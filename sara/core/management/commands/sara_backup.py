from django.core.management.base import BaseCommand, CommandError

from sara.core import backup


class Command(BaseCommand):
    help = "Write one backup file (database dump and stored files) and keep the newest N."

    def add_arguments(self, parser):
        parser.add_argument("--to", help="Folder for the backup (default: SARA_BACKUP_DIR).")
        parser.add_argument("--keep", type=int, help="How many backups to keep (default: SARA_BACKUP_KEEP).")

    def handle(self, *args, **options):
        try:
            path = backup.create_backup(to=options["to"], keep=options["keep"])
        except backup.BackupError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{path} ({path.stat().st_size / 1024 ** 2:.1f} MB)")
