"""Stage 2b-2: template columns follow the user-defined model (named levels, field library, parent barcode)."""
from django.db import migrations, models

RENAMES = {"building": "level1", "level": "level2", "area": "level3"}
# Stage 2 default labels: the old TemplateField.Key labels.
OLD_LABELS = {
    "building": "Building", "level": "Level", "area": "Area", "subsystem": "Subsystem",
    "asset_class": "Asset class", "description": "Description", "manufacturer": "Manufacturer",
    "model": "Model", "serial": "Serial", "barcode": "Barcode", "rate_variant": "Rate variant",
    "result": "Result", "condition": "Condition", "defect_description": "Defect description",
    "defect_severity": "Defect severity", "notes": "Notes", "tech_initials": "Tech initials",
    "date_serviced": "Date serviced",
}
# Default labels of the keys the reverse step gives back their old names.
BACK_LABELS = {"level1": "Building", "level2": "Level", "level3": "Area"}


def forwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    for tpl in SheetTemplate.objects.all():
        rows = list(TemplateField.objects.filter(template=tpl).order_by("order", "id"))
        for row in rows:
            if row.label == OLD_LABELS.get(row.key):
                row.label = ""
            row.key = RENAMES.get(row.key, row.key)
        keys = [r.key for r in rows]
        if "level3" in keys:
            at = keys.index("level3") + 1
        else:
            at = max((keys.index(k) + 1 for k in ("level2", "level1") if k in keys), default=0)
        rows.insert(at, TemplateField(template=tpl, key="level4", label="", hidden=False, required=False))
        keys.insert(at, "level4")
        at = keys.index("asset_class") + 1 if "asset_class" in keys else len(rows)
        rows.insert(at, TemplateField(template=tpl, key="parent_barcode", label="", hidden=False, required=False))
        # Renumbering in two passes keeps the order values clear of each other while saving.
        for n, row in enumerate(rows, start=1):
            row.order = n
            row.save()


def backwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    back = {v: k for k, v in RENAMES.items()}
    TemplateField.objects.filter(key__in=["level4", "parent_barcode"]).delete()
    for tpl in SheetTemplate.objects.all():
        rows = list(TemplateField.objects.filter(template=tpl).order_by("order", "id"))
        for n, row in enumerate(rows, start=1):
            if row.label == "":
                row.label = BACK_LABELS.get(row.key) or OLD_LABELS.get(back.get(row.key, row.key), row.key)
            row.key = back.get(row.key, row.key)
            row.order = n
            row.save()


class Migration(migrations.Migration):
    dependencies = [("rounds", "0002_workbook_file")]

    operations = [
        migrations.AlterField(
            "templatefield", "key",
            models.CharField(max_length=60, help_text="A core column key or the key of a field in the library."),
        ),
        migrations.AlterField(
            "templatefield", "label",
            models.CharField(blank=True, max_length=100, help_text="Blank uses the default label."),
        ),
        migrations.AddField("templatefield", "read_only", models.BooleanField(default=False)),
        migrations.RunPython(forwards, backwards),
    ]
