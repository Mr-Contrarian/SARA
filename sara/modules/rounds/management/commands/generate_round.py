from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from sara.modules.rounds import api
from sara.modules.rounds.models import WorkbookCopy


class Command(BaseCommand):
    help = "Generate the workbook of every live copy of a round; with --out, also write the files to a folder."

    def add_arguments(self, parser):
        parser.add_argument("--round", type=int, required=True, dest="round_id")
        parser.add_argument("--out", default=None, help="Folder to write the .xlsx files to.")

    def handle(self, *args, **options):
        copies = list(
            WorkbookCopy.objects.filter(round_id=options["round_id"])
            .exclude(status__in=[WorkbookCopy.Status.IMPORTED, WorkbookCopy.Status.VOID])
            .order_by("copy_number")
        )
        if not copies:
            raise CommandError(f"Round {options['round_id']} has no live copies to generate.")
        out = Path(options["out"]) if options["out"] else None
        if out:
            out.mkdir(parents=True, exist_ok=True)
        for copy in copies:
            try:
                data = api.generate(copy.pk)
            except ValidationError as exc:
                raise CommandError(f"Copy {copy.copy_number}: {'; '.join(exc.messages)}") from exc
            copy.refresh_from_db()
            name = api.file_name(copy)
            if out:
                (out / name).write_bytes(data)
                self.stdout.write(str(out / name))
            else:
                self.stdout.write(copy.file.path)
