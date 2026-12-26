from django.db import migrations, models

# (key, label, type, role): added after condition, in this order (brief 3.2)
NEW_FIELDS = [
    ("date_installed", "Date installed", "date", ""),
    ("client_asset_id", "Client asset ID", "text", "client_asset_id"),
]


def add_fields(apps, schema_editor):
    Field = apps.get_model("core", "Field")
    last = Field.objects.filter(key="condition").first()
    start = last.order if last else (Field.objects.order_by("-order").values_list("order", flat=True).first() or 0)
    keys = [k for k, *_ in NEW_FIELDS]
    # Make room right after condition, keeping the relative order of everything that followed it.
    Field.objects.filter(order__gt=start).exclude(key__in=keys).update(order=models.F("order") + len(NEW_FIELDS))
    for offset, (key, label, kind, role) in enumerate(NEW_FIELDS, start=1):
        Field.objects.get_or_create(key=key, defaults={
            "label": label, "type": kind, "role": role, "audience": "customer", "active": True,
            "order": start + offset, "help_text": "",
        })


def remove_fields(apps, schema_editor):
    Field = apps.get_model("core", "Field")
    mine = Field.objects.filter(key__in=[k for k, *_ in NEW_FIELDS])
    gone = mine.count()
    last = mine.order_by("-order").values_list("order", flat=True).first()
    mine.delete()
    if last is not None:  # close the gap the forward step opened
        Field.objects.filter(order__gt=last).update(order=models.F("order") - gone)


class Migration(migrations.Migration):
    # Separate from 0012: removing fields on the way back must not share a transaction with the column change.
    dependencies = [("core", "0012_field_audience")]
    operations = [migrations.RunPython(add_fields, remove_fields)]
