import hashlib
import json
import re
from itertools import groupby

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.contrib.auth.views import LogoutView as DjangoLogoutView
from django.contrib.messages.views import SuccessMessageMixin
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import Prefetch, Q
from django.db.models.functions import Lower
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseServerError,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import get_language, gettext
from django.utils.translation import gettext_lazy as _
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)

from .data_export import export_user_data
from .forms import (
    AccountDeleteForm,
    CropForm,
    CultivationForm,
    ErrorReportForm,
    FieldForm,
    FieldWorkForm,
    HarvestForm,
    LoginForm,
    ProfileEditForm,
    RegistrationForm,
    SprayingForm,
)
from .models import (
    SEASON_YEAR_MAX,
    SEASON_YEAR_MIN,
    Crop,
    Cultivation,
    ErrorReport,
    ErrorReportAttachment,
    Field,
    FieldWork,
    Harvest,
    PrivacyAcceptance,
    Spraying,
    UserActivity,
)
from .services import geometry
from .services.report_export import (
    build_field_report_pdf,
    build_field_report_xlsx,
    export_filename,
)
from .services.reports import (
    calculate_totals,
    get_cultivation_report,
    get_cultivation_reports,
    get_field_report,
    get_user_report,
)


def home(request):
    """Home page: app description for guests, dashboard with a next-step hint for signed-in users."""
    if not request.user.is_authenticated:
        return render(request, "core/home.html")

    totals = get_user_report(request.user)["totals"]
    no_crops = not Crop.objects.exists()
    if totals["field_count"] == 0:
        next_step = {
            "title": gettext("Add your first field"),
            "text": gettext("A field is the starting point: on it you record cultivations, works, sprayings and harvests."),
            "button": gettext("Add field"),
            "url": reverse("core:field_create"),
        }
    elif totals["cultivation_count"] == 0:
        next_step = {
            "title": gettext("Add a cultivation to your field"),
            "text": gettext("Choose a crop and a season year to start recording treatments and harvests."),
            "button": gettext("Add cultivation"),
            "url": reverse("core:cultivation_create"),
        }
    elif totals["work_count"] + totals["spraying_count"] + totals["harvest_count"] == 0:
        next_step = {
            "title": gettext("Record your first work or harvest"),
            "text": gettext("Add a completed work, spraying or harvest and the report will calculate costs and profit."),
            "button": gettext("Record work"),
            "url": reverse("core:fieldwork_create"),
        }
    else:
        next_step = {
            "title": gettext("Check your farm results"),
            "text": gettext("The report shows costs, revenue and profit for fields and cultivations."),
            "button": gettext("View report"),
            "url": reverse("core:report_dashboard"),
        }
    return render(
        request,
        "core/dashboard.html",
        {"totals": totals, "next_step": next_step, "no_crops": no_crops},
    )


SEASON_YEAR_PATTERN = re.compile(r"[0-9]{4}")


def parse_filter_date(value):
    try:
        return parse_date(value)
    except ValueError:
        return None


def parse_season_year(value):
    if not value:
        return None, True
    if SEASON_YEAR_PATTERN.fullmatch(value) and SEASON_YEAR_MIN <= int(value) <= SEASON_YEAR_MAX:
        return int(value), True
    return None, False


