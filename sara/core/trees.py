"""Tree list component (spec 11c.9, brief 4b-1 section 1.5): groups with children, and leaf records under them.

A module declares a screens.TreeScreen and its view is one line: `return trees.serve_tree(request, SCREEN)`.
Actions are plain form posts (`_action`): add_child, cell, reorder, move (up / down), delete, move_to, panel.
JSON is returned only when the script asks (X-Requested-With: fetch).

Rules kept here: drag and the up / down buttons reorder siblings only (a sequence that is not exactly the
siblings of one parent is refused); a node changes parent only through `Move to...`, which shows the impact
first and then needs Confirm; a move that would make a loop is refused; a delete refused by PROTECT says why.
"""
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.db.models.deletion import ProtectedError, RestrictedError
from django.forms import modelform_factory
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.utils.module_loading import import_string

from .lists import (audit_reorder, back, form_errors, model_of, protected_reason, reply, spread, try_save,
                    url_with, wants_json)


def _perm(model, kind):
    meta = model._meta
    return f"{meta.app_label}.{kind}_{meta.model_name}"


class _Tree:
    """The screen's models and one snapshot of the whole tree."""

    def __init__(self, screen):
        self.screen = screen
        self.group_model = model_of(screen.group_model)
        self.leaf_model = model_of(screen.leaf_model)
        self.groups = {g.pk: g for g in self.group_model.objects.all()}
        self.children = {}
        for g in self.groups.values():
            self.children.setdefault(getattr(g, screen.parent_field + "_id"), []).append(g)
        for kids in self.children.values():
            kids.sort(key=lambda g: (getattr(g, screen.group_order_field), g.name, g.pk))
        self.leaves = {}
        for leaf in self.leaf_model.objects.all():
            self.leaves.setdefault(getattr(leaf, screen.leaf_parent_field + "_id"), []).append(leaf)
        for items in self.leaves.values():
            items.sort(key=lambda x: (x.name.lower(), x.pk))

    def model(self, kind):
        return self.group_model if kind == "group" else self.leaf_model

    def get(self, kind, pk):
        if kind not in ("group", "leaf"):
            raise Http404("No such kind")
        try:
            return self.model(kind).objects.get(pk=pk)
        except (self.model(kind).DoesNotExist, ValueError, TypeError):
            raise Http404("No such row") from None

    def siblings(self, parent_id):
        return self.children.get(parent_id, [])

    def ancestors(self, group_id):
        out, seen = [], set()
        while group_id and group_id not in seen and group_id in self.groups:
            seen.add(group_id)
            out.append(group_id)
            group_id = getattr(self.groups[group_id], self.screen.parent_field + "_id")
        return out[::-1]  # root first, group_id last

    def descendants(self, group_id):
        found, frontier = set(), [group_id]
        while frontier:
            kids = {k.pk for p in frontier for k in self.children.get(p, [])} - found
            found |= kids
            frontier = list(kids)
        return found

    def path(self, group_id):
        return " / ".join(self.groups[i].name for i in self.ancestors(group_id))


# ---- the view ----

def serve_tree(request, screen, crumbs=None, actions=None, title=None):
    tree_perm = lambda kind, model: request.user.has_perm(_perm(model, kind))  # noqa: E731
    tree = _Tree(screen)
    if not tree_perm("view", tree.group_model):
        raise PermissionDenied
    state = {"errors": {}, "add_errors": {}, "add_value": "", "panel_form": None, "panel_pk": "", "move": None}
    if request.method == "POST":
        response = _post(request, screen, tree, state)
        if response is not None:
            return response
        tree = _Tree(screen)
    else:
        _open_panel(request, screen, tree, state)
        _open_move(request, screen, tree, state)
    return _render(request, screen, tree, state, crumbs, actions, title)


def _require(request, model, kind):
    if not request.user.has_perm(_perm(model, kind)):
        raise PermissionDenied


def _done(request, message="", to=None):
    answer = reply(request, True, message=message)
    if answer is not None:
        return answer
    if message:
        messages.success(request, message)
    return redirect(to or back(request))


def _refused(request, text):
    answer = reply(request, False, {"__all__": [text]}, message=text)
    if answer is not None:
        return answer
    messages.error(request, text)
    return redirect(back(request))


