from django.core.management.base import BaseCommand
from django.db import transaction

from sara.core import guide
from sara.core.models import HelpTopic


class Command(BaseCommand):
    help = "Rebuild HelpTopic rows from the headings of the guide pages in docs/guide."

    @transaction.atomic
    def handle(self, *args, **options):
        keys = guide.all_keys()
        for key, (page, anchor, title) in keys.items():
            HelpTopic.objects.update_or_create(
                key=key, defaults={"page": page, "anchor": anchor, "title": title}
            )
        stale = HelpTopic.objects.exclude(key__in=list(keys))
        removed = stale.count()
        stale.delete()
        self.stdout.write(f"{len(keys)} help topics synced, {removed} removed.")
