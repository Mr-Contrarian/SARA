"""Shared list components (spec 11c rule 9): add row, edit in place, drag to reorder, side panel, retire, delete.

A module declares a ListScreen (screens.py) with `model`, `editable` columns, `can_add`, `order_field`,
`panel_form`, `retire_field` or `can_delete`, and its view is one line:

    def frequency_list(request):
        return lists.serve(request, FREQUENCY_LIST, Frequency.objects.all())

`serve` draws the page and handles every POST the page sends (`_action` = add, cell, reorder, move, retire,
restore, delete, panel). Everything works as a plain form post; lists.js only makes it quicker (one request per
cell, drag and drop, focus moves).

The rows come from a store. `ModelStore` is a queryset of one model; a module whose rows are not model rows
(a task list's tasks) gives its own store with the same methods:

    perm(kind)            permission name for kind in view / add / change / delete
    objects()             the rows in display order (each has .pk)
    get(pk)               one row, Http404 when it is not in the list
    pks()                 the pks in display order
    cell_form(obj, key, data=None)   a form with the one field `key`
    add_form(data=None)   the form of the add row
    save(form)            save a valid form (may raise ValidationError)
    reorder(ids, user)    save the new sequence, ValidationError when it is not the whole list
    delete(obj)           hard delete (ProtectedError / ValidationError when refused)
    deletable(obj)        True when nothing refers to the record
    set_retired(obj, flag)   retire or restore
    is_retired(obj)       bool
    new_instance()        an empty row with the list's defaults (for the panel form)
"""
from django.apps import apps
from django.contrib import messages
from django.contrib.admin.utils import NestedObjects
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import DEFAULT_DB_ALIAS, models, transaction
from django.db.models import Max
from django.db.models.deletion import ProtectedError, RestrictedError
from django import forms
from django.forms import modelform_factory
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.module_loading import import_string

from .models import AuditEntry
from .screens import user_columns


# ---- helpers ----

def wants_json(request):
    return request.headers.get("X-Requested-With") == "fetch"


def form_errors(form):
    """{field: [messages]} of a form, non-field errors under `__all__`."""
    return {k: [str(m) for m in v] for k, v in form.errors.items()}


def spread(form, exc):
    """Put a ValidationError raised after the form's own checks onto the form (field errors where they belong)."""
    if hasattr(exc, "error_dict"):
        for name, errs in exc.error_dict.items():
            for err in errs:
                form.add_error(name if name in form.fields else None, err)
    else:
        form.add_error(None, exc)


def try_save(form, saver):
    """True when the form is valid and `saver()` succeeded; the errors are on the form otherwise."""
    if not form.is_valid():
        return False
    try:
        saver()
    except ValidationError as exc:
        spread(form, exc)
        return False
    return True


def protected_reason(exc):
    """A sentence saying what refers to a record that cannot be deleted."""
    objs = getattr(exc, "protected_objects", None) or getattr(exc, "restricted_objects", None) or []
    counts = {}
    for o in objs:
        name = o._meta.verbose_name_plural
        counts[name] = counts.get(name, 0) + 1
    if counts:
        return "It is used by " + ", ".join(f"{n} {name}" for name, n in counts.items()) + "."
    return "Something still refers to it."


def reply(request, ok=True, errors=None, status=None, message="", **extra):
    """A JSON answer for the script, else None (the caller redirects or draws the page)."""
    if not wants_json(request):
        return None
    body = {"ok": ok, "errors": errors or {}, "message": message, **extra}
    return JsonResponse(body, status=status or (200 if ok else 422))


def back(request, drop=("panel", "move", "to", "add")):
    """This page's URL without the one-shot query keys."""
    query = request.GET.copy()
    for key in drop:
        query.pop(key, None)
    qs = query.urlencode()
    return request.path + (f"?{qs}" if qs else "")


def url_with(request, **params):
    query = request.GET.copy()
    for key, value in params.items():
        query[key] = value
    return f"{request.path}?{query.urlencode()}"


def model_of(label):
    return apps.get_model(label)


def audit_reorder(user, model, before, after):
    AuditEntry.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action="update", model=model._meta.label, object_id="order",
        before={"order": before}, after={"order": after},
    )


# ---- the model store ----

