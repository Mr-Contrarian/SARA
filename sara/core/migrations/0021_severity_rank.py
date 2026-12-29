from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0020_site_client_round_contract")]

    operations = [
        migrations.RemoveConstraint(model_name="severitylevel", name="uniq_level_order_per_scale"),
        migrations.RenameField(model_name="severitylevel", old_name="order", new_name="rank"),
        migrations.AlterField(model_name="severitylevel", name="rank", field=models.PositiveSmallIntegerField(
            help_text="Priority rank: 1 (most urgent) to 5. Ranks may skip.")),
        migrations.AlterModelOptions(name="severitylevel", options={"ordering": ["scale_id", "rank"]}),
        migrations.AddConstraint(
            model_name="severitylevel",
            constraint=models.UniqueConstraint(fields=("scale", "rank"), name="uniq_level_rank_per_scale"),
        ),
        migrations.AddConstraint(
            model_name="severitylevel",
            constraint=models.CheckConstraint(
                condition=models.Q(rank__gte=1, rank__lte=5), name="severity_rank_1_to_5"),
        ),
    ]
