"""Locality and parcel lookups (core.services.geodata), hint views and the field form.

The external services are never called: core.services.geodata._fetch is replaced.
"""

import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from ..forms import FieldForm
from ..services import geodata

LOCALITIES = [
    {"sym": "0093562", "nazwa": "Niemcz", "gmina": "Osielsko", "powiat": "bydgoski",
     "wojewodztwo": "KUJAWSKO-POMORSKIE", "label": "Niemcz (Osielsko, kujawsko-pomorskie)"},
]
REGION_ANSWER = "0\n040306_2.0008|Niemcz|Osielsko|powiat bydgoski|kujawsko-pomorskie\n"
PARCEL_ANSWER = (
    "0\n040306_2.0008.100/1|kujawsko-pomorskie|powiat bydgoski|Osielsko|Niemcz|100/1|"
    "18.0486198,53.1822498,18.0488512,53.1825087\n"
)
NOT_FOUND = "-1 brak wyników\n"
# A square of about 100 m x 100 m near Niemcz, as ULDK answers (longitude first).
PARCEL_AT_ANSWER = (
    "0\n040306_2.0008.100/1|SRID=4326;POLYGON((18.0480 53.1820,18.0495 53.1820,"
    "18.0495 53.1829,18.0480 53.1829,18.0480 53.1820))\n"
)


def fake_fetch(answers):
    """_fetch replacement: picks the answer by URL path or ULDK request name."""
    def fetch(url, params, headers=None):
        key = params.get("request") or url.rsplit("/v1/", 1)[-1]
        answer = answers[key]
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            answer = answer(params)
        return answer if isinstance(answer, str) else json.dumps(answer)
    return fetch


class GeodataServiceTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_search_localities_maps_fields(self):
        with mock.patch.object(geodata, "_fetch", fake_fetch({"miejscowosci": LOCALITIES})):
            result = geodata.search_localities("Niemcz")

        self.assertEqual(result[0]["sym"], "0093562")
        self.assertEqual(result[0]["commune"], "Osielsko")
        self.assertEqual(result[0]["voivodeship"], "kujawsko-pomorskie")

    def test_short_query_does_not_call_the_service(self):
        with mock.patch.object(geodata, "_fetch") as fetch:
            self.assertEqual(geodata.search_localities("N"), [])
        fetch.assert_not_called()

    def test_find_region_filters_by_commune(self):
        answer = REGION_ANSWER + "123456_1.0001|Niemcz|Inna|powiat x|y\n"
        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetRegionByNameOrId": answer})):
            self.assertEqual(geodata.find_region("Niemcz", "Osielsko"), "040306_2.0008")
            self.assertIsNone(geodata.find_region("Niemcz"))  # two regions, no commune

    def test_get_parcel_returns_centre_of_extent(self):
        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetParcelById": PARCEL_ANSWER})):
            parcel = geodata.get_parcel("040306_2.0008.100/1")

        self.assertEqual(parcel["id"], "040306_2.0008.100/1")
        self.assertEqual(parcel["latitude"], Decimal("53.182379"))
        self.assertEqual(parcel["longitude"], Decimal("18.048736"))

    def test_missing_parcel_is_none(self):
        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetParcelById": NOT_FOUND})):
            self.assertIsNone(geodata.get_parcel("040306_2.0008.50"))

    def test_uldk_error_raises_service_error(self):
        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetParcelById": "Błąd serwera"})):
            with self.assertRaises(geodata.GeoServiceError):
                geodata.get_parcel("040306_2.0008.100/1")


@override_settings(GEODATA_ENABLED=True)
class GeoHintViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username="hints", password="StrongPass!2026")

    def test_anonymous_user_is_refused(self):
        response = self.client.get(reverse("core:geo_localities"), {"q": "Niemcz"})

        self.assertEqual(response.status_code, 403)

    def test_localities_hint(self):
        self.client.force_login(self.user)
        with mock.patch.object(geodata, "_fetch", fake_fetch({"miejscowosci": LOCALITIES})):
            response = self.client.get(reverse("core:geo_localities"), {"q": "Niemcz"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["name"], "Niemcz")

    def test_service_failure_answers_503(self):
        self.client.force_login(self.user)
        error = geodata.GeoServiceError("down")
        with mock.patch.object(geodata, "_fetch", fake_fetch({"miejscowosci": error})):
            response = self.client.get(reverse("core:geo_localities"), {"q": "Niemcz"})

        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["available"])

    def test_requests_are_limited_per_user(self):
        self.client.force_login(self.user)
        with mock.patch("core.geo_views.HINT_REQUESTS_PER_MINUTE", 2), \
                mock.patch.object(geodata, "_fetch", fake_fetch({"miejscowosci": LOCALITIES})):
            codes = [
                self.client.get(reverse("core:geo_localities"), {"q": "Niemcz"}).status_code
                for _ in range(3)
            ]

        self.assertEqual(codes, [200, 200, 429])

    @override_settings(GEODATA_ENABLED=False)
    def test_disabled_service_returns_no_hints(self):
        self.client.force_login(self.user)
        with mock.patch.object(geodata, "_fetch") as fetch:
            response = self.client.get(reverse("core:geo_localities"), {"q": "Niemcz"})

        fetch.assert_not_called()
        self.assertEqual(response.json(), {"results": [], "available": False})