def _post(request, screen, tree, state):
    action = request.POST.get("_action", "")
    handler = {
        "add_child": _do_add_child, "cell": _do_cell, "reorder": _do_reorder, "move": _do_step,
        "delete": _do_delete, "move_to": _do_move_to, "panel": _do_panel,
    }.get(action)
    if handler is None:
        return HttpResponseBadRequest(b"Unknown action")
    return handler(request, screen, tree, state)


def _fk_name(screen, kind):
    return screen.parent_field if kind == "group" else screen.leaf_parent_field


def _do_add_child(request, screen, tree, state):
    kind = request.POST.get("kind", "")
    if kind not in ("group", "leaf"):
        return HttpResponseBadRequest(b"Bad kind")
    model = tree.model(kind)
    _require(request, model, "add")
    raw_parent = request.POST.get("parent", "")
    parent = None
    if raw_parent:
        parent = tree.groups.get(int(raw_parent)) if raw_parent.isdigit() else None
        if parent is None:
            raise Http404("No such parent")
    elif kind == "leaf":
        return HttpResponseBadRequest(b"A class needs a group")
    form = modelform_factory(model, fields=["name"])(request.POST, instance=model())

    def save():
        obj = form.save(commit=False)
        setattr(obj, _fk_name(screen, kind), parent)
        if kind == "group":
            top = max((getattr(g, screen.group_order_field) for g in tree.siblings(parent.pk if parent else None)),
                      default=0)
            setattr(obj, screen.group_order_field, top + 1)
        obj.full_clean()
        obj.save()

    if try_save(form, save):
        return _done(request, to=url_with(request, add=raw_parent or "root") if not wants_json(request) else None)
    answer = reply(request, False, form_errors(form))
    if answer is not None:
        return answer
    state["add_errors"] = {"__all__": " ".join(m for v in form_errors(form).values() for m in v)}
    state["add_value"] = request.POST.get("name", "")
    request.GET = request.GET.copy()
    request.GET["add"] = raw_parent or "root"
    return None


def _do_cell(request, screen, tree, state):
    kind = request.POST.get("kind", "")
    field = request.POST.get("field", "")
    allowed = screen.group_editable if kind == "group" else screen.leaf_editable
    if kind not in ("group", "leaf") or field not in allowed:
        return HttpResponseBadRequest(b"That column is not edited in place")
    model = tree.model(kind)
    _require(request, model, "change")
    obj = tree.get(kind, request.POST.get("pk"))
    form = modelform_factory(model, fields=[field])(request.POST, instance=obj)

    def save():
        saved = form.save(commit=False)
        saved.full_clean()
        saved.save()

    if try_save(form, save):
        return _done(request)
    errors = form_errors(form)
    answer = reply(request, False, errors)
    if answer is not None:
        return answer
    state["errors"][(kind[0] + str(obj.pk), field)] = " ".join(m for v in errors.values() for m in v)
    return None


def _do_reorder(request, screen, tree, state):
    model = tree.group_model
    _require(request, model, "change")
    raw = request.POST.get("parent", "")
    parent_id = int(raw) if raw.isdigit() else None
    try:
        ids = [int(x) for x in request.POST.get("ids", "").split(",") if x.strip()]
    except ValueError:
        return HttpResponseBadRequest(b"Bad sequence")
    return _save_order(request, screen, tree, parent_id, ids)


def _save_order(request, screen, tree, parent_id, ids):
    current = [g.pk for g in tree.siblings(parent_id)]
    if sorted(ids) != sorted(current):
        return _refused(request, "Groups can only be reordered among their own siblings. Reload the page and try again.")
    if ids != current:
        field = screen.group_order_field
        with transaction.atomic():
            for n, pk in enumerate(ids, start=1):
                tree.group_model._base_manager.filter(pk=pk).update(**{field: n})
            audit_reorder(request.user, tree.group_model, current, ids)
    return _done(request)


def _do_step(request, screen, tree, state):
    _require(request, tree.group_model, "change")
    group = tree.get("group", request.POST.get("pk"))
    parent_id = getattr(group, screen.parent_field + "_id")
    ids = [g.pk for g in tree.siblings(parent_id)]
    i = ids.index(group.pk)
    j = i - 1 if request.POST.get("dir") == "up" else i + 1
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
    return _save_order(request, screen, tree, parent_id, ids)


