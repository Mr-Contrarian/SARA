from django.db import migrations, models


def move_to_values(apps, schema_editor):
    RoundResult = apps.get_model("returns", "RoundResult")
    for row in RoundResult.objects.all().iterator():
        values = {"condition": row.condition, "notes": row.notes}
        values = {k: v for k, v in values.items() if v and str(v).strip()}
        if values:
            RoundResult.objects.filter(pk=row.pk).update(values=values)


class Migration(migrations.Migration):
    """Stage 2b-1: condition and notes become keyed values (spec 5a.3)."""

    dependencies = [("returns", "0001_initial")]

    operations = [
        migrations.AddField(
            "roundresult", "values",
            models.JSONField(blank=True, default=dict, help_text="Recorded values keyed by field key: condition, notes."),
        ),
        migrations.RunPython(move_to_values, migrations.RunPython.noop),
        migrations.RemoveField("roundresult", "condition"),
        migrations.RemoveField("roundresult", "notes"),
    ]
