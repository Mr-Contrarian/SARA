"""Stage 3b-1 3.5: a result records the frequencies serviced (many), technicians and tech notes.

Forwards: the stored frequency moves into `frequencies`; the rule link is dropped (the rule is derived,
not recorded). Backwards: the highest-months frequency becomes `frequency` again; the rule link is null.
"""
import django.db.models.deletion
from django.db import migrations, models


def frequency_to_many(apps, schema_editor):
    RoundResult = apps.get_model("returns", "RoundResult")
    for row in RoundResult.objects.exclude(frequency__isnull=True).iterator():
        row.frequencies.add(row.frequency_id)


def many_to_frequency(apps, schema_editor):
    RoundResult = apps.get_model("returns", "RoundResult")
    Frequency = apps.get_model("core", "Frequency")
    fallback = Frequency.objects.order_by("-months").first()
    for row in RoundResult.objects.all().iterator():
        chosen = row.frequencies.order_by("-months").first() or fallback
        if chosen is None:
            raise RuntimeError("Cannot reverse: a result has no frequency and no frequency exists to use.")
        RoundResult.objects.filter(pk=row.pk).update(frequency=chosen)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0015_result_defect_estimates"),
        ("returns", "0003_integrity_protect"),
    ]

    operations = [
        migrations.AddField(
            "roundresult", "frequencies",
            models.ManyToManyField(blank=True, help_text="The frequencies serviced.", related_name="+", to="core.frequency"),
        ),
        migrations.AddField(
            "roundresult", "technicians",
            models.ManyToManyField(blank=True, help_text="Resolved from the initials.", related_name="+", to="core.technician"),
        ),
        migrations.AddField("roundresult", "tech_notes", models.TextField(blank=True)),
        migrations.AlterField("roundresult", "tech_initials", models.CharField(blank=True, max_length=40)),
        # Nullable while the data moves, so the reverse can add the column back before filling it.
        migrations.AlterField(
            "roundresult", "frequency",
            models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.frequency"),
        ),
        migrations.RunPython(frequency_to_many, many_to_frequency),
        migrations.RemoveField("roundresult", "frequency"),
        migrations.RemoveField("roundresult", "work_order_rule"),
    ]