class RegisterView(FormView):
    template_name = "core/register.html"
    form_class = RegistrationForm
    success_url = reverse_lazy("core:login")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("core:home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        with transaction.atomic():
            user = form.save()
            PrivacyAcceptance.objects.create(
                user=user, policy_version=settings.PRIVACY_POLICY_VERSION
            )
        messages.success(
            self.request,
            gettext("Your account has been created. You can log in now."),
        )
        return super().form_valid(form)


LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60


class LoginView(DjangoLoginView):
    """Login with a lockout after a series of failed attempts (per IP address and username)."""

    template_name = "core/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def _failure_cache_key(self):
        username = self.request.POST.get("username", "").strip().lower()
        identity = f"{self.request.META.get('REMOTE_ADDR', '')}|{username}"
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return f"login-failures:{digest}"

    def post(self, request, *args, **kwargs):
        self._locked_out = (
            cache.get(self._failure_cache_key(), 0) >= LOGIN_MAX_FAILURES
        )
        if self._locked_out:
            form = self.get_form()
            form.add_error(
                None,
                gettext("Too many failed login attempts. Try again in a few minutes."),
            )
            return self.form_invalid(form)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        cache.delete(self._failure_cache_key())
        return super().form_valid(form)

    def form_invalid(self, form):
        if not self._locked_out:
            key = self._failure_cache_key()
            cache.add(key, 0, LOGIN_LOCKOUT_SECONDS)
            try:
                cache.incr(key)
            except ValueError:
                cache.set(key, 1, LOGIN_LOCKOUT_SECONDS)
        return super().form_invalid(form)


class LogoutView(DjangoLogoutView):
    http_method_names = ["post", "options"]


class ProfileView(LoginRequiredMixin, TemplateView):
    template_name = "core/profile.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["error_report_count"] = self.request.user.error_reports.count()
        return context


class ProfileEditView(LoginRequiredMixin, FormView):
    template_name = "core/profile_edit.html"
    form_class = ProfileEditForm
    success_url = reverse_lazy("core:profile")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.save()
        messages.success(self.request, gettext("Your profile has been updated."))
        return super().form_valid(form)


class PasswordChangeView(LoginRequiredMixin, FormView):
    template_name = "core/password_change.html"
    form_class = PasswordChangeForm
    success_url = reverse_lazy("core:profile")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        user = form.save()
        update_session_auth_hash(self.request, user)
        messages.success(self.request, gettext("Your password has been changed."))
        return super().form_valid(form)


def text_template(folder):
    """Long texts (privacy policy, flyer) are a template per language: core/<folder>/<lang>.html."""
    language = (get_language() or "pl").split("-")[0]
    if language not in ("pl", "uk", "en"):
        language = "pl"
    return f"core/{folder}/{language}.html"


class AboutView(TemplateView):
    """What the app is and what it is for, as a two-page A4 flyer (open to everyone;
    linked for visitors who are not signed in). Page 1 is for farmers, page 2 is
    about the project: team, problem and solution, technology, future plans."""

    template_name = "core/about.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["flyer_text_template"] = text_template("about")
        context["flyer_page2_template"] = text_template("about_page2")
        context["site_host"] = self.request.get_host()
        return context


class PrivacyPolicyView(TemplateView):
    """The privacy policy; its text is a separate template per language."""

    template_name = "core/privacy.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            "policy_text_template": text_template("privacy"),
            "policy_version": settings.PRIVACY_POLICY_VERSION,
            "controller": settings.PRIVACY_CONTROLLER,
            "contact_email": settings.PRIVACY_CONTACT_EMAIL,
            "retention_days": settings.ACTIVITY_RETENTION_DAYS,
        })
        return context


