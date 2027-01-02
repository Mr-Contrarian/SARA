"""Stage 4a9: existing templates gain the read-only To capture and Open defects columns once, at the end."""
from django.db import migrations

NEW = ["to_capture", "open_defects"]


def forwards(apps, schema_editor):
    SheetTemplate = apps.get_model("rounds", "SheetTemplate")
    TemplateField = apps.get_model("rounds", "TemplateField")
    for tpl in SheetTemplate.objects.all():
        rows = list(TemplateField.objects.filter(template=tpl).order_by("order", "id"))
        have = {r.key for r in rows}
        order = max((r.order for r in rows), default=0)
        for key in NEW:
            if key not in have:  # a layout that already has the key (or hid it) is left as it is
                order += 1
                TemplateField.objects.create(template=tpl, key=key, label="", order=order, hidden=False,
                                             required=False, read_only=True)


def backwards(apps, schema_editor):
    apps.get_model("rounds", "TemplateField").objects.filter(key__in=NEW).delete()


class Migration(migrations.Migration):
    dependencies = [("rounds", "0007_templates_gain_needs_inspection")]
    operations = [migrations.RunPython(forwards, backwards)]
