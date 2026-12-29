from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from sara.core.models import Contract, Round, Site
from sara.demo.generator import CONTRACT_NUMBER
from sara.modules.rounds import api as rounds_api

SITE_CODE = "DEMO-S1"
PERIOD = "2027-H1"
COPIES = [
    {"technicians": ["DT1"], "by": "level1", "values": ["Block A"]},
    {"technicians": ["DT2"], "by": "level1", "values": ["Block B"]},
]


class Command(BaseCommand):
    help = "Plan, allocate and generate the demo round (needs sara_demo first). Re-running changes nothing."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=1)
        parser.add_argument("--contract", default=CONTRACT_NUMBER, help="Contract number (default the first contract).")
        parser.add_argument("--out", default=None, help="Folder to write the .xlsx files to.")

    def handle(self, *args, **options):
        site = Site.objects.filter(code=SITE_CODE).first()
        if site is None:
            raise CommandError("Demo site DEMO-S1 not found: run `manage.py sara_demo --seed 1` first.")
        contract = Contract.objects.filter(number=options["contract"]).first()
        if contract is None:
            raise CommandError(f"Contract {options['contract']} not found.")
        rnd = Round.objects.filter(site=site, contract=contract, period_label=PERIOD).first()
        if rnd is None:
            round_id = rounds_api.plan_round(
                site.pk, contract.pk, PERIOD, ["6M", "12M"], planned_start=date(2027, 3, 1), planned_end=date(2027, 3, 31)
            )
            copy_ids = rounds_api.allocate(round_id, COPIES)
            for copy_id in copy_ids:
                rounds_api.generate(copy_id)
            self.stdout.write(f"Demo round {PERIOD} created with {len(copy_ids)} copies.")
            rnd = Round.objects.get(pk=round_id)
        else:
            self.stdout.write(f"Demo round {PERIOD} already present; nothing changed.")
        if options["out"]:
            out = Path(options["out"])
            out.mkdir(parents=True, exist_ok=True)
            for copy in rnd.copies.order_by("copy_number"):
                if not copy.file:
                    continue
                target = out / rounds_api.file_name(copy)
                with copy.file.open("rb") as fh:
                    target.write_bytes(fh.read())
                self.stdout.write(str(target))
