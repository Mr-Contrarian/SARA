import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Stage 2b-1: Subsystem becomes ClassGroup (a tree); locations get four levels; sites name them."""

    # work_order_rules 0001 points at core.subsystem, so it must exist before the rename.
    dependencies = [("core", "0004_auditentry_timestamps"), ("work_order_rules", "0001_initial")]

    operations = [
        migrations.RenameModel("Subsystem", "ClassGroup"),
        migrations.AlterModelOptions("classgroup", options={"ordering": ["order", "name"]}),
        migrations.AlterField("classgroup", "name", models.CharField(max_length=100)),
        migrations.AddField(
            "classgroup", "parent",
            models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="children", to="core.classgroup",
            ),
        ),
        migrations.AddField("classgroup", "order", models.IntegerField(default=0)),
        migrations.AddConstraint(
            "classgroup",
            models.UniqueConstraint(
                condition=models.Q(parent__isnull=True), fields=("name",), name="uniq_group_name_top_level"
            ),
        ),
        migrations.AddConstraint(
            "classgroup", models.UniqueConstraint(fields=("parent", "name"), name="uniq_group_name_per_parent")
        ),
        migrations.RemoveConstraint("assetclass", "uniq_class_per_subsystem"),
        migrations.RenameField("assetclass", "subsystem", "group"),
        migrations.AlterModelOptions(
            "assetclass", options={"ordering": ["group__name", "name"], "verbose_name_plural": "asset classes"}
        ),
        migrations.AddConstraint(
            "assetclass", models.UniqueConstraint(fields=("group", "name"), name="uniq_class_per_group")
        ),
        migrations.AddField(
            "assetclass", "container",
            models.BooleanField(
                default=False,
                help_text="Racks, cabinets and enclosures that hold other assets. A container needs a barcode.",
            ),
        ),
        migrations.RemoveConstraint("location", "uniq_location_per_site"),
        migrations.RenameField("location", "building", "level1"),
        migrations.RenameField("location", "level", "level2"),
        migrations.RenameField("location", "area", "level3"),
        migrations.AddField(
            "location", "level4", models.CharField(blank=True, default="", max_length=100)
        ),
        migrations.AlterModelOptions(
            "location", options={"ordering": ["site_id", "level1", "level2", "level3", "level4"]}
        ),
        migrations.AddConstraint(
            "location",
            models.UniqueConstraint(
                fields=("site", "level1", "level2", "level3", "level4"), name="uniq_location_per_site"
            ),
        ),
        migrations.AddField("site", "level1_name", models.CharField(default="Building", max_length=60)),
        migrations.AddField("site", "level2_name", models.CharField(blank=True, default="Level", max_length=60)),
        migrations.AddField("site", "level3_name", models.CharField(blank=True, default="Area", max_length=60)),
        migrations.AddField("site", "level4_name", models.CharField(blank=True, default="Room", max_length=60)),
    ]
