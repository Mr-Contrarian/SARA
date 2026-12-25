import django.utils.timezone
from django.db import migrations, models


def backfill(apps, schema_editor):
    """Existing audit rows take their `at` as created_at and updated_at."""
    apps.get_model("core", "AuditEntry").objects.update(created_at=models.F("at"), updated_at=models.F("at"))


class Migration(migrations.Migration):
    dependencies = [("core", "0003_shipped_data")]

    operations = [
        migrations.AddField(
            model_name="auditentry", name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="auditentry", name="updated_at",
            field=models.DateTimeField(auto_now=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
