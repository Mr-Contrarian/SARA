from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0017_alias_not_a_name")]

    operations = [
        migrations.AddConstraint(
            "field",
            models.CheckConstraint(
                condition=models.Q(audience__in=["customer", "internal"]), name="field_audience_chosen",
                violation_error_message="Choose who sees this field: customer or internal.",
            ),
        ),
    ]
