"""Stage 3b-1 3.2: existing templates gain date_installed and client_asset_id after their last field column."""
from django.db import migrations

NEW = [("date_installed", False), ("client_asset_id", True)]  # (key, read_only)
CORE_KEYS = [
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
        add = [(k, ro) for k, ro in NEW if k not in have]
        if not add:
            continue
        field_at = [i for i, r in enumerate(rows) if r.key not in CORE_KEYS]
        if field_at:
            at = field_at[-1] + 1
        else:
            core7 = [i for i, r in enumerate(rows) if r.key == "parent_barcode"]
            at = core7[0] + 1 if core7 else len(rows)
        for offset, (key, read_only) in enumerate(add):
            rows.insert(at + offset, TemplateField(template=tpl, key=key, label="", read_only=read_only))
        _renumber(rows)


def backwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    TemplateField.objects.filter(key__in=[k for k, _ in NEW]).delete()
    for tpl in SheetTemplate.objects.all():
        _renumber(list(TemplateField.objects.filter(template=tpl).order_by("order", "id")))


class Migration(migrations.Migration):
    dependencies = [("rounds", "0004_integrity_protect"), ("core", "0013_ready_made_fields")]
    operations = [migrations.RunPython(forwards, backwards)]
