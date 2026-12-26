"""Stage 3b-1 4.1: existing templates gain tech_notes and the three defect estimate columns after their last core column."""
from django.db import migrations

NEW = [("tech_notes", ""), ("defect_material", ""), ("defect_labour", ""), ("defect_plant", "")]
OLD_CORE_KEYS = [
    "level1", "level2", "level3", "level4", "subsystem", "asset_class", "parent_barcode", "rate_variant", "result",
    "defect_description", "defect_severity", "tech_initials", "date_serviced",
]


def _renumber(rows):
    for n, row in enumerate(rows, start=1):
        row.order = n
        row.save()


def forwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    for tpl in SheetTemplate.objects.all():
        rows = list(TemplateField.objects.filter(template=tpl).order_by("order", "id"))
        have = {r.key for r in rows}
        add = [k for k, _ in NEW if k not in have]
        if not add:
            continue
        core_at = [i for i, r in enumerate(rows) if r.key in OLD_CORE_KEYS]
        at = core_at[-1] + 1 if core_at else len(rows)
        for offset, key in enumerate(add):
            rows.insert(at + offset, TemplateField(template=tpl, key=key, label="", hidden=False))
        _renumber(rows)


def backwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    TemplateField.objects.filter(key__in=[k for k, _ in NEW]).delete()
    for tpl in SheetTemplate.objects.all():
        _renumber(list(TemplateField.objects.filter(template=tpl).order_by("order", "id")))


class Migration(migrations.Migration):
    dependencies = [("rounds", "0005_templates_gain_new_fields")]
    operations = [migrations.RunPython(forwards, backwards)]
