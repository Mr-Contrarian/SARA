"""Stage 3b-1 3.4: task lists per site (schema). Every existing list is a preset (site blank)."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("class_library", "0001_initial"), ("core", "0014_client_class_code")]

    operations = [
        migrations.AddField(
            "tasklist", "site",
            models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="task_lists",
                to="core.site", help_text="Leave blank for a preset; set it for the list one site uses."),
        ),
        migrations.AddField(
            "tasklist", "source_preset",
            models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="copies",
                to="class_library.tasklist", help_text="The preset this list was copied from."),
        ),
        migrations.RemoveConstraint("tasklist", "uniq_tasklist_class_freq"),
        migrations.AddConstraint(
            "tasklist",
            models.UniqueConstraint(
                fields=("asset_class", "frequency"), condition=models.Q(site__isnull=True),
                name="uniq_tasklist_preset"),
        ),
        migrations.AddConstraint(
            "tasklist",
            models.UniqueConstraint(
                fields=("site", "asset_class", "frequency"), condition=models.Q(site__isnull=False),
                name="uniq_tasklist_site"),
        ),
        migrations.AlterModelOptions(
            "tasklist", options={"ordering": ["asset_class__name", "frequency__months", "site_id"]}),
    ]