def _do_delete(request, screen, tree, state):
    kind = request.POST.get("kind", "")
    if kind not in ("group", "leaf"):
        return HttpResponseBadRequest(b"Bad kind")
    _require(request, tree.model(kind), "delete")
    obj = tree.get(kind, request.POST.get("pk"))
    try:
        with transaction.atomic():
            obj.delete()
    except (ProtectedError, RestrictedError) as exc:
        return _refused(request, f"{obj.name} cannot be deleted. {protected_reason(exc)}")
    except ValidationError as exc:
        return _refused(request, " ".join(exc.messages))
    return _done(request)


# ---- Move to... ----

def _move_target(request, tree, kind, pk, raw_to):
    """(node, new parent id or None, error). `raw_to` blank means the top level (groups only)."""
    node = tree.get(kind, pk)
    if raw_to in ("", None):
        if kind == "leaf":
            return node, None, "Choose the group to move it to."
        return node, None, ""
    if not str(raw_to).isdigit() or int(raw_to) not in tree.groups:
        return node, None, "Choose a group from the list."
    to = int(raw_to)
    if kind == "group" and (to == node.pk or to in tree.descendants(node.pk)):
        return node, to, "That would put the group inside itself: a loop in the tree."
    return node, to, ""


def _open_move(request, screen, tree, state):
    spec = request.GET.get("move", "")
    if not spec:
        return
    kind = {"g": "group", "l": "leaf"}.get(spec[:1])
    if kind is None or not spec[1:].isdigit():
        raise Http404("Bad move")
    _require(request, tree.model(kind), "change")
    node = tree.get(kind, spec[1:])
    raw_to = request.GET.get("to")
    move = {"kind": kind, "node": node, "spec": spec, "to": raw_to, "error": "", "impact": None,
            "choices": _choices(tree, kind, node)}
    if raw_to is not None:
        _node, to, error = _move_target(request, tree, kind, node.pk, raw_to)
        move["error"] = error
        if not error and screen.impact:
            move["impact"] = screen.impact(kind, node, to)
        move["ready"] = not error and (to is not None or kind == "group")
        move["to_id"] = to
    state["move"] = move


def _choices(tree, kind, node):
    """Groups the node may move to, with their paths; a group never offers itself or its descendants."""
    banned = {node.pk} | tree.descendants(node.pk) if kind == "group" else set()
    out = [(pk, tree.path(pk)) for pk in tree.groups if pk not in banned]
    return sorted(out, key=lambda x: x[1].lower())


def _do_move_to(request, screen, tree, state):
    kind = request.POST.get("kind", "")
    if kind not in ("group", "leaf"):
        return HttpResponseBadRequest(b"Bad kind")
    _require(request, tree.model(kind), "change")
    node, to, error = _move_target(request, tree, kind, request.POST.get("pk"), request.POST.get("to", ""))
    if error:
        return _refused(request, error)
    if not request.POST.get("confirm"):
        return _refused(request, "Confirm the move after reading the impact.")
    setattr(node, _fk_name(screen, kind), tree.groups[to] if to else None)
    try:
        with transaction.atomic():
            node.full_clean()
            node.save()
    except ValidationError as exc:
        return _refused(request, " ".join(exc.messages))
    return _done(request, message=f"Moved {node.name}.")


# ---- side panel (classes) ----

def _open_panel(request, screen, tree, state):
    pk = request.GET.get("panel")
    if not pk or not screen.leaf_panel_form:
        return
    _require(request, tree.leaf_model, "change")
    state["panel_pk"] = pk
    state["panel_form"] = import_string(screen.leaf_panel_form)(instance=tree.get("leaf", pk))


def _do_panel(request, screen, tree, state):
    if not screen.leaf_panel_form:
        return HttpResponseBadRequest(b"No side panel")
    _require(request, tree.leaf_model, "change")
    pk = request.POST.get("pk", "")
    form = import_string(screen.leaf_panel_form)(request.POST, instance=tree.get("leaf", pk))
    if try_save(form, form.save):
        return _done(request)
    state["panel_pk"] = pk
    state["panel_form"] = form
    return None


# ---- drawing ----

def _label(model, key):
    return str(model._meta.get_field(key).verbose_name).capitalize()


