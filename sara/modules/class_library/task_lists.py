"""Task list screens (stage 4b-1 section 2.8): find a list by site, class and frequency; edit its tasks."""
from django import forms
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from sara.core import lists, screens
from sara.core.models import AssetClass, Frequency, Site
from sara.core.roles import require_perm
from sara.core.screens import Column, ListScreen

from .models import TaskList

TASK_LISTS = ListScreen(
    key="class_library.task_lists", title="Task lists", help_key="class-library.using-the-task-lists-screens",
    columns=[Column("asset_class", "Class"), Column("frequency", "Frequency"), Column("site", "Site"),
             Column("tasks", "Tasks", numeric=True)],
    default_columns=["asset_class", "frequency", "site", "tasks"],
    display={
        "asset_class": lambda o: format_html('<a href="{}">{}</a>', reverse("class_library:task_list", args=[o.pk]),
                                              o.asset_class.name),
        "site": lambda o: o.site.name if o.site_id else "Preset",
        "tasks": lambda o: str(len(o.tasks)),
    },
)

TASKS = ListScreen(
    key="class_library.tasks", title="Tasks", help_key="class-library.using-the-task-lists-screens",
    columns=[Column("text", "Task")], default_columns=["text"],
    model="class_library.TaskList", editable=("text",), can_add=True, order_field="order", can_delete=True,
)


def register_all():
    for screen in (TASK_LISTS, TASKS):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)


class Task:
    """One task of a list as a row: its pk is its 1-based place in the list."""

    def __init__(self, pk, text):
        self.pk, self.text = pk, text

    def __str__(self):
        return self.text


class TaskForm(forms.Form):
    text = forms.CharField(label="Task", max_length=300)

    def __init__(self, data=None, initial_text="", **kwargs):
        super().__init__(data, initial={"text": initial_text}, **kwargs)

    def clean_text(self):
        return self.cleaned_data["text"].strip()


class TaskStore(lists.ModelStore):
    """The tasks of one TaskList, held as its JSON list; every change saves the list (so it is audited)."""

    def __init__(self, screen, task_list):
        super().__init__(screen, TaskList.objects.filter(pk=task_list.pk))
        self.task_list = task_list

    def objects(self):
        return [Task(i, t) for i, t in enumerate(self.task_list.tasks, start=1)]

    def pks(self):
        return list(range(1, len(self.task_list.tasks) + 1))

    def get(self, pk):
        try:
            i = int(pk)
            return Task(i, self.task_list.tasks[i - 1]) if i >= 1 else self._missing()
        except (TypeError, ValueError, IndexError):
            self._missing()

    @staticmethod
    def _missing():
        raise Http404("No such task")

    def new_instance(self):
        return Task(None, "")

    def cell_form(self, obj, key, data=None):
        form = TaskForm(data, obj.text, auto_id=f"c{obj.pk}_%s")
        form.task_pk = obj.pk
        return form

    def add_form(self, data=None):
        return TaskForm(data, auto_id="add_%s")

    def _store(self, tasks):
        self.task_list.tasks = tasks
        self.task_list.full_clean()
        self.task_list.save()

    def save(self, form):
        tasks = list(self.task_list.tasks)
        text = form.cleaned_data["text"]
        pk = getattr(form, "task_pk", None)
        if pk:
            tasks[pk - 1] = text
        else:
            tasks.append(text)
        self._store(tasks)

    def reorder(self, ids, user):
        current = self.pks()
        if sorted(ids) != current:
            raise ValidationError("The list changed while you were dragging. Reload the page and try again.")
        if ids != current:
            self._store([self.task_list.tasks[i - 1] for i in ids])

    def delete(self, obj):
        tasks = list(self.task_list.tasks)
        del tasks[obj.pk - 1]
        self._store(tasks)

    def deletable(self, obj):
        return True

    def is_retired(self, obj):
        return False


@require_perm("class_library.view_tasklist")
def task_lists(request):
    """Find a task list by site, class and frequency (GET filters), then open it."""
    qs = TaskList.objects.select_related("asset_class", "frequency", "site")
    site, cls, freq = (request.GET.get(k, "") for k in ("site", "asset_class", "frequency"))
    if site == "preset":
        qs = qs.filter(site__isnull=True)
    elif site.isdigit():
        qs = qs.filter(site_id=int(site))
    if cls.isdigit():
        qs = qs.filter(asset_class_id=int(cls))
    if freq.isdigit():
        qs = qs.filter(frequency_id=int(freq))
    return lists.serve(request, TASK_LISTS, qs, filters_html=_filters(site, cls, freq), empty="No task lists match.")


def _options(items, chosen, any_label):
    opts = [format_html('<option value="">{}</option>', any_label)]
    for value, label in items:
        sel = " selected" if str(value) == chosen else ""
        opts.append(format_html('<option value="{}"{}>{}</option>', value, sel, label))
    return mark_safe("".join(opts))


def _filters(site, cls, freq):
    sites = [("preset", "Preset (no site)")] + [(s.pk, s.name) for s in Site.objects.order_by("name")]
    return format_html(
        '<form method="get" class="filter-form">'
        '<label>Site <select name="site">{}</select></label> '
        '<label>Class <select name="asset_class">{}</select></label> '
        '<label>Frequency <select name="frequency">{}</select></label> '
        '<button type="submit" class="btn btn-small">Filter</button></form>',
        _options(sites, site, "Any site"),
        _options([(c.pk, c.name) for c in AssetClass.objects.order_by("name")], cls, "Any class"),
        _options([(f.pk, f.code) for f in Frequency.objects.order_by("months")], freq, "Any frequency"),
    )


@require_perm("class_library.view_tasklist")
def task_list(request, pk):
    obj = get_object_or_404(TaskList.objects.select_related("asset_class", "frequency", "site"), pk=pk)
    scope = obj.site.name if obj.site_id else "Preset"
    title = f"{obj.asset_class.name}, {obj.frequency.code} ({scope})"
    store = TaskStore(TASKS, obj)
    crumbs = [("Task lists", reverse("class_library:task_lists"))]
    return lists.serve(request, TASKS, store, crumbs=crumbs, title=title, empty="No tasks yet. Add one below.")