class ModelStore:
    form_base = forms.ModelForm  # a store whose model needs its own form clean() (links saved with the row) sets this

    def __init__(self, screen, queryset, defaults=None):
        self.screen = screen
        self.qs = queryset
        self.model = queryset.model
        self.defaults = dict(defaults or {})

    def perm(self, kind):
        meta = self.model._meta
        return f"{meta.app_label}.{kind}_{meta.model_name}"

    def objects(self):
        return list(self.qs)

    def pks(self):
        return [o.pk for o in self.qs]

    def get(self, pk):
        try:
            return self.qs.get(pk=pk)
        except (ObjectDoesNotExist, ValueError, TypeError):
            raise Http404("No such row") from None

    def new_instance(self):
        return self.model(**self.defaults)

    def cell_form(self, obj, key, data=None):
        # A model clean() may name a field this one-field form lacks (a list type with no value list
        # names value_list): Django would raise ValueError, so such errors go to the cell instead.
        base = modelform_factory(self.model, form=self.form_base, fields=[key])

        class CellForm(base):
            def _update_errors(self, errors):
                if hasattr(errors, "error_dict"):
                    errors = ValidationError({(k if k in self.fields else "__all__"): v
                                              for k, v in errors.error_dict.items()})
                super()._update_errors(errors)

        return CellForm(data, instance=obj, auto_id=f"c{obj.pk}_%s")

    def add_form(self, data=None):
        fields = list(self.screen.add_fields or self.screen.editable)
        return modelform_factory(self.model, form=self.form_base, fields=fields)(data, instance=self.new_instance(), auto_id="add_%s")

    def save(self, form):
        obj = form.save(commit=False)
        of = self.screen.order_field
        if of and not obj.pk and not getattr(obj, of, 0):
            setattr(obj, of, (self.qs.aggregate(m=Max(of))["m"] or 0) + 1)
        obj.full_clean()
        obj.save()
        form.save_m2m()
        return obj

    def reorder(self, ids, user):
        current = self.pks()
        if sorted(ids) != sorted(current):
            raise ValidationError("The list changed while you were dragging. Reload the page and try again.")
        if ids == current:
            return
        field = self.screen.order_field
        with transaction.atomic():
            for n, pk in enumerate(ids, start=1):
                self.model._base_manager.filter(pk=pk).update(**{field: n})
            audit_reorder(user, self.model, current, ids)

    def delete(self, obj):
        obj.delete()

    def deletable(self, obj):
        collector = NestedObjects(using=DEFAULT_DB_ALIAS)
        collector.collect([obj])
        return not collector.protected and sum(len(v) for v in collector.data.values()) == 1

    def _retire_model_field(self):
        return self.model._meta.get_field(self.screen.retire_field)

    def is_retired(self, obj):
        name = self.screen.retire_field
        if not name:
            return False
        value = getattr(obj, name)
        return (value is not None) if isinstance(self._retire_model_field(), models.DateTimeField) else not value

    def set_retired(self, obj, flag):
        name = self.screen.retire_field
        if isinstance(self._retire_model_field(), models.DateTimeField):
            setattr(obj, name, timezone.now() if flag else None)
        else:
            setattr(obj, name, not flag)
        obj.save()


# ---- rows ----

def cell_text(screen, obj, key):
    if key in screen.display:
        return screen.display[key](obj)
    value = getattr(obj, key, "")
    shown = getattr(obj, f"get_{key}_display", None)
    if shown:
        return shown()
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return "" if value is None else str(value)


def _widget_label(form, key, label):
    form.fields[key].widget.attrs["aria-label"] = label