def _render(request, screen, tree, state, crumbs, actions, title):
    user = request.user
    can = {
        "add_group": user.has_perm(_perm(tree.group_model, "add")),
        "add_leaf": user.has_perm(_perm(tree.leaf_model, "add")),
        "change_group": user.has_perm(_perm(tree.group_model, "change")),
        "change_leaf": user.has_perm(_perm(tree.leaf_model, "change")),
        "delete_group": user.has_perm(_perm(tree.group_model, "delete")),
        "delete_leaf": user.has_perm(_perm(tree.leaf_model, "delete")),
    }
    extra_keys = [k for k in screen.leaf_editable if k != "name"]
    extra_columns = [{"key": k, "label": _label(tree.leaf_model, k),
                      "boolean": tree.leaf_model._meta.get_field(k).get_internal_type() == "BooleanField"}
                     for k in extra_keys]
    add_spec = request.GET.get("add", "")
    rows = []

    def cell(kind, obj, key):
        editable = can[f"change_{kind}"] and key in (screen.group_editable if kind == "group" else screen.leaf_editable)
        form = None
        if editable:
            form = modelform_factory(tree.model(kind), fields=[key])(instance=obj, auto_id=f"{kind[0]}{obj.pk}_%s")[key]
            form.field.widget.attrs["aria-label"] = _label(tree.model(kind), key)
        value = getattr(obj, key, "")
        if isinstance(value, bool):
            value = "Yes" if value else "No"
        return {"key": key, "form": form, "value": value, "error": state["errors"].get((kind[0] + str(obj.pk), key), "")}

    def add_row(parent_id, depth):
        return {"add": True, "depth": depth, "parent": parent_id if parent_id is not None else "", "anc": "",
                "value": state["add_value"], "error": state["add_errors"].get("__all__", ""),
                "can_group": can["add_group"], "can_leaf": can["add_leaf"] and parent_id is not None}

    def walk(parent_id, depth):
        kids = tree.siblings(parent_id)
        for i, g in enumerate(kids):
            leaves = tree.leaves.get(g.pk, [])
            has_children = bool(tree.children.get(g.pk)) or bool(leaves)
            anc = "," + ",".join(str(x) for x in tree.ancestors(g.pk)) + ","
            rows.append({
                "kind": "group", "key": f"g{g.pk}", "pk": g.pk, "obj": g, "depth": depth, "parent": parent_id or "",
                "anc": anc, "has_children": has_children, "name": cell("group", g, "name"), "extras": [{"blank": True}] * len(extra_keys),
                "first": i == 0, "last": i == len(kids) - 1, "can_order": can["change_group"] and len(kids) > 1,
                "can_move": can["change_group"], "can_delete": can["delete_group"],
                "can_add": can["add_group"] or can["add_leaf"], "add_url": url_with(request, add=g.pk),
                "move_url": url_with(request, move=f"g{g.pk}"), "label": screen.group_label,
            })
            if add_spec == str(g.pk) and (can["add_group"] or can["add_leaf"]):
                rows.append(add_row(g.pk, depth + 1))
            walk(g.pk, depth + 1)
            for leaf in leaves:
                rows.append({
                    "kind": "leaf", "key": f"l{leaf.pk}", "pk": leaf.pk, "obj": leaf, "depth": depth + 1,
                    "parent": g.pk, "anc": anc, "has_children": False,
                    "name": cell("leaf", leaf, "name"), "extras": [cell("leaf", leaf, k) for k in extra_keys],
                    "can_move": can["change_leaf"], "can_delete": can["delete_leaf"], "label": screen.leaf_label,
                    "move_url": url_with(request, move=f"l{leaf.pk}"),
                    "panel_url": url_with(request, panel=leaf.pk) if screen.leaf_panel_form and can["change_leaf"] else "",
                })

    walk(None, 0)
    top_add = add_row(None, 0) if (can["add_group"] and add_spec == "root") else None
    context = {
        "screen": screen, "title": title or screen.title, "crumbs": crumbs or [], "crumb_here": title or screen.title,
        "rows": rows, "extra_columns": extra_columns, "actions": list(actions or []), "top_add": top_add,
        "top_add_url": url_with(request, add="root") if can["add_group"] else "",
        "panel_form": state["panel_form"], "panel_pk": state["panel_pk"], "panel_close": back(request),
        "move": state["move"], "move_base": back(request), "can": can,
        "colspan": 2 + len(extra_keys), "empty": "No groups yet.",
    }
    return render(request, "sara/tree.html", context)
