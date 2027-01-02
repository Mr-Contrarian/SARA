from django.core.management.base import BaseCommand, CommandError

from sara.core import backup


class Command(BaseCommand):
    help = "Replace this install's database and stored files with a backup file (never merges)."

    def add_arguments(self, parser):
        parser.add_argument("file", help="A .sarabackup file.")
        parser.add_argument("--yes", action="store_true", help="Do not ask for confirmation.")

    def handle(self, *args, **options):
        try:
            manifest = backup.read_manifest(options["file"])
            backup.check_compatible(manifest)
            if not options["yes"]:
                for line in backup.preview(manifest):
                    self.stdout.write(line)
                company = backup.company_name()
                ask = f"Type the company name ({company}) or RESTORE to replace this install: " if company \
                    else "Type RESTORE to replace this install: "
                answer = input(ask).strip()
                if answer != "RESTORE" and not (company and answer == company):
                    raise CommandError("Not confirmed. Nothing was changed.")
            result = backup.restore_backup(options["file"])
        except backup.BackupError as exc:
            raise CommandError(str(exc)) from exc
        if result["safety"]:
            self.stdout.write(f"Safety backup of the previous data: {result['safety']}")
        if result["media_aside"]:
            self.stdout.write(f"Previous stored files kept in: {result['media_aside']}")
        self.stdout.write("Restore complete.")
