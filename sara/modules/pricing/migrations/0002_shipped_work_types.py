from decimal import Decimal

from django.db import migrations

WORK_TYPES = [("Normal", "1.0"), ("After hours", "1.5"), ("Weekend/public holiday", "2.0")]


def load(apps, schema_editor):
    WorkType = apps.get_model("pricing", "WorkType")
    for name, multiplier in WORK_TYPES:
        WorkType.objects.get_or_create(name=name, defaults={"multiplier": Decimal(multiplier)})


class Migration(migrations.Migration):
    dependencies = [("pricing", "0001_initial")]

    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
