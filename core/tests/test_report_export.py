from datetime import date
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from ..models import Crop, Cultivation, Field, FieldWork, Harvest


class FieldReportExportTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user(username="exporter", password="StrongPass!2026")
        self.other = users.objects.create_user(username="stranger", password="StrongPass!2026")
        self.field = Field.objects.create(
            owner=self.user, name="Pole Łąkowe", area_ha=Decimal("10"),
            soil_type=Field.SoilType.LOAMY, location_method=Field.LocationMethod.PARCEL,
            parcel_identifier="X1",
        )
        self.other_field = Field.objects.create(
            owner=self.other, name="Cudze", area_ha=Decimal("5"),
            soil_type=Field.SoilType.SANDY, location_method=Field.LocationMethod.PARCEL,
            parcel_identifier="X2",
        )
        crop = Crop.objects.create(name="Pszenica eksportowa", category=Crop.Category.CEREALS)
        self.current = Cultivation.objects.create(
            field=self.field, crop=crop, season_year=2026, status=Cultivation.Status.ACTIVE,
        )
        self.old = Cultivation.objects.create(
            field=self.field, crop=crop, season_year=2025, status=Cultivation.Status.COMPLETED,
        )
        FieldWork.objects.create(
            cultivation=self.current, work_type=FieldWork.WorkType.PLOWING,
            work_date=date(2026, 3, 1), cost=Decimal("30.00"),
        )
        Harvest.objects.create(
            cultivation=self.current, harvest_date=date(2026, 8, 1), quantity=Decimal("2"),
            unit=Harvest.Unit.T, revenue=Decimal("500.00"), harvest_cost=Decimal("20.00"),
        )
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
        self.client.force_login(self.user)

    def url(self, file_format, season=None):
        url = reverse("core:field_report_export", args=[self.field.pk, file_format])
        return f"{url}?season_year={season}" if season else url

    def workbook(self, response):
        return load_workbook(BytesIO(response.content)).active

    def test_report_page_links_to_both_files_for_the_chosen_season(self):
        response = self.client.get(
            reverse("core:field_report", args=[self.field.pk]), {"season_year": "2026"}
        )

        self.assertContains(response, self.url("pdf", 2026))
        self.assertContains(response, self.url("xlsx", 2026))

    def test_invalid_year_hides_the_links_and_is_refused(self):
        response = self.client.get(
            reverse("core:field_report", args=[self.field.pk]), {"season_year": "abc"}
        )
        self.assertNotContains(response, self.url("pdf"))

        self.assertEqual(self.client.get(self.url("pdf", "abc")).status_code, 400)

    def test_pdf_download(self):
        response = self.client.get(self.url("pdf", 2026))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="field-report-pole-lakowe-2026.pdf"',
        )
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertTrue(response.content.startswith(b"%PDF"))
        # The embedded font carries the Polish and Ukrainian letters.
        self.assertIn(b"NotoSans", response.content)

    def test_pdf_without_cultivations_and_in_ukrainian(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "uk"
        response = self.client.get(self.url("pdf", 2030))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_xlsx_has_the_figures_and_formulas(self):
        response = self.client.get(self.url("xlsx", 2026))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("field-report-pole-lakowe-2026.xlsx", response["Content-Disposition"])
        sheet = self.workbook(response)
        self.assertEqual(sheet["A1"].value, "Field report: Pole Łąkowe")
        self.assertEqual(sheet["A2"].value, "Season 2026")
        self.assertEqual(sheet["B3"].value, 10)
        self.assertEqual(sheet["B7"].value, 500)  # revenue
        self.assertEqual(sheet["B11"].value, "=B8+B9+B10")  # total costs
        self.assertEqual(sheet["B12"].value, "=B7-B11")  # profit
        rows = [row for row in sheet.iter_rows(values_only=True) if row[0] == 2026]
        self.assertEqual(len(rows), 1)
        _season, crop, group, harvested, *_ = rows[0]
        self.assertEqual((crop, group, harvested), ("Pszenica eksportowa", "Cereals", 2000))
        self.assertTrue(any(row[0] == "Total" for row in sheet.iter_rows(values_only=True)))

    def test_xlsx_all_seasons_lists_every_cultivation(self):
        response = self.client.get(self.url("xlsx"))

        self.assertIn("all-seasons", response["Content-Disposition"])
        seasons = {row[0] for row in self.workbook(response).iter_rows(values_only=True)}
        self.assertTrue({2025, 2026} <= seasons)

    def test_xlsx_in_polish(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "pl"
        sheet = self.workbook(self.client.get(self.url("xlsx", 2026)))

        self.assertEqual(sheet["A1"].value, "Raport pola: Pole Łąkowe")
        self.assertEqual(sheet["A7"].value, "Przychód")

    def test_cyrillic_field_name_falls_back_to_the_id(self):
        self.field.name = "Поле"
        self.field.save()

        response = self.client.get(self.url("pdf"))

        self.assertIn(f"field-report-{self.field.pk}-all-seasons.pdf", response["Content-Disposition"])

    def test_only_the_owner_can_download(self):
        url = reverse("core:field_report_export", args=[self.other_field.pk, "xlsx"])

        self.assertEqual(self.client.get(url).status_code, 404)

    def test_login_required(self):
        self.client.logout()

        response = self.client.get(self.url("pdf"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("core:login"), response["Location"])

    def test_unknown_format_is_not_found(self):
        response = self.client.get(f"/reports/fields/{self.field.pk}/export/csv/")

        self.assertEqual(response.status_code, 404)
