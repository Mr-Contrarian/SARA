from django.core.management.base import BaseCommand

from sara.modules.quotes import builder


class Command(BaseCommand):
    help = "Expire issued quotes whose valid-until date has passed; their defects go back to open."

    def handle(self, *args, **options):
        self.stdout.write(f"Expired {builder.expire_due()} quote(s).")
