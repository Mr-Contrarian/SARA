from django.db import migrations, models
from django.db.models.functions import Lower, Trim


def trim_existing(apps, schema_editor):
    for model in ("AssetClassAlias", "ManufacturerAlias"):
        for row in apps.get_model("core", model).objects.all():
            if row.alias != row.alias.strip():
                row.alias = row.alias.strip()
                row.save(update_fields=["alias"])


class Migration(migrations.Migration):
    dependencies = [("core", "0015_result_defect_estimates")]

    operations = [
        migrations.RemoveConstraint("assetclassalias", "uniq_asset_class_alias"),
        migrations.RemoveConstraint("manufactureralias", "uniq_manufacturer_alias"),
        migrations.RunPython(trim_existing, migrations.RunPython.noop),
        migrations.AddConstraint(
            "assetclassalias",
            models.UniqueConstraint(Lower(Trim("alias")), name="uniq_asset_class_alias"),
        ),
        migrations.AddConstraint(
            "manufactureralias",
            models.UniqueConstraint(Lower(Trim("alias")), name="uniq_manufacturer_alias"),
        ),
    ]
