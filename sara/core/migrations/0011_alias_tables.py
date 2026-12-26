import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models


def _copy(apps, owner_model, alias_model, fk):
    Owner = apps.get_model("core", owner_model)
    Alias = apps.get_model("core", alias_model)
    # Every name and every alias seen so far, lower-cased, with its owner, to name both owners on a clash.
    taken = {o.name.strip().lower(): o.name for o in Owner.objects.all()}
    for owner in Owner.objects.order_by("pk"):
        for raw in owner.aliases or []:
            alias = str(raw).strip()
            if not alias:
                continue
            key = alias.lower()
            if key in taken and taken[key] != owner.name:
                raise RuntimeError(
                    f"'{alias}' is already a name or alias of {taken[key]} (found again on {owner.name}). "
                    "Remove the duplicate from one of them, then migrate again."
                )
            if key in taken:  # the owner repeating its own name or alias: drop it
                continue
            taken[key] = owner.name
            Alias.objects.create(**{fk: owner, "alias": alias})


def forwards(apps, schema_editor):
    _copy(apps, "AssetClass", "AssetClassAlias", "asset_class")
    _copy(apps, "Manufacturer", "ManufacturerAlias", "manufacturer")


def backwards(apps, schema_editor):
    for owner_model, alias_model, fk in (
        ("AssetClass", "AssetClassAlias", "asset_class"),
        ("Manufacturer", "ManufacturerAlias", "manufacturer"),
    ):
        Owner = apps.get_model("core", owner_model)
        Alias = apps.get_model("core", alias_model)
        for owner in Owner.objects.all():
            owner.aliases = list(Alias.objects.filter(**{fk: owner}).order_by("alias").values_list("alias", flat=True))
            owner.save(update_fields=["aliases"])


class Migration(migrations.Migration):
    dependencies = [("core", "0010_defect_one_site")]

    operations = [
        migrations.CreateModel(
            name="AssetClassAlias",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("alias", models.CharField(max_length=150)),
                ("asset_class", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="alias_rows", to="core.assetclass")),
            ],
            options={"verbose_name_plural": "asset class aliases", "ordering": ["alias"]},
        ),
        migrations.CreateModel(
            name="ManufacturerAlias",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("alias", models.CharField(max_length=150)),
                ("manufacturer", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="alias_rows", to="core.manufacturer")),
            ],
            options={"verbose_name_plural": "manufacturer aliases", "ordering": ["alias"]},
        ),
        migrations.RunPython(forwards, backwards),
        migrations.RemoveField("assetclass", "aliases"),
        migrations.RemoveField("manufacturer", "aliases"),
        migrations.AlterField(
            "assetclassalias", "asset_class",
            models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="aliases", to="core.assetclass"),
        ),
        migrations.AlterField(
            "manufactureralias", "manufacturer",
            models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="aliases", to="core.manufacturer"),
        ),
        migrations.AddConstraint(
            "assetclassalias",
            models.UniqueConstraint(django.db.models.functions.text.Lower("alias"), name="uniq_asset_class_alias"),
        ),
        migrations.AddConstraint(
            "manufactureralias",
            models.UniqueConstraint(django.db.models.functions.text.Lower("alias"), name="uniq_manufacturer_alias"),
        ),
    ]