class DataExportView(LoginRequiredMixin, View):
    """Downloads all data of the signed-in user as a JSON file (GDPR art. 15, 20)."""

    def get(self, request):
        data = export_user_data(request.user)
        filename = f"farmer-app-data-{request.user.pk}-{timezone.localdate():%Y-%m-%d}.json"
        response = JsonResponse(
            data, json_dumps_params={"ensure_ascii": False, "indent": 2}
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "no-store"
        return response


class AccountDeleteView(LoginRequiredMixin, FormView):
    """Deletes the signed-in user's account with all their data (GDPR art. 17).

    Fields (with their cultivations, works, sprayings and harvests) and error
    reports (with their attachment files) go with the user through CASCADE.
    The activity trail stays anonymised (UserActivity.anonymize_for): without the
    user link and the login, only the former account number, and it is removed
    after ACTIVITY_RETENTION_DAYS like all other entries.
    The shared crop catalog is not personal data and stays.
    """

    template_name = "core/account_delete.html"
    form_class = AccountDeleteForm
    success_url = reverse_lazy("core:home")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        user = self.request.user
        with transaction.atomic():
            UserActivity.anonymize_for(user)
            self.request._log_deleted_user_id = user.pk
            user.delete()
        logout(self.request)
        messages.success(
            self.request, gettext("Your account and all its data have been deleted.")
        )
        return redirect(self.get_success_url())


class UniqueConflictMixin:
    """Save the form and show a form error if the database reports a unique conflict.

    Two requests can pass form validation with the same unique values at the same
    time (for example a double-clicked submit button). The second save then fails
    on the unique index; this turns that failure into a form error instead of
    HTTP 500. Any other IntegrityError is re-raised.
    """

    unique_conflict_field = None
    unique_conflict_message = ""
    success_message = ""

    def get_success_message(self):
        return self.success_message

    def has_unique_conflict(self, form):
        instance = form.instance
        try:
            instance.validate_unique()
            for constraint in instance._meta.constraints:
                if isinstance(constraint, models.UniqueConstraint):
                    constraint.validate(type(instance), instance)
        except ValidationError:
            return True
        return False

    def form_valid(self, form):
        try:
            with transaction.atomic():
                response = super().form_valid(form)
        except IntegrityError:
            if not self.has_unique_conflict(form):
                raise
            form.add_error(self.unique_conflict_field, self.unique_conflict_message)
            return self.form_invalid(form)
        messages.success(self.request, self.get_success_message())
        return response


class FieldOwnerQuerysetMixin(LoginRequiredMixin):
    model = Field

    def get_queryset(self):
        return Field.objects.filter(owner=self.request.user)


class FieldFormUserMixin:
    form_class = FieldForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs


def selected_crop_filters(params):
    """Valid crop group and crop type from the query string: (group, crop_id)."""
    group = params.get("crop_group", "")
    crop_id = params.get("crop", "")
    return (
        group if group in Crop.Category.values else "",
        crop_id if crop_id.isdigit() else "",
    )


def filter_by_crop(queryset, params, crop_path):
    """Filter by crop group and crop type; crop_path leads to the Crop, e.g.
    "crop" for cultivations or "cultivation__crop" for harvests."""
    group, crop_id = selected_crop_filters(params)
    if group:
        queryset = queryset.filter(**{f"{crop_path}__category": group})
    if crop_id:
        queryset = queryset.filter(**{f"{crop_path}_id": crop_id})
    return queryset


def crop_filter_context(params, user):
    """Context for core/partials/crop_filters.html.

    Only crop types the user grows are offered: the catalog is shared, so other
    users' crop names would mean nothing here and would show what others grow.
    """
    crops = Crop.objects.filter(cultivations__field__owner=user).distinct()
    crops = sorted(crops.only("id", "name", "category"), key=lambda c: c.name.casefold())
    crops_by_group = [
        {"label": label, "crops": [crop for crop in crops if crop.category == value]}
        for value, label in Crop.Category.choices
    ]
    return {
        "crop_groups": Crop.Category.choices,
        "crops_by_group": [group for group in crops_by_group if group["crops"]],
        "selected_crop_group": params.get("crop_group", ""),
        "selected_crop": params.get("crop", ""),
    }


def group_cultivations_by_season(cultivations):
    """Group cultivations already ordered by season year (newest first)."""
    return [
        {"year": year, "cultivations": list(items)}
        for year, items in groupby(cultivations, key=lambda cultivation: cultivation.season_year)
    ]


class FieldListView(FieldOwnerQuerysetMixin, ListView):
    template_name = "core/field_list.html"
    context_object_name = "fields"
    paginate_by = 10

    def get_queryset(self):
        # Only the season years are needed for the list, fetched in one extra query.
        season_cultivations = Cultivation.objects.only("id", "field_id", "season_year").order_by(
            "-season_year"
        )
        queryset = (
            super()
            .get_queryset()
            .order_by("name")
            .prefetch_related(
                Prefetch("cultivations", queryset=season_cultivations, to_attr="season_cultivations")
            )
        )
        query = self.request.GET.get("q", "").strip()
        soil_type = self.request.GET.get("soil_type", "")
        location_method = self.request.GET.get("location_method", "")

        if query:
            queryset = queryset.filter(
                Q(name__icontains=query)
                | Q(parcel_identifier__icontains=query)
            )
        if soil_type:
            queryset = queryset.filter(soil_type=soil_type)
        if location_method:
            queryset = queryset.filter(location_method=location_method)
        group, crop_id = selected_crop_filters(self.request.GET)
        if group or crop_id:
            # Fields where the chosen crop is (or was) grown in any season.
            grown = filter_by_crop(Cultivation.objects.all(), self.request.GET, "crop")
            queryset = queryset.filter(pk__in=grown.values("field_id"))
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for field in context["fields"]:
            # Unique years, newest first; the prefetch is already ordered descending.
            field.season_years = list(
                dict.fromkeys(cultivation.season_year for cultivation in field.season_cultivations)
            )
        query_parameters = self.request.GET.copy()
        query_parameters.pop("page", None)
        context.update(
            {
                "query": self.request.GET.get("q", ""),
                "selected_soil_type": self.request.GET.get("soil_type", ""),
                "selected_location_method": self.request.GET.get(
                    "location_method", ""
                ),
                "soil_type_choices": Field.SoilType.choices,
                "location_method_choices": Field.LocationMethod.choices,
                "querystring": query_parameters.urlencode(),
                **crop_filter_context(self.request.GET, self.request.user),
            }
        )
        return context


class FieldDetailView(FieldOwnerQuerysetMixin, DetailView):
    template_name = "core/field_detail.html"
    context_object_name = "field"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cultivations = self.object.cultivations.select_related("crop").order_by(
            "-season_year", "crop__name"
        )
        context["season_groups"] = group_cultivations_by_season(cultivations)
        if self.object.boundary:
            context["outline_json"] = json.dumps(self.object.boundary)
            context["outline_area_ha"] = geometry.area_ha(self.object.boundary)
        return context


class FieldCreateView(LoginRequiredMixin, FieldFormUserMixin, UniqueConflictMixin, CreateView):
    model = Field
    template_name = "core/field_form.html"
    unique_conflict_field = "name"
    unique_conflict_message = _("You already have a field with this name.")
    success_message = _("The field has been created.")

    def form_valid(self, form):
        form.instance.owner = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("core:field_detail", kwargs={"pk": self.object.pk})


class FieldUpdateView(
    FieldOwnerQuerysetMixin, FieldFormUserMixin, UniqueConflictMixin, UpdateView
):
    template_name = "core/field_form.html"
    context_object_name = "field"
    unique_conflict_field = "name"
    unique_conflict_message = _("You already have a field with this name.")
    success_message = _("The field has been updated.")

    def form_valid(self, form):
        form.instance.owner = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("core:field_detail", kwargs={"pk": self.object.pk})


class FieldDeleteView(FieldOwnerQuerysetMixin, DeleteView):
    template_name = "core/field_confirm_delete.html"
    context_object_name = "field"
    success_url = reverse_lazy("core:field_list")
    http_method_names = ["get", "post", "head", "options"]

    def form_valid(self, form):
        messages.success(self.request, gettext("The field has been deleted."))
        return super().form_valid(form)


class CultivationOwnerQuerysetMixin(LoginRequiredMixin):
    model = Cultivation

    def get_queryset(self):
        return Cultivation.objects.filter(
            field__owner=self.request.user
        ).select_related("field", "crop")


class CultivationFormUserMixin:
    form_class = CultivationForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["has_fields"] = Field.objects.filter(owner=self.request.user).exists()
        context["has_crops"] = Crop.objects.exists()
        return context


class CropListView(LoginRequiredMixin, ListView):
    template_name = "core/crop_list.html"
    context_object_name = "crops"
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        queryset = Crop.objects.order_by(Lower("name"), "name")
        group = self.request.GET.get("crop_group", "")
        if group in Crop.Category.values:
            queryset = queryset.filter(category=group)
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(name__icontains=query)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        crops = list(context["crops"])
        context.update({
            "crop_groups": Crop.Category.choices,
            "selected_crop_group": self.request.GET.get("crop_group", ""),
            "query": self.request.GET.get("q", ""),
            "groups": [
                {"value": value, "label": label,
                 "crops": [crop for crop in crops if crop.category == value]}
                for value, label in Crop.Category.choices
                if any(crop.category == value for crop in crops)
            ],
            "crop_count": len(crops),
        })
        return context


class CropCreateView(LoginRequiredMixin, UniqueConflictMixin, CreateView):
    model = Crop
    form_class = CropForm
    template_name = "core/crop_form.html"
    success_url = reverse_lazy("core:crop_list")
    http_method_names = ["get", "post", "head", "options"]
    unique_conflict_field = "name"
    unique_conflict_message = _("A crop type with this name already exists.")

    def get_success_message(self):
        return gettext("Crop type “%(name)s” has been added.") % {"name": self.object.name}


class CultivationListView(CultivationOwnerQuerysetMixin, ListView):
    template_name = "core/cultivation_list.html"
    context_object_name = "cultivations"
    paginate_by = 10

    def get_queryset(self):
        queryset = super().get_queryset().order_by(
            "-season_year", "field__name", "crop__name"
        )
        field_id = self.request.GET.get("field", "")
        status = self.request.GET.get("status", "")
        season_year, _ = parse_season_year(self.request.GET.get("season_year", ""))

        if field_id.isdigit():
            queryset = queryset.filter(field_id=field_id)
        queryset = filter_by_crop(queryset, self.request.GET, "crop")
        if status in Cultivation.Status.values:
            queryset = queryset.filter(status=status)
        if season_year is not None:
            queryset = queryset.filter(season_year=season_year)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query_parameters = self.request.GET.copy()
        query_parameters.pop("page", None)
        user_fields = Field.objects.filter(owner=self.request.user).order_by("name")
        context.update(
            {
                "user_fields": user_fields,
                "has_fields": user_fields.exists(),
                "status_choices": Cultivation.Status.choices,
                "selected_field": self.request.GET.get("field", ""),
                **crop_filter_context(self.request.GET, self.request.user),
                "selected_status": self.request.GET.get("status", ""),
                "selected_season_year": self.request.GET.get("season_year", ""),
                "querystring": query_parameters.urlencode(),
            }
        )
        return context


class CultivationDetailView(CultivationOwnerQuerysetMixin, DetailView):
    template_name = "core/cultivation_detail.html"
    context_object_name = "cultivation"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "work_count": self.object.works.count(),
                "spraying_count": self.object.sprayings.count(),
                "harvest_count": self.object.harvests.count(),
                "works": self.object.works.order_by("-work_date", "-id"),
                "sprayings": self.object.sprayings.order_by(
                    "-spraying_date", "-id"
                ),
                "harvests": self.object.harvests.order_by("-harvest_date", "-id"),
            }
        )
        return context


