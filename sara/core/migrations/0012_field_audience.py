from django.db import migrations, models

ROLES = [
    ("", "(no role)"), ("description", "Description"), ("manufacturer", "Manufacturer"), ("model", "Model"),
    ("serial", "Serial"), ("barcode", "Barcode"), ("condition", "Condition"), ("notes", "Notes"),
    ("client_asset_id", "Client asset ID"),
]
AUDIENCES = [("customer", "Customer"), ("internal", "Internal")]
MESSAGE = "Choose who sees this field: customer or internal."


class Migration(migrations.Migration):
    dependencies = [("core", "0011_alias_tables")]

    operations = [
        migrations.AddField(
            "field", "audience",
            models.CharField(max_length=10, choices=AUDIENCES, default="customer"),
        ),
        # The default only carries existing rows; the model has none.
        migrations.AlterField(
            "field", "audience",
            models.CharField(
                max_length=10, choices=AUDIENCES,
                error_messages={"blank": MESSAGE, "null": MESSAGE},
                help_text="Customer fields appear on customer reports; internal fields stay inside the company.",
            ),
        ),
        migrations.AlterField(
            "field", "role", models.CharField(blank=True, choices=ROLES, default="", max_length=20),
        ),
    ]
