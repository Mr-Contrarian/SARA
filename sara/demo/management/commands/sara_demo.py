from django.core.management.base import BaseCommand

from sara.demo import generator


class Command(BaseCommand):
    help = "Create the fictional demo client, contract and data. Re-running with the demo present changes nothing."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=1)
        parser.add_argument("--reset", action="store_true", help="Remove the demo client and its data first.")

    def handle(self, *args, **options):
        if options["reset"]:
            generator.reset()
            self.stdout.write("Demo data removed.")
        result = generator.generate(options["seed"])
        self.stdout.write("Demo data created." if result["created"] else "Demo data already present; nothing changed.")
