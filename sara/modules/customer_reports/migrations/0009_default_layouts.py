from django.db import migrations

from sara.modules.customer_reports import defaults


def create_layouts(apps, schema_editor):
    """Every existing client gets its default layouts (4a8 A4); the historical models are used throughout."""
    Client = apps.get_model("core", "Client")
    Field = apps.get_model("core", "Field")
    Template = apps.get_model("customer_reports", "CustomerTemplate")
    Column = apps.get_model("customer_reports", "TemplateColumn")
    for client_id in Client.objects.values_list("pk", flat=True):
        defaults.create_defaults(Template, Column, Field, client_id)


def remove_layouts(apps, schema_editor):
    Template = apps.get_model("customer_reports", "CustomerTemplate")
    Template.objects.filter(is_default=True).exclude(layout_report="").delete()  # their columns go with them


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0030_hire_and_when_completed"),
        ("customer_reports", "0008_report_layouts"),
    ]
    operations = [migrations.RunPython(create_layouts, remove_layouts)]