class CultivationCreateView(
    LoginRequiredMixin, CultivationFormUserMixin, UniqueConflictMixin, CreateView
):
    model = Cultivation
    template_name = "core/cultivation_form.html"
    unique_conflict_message = _("This crop is already assigned to this field and season.")
    success_message = _("The cultivation has been created.")

    def get_initial(self):
        initial = super().get_initial()
        field_id = self.request.GET.get("field", "")
        if field_id.isdigit():
            field = Field.objects.filter(
                pk=field_id, owner=self.request.user
            ).first()
            if field is not None:
                initial["field"] = field
        return initial

    def get_success_url(self):
        return reverse("core:cultivation_detail", kwargs={"pk": self.object.pk})


class CultivationUpdateView(
    CultivationOwnerQuerysetMixin, CultivationFormUserMixin, UniqueConflictMixin, UpdateView
):
    template_name = "core/cultivation_form.html"
    context_object_name = "cultivation"
    unique_conflict_message = _("This crop is already assigned to this field and season.")
    success_message = _("The cultivation has been updated.")

    def get_success_url(self):
        return reverse("core:cultivation_detail", kwargs={"pk": self.object.pk})


class CultivationDeleteView(CultivationOwnerQuerysetMixin, DeleteView):
    template_name = "core/cultivation_confirm_delete.html"
    context_object_name = "cultivation"
    success_url = reverse_lazy("core:cultivation_list")
    http_method_names = ["get", "post", "head", "options"]

    def form_valid(self, form):
        messages.success(self.request, gettext("The cultivation has been deleted."))
        return super().form_valid(form)