BASE = {"name": "Pole", "area_ha": "2.00", "soil_type": "LOAMY", "description": ""}


@override_settings(GEODATA_ENABLED=True)
class FieldFormLookupTests(TestCase):
    def setUp(self):
        cache.clear()

    def form(self, answers, **data):
        with mock.patch.object(geodata, "_fetch", fake_fetch(answers)):
            form = FieldForm(data={**BASE, **data})
            form.is_valid()
        return form

    def test_parcel_from_locality_and_number(self):
        form = self.form(
            {"GetRegionByNameOrId": REGION_ANSWER, "GetParcelById": PARCEL_ANSWER},
            location_method="PARCEL", locality_name="Niemcz", locality_commune="Osielsko",
            parcel_number="100/1",
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["parcel_identifier"], "040306_2.0008.100/1")
        self.assertEqual(form.cleaned_data["longitude"], Decimal("18.048736"))

    def test_missing_parcel_gives_one_clear_error(self):
        form = self.form(
            {"GetRegionByNameOrId": REGION_ANSWER, "GetParcelById": NOT_FOUND},
            location_method="PARCEL", locality_name="Niemcz", locality_commune="Osielsko",
            parcel_number="50",
        )

        self.assertEqual(list(form.errors), ["parcel_number"])

    def test_typed_full_parcel_id_is_checked(self):
        form = self.form(
            {"GetParcelById": NOT_FOUND}, location_method="PARCEL",
            parcel_identifier="040306_2.0008.50",
        )

        self.assertEqual(list(form.errors), ["parcel_identifier"])

    def test_free_form_parcel_id_is_kept_without_lookup(self):
        with mock.patch.object(geodata, "_fetch") as fetch:
            form = FieldForm(data={**BASE, "location_method": "PARCEL", "parcel_identifier": "OLD-1"})
            self.assertTrue(form.is_valid(), form.errors)
        fetch.assert_not_called()

    def test_coordinates_typed_by_user_are_not_replaced(self):
        form = self.form(
            {"GetRegionByNameOrId": REGION_ANSWER, "GetParcelById": PARCEL_ANSWER},
            location_method="PARCEL", locality_name="Niemcz", locality_commune="Osielsko",
            parcel_number="100/1", latitude="50.000000", longitude="20.000000",
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["latitude"], Decimal("50.000000"))


class ParcelAtPointTests(TestCase):
    """A click on the map finds the cadastral parcel there, its outline and area."""

    def setUp(self):
        cache.clear()

    def test_parcel_outline_and_area(self):
        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetParcelByXY": PARCEL_AT_ANSWER})):
            parcel = geodata.get_parcel_at(53.1825, 18.0487)

        self.assertEqual(parcel["id"], "040306_2.0008.100/1")
        self.assertEqual(len(parcel["outline"]), 4)  # the closing point is dropped
        self.assertEqual(parcel["outline"][0], [53.182, 18.048])  # latitude first
        # 0.0015 deg of longitude x 0.0009 deg of latitude at 53 N: about 1 ha.
        self.assertAlmostEqual(float(parcel["area_ha"]), 1.00, delta=0.02)

    def test_point_outside_poland_does_not_call_the_service(self):
        with mock.patch.object(geodata, "_fetch") as fetch:
            self.assertIsNone(geodata.get_parcel_at(48.85, 2.35))
        fetch.assert_not_called()

    def test_no_parcel_at_point(self):
        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetParcelByXY": NOT_FOUND})):
            self.assertIsNone(geodata.get_parcel_at(53.1825, 18.0487))

    def test_request_sends_the_point_as_longitude_latitude(self):
        seen = {}

        def answer(params):
            seen.update(params)
            return PARCEL_AT_ANSWER

        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetParcelByXY": answer})):
            geodata.get_parcel_at(53.1825, 18.0487)

        self.assertEqual(seen["xy"], "18.0487000,53.1825000,4326")
        self.assertNotIn("id", seen)

    @override_settings(GEODATA_ENABLED=True)
    def test_endpoint(self):
        user = get_user_model().objects.create_user(username="parcel_at", password="x")
        self.client.force_login(user)
        with mock.patch.object(geodata, "_fetch", fake_fetch({"GetParcelByXY": PARCEL_AT_ANSWER})):
            response = self.client.get(reverse("core:geo_parcel_at"), {"lat": "53.1825", "lng": "18.0487"})

        self.assertEqual(response.status_code, 200)
        result = response.json()["results"][0]
        self.assertEqual(result["id"], "040306_2.0008.100/1")
        self.assertIn("area_ha", result)

    @override_settings(GEODATA_ENABLED=True)
    def test_endpoint_rejects_bad_coordinates(self):
        user = get_user_model().objects.create_user(username="parcel_bad", password="x")
        self.client.force_login(user)
        with mock.patch.object(geodata, "_fetch") as fetch:
            for params in ({"lat": "x", "lng": "18"}, {"lat": "nan", "lng": "18"}, {}):
                response = self.client.get(reverse("core:geo_parcel_at"), params)
                self.assertEqual(response.json()["results"], [])
        fetch.assert_not_called()

    def test_anonymous_user_is_refused(self):
        response = self.client.get(reverse("core:geo_parcel_at"), {"lat": "53.1", "lng": "18.0"})

        self.assertEqual(response.status_code, 403)


