"""Stage 4a12 A4: the To capture column is gone; the shaded cell and its comment replace it. Existing layouts lose it."""
from django.db import migrations


def forwards(apps, schema_editor):
    apps.get_model("rounds", "TemplateField").objects.filter(key="to_capture").delete()


class Migration(migrations.Migration):
    dependencies = [("rounds", "0008_templates_gain_info_columns")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