class CultivationEventOwnerMixin(LoginRequiredMixin):
    """Limit cultivation events (works, sprayings, harvests) to fields of the signed-in owner."""

    def get_queryset(self):
        return self.model.objects.filter(
            cultivation__field__owner=self.request.user
        ).select_related("cultivation", "cultivation__field", "cultivation__crop")


class CultivationEventFormMixin:
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["has_cultivations"] = Cultivation.objects.filter(
            field__owner=self.request.user
        ).exists()
        return context


class CultivationEventListView(CultivationEventOwnerMixin, ListView):
    """List with search and filters shared by works, sprayings and harvests.

    Subclasses set ``date_field``, ``search_fields`` (extra text fields)
    and ``choice_filters`` as tuples ``(parameter, context_choices_name, enum)``.
    """

    paginate_by = 10
    date_field = None
    search_fields = ()
    choice_filters = ()

    def get_queryset(self):
        queryset = super().get_queryset().order_by(f"-{self.date_field}", "-id")
        params = self.request.GET
        query = params.get("q", "").strip()
        cultivation_id = params.get("cultivation", "")
        field_id = params.get("field", "")
        date_from = parse_filter_date(params.get("date_from", ""))
        date_to = parse_filter_date(params.get("date_to", ""))

        if query:
            condition = (
                Q(cultivation__field__name__icontains=query)
                | Q(cultivation__crop__name__icontains=query)
            )
            for name in self.search_fields:
                condition |= Q(**{f"{name}__icontains": query})
            queryset = queryset.filter(condition)
        if cultivation_id.isdigit():
            queryset = queryset.filter(cultivation_id=cultivation_id)
        if field_id.isdigit():
            queryset = queryset.filter(cultivation__field_id=field_id)
        queryset = filter_by_crop(queryset, params, "cultivation__crop")
        for param, _context_name, choices in self.choice_filters:
            value = params.get(param, "")
            if value in choices.values:
                queryset = queryset.filter(**{param: value})
        if date_from:
            queryset = queryset.filter(**{f"{self.date_field}__gte": date_from})
        if date_to:
            queryset = queryset.filter(**{f"{self.date_field}__lte": date_to})
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        query_parameters = params.copy()
        query_parameters.pop("page", None)
        context.update(
            {
                "user_fields": Field.objects.filter(
                    owner=self.request.user
                ).order_by("name"),
                "user_cultivations": Cultivation.objects.filter(
                    field__owner=self.request.user
                ).select_related("field", "crop").order_by(
                    "-season_year", "field__name", "crop__name"
                ),
                "selected_cultivation": params.get("cultivation", ""),
                "selected_field": params.get("field", ""),
                "selected_date_from": params.get("date_from", ""),
                "selected_date_to": params.get("date_to", ""),
                "query": params.get("q", ""),
                "querystring": query_parameters.urlencode(),
                **crop_filter_context(params, self.request.user),
            }
        )
        for param, context_name, choices in self.choice_filters:
            context[context_name] = choices.choices
            context[f"selected_{param}"] = params.get(param, "")
        return context


