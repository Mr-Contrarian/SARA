"""Stage 4a2: a site belongs to the client; a round belongs to one contract. Schema only, no data moves."""
import django.db.models.deletion
from django.db import migrations, models

REFUSAL = (
    "Stage 4a2 changes how sites and rounds link to contracts. Drop and recreate the database "
    "(or reset demo data with the previous code), then migrate."
)


def refuse_when_rows_exist(apps, schema_editor):
    """Hand-written guard: `client` and `contract` are non-null and nothing converts old rows."""
    if apps.get_model("core", "Site").objects.exists() or apps.get_model("core", "Round").objects.exists():
        raise RuntimeError(REFUSAL)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0019_name_not_an_alias"),
        # The old rule/site contract triggers read core_site.contract_id, so they go first.
        ("work_order_rules", "0007_drop_site_contract_triggers"),
    ]

    operations = [
        # Forwards this guard runs first; backwards the last one below runs first (before the schema moves back).
        migrations.RunPython(refuse_when_rows_exist, refuse_when_rows_exist),
        migrations.RemoveField(model_name="site", name="contract"),
        migrations.AddField(
            model_name="site",
            name="client",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name="sites", to="core.client"
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="round",
            name="contract",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name="rounds", to="core.contract"
            ),
            preserve_default=False,
        ),
        migrations.AlterModelOptions(name="site", options={"ordering": ["client_id", "code"]}),
        migrations.AddConstraint(
            model_name="site",
            constraint=models.UniqueConstraint(fields=("client", "code"), name="uniq_site_code_per_client"),
        ),
        migrations.RunPython(refuse_when_rows_exist, refuse_when_rows_exist),
    ]