def _page_of(request, screen, total):
    """(first, last, info) of the page asked for (?page=N, 1-based, clamped); a screen with no page_size is one page."""
    size = screen.page_size
    if not size:
        return 0, total, None
    pages = max(1, -(-total // size))
    try:
        number = min(max(int(request.GET.get("page", 1)), 1), pages)
    except ValueError:
        number = 1
    info = {"number": number, "pages": pages, "total": total, "size": size,
            "prev": url_with(request, page=number - 1) if number > 1 else "",
            "next": url_with(request, page=number + 1) if number < pages else ""}
    return (number - 1) * size, min(number * size, total), info


def _build_rows(request, screen, store, columns, cell_errors, can_change, can_delete):
    objs = store.objects()
    pks = [o.pk for o in objs]
    first, last, paging = _page_of(request, screen, len(objs))
    objs = objs[first:last]
    rows = []
    for i, obj in enumerate(objs):
        cells = []
        for column in columns:
            cell = {"column": column, "value": cell_text(screen, obj, column.key), "form": None,
                    "error": " ".join(cell_errors.get((str(obj.pk), column.key), []))}
            if can_change and column.key in screen.editable:
                form = store.cell_form(obj, column.key)
                _widget_label(form, column.key, column.label)
                cell["form"] = form[column.key]
            cells.append(cell)
        retired = store.is_retired(obj)
        rows.append({
            "pk": obj.pk, "obj": obj, "cells": cells, "retired": retired,
            "url": screen.row_url(obj) if screen.row_url else "",
            "can_retire": bool(screen.retire_field and can_change),
            "retire_action": "restore" if retired else "retire",
            "retire_label": "Restore" if retired else "Retire",
            "can_delete": bool(screen.can_delete and can_delete and store.deletable(obj)),
            "can_order": bool(screen.order_field and can_change and len(objs) > 1),
            "first": i == 0, "last": i == len(objs) - 1,
            "panel_url": url_with(request, panel=obj.pk) if screen.panel_form and can_change else "",
        })
    return rows, pks, paging


def _add_row(screen, store, columns, form):
    """The add row: an input per add field, in its column when that column is shown, else in an extra cell."""
    if form is None:
        form = store.add_form()
    shown = {c.key for c in columns}
    cells = []
    for column in columns:
        bound = form[column.key] if column.key in form.fields else None
        if bound is not None:
            bound.field.widget.attrs.update({"form": "add-form", "aria-label": column.label})
        cells.append({"column": column, "bound": bound,
                      "error": " ".join(str(m) for m in form.errors.get(column.key, []))})
    extra = []
    for name in form.fields:
        if name not in shown:
            form.fields[name].widget.attrs.update({"form": "add-form", "aria-label": form.fields[name].label or name})
            extra.append({"bound": form[name], "label": form.fields[name].label or name,
                          "error": " ".join(str(m) for m in form.errors.get(name, []))})
    return {"cells": cells, "extra": extra, "general": " ".join(str(m) for m in form.errors.get("__all__", []))}


# ---- the view ----

def serve(request, screen, source, *, defaults=None, crumbs=None, actions=None, filters_html="",
          empty="Nothing to show.", title=None, extra=None):
    """Draw the list and handle its posts. `source` is a queryset or a store."""
    store = source if hasattr(source, "perm") else ModelStore(screen, source, defaults)
    user = request.user
    if not user.has_perm(store.perm("view")):
        raise PermissionDenied
    state = {"add_form": None, "cell_errors": {}, "panel_form": None, "panel_pk": None}
    if request.method == "POST":
        response = _post(request, screen, store, state)
        if response is not None:
            return response
    else:
        _open_panel(request, screen, store, state)
    return _render(request, screen, store, state, crumbs, actions, filters_html, empty, title, extra)


def _require(request, store, kind):
    if not request.user.has_perm(store.perm(kind)):
        raise PermissionDenied


def _done(request, message=""):
    """Success: JSON for the script, else back to the page."""
    answer = reply(request, True, message=message)
    if answer is not None:
        return answer
    if message:
        messages.success(request, message)
    return redirect(back(request))


def _refused(request, text, status=422):
    answer = reply(request, False, {"__all__": [text]}, status=status, message=text)
    if answer is not None:
        return answer
    messages.error(request, text)
    return redirect(back(request))


def _ids(request):
    try:
        return [int(x) for x in request.POST.get("ids", "").split(",") if x.strip()]
    except ValueError:
        return None


def _post(request, screen, store, state):
    action = request.POST.get("_action", "")
    handler = {
        "add": _do_add, "cell": _do_cell, "reorder": _do_reorder, "move": _do_move, "retire": _do_retire,
        "restore": _do_retire, "delete": _do_delete, "panel": _do_panel,
    }.get(action)
    if handler is None:
        return HttpResponseBadRequest("Unknown action")
    return handler(request, screen, store, state)


def _do_add(request, screen, store, state):
    if not screen.can_add:
        return HttpResponseBadRequest("This list has no add row")
    _require(request, store, "add")
    form = store.add_form(request.POST)
    if try_save(form, lambda: store.save(form)):
        return _done(request)
    answer = reply(request, False, form_errors(form))
    if answer is not None:
        return answer
    state["add_form"] = form
    return None


def _do_cell(request, screen, store, state):
    key = request.POST.get("field", "")
    if key not in screen.editable:
        return HttpResponseBadRequest("That column is not edited in place")
    _require(request, store, "change")
    obj = store.get(request.POST.get("pk"))
    form = store.cell_form(obj, key, request.POST)
    if try_save(form, lambda: store.save(form)):
        return _done(request)
    errors = form_errors(form)
    answer = reply(request, False, errors)
    if answer is not None:
        return answer
    state["cell_errors"][(str(obj.pk), key)] = [m for v in errors.values() for m in v]
    return None


def _do_reorder(request, screen, store, state):
    if not screen.order_field:
        return HttpResponseBadRequest("This list is not ordered")
    _require(request, store, "change")
    ids = _ids(request)
    if ids is None:
        return HttpResponseBadRequest("Bad sequence")
    try:
        store.reorder(ids, request.user)
    except ValidationError as exc:
        return _refused(request, " ".join(exc.messages))
    return _done(request)


def _do_move(request, screen, store, state):
    """Move up / move down: the keyboard and no-script way to reorder."""
    if not screen.order_field:
        return HttpResponseBadRequest("This list is not ordered")
    _require(request, store, "change")
    pks = store.pks()
    try:
        pk = store.get(request.POST.get("pk")).pk
        i = pks.index(pk)
    except ValueError:
        return HttpResponseBadRequest("Not in the list")
    j = i - 1 if request.POST.get("dir") == "up" else i + 1
    if 0 <= j < len(pks):
        pks[i], pks[j] = pks[j], pks[i]
        try:
            store.reorder(pks, request.user)
        except ValidationError as exc:
            return _refused(request, " ".join(exc.messages))
    return _done(request)


def _do_retire(request, screen, store, state):
    if not screen.retire_field:
        return HttpResponseBadRequest("This list does not retire")
    _require(request, store, "change")
    obj = store.get(request.POST.get("pk"))
    store.set_retired(obj, request.POST.get("_action") == "retire")
    return _done(request)


def _do_delete(request, screen, store, state):
    if not screen.can_delete:
        return HttpResponseBadRequest("This list does not delete")
    _require(request, store, "delete")
    obj = store.get(request.POST.get("pk"))
    try:
        with transaction.atomic():
            store.delete(obj)
    except (ProtectedError, RestrictedError) as exc:
        return _refused(request, f"{obj} cannot be deleted. {protected_reason(exc)}")
    except ValidationError as exc:
        return _refused(request, " ".join(exc.messages))
    return _done(request)


def _panel_instance(request, store, pk):
    if pk == "new":
        _require(request, store, "add")
        return store.new_instance()
    _require(request, store, "change")
    return store.get(pk)


def _open_panel(request, screen, store, state):
    pk = request.GET.get("panel")
    if not pk or not screen.panel_form:
        return
    instance = _panel_instance(request, store, pk)
    state["panel_pk"] = pk
    state["panel_form"] = import_string(screen.panel_form)(instance=instance)


def _do_panel(request, screen, store, state):
    if not screen.panel_form:
        return HttpResponseBadRequest("This list has no side panel")
    pk = request.POST.get("pk", "")
    instance = _panel_instance(request, store, pk)
    form = import_string(screen.panel_form)(request.POST, request.FILES, instance=instance)
    if try_save(form, form.save):
        return _done(request)
    state["panel_pk"] = pk
    state["panel_form"] = form
    return None


def _render(request, screen, store, state, crumbs, actions, filters_html, empty, title, extra):
    user = request.user
    columns = user_columns(user, screen)
    can_change = user.has_perm(store.perm("change"))
    can_add = bool(screen.can_add and user.has_perm(store.perm("add")))
    rows, pks, paging = _build_rows(request, screen, store, columns, state["cell_errors"], can_change,
                            user.has_perm(store.perm("delete")))
    chosen = [c.key for c in columns]
    order = chosen + [c.key for c in screen.columns if c.key not in chosen]
    chooser = [
        {"column": next(c for c in screen.columns if c.key == k), "checked": k in chosen, "position": i}
        for i, k in enumerate(order, start=1)
    ]
    panel_form = state["panel_form"]
    actions = list(actions or [])
    if screen.panel_form and user.has_perm(store.perm("add")) and screen.can_add is False:
        actions.append({"label": "Add", "url": url_with(request, panel="new"), "primary": True})
    context = {
        "screen": screen, "columns": columns, "rows": rows, "paging": paging, "chooser": chooser, "filters_html": filters_html,
        "actions": actions, "empty": empty, "crumbs": crumbs or [], "crumb_here": title or screen.title,
        "title": title or screen.title, "can_change": can_change, "ordered": bool(screen.order_field and can_change),
        "add_row": _add_row(screen, store, columns, state["add_form"]) if can_add else None,
        "panel_form": panel_form, "panel_pk": state["panel_pk"], "panel_close": back(request),
        "colspan": len(columns) + 1, "page_url": request.get_full_path(),
    }
    context.update(extra or {})
    status = 200
    return render(request, "sara/managed_list.html", context, status=status)