class CultivationEventCreateView(
    LoginRequiredMixin, CultivationEventFormMixin, SuccessMessageMixin, CreateView
):
    detail_url_name = None

    def get_initial(self):
        initial = super().get_initial()
        cultivation_id = self.request.GET.get("cultivation", "")
        if cultivation_id.isdigit():
            cultivation = Cultivation.objects.filter(
                pk=cultivation_id, field__owner=self.request.user
            ).select_related("field", "crop").first()
            if cultivation:
                initial["cultivation"] = cultivation
        return initial

    def get_success_url(self):
        return reverse(self.detail_url_name, kwargs={"pk": self.object.pk})


class CultivationEventUpdateView(
    CultivationEventOwnerMixin,
    CultivationEventFormMixin,
    SuccessMessageMixin,
    UpdateView,
):
    detail_url_name = None

    def get_success_url(self):
        return reverse(self.detail_url_name, kwargs={"pk": self.object.pk})


class CultivationEventDeleteView(
    CultivationEventOwnerMixin, SuccessMessageMixin, DeleteView
):
    http_method_names = ["get", "post", "head", "options"]

    def get_success_url(self):
        return reverse(
            "core:cultivation_detail", kwargs={"pk": self.object.cultivation_id}
        )


class FieldWorkListView(CultivationEventListView):
    model = FieldWork
    template_name = "core/fieldwork_list.html"
    context_object_name = "works"
    date_field = "work_date"
    search_fields = ("description",)
    choice_filters = (("work_type", "work_type_choices", FieldWork.WorkType),)


class FieldWorkDetailView(CultivationEventOwnerMixin, DetailView):
    model = FieldWork
    template_name = "core/fieldwork_detail.html"
    context_object_name = "work"


class FieldWorkCreateView(CultivationEventCreateView):
    model = FieldWork
    form_class = FieldWorkForm
    template_name = "core/fieldwork_form.html"
    detail_url_name = "core:fieldwork_detail"
    success_message = _("The work has been created.")


class FieldWorkUpdateView(CultivationEventUpdateView):
    model = FieldWork
    form_class = FieldWorkForm
    template_name = "core/fieldwork_form.html"
    context_object_name = "work"
    detail_url_name = "core:fieldwork_detail"
    success_message = _("The work has been updated.")


class FieldWorkDeleteView(CultivationEventDeleteView):
    model = FieldWork
    template_name = "core/fieldwork_confirm_delete.html"
    context_object_name = "work"
    success_message = _("The work has been deleted.")


class SprayingListView(CultivationEventListView):
    model = Spraying
    template_name = "core/spraying_list.html"
    context_object_name = "sprayings"
    date_field = "spraying_date"
    search_fields = ("product_name", "description")
    choice_filters = (("unit", "unit_choices", Spraying.Unit),)


class SprayingDetailView(CultivationEventOwnerMixin, DetailView):
    model = Spraying
    template_name = "core/spraying_detail.html"
    context_object_name = "spraying"


class SprayingCreateView(CultivationEventCreateView):
    model = Spraying
    form_class = SprayingForm
    template_name = "core/spraying_form.html"
    detail_url_name = "core:spraying_detail"
    success_message = _("The spraying has been created.")


class SprayingUpdateView(CultivationEventUpdateView):
    model = Spraying
    form_class = SprayingForm
    template_name = "core/spraying_form.html"
    context_object_name = "spraying"
    detail_url_name = "core:spraying_detail"
    success_message = _("The spraying has been updated.")


class SprayingDeleteView(CultivationEventDeleteView):
    model = Spraying
    template_name = "core/spraying_confirm_delete.html"
    context_object_name = "spraying"
    success_message = _("The spraying has been deleted.")


