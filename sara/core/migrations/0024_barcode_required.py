from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0023_condition_scale")]
    operations = [
        migrations.AddField(
            model_name="clientclasscode",
            name="barcode_required",
            field=models.BooleanField(
                default=False,
                help_text="Assets of this class (or group) must carry a barcode (register import, brief 12)."),
        ),
    ]
