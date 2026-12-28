"""Stage 4 brief 1.1: existing templates gain defect_needs_inspection right after defect_severity."""
from django.db import migrations

KEY = "defect_needs_inspection"


def _renumber(rows):
    for n, row in enumerate(rows, start=1):
        row.order = n
        row.save()


def forwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    for tpl in SheetTemplate.objects.all():
        rows = list(TemplateField.objects.filter(template=tpl).order_by("order", "id"))
        if any(r.key == KEY for r in rows):
            continue
        at = next((i + 1 for i, r in enumerate(rows) if r.key == "defect_severity"), len(rows))
        rows.insert(at, TemplateField(template=tpl, key=KEY, label="", hidden=False))
        _renumber(rows)


def backwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    TemplateField.objects.filter(key=KEY).delete()
    for tpl in SheetTemplate.objects.all():
        _renumber(list(TemplateField.objects.filter(template=tpl).order_by("order", "id")))


class Migration(migrations.Migration):
    dependencies = [("rounds", "0006_templates_gain_entry_columns")]
    operations = [migrations.RunPython(forwards, backwards)]