class OutlineTests(SimpleTestCase):
    def test_area_of_a_known_square(self):
        from ..services import geometry

        # About 111 m x 67 m at 53 N.
        square = [[53.0, 18.0], [53.0, 18.001], [53.001, 18.001], [53.001, 18.0]]
        self.assertAlmostEqual(geometry.area_m2(square), 111.3 * 67.0, delta=150)

    def test_invalid_outlines_are_rejected(self):
        from ..services import geometry

        for bad in (
            "text", [[1, 2], [3, 4]], [[91, 0], [0, 0], [0, 1]], [[0, 0], [0, 0], [0, 0]],
            [[True, 1], [0, 1], [1, 1]], [[0, 0, 0], [1, 1], [2, 2]],
        ):
            with self.assertRaises((ValueError, TypeError), msg=bad):
                geometry.clean_outline(bad)

    def test_long_outlines_are_thinned(self):
        from ..services import geometry

        circle = [
            [53 + 0.01 * __import__("math").sin(i / 500), 18 + 0.01 * __import__("math").cos(i / 500)]
            for i in range(3142)
        ]
        self.assertLessEqual(len(geometry.clean_outline(circle)), geometry.MAX_POINTS)


class FieldOutlineFormTests(TestCase):
    """The outline marked on the map is saved with the field and shown on its page."""

    OUTLINE = [[53.0, 18.0], [53.0, 18.001], [53.001, 18.001], [53.001, 18.0]]

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="outline", password="x")
        self.client.force_login(self.user)

    def data(self, **extra):
        return {
            **BASE, "location_method": "MAP", "latitude": "53.0005", "longitude": "18.0005",
            **extra,
        }

    def test_outline_is_saved_and_shown(self):
        response = self.client.post(
            reverse("core:field_create"), self.data(boundary=json.dumps(self.OUTLINE)),
        )
        self.assertEqual(response.status_code, 302)
        from ..models import Field

        field = Field.objects.get(owner=self.user)
        self.assertEqual(field.boundary, self.OUTLINE)

        page = self.client.get(reverse("core:field_detail", args=[field.pk])).content.decode()
        self.assertIn("data-outline=", page)
        self.assertIn("0,75 ha", page)  # outline area differs from the typed 2.00 ha

    def test_invalid_outline_is_a_form_error(self):
        form = FieldForm(data=self.data(boundary="[[1,2]]"), user=self.user)

        self.assertFalse(form.is_valid())
        self.assertIn("boundary", form.errors)

    def test_empty_outline_clears_the_saved_one(self):
        from ..models import Field

        field = Field.objects.create(
            owner=self.user, name="Pole", area_ha="2.00", soil_type="LOAMY",
            location_method="MAP", latitude="53.0005", longitude="18.0005",
            boundary=self.OUTLINE,
        )
        form = FieldForm(data=self.data(boundary=""), instance=field, user=self.user)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        field.refresh_from_db()
        self.assertIsNone(field.boundary)

    def test_edit_form_carries_the_saved_outline(self):
        from ..models import Field

        field = Field.objects.create(
            owner=self.user, name="Pole", area_ha="2.00", soil_type="LOAMY",
            location_method="MAP", latitude="53.0005", longitude="18.0005",
            boundary=self.OUTLINE,
        )
        page = self.client.get(reverse("core:field_update", args=[field.pk])).content.decode()

        self.assertIn("data-field-boundary", page)
        self.assertIn("[[53.0, 18.0]", page.replace("&quot;", '"'))