class HarvestListView(CultivationEventListView):
    model = Harvest
    template_name = "core/harvest_list.html"
    context_object_name = "harvests"
    date_field = "harvest_date"
    search_fields = ("notes",)
    choice_filters = (
        ("unit", "unit_choices", Harvest.Unit),
        ("disposition", "disposition_choices", Harvest.Disposition),
    )


class HarvestDetailView(CultivationEventOwnerMixin, DetailView):
    model = Harvest
    template_name = "core/harvest_detail.html"
    context_object_name = "harvest"


class HarvestCreateView(CultivationEventCreateView):
    model = Harvest
    form_class = HarvestForm
    template_name = "core/harvest_form.html"
    detail_url_name = "core:harvest_detail"
    success_message = _("The harvest has been created.")


class HarvestUpdateView(CultivationEventUpdateView):
    model = Harvest
    form_class = HarvestForm
    template_name = "core/harvest_form.html"
    context_object_name = "harvest"
    detail_url_name = "core:harvest_detail"
    success_message = _("The harvest has been updated.")


class HarvestDeleteView(CultivationEventDeleteView):
    model = Harvest
    template_name = "core/harvest_confirm_delete.html"
    context_object_name = "harvest"
    success_message = _("The harvest has been deleted.")


class ReportDashboardView(LoginRequiredMixin, TemplateView):
    template_name = "core/report_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user_fields = Field.objects.filter(owner=self.request.user).order_by("name")
        field_value = self.request.GET.get("field", "")
        season_value = self.request.GET.get("season_year", "")
        season_year, valid_year = parse_season_year(season_value)
        selected_field = None
        valid_field = not field_value
        if field_value.isdigit():
            selected_field = user_fields.filter(pk=field_value).first()
            valid_field = selected_field is not None

        params = self.request.GET
        crop_group, crop_id = selected_crop_filters(params)
        valid_crop = (
            params.get("crop_group", "") == crop_group and params.get("crop", "") == crop_id
        )
        selected_crop = Crop.objects.filter(pk=crop_id).first() if crop_id else None
        if crop_id and selected_crop is None:
            valid_crop = False

        if valid_field and valid_year and valid_crop:
            report = get_user_report(
                self.request.user,
                field=selected_field,
                season_year=season_year,
                crop_group=crop_group or None,
                crop=selected_crop,
            )
        else:
            empty_queryset = Cultivation.objects.none()
            report = {
                "totals": calculate_totals(empty_queryset),
                "cultivation_reports": get_cultivation_reports(empty_queryset),
                "crop_summaries": [],
            }
            report["totals"]["field_count"] = 0

        context.update(
            {
                **report,
                **crop_filter_context(params, self.request.user),
                "user_fields": user_fields,
                "selected_field": field_value,
                "selected_season_year": season_value,
                "invalid_filters": not (valid_field and valid_year and valid_crop),
                # What the report shows, in words (see report_dashboard.html).
                "scope_field": selected_field,
                "scope_season": season_year,
                "scope_crop": selected_crop,
                "scope_crop_group": Crop.Category(crop_group).label if crop_group else "",
            }
        )
        return context


def _field_report_for_season(field, season_value):
    """The field report for the season_year query value: (report, season_year, valid)."""
    season_year, valid_year = parse_season_year(season_value)
    if valid_year:
        return get_field_report(field, season_year=season_year), season_year, True
    report = {
        "field": field,
        "totals": calculate_totals(Cultivation.objects.none()),
        "cultivation_reports": [],
    }
    report["totals"]["field_count"] = 1
    return report, None, False


