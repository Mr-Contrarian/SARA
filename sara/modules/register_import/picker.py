"""The two linked dropdowns of every "use existing class" answer (stage 4a11 B1): subsystem, then its classes."""
from sara.core.models import AssetClass, ClassGroup


def class_map():
    """(subsystems, by_subsystem): the top-level groups, and {subsystem id: [(class id, label)]} where the label
    carries the group path inside the subsystem when it has subgroups. Two queries however many classes there are."""
    groups = {g.pk: g for g in ClassGroup.objects.all()}

    def chain(group):
        names, seen = [], set()
        while group is not None and group.pk not in seen:
            seen.add(group.pk)
            names.append(group)
            group = groups.get(group.parent_id)
        return names[::-1]

    subsystems = sorted((g for g in groups.values() if g.parent_id is None), key=lambda g: (g.order, g.name))
    by_sub = {g.pk: [] for g in subsystems}
    for cls in AssetClass.objects.order_by("name"):
        nodes = chain(groups.get(cls.group_id))
        if not nodes:
            continue
        inner = " / ".join(n.name for n in nodes[1:])
        by_sub.setdefault(nodes[0].pk, []).append((cls.pk, f"{inner} / {cls.name}" if inner else cls.name))
    for rows in by_sub.values():
        rows.sort(key=lambda r: r[1].lower())
    return subsystems, by_sub


def picker_context(subsystems, by_sub, prefix, sub_id=None, class_id=None):
    """One picker's template context. `sub_id` chosen (or derived from the class) fills the second list on the
    server; the script refills it at once when the subsystem changes."""
    if class_id and not sub_id:
        for sid, rows in by_sub.items():
            if any(pk == class_id for pk, _ in rows):
                sub_id = sid
                break
    return {"prefix": prefix, "subsystems": subsystems, "sub_id": sub_id, "class_id": class_id,
            "classes": by_sub.get(sub_id, []) if sub_id else []}
