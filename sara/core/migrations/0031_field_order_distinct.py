from django.db import migrations


def renumber(apps, schema_editor):
    """Field order is one distinct sequence (4a8 A7). Tied numbers are renumbered 1..n in today's shown order
    (order, then key), so every list that shows fields in order shows them as before."""
    Field = apps.get_model("core", "Field")
    for n, pk in enumerate(Field.objects.order_by("order", "key").values_list("pk", flat=True), start=1):
        Field.objects.filter(pk=pk).update(order=n)


class Migration(migrations.Migration):
    dependencies = [("core", "0030_hire_and_when_completed")]
    operations = [migrations.RunPython(renumber, migrations.RunPython.noop)]
