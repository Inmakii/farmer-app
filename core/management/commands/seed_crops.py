from django.core.management.base import BaseCommand
from django.db import transaction

from core.crop_catalog import catalog
from core.models import Crop


class Command(BaseCommand):
    help = (
        "Add the common crop types (core/crop_catalog.py) to the crop catalog. "
        "Crops that already exist (any letter case) keep their name and description; "
        "those still in the group \"Other\" get the group from the catalog."
    )

    def handle(self, *args, **options):
        existing = {
            crop.name.casefold(): crop
            for crop in Crop.objects.only("id", "name", "category")
        }
        missing = []
        regrouped = []
        for name, category in catalog():
            crop = existing.get(name.casefold())
            if crop is None:
                missing.append(Crop(name=name, category=category))
            elif crop.category == Crop.Category.OTHER and category != Crop.Category.OTHER:
                crop.category = category
                regrouped.append(crop)
        with transaction.atomic():
            Crop.objects.bulk_create(missing, ignore_conflicts=True)
            Crop.objects.bulk_update(regrouped, ["category"])
        self.stdout.write(f"Crop catalog: added {len(missing)}, already present {len(catalog()) - len(missing)}.")
