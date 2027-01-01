"""Task lists as setup package sections (stage 4d brief 2, fix 1): the presets (definitions) and a client's site lists."""
from sara.core.package_keys import (SEP, class_path, find_class, find_frequency, find_site, group_paths, install_client,
                                    scope_client)
from sara.core.packages import CLIENT, DEFINITIONS, Provider, save_model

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


class SiteTaskLists(Provider):
    """A client's site task lists (what the task list import makes: one list per site, class and frequency). Classes
    that share one imported list each hold their own row with the same tasks; which classes were given the same list
    is the import's saved choice, carried by `reference_import_mappings`."""

    key, layer, label = "site_task_lists", CLIENT, "Site task lists"
    description = "Each site's task list per class and frequency, with its tasks in order."
    depends = ("sites", "class_tree", "frequencies")

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        paths = group_paths()
        rows = [{"site": t.site.code, "class": class_path(t.asset_class, paths), "frequency": t.frequency.code,
                 "tasks": list(t.tasks)}
                for t in TaskList.objects.filter(site__client=client).select_related(
                    "site", "asset_class", "frequency")]
        return sorted(rows, key=lambda r: self.row_key(r))

    def row_key(self, row):
        return SEP.join([row["site"], row["class"], row["frequency"]])

    def row_label(self, row):
        return f"{row['site']}: {row['class']} ({row['frequency']})"

    def write(self, row, existing, install):
        site = find_site(install_client(install), row["site"])
        asset_class, frequency = find_class(row["class"]), find_frequency(row["frequency"])
        obj = TaskList.objects.filter(site=site, asset_class=asset_class, frequency=frequency).first() \
            or TaskList(site=site, asset_class=asset_class, frequency=frequency)
        obj.tasks = list(row["tasks"])
        save_model(obj)