class FieldReportView(LoginRequiredMixin, DetailView):
    model = Field
    template_name = "core/field_report.html"
    context_object_name = "field"

    def get_queryset(self):
        return Field.objects.filter(owner=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        season_value = self.request.GET.get("season_year", "")
        report, _season_year, valid_year = _field_report_for_season(self.object, season_value)
        context.update(
            {
                **report,
                "selected_season_year": season_value,
                "invalid_filter": not valid_year,
            }
        )
        return context


class FieldReportExportView(LoginRequiredMixin, View):
    """Downloads the field report as PDF or Excel, for the same season as the page."""

    FORMATS = {
        "pdf": (build_field_report_pdf, "application/pdf"),
        "xlsx": (
            build_field_report_xlsx,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
    }

    def get(self, request, pk, file_format):
        field = get_object_or_404(Field, pk=pk, owner=request.user)
        report, season_year, valid_year = _field_report_for_season(
            field, request.GET.get("season_year", "")
        )
        if not valid_year:
            return HttpResponseBadRequest(gettext("The given year is not valid."))
        build, content_type = self.FORMATS[file_format]
        response = HttpResponse(build(report, season_year), content_type=content_type)
        filename = export_filename(field, season_year, file_format)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "no-store"
        return response


class CultivationReportView(LoginRequiredMixin, DetailView):
    model = Cultivation
    template_name = "core/cultivation_report.html"
    context_object_name = "cultivation"

    def get_queryset(self):
        return Cultivation.objects.filter(
            field__owner=self.request.user
        ).select_related("field", "crop")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["report"] = get_cultivation_report(self.object)
        return context


class ErrorReportOwnerQuerysetMixin(LoginRequiredMixin):
    model = ErrorReport

    def get_queryset(self):
        return ErrorReport.objects.filter(user=self.request.user)


class ErrorReportListView(ErrorReportOwnerQuerysetMixin, ListView):
    template_name = "core/error_report_list.html"
    context_object_name = "error_reports"
    paginate_by = 10

    def get_queryset(self):
        queryset = super().get_queryset().order_by("-created_at")
        category = self.request.GET.get("category", "")
        status = self.request.GET.get("status", "")
        if category in ErrorReport.Category.values:
            queryset = queryset.filter(category=category)
        if status in ErrorReport.Status.values:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "category_choices": ErrorReport.Category.choices,
                "status_choices": ErrorReport.Status.choices,
                "selected_category": self.request.GET.get("category", ""),
                "selected_status": self.request.GET.get("status", ""),
            }
        )
        return context


class ErrorReportDetailView(ErrorReportOwnerQuerysetMixin, DetailView):
    template_name = "core/error_report_detail.html"
    context_object_name = "error_report"


class ErrorReportCreateView(LoginRequiredMixin, CreateView):
    model = ErrorReport
    form_class = ErrorReportForm
    template_name = "core/error_report_form.html"

    def get_source_page(self):
        """Address of the page the report was opened from (only a path within this app)."""
        source = self.request.GET.get("from", "")
        if source.startswith("/") and url_has_allowed_host_and_scheme(
            source, allowed_hosts={self.request.get_host()}
        ):
            return source
        return ""

    def get_error_code(self):
        """Request code from the error page (core/500.html), only when it looks like one."""
        code = self.request.GET.get("code", "")
        return code if re.fullmatch(r"[0-9a-f]{10}", code) else ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["source_page"] = self.get_source_page()
        context["error_code"] = self.get_error_code()
        return context

    def form_valid(self, form):
        form.instance.user = self.request.user
        form.instance.status = ErrorReport.Status.NEW
        # The page is kept next to the report, not written into the description.
        form.instance.page = self.get_source_page()[:500]
        form.instance.error_code = self.get_error_code()
        response = super().form_valid(form)
        messages.success(self.request, gettext("The error report has been created."))
        return response

    def get_success_url(self):
        return reverse("core:error_report_detail", kwargs={"pk": self.object.pk})


class ErrorReportAttachmentView(LoginRequiredMixin, View):
    """Sends an attachment to the report's author or to an administrator who may view
    reports. Images open in the browser, PDF files are downloaded."""

    def get(self, request, pk):
        attachment = get_object_or_404(
            ErrorReportAttachment.objects.select_related("report"), pk=pk
        )
        user = request.user
        allowed = attachment.report.user_id == user.pk or (
            user.is_staff and user.has_perm("core.view_errorreport")
        )
        if not allowed:
            raise Http404
        try:
            handle = attachment.file.open("rb")
        except FileNotFoundError as error:
            raise Http404 from error
        response = FileResponse(
            handle,
            content_type=attachment.content_type,
            as_attachment=not attachment.is_image,
            filename=attachment.original_name,
        )
        response["Cache-Control"] = "private, no-store"
        return response


def server_error(request):
    """Error 500 page with the request code (core/activity.py), so the user can
    give it in a report and the log lines of that request can be found."""
    from django.template import loader
    from django.utils.translation import get_language

    request_id = getattr(request, "request_id", "")
    try:
        # No context processors: they could hit the same broken database.
        body = loader.render_to_string("core/500.html", {
            "request": request, "request_id": request_id, "LANGUAGE_CODE": get_language(),
        })
    except Exception:  # noqa: BLE001 - the error page itself must not fail
        body = f"Server error. Error code: {request_id}" if request_id else "Server error."
        return HttpResponseServerError(body, content_type="text/plain; charset=utf-8")
    return HttpResponseServerError(body)
