"""Stage 4a12 C5: stage a fictional register import run that leaves one open subsystem, class, list value and two
similar new manufacturers on the Resolve screen, so a person can check the screen in a real browser."""
import io

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from openpyxl import Workbook

from sara.core.models import AssetClass, ClassGroup, Site
from sara.modules.register_import import mapping as mp
from sara.modules.register_import.models import ImportRun

HEAD = ["Building", "Floor", "Area", "Room", "Sub", "Type", "Make", "Barcode", "Cond"]
ASSIGN = {"Building": "level1", "Floor": "level2", "Area": "level3", "Room": "level4", "Sub": "subsystem",
          "Type": "class", "Make": "field:manufacturer", "Barcode": "field:barcode", "Cond": "field:condition"}
ROWS = [
    ["Block A", "L1", "Lobby", "Desk", "Demo subsystem", "Dome camera", "", "IMP-0001", "Excellent"],
    ["Block A", "L1", "Lobby", "Desk", "CCTV", "Demo class", "", "IMP-0002", "Excellent"],
    ["Block A", "L1", "Lobby", "Desk", "CCTV", "Dome camera", "Senstar", "IMP-0003", "Excellent"],
    ["Block A", "L1", "Lobby", "Desk", "CCTV", "Dome camera", "Senstrar", "IMP-0004", "Excellent"],
]


def workbook_bytes():
    wb = Workbook()
    ws = wb.active
    ws.title = "Register"
    for r in [HEAD] + ROWS:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class Command(BaseCommand):
    help = "Stage a fictional register import run with open Resolve items (subsystem, class, list value, two similar makes)."

    def add_arguments(self, parser):
        parser.add_argument("--site", default="DEMO-S1", help="Site code (default the demo site).")

    def handle(self, *args, **options):
        site = Site.objects.filter(code=options["site"]).first()
        if site is None:
            raise CommandError(f"Site {options['site']} not found: run `manage.py sara_demo --seed 1` first.")
        root = ClassGroup.objects.filter(name="CCTV", parent__isnull=True).first()
        if root is None:
            raise CommandError("The CCTV subsystem is not set up.")
        AssetClass.objects.get_or_create(group=root, name="Dome camera")  # the one class the third row knows
        mapping = mp.save_mapping(site.client, "Demo import mapping", 1, "-", ASSIGN)
        run = ImportRun(site=site, file_name="demo-import.xlsx", sheet_name="Register", heading_row=1, mapping=mapping)
        run.file.save("demo-import.xlsx", ContentFile(workbook_bytes()), save=False)
        run.save()
        self.stdout.write(f"Staged import run {run.pk}: open /register-import/{run.pk}/resolve/")
