"""Crop group and crop type filters on every list and in the reports (TODO 2026-12)."""

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ..models import Crop, Cultivation, Field, FieldWork, Harvest, Spraying


class CropFilterTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user(username="filters", password="x")
        self.other = users.objects.create_user(username="neighbour", password="x")
        self.wheat = Crop.objects.create(name="Pszenica", category=Crop.Category.CEREALS)
        self.carrot = Crop.objects.create(name="Marchew", category=Crop.Category.VEGETABLES)
        self.secret = Crop.objects.create(name="Tajna roślina", category=Crop.Category.FRUIT)
        self.north = self.field("Pole Północne", self.user, "10.00")
        self.south = self.field("Pole Południowe", self.user, "5.00")
        self.wheat_c = Cultivation.objects.create(
            field=self.north, crop=self.wheat, season_year=2026, status=Cultivation.Status.ACTIVE,
        )
        self.carrot_c = Cultivation.objects.create(
            field=self.south, crop=self.carrot, season_year=2026, status=Cultivation.Status.ACTIVE,
        )
        Cultivation.objects.create(
            field=self.field("Cudze", self.other, "1.00"), crop=self.secret,
            season_year=2026, status=Cultivation.Status.ACTIVE,
        )
        for cultivation, cost in ((self.wheat_c, "100.00"), (self.carrot_c, "40.00")):
            FieldWork.objects.create(
                cultivation=cultivation, work_type=FieldWork.WorkType.PLOWING,
                work_date=date(2026, 4, 1), cost=Decimal(cost),
            )
            Spraying.objects.create(
                cultivation=cultivation, spraying_date=date(2026, 5, 1), product_name="Środek",
                quantity=Decimal("1"), unit=Spraying.Unit.L,
            )
            Harvest.objects.create(
                cultivation=cultivation, harvest_date=date(2026, 8, 1), quantity=Decimal("1"),
                unit=Harvest.Unit.T, revenue=Decimal("500.00"),
            )
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "pl"
        self.client.force_login(self.user)

    @staticmethod
    def field(name, owner, area):
        return Field.objects.create(
            owner=owner, name=name, area_ha=Decimal(area), soil_type=Field.SoilType.LOAMY,
            location_method=Field.LocationMethod.PARCEL, parcel_identifier=name,
        )

    def test_every_list_filters_by_crop_group(self):
        for url in ("core:cultivation_list", "core:fieldwork_list", "core:spraying_list",
                    "core:harvest_list", "core:field_list"):
            with self.subTest(url=url):
                response = self.client.get(reverse(url), {"crop_group": "VEGETABLES"})
                self.assertEqual(len(response.context["object_list"]), 1)
                self.assertContains(response, 'name="crop_group"')

    def test_every_list_filters_by_crop_type(self):
        for url in ("core:cultivation_list", "core:fieldwork_list", "core:harvest_list", "core:field_list"):
            with self.subTest(url=url):
                response = self.client.get(reverse(url), {"crop": self.wheat.pk})
                self.assertEqual(len(response.context["object_list"]), 1)

    def test_invalid_filter_values_are_ignored(self):
        response = self.client.get(reverse("core:harvest_list"), {"crop_group": "X", "crop": "abc"})

        self.assertEqual(len(response.context["object_list"]), 2)

    def test_only_own_crops_are_offered(self):
        response = self.client.get(reverse("core:cultivation_list"))

        self.assertContains(response, "Pszenica")
        self.assertNotContains(response, "Tajna roślina")

    def test_report_shows_which_crop_it_covers(self):
        response = self.client.get(reverse("core:report_dashboard"), {"crop": self.wheat.pk})

        self.assertContains(response, "Raport pokazuje:")
        self.assertContains(response, "uprawę Pszenica (Zboża)")
        self.assertEqual(response.context["totals"]["field_count"], 1)
        self.assertEqual([row["crop"] for row in response.context["crop_summaries"]], [self.wheat])

    def test_report_by_crop_group_and_summary(self):
        response = self.client.get(reverse("core:report_dashboard"))

        self.assertContains(response, "wszystkie uprawy")
        self.assertContains(response, "Wyniki według upraw")
        rows = {row["crop"].name: row for row in response.context["crop_summaries"]}
        self.assertEqual(set(rows), {"Pszenica", "Marchew"})
        self.assertEqual(rows["Pszenica"]["yield_kg_per_ha"], Decimal("100"))

        grouped = self.client.get(reverse("core:report_dashboard"), {"crop_group": "VEGETABLES"})
        self.assertContains(grouped, "wszystkie uprawy z grupy Warzywa")
        self.assertEqual(len(grouped.context["cultivation_reports"]), 1)

    def test_report_rejects_unknown_crop(self):
        response = self.client.get(reverse("core:report_dashboard"), {"crop": "99999"})

        self.assertTrue(response.context["invalid_filters"])
