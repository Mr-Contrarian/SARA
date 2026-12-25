import django.core.validators
import django.db.models.deletion
from django.db import migrations, models

KEY_VALIDATOR = django.core.validators.RegexValidator(
    "^[a-z0-9]+(?:[-_][a-z0-9]+)*$", "Use lower-case letters and digits, joined by single - or _."
)

ROLES = [
    ("", "(no role)"), ("description", "Description"), ("manufacturer", "Manufacturer"), ("model", "Model"),
    ("serial", "Serial"), ("barcode", "Barcode"), ("condition", "Condition"), ("notes", "Notes"),
]

# (key, label, type, role, unique); every field applies to every class (spec 5a.3)
SHIPPED_FIELDS = [
    ("description", "Description", "text", "description", False),
    ("manufacturer", "Manufacturer", "list", "manufacturer", False),
    ("model", "Model", "text", "model", False),
    ("serial", "Serial", "text", "serial", False),
    ("barcode", "Barcode", "text", "barcode", True),
    ("condition", "Condition", "list", "condition", False),
    ("notes", "Notes", "text", "notes", False),
]


def seed_and_copy(apps, schema_editor):
    Group = apps.get_model("core", "ValueListGroup")
    ValueList = apps.get_model("core", "ValueList")
    Item = apps.get_model("core", "ValueListItem")
    Field = apps.get_model("core", "Field")
    Asset = apps.get_model("core", "Asset")

    group, _ = Group.objects.get_or_create(name="General", defaults={"order": 0})
    condition, _ = ValueList.objects.get_or_create(
        key="condition", defaults={"group": group, "name": "Condition", "active": True}
    )
    for order, value in enumerate(["Good", "Fair", "Poor"]):
        Item.objects.get_or_create(value_list=condition, value=value, defaults={"order": order})
    for order, (key, label, kind, role, unique) in enumerate(SHIPPED_FIELDS):
        Field.objects.get_or_create(
            key=key,
            defaults={
                "label": label, "type": kind, "role": role, "unique": unique, "active": True, "order": order,
                "value_list": condition if key == "condition" else None, "help_text": "",
            },
        )

    manufacturer_name = {m.pk: m.name for m in apps.get_model("core", "Manufacturer").objects.all()}
    for asset in Asset.objects.all().iterator():
        values = {
            "description": asset.description,
            "manufacturer": manufacturer_name.get(asset.manufacturer_id, ""),
            "model": asset.model,
            "serial": asset.serial,
            "barcode": asset.barcode,
        }
        values = {k: v for k, v in values.items() if v and str(v).strip()}
        if values:
            Asset.objects.filter(pk=asset.pk).update(values=values)


class Migration(migrations.Migration):
    dependencies = [("core", "0005_class_tree_and_locations")]

    operations = [
        migrations.CreateModel(
            name="ValueListGroup",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=100, unique=True)),
                ("order", models.IntegerField(default=0)),
            ],
            options={"ordering": ["order", "name"]},
        ),
        migrations.CreateModel(
            name="ValueList",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(max_length=60, unique=True, validators=[KEY_VALIDATOR])),
                ("name", models.CharField(max_length=100)),
                ("active", models.BooleanField(default=True)),
                ("group", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lists", to="core.valuelistgroup")),
            ],
            options={"ordering": ["group__order", "group__name", "name"]},
        ),
        migrations.CreateModel(
            name="ValueListItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("value", models.CharField(max_length=200)),
                ("order", models.IntegerField(default=0)),
                ("retired_at", models.DateTimeField(blank=True, null=True)),
                ("value_list", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="core.valuelist")),
            ],
            options={"ordering": ["value_list_id", "order", "id"]},
        ),
        migrations.AddConstraint(
            "valuelistitem", models.UniqueConstraint(fields=("value_list", "value"), name="uniq_item_per_list")
        ),
        migrations.CreateModel(
            name="Field",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(max_length=60, unique=True, validators=[KEY_VALIDATOR])),
                ("label", models.CharField(max_length=100)),
                ("type", models.CharField(choices=[("text", "Text"), ("number", "Number"), ("date", "Date"), ("yesno", "Yes / no"), ("list", "List")], default="text", max_length=10)),
                ("role", models.CharField(blank=True, choices=ROLES, default="", max_length=20)),
                ("unique", models.BooleanField(default=False, help_text="No two active assets of one client may share a value.")),
                ("active", models.BooleanField(default=True)),
                ("order", models.IntegerField(default=0)),
                ("help_text", models.TextField(blank=True)),
                ("applies_to_classes", models.ManyToManyField(blank=True, related_name="fields", to="core.assetclass")),
                ("applies_to_groups", models.ManyToManyField(blank=True, related_name="fields", to="core.classgroup")),
                ("value_list", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="fields", to="core.valuelist")),
            ],
            options={"ordering": ["order", "key"]},
        ),
        migrations.AddConstraint(
            "field",
            models.UniqueConstraint(
                condition=models.Q(("active", True), models.Q(("role", ""), _negated=True)),
                fields=("role",), name="one_active_field_per_role",
            ),
        ),
        migrations.AddField(
            "asset", "values",
            models.JSONField(blank=True, default=dict, help_text="Field values keyed by field key."),
        ),
        migrations.AddField(
            "asset", "parent",
            models.ForeignKey(
                blank=True, help_text="The container this asset is in.", null=True,
                on_delete=django.db.models.deletion.SET_NULL, related_name="children", to="core.asset",
            ),
        ),
        migrations.RunPython(seed_and_copy, migrations.RunPython.noop),
        migrations.RemoveField("asset", "description"),
        migrations.RemoveField("asset", "manufacturer"),
        migrations.RemoveField("asset", "model"),
        migrations.RemoveField("asset", "serial"),
        migrations.RemoveField("asset", "barcode"),
    ]
