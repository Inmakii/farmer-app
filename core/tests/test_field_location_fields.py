"""Field form: the location method comes first and marks the fields that belong to it."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ..forms import FieldForm
from ..models import Field


class LocationFieldFormTests(TestCase):
    def test_location_method_comes_before_location_fields(self):
        names = list(FieldForm().fields)

        method = names.index("location_method")
        for name in ("parcel_identifier", "latitude", "longitude"):
            self.assertLess(method, names.index(name), name)

    def test_location_fields_are_tagged_with_their_methods(self):
        form = FieldForm()

        self.assertIn("data-location-method", form.fields["location_method"].widget.attrs)
        expected = {
            "parcel_identifier": "PARCEL",
            "locality": "PARCEL",
            "parcel_number": "PARCEL",
            "latitude": "MAP",
            "longitude": "MAP",
        }
        for name, methods in expected.items():
            self.assertEqual(form.fields[name].widget.attrs["data-location-for"], methods)

    def test_values_of_other_methods_are_kept(self):
        # Hiding is only visual; a parcel number saved with a map point is not lost.
        form = FieldForm(data={
            "name": "Pole", "area_ha": "2.00", "soil_type": Field.SoilType.LOAMY,
            "location_method": Field.LocationMethod.MAP,
            "parcel_identifier": "P-1", "latitude": "53.1", "longitude": "18.1", "description": "",
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["parcel_identifier"], "P-1")


class LocationFieldPageTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            username="location_owner", password="StrongPass!2026"
        )
        self.client.force_login(self.owner)

    def create_field(self, **values):
        return Field.objects.create(
            owner=self.owner, name=values.pop("name", "Pole"), area_ha=Decimal("3.00"),
            soil_type=Field.SoilType.LOAMY, **values,
        )

    def test_add_page_renders_method_select_before_location_inputs(self):
        content = self.client.get(reverse("core:field_create")).content.decode()

        method = content.index('name="location_method"')
        self.assertIn("data-location-method", content)
        for name in ("parcel_identifier", "latitude", "longitude"):
            self.assertLess(method, content.index(f'name="{name}"'), name)

    def test_detail_shows_only_location_data_of_the_method(self):
        field = self.create_field(
            location_method=Field.LocationMethod.PARCEL, parcel_identifier="040306_2.0008.100/1"
        )

        content = self.client.get(reverse("core:field_detail", args=[field.pk])).content.decode()

        self.assertIn("040306_2.0008.100/1", content)
        self.assertNotIn("Współrzędne", content)

    def test_detail_still_shows_extra_saved_values(self):
        field = self.create_field(
            location_method=Field.LocationMethod.MAP, latitude=Decimal("53.1"),
            longitude=Decimal("18.1"), parcel_identifier="EXTRA-1",
        )

        content = self.client.get(reverse("core:field_detail", args=[field.pk])).content.decode()

        self.assertIn("EXTRA-1", content)
        self.assertIn("53", content)


class GpsMethodRemovedTests(TestCase):
    """GPS coordinates and a point on a map were the same; only MAP is left."""

    def test_gps_is_not_a_choice(self):
        self.assertNotIn("GPS", Field.LocationMethod.values)
        choices = [value for value, _ in FieldForm().fields["location_method"].choices]
        self.assertNotIn("GPS", choices)
        self.assertIn("MAP", choices)

    def test_migration_turns_gps_fields_into_map_points(self):
        from importlib import import_module

        from django.apps import apps

        owner = get_user_model().objects.create_user(username="gps_owner", password="x")
        field = Field.objects.create(
            owner=owner, name="Stare pole GPS", area_ha=Decimal("1.00"),
            soil_type=Field.SoilType.LOAMY, location_method="GPS",
            latitude=Decimal("53.1"), longitude=Decimal("18.1"),
        )

        import_module("core.migrations.0008_remove_gps_location_method").gps_to_map(apps, None)

        field.refresh_from_db()
        self.assertEqual(field.location_method, Field.LocationMethod.MAP)
        self.assertEqual(field.latitude, Decimal("53.100000"))


class AddressMethodRemovedTests(TestCase):
    """The exact address of a field is not kept: only a map point or a parcel."""

    def test_address_is_not_a_choice_nor_a_form_field(self):
        self.assertNotIn("ADDRESS", Field.LocationMethod.values)
        form = FieldForm()
        self.assertNotIn("ADDRESS", [value for value, _ in form.fields["location_method"].choices])
        for name in ("address", "street", "house_number"):
            self.assertNotIn(name, form.fields)
        self.assertFalse(hasattr(Field, "address"))

    def test_add_page_has_no_address_inputs(self):
        owner = get_user_model().objects.create_user(username="no_address", password="x")
        self.client.force_login(owner)

        content = self.client.get(reverse("core:field_create")).content.decode()

        self.assertNotIn('name="address"', content)
        self.assertNotIn('name="street"', content)
        self.assertNotIn('name="house_number"', content)

    def test_posted_address_is_ignored(self):
        form = FieldForm(data={
            "name": "Pole", "area_ha": "2.00", "soil_type": Field.SoilType.LOAMY,
            "location_method": Field.LocationMethod.MAP, "latitude": "53.1",
            "longitude": "18.1", "address": "ul. Polna 1, Toruń",
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertNotIn("address", form.cleaned_data)

    def test_migration_moves_address_fields_to_map_or_parcel(self):
        from importlib import import_module

        from django.apps import apps

        owner = get_user_model().objects.create_user(username="addr_owner", password="x")
        with_point = Field.objects.create(
            owner=owner, name="Z punktem", area_ha=Decimal("1.00"),
            soil_type=Field.SoilType.LOAMY, location_method="ADDRESS",
            latitude=Decimal("53.1"), longitude=Decimal("18.1"),
        )
        with_parcel = Field.objects.create(
            owner=owner, name="Z działką", area_ha=Decimal("1.00"),
            soil_type=Field.SoilType.LOAMY, location_method="ADDRESS",
            parcel_identifier="040306_2.0008.100/1",
        )

        import_module("core.migrations.0009_crop_category_field_outline_no_address").forward(apps, None)

        with_point.refresh_from_db()
        with_parcel.refresh_from_db()
        self.assertEqual(with_point.location_method, Field.LocationMethod.MAP)
        self.assertEqual(with_parcel.location_method, Field.LocationMethod.PARCEL)
