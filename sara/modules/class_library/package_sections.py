"""Task list presets as a setup package section (stage 4d brief 2). A site's own list is not a definition."""
from sara.core.package_keys import SEP, class_path, find_class, find_frequency, group_paths
from sara.core.packages import DEFINITIONS, Provider, save_model

from .models import TaskList


class TaskListPresets(Provider):
    key, layer, label = "task_list_presets", DEFINITIONS, "Task list presets"
    description = "The shipped task lists per class and frequency (site blank)."
    depends = ("class_tree", "frequencies")

    def export(self, scope=None):
        paths = group_paths()
        rows = [{"class": class_path(t.asset_class, paths), "frequency": t.frequency.code, "tasks": list(t.tasks)}
                for t in TaskList.objects.filter(site__isnull=True).select_related("asset_class", "frequency")]
        return sorted(rows, key=lambda r: (r["class"], r["frequency"]))

    def row_key(self, row):
        return f"{row['class']}{SEP}{row['frequency']}"

    def row_label(self, row):
        return f"{row['class']} ({row['frequency']})"

    def write(self, row, existing, install):
        asset_class, frequency = find_class(row["class"]), find_frequency(row["frequency"])
        obj = TaskList.objects.filter(site__isnull=True, asset_class=asset_class, frequency=frequency).first() \
            or TaskList(asset_class=asset_class, frequency=frequency)
        obj.tasks = list(row["tasks"])
        save_model(obj)
