from django.core.management.base import BaseCommand

from sara.demo import generator


class Command(BaseCommand):
    help = "Print the demo data as JSON: sorted keys, no ids or timestamps."

    def handle(self, *args, **options):
        self.stdout.write(generator.dump_json(), ending="")
