"""Stage 3b-1 3.4: each existing site gets a copy of every preset. Backwards removes the site lists."""
from django.db import migrations


def copy_to_sites(apps, schema_editor):
    TaskList = apps.get_model("class_library", "TaskList")
    Site = apps.get_model("core", "Site")
    presets = list(TaskList.objects.filter(site__isnull=True).order_by("pk"))
    for site in Site.objects.order_by("pk"):
        have = set(TaskList.objects.filter(site=site).values_list("asset_class_id", "frequency_id"))
        TaskList.objects.bulk_create([
            TaskList(asset_class_id=p.asset_class_id, frequency_id=p.frequency_id, site=site,
                     source_preset=p, tasks=list(p.tasks))
            for p in presets if (p.asset_class_id, p.frequency_id) not in have
        ])


def remove_site_lists(apps, schema_editor):
    apps.get_model("class_library", "TaskList").objects.filter(site__isnull=False).delete()


class Migration(migrations.Migration):
    dependencies = [("class_library", "0002_task_lists_per_site")]
    operations = [migrations.RunPython(copy_to_sites, remove_site_lists)]
