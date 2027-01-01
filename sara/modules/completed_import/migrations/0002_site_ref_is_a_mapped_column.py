"""The site asset ref column is mapped like any other (stage 4a5-2 brief 3.3): each saved mapping's
`site_ref_heading` becomes that heading's target (the active field whose role is site_ref), then the column drops."""
from django.db import migrations


def attach(Column, field_key, pairs):
    """Give each (mapping id, heading) the site ref field as that heading's target, unless the mapping already
    maps some column to it."""
    for mapping_id, heading in pairs:
        if Column.objects.filter(mapping_id=mapping_id, target=field_key).exists():
            continue
        Column.objects.update_or_create(mapping_id=mapping_id, heading=heading, defaults={"target": field_key})


def move_site_ref_heading(apps, schema_editor):
    Mapping = apps.get_model("completed_import", "CompletedMapping")
    Field = apps.get_model("core", "Field")
    field = Field.objects.filter(active=True, role="site_ref").first()
    if field is not None:
        attach(apps.get_model("completed_import", "CompletedColumn"), field.key,
               list(Mapping.objects.exclude(site_ref_heading="").values_list("pk", "site_ref_heading")))


class Migration(migrations.Migration):

    dependencies = [
        ("completed_import", "0001_initial"),
        ("core", "0026_class_code_detail_flags"),
    ]

    operations = [
        migrations.RunPython(move_site_ref_heading, migrations.RunPython.noop),
        migrations.RemoveField(model_name="completedmapping", name="site_ref_heading"),
    ]
