from django.db import migrations, models


class Migration(migrations.Migration):
    """Stage 2b-1: rules follow the class tree and the four location levels (data kept by renames)."""

    dependencies = [
        ("core", "0005_class_tree_and_locations"),
        ("work_order_rules", "0001_initial"),
    ]

    operations = [
        migrations.RenameField("workorderrule", "subsystem", "class_group"),
        migrations.RenameField("workorderrule", "scope_buildings", "scope_level1"),
        migrations.RenameField("workorderrule", "scope_level", "scope_level2"),
        migrations.AlterField(
            "workorderrule", "scope_level1",
            models.JSONField(
                blank=True, default=list,
                help_text="Level 1 location values this rule covers. Empty means the whole site.",
            ),
        ),
        migrations.AlterField(
            "workorderrule", "scope_level2",
            models.CharField(blank=True, default="", help_text="Only with exactly one level 1 value.", max_length=100),
        ),
        migrations.AlterModelOptions(
            "workorderrule",
            options={"ordering": ["site_id", "class_group__name", "frequency__months", "valid_from"]},
        ),
    ]
