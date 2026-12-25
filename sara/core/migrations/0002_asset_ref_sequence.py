from django.db import migrations


class Migration(migrations.Migration):
    """Asset refs come from a Postgres sequence: never reused, even after a delete (brief 3.3)."""

    dependencies = [("core", "0001_initial")]

    operations = [
        migrations.RunSQL(
            "CREATE SEQUENCE IF NOT EXISTS core_asset_ref_seq START 1",
            "DROP SEQUENCE IF EXISTS core_asset_ref_seq",
        )
    ]
