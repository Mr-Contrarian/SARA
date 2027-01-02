import sys

from django.core.management.base import BaseCommand

from sara.core import doctor


class Command(BaseCommand):
    help = "Check this install: one line per check, OK or what to fix. Exit code 0 only when all are OK."

    def handle(self, *args, **options):
        failed = 0
        for _name, ok, message in doctor.run_checks():
            self.stdout.write(f"{'OK ' if ok else 'FIX'}  {message}")
            failed += 0 if ok else 1
        if failed:
            self.stdout.write(f"{failed} check(s) need attention.")
            sys.exit(1)
        self.stdout.write("All checks OK.")
