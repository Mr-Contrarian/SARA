"""What moving a class group or class changes (brief 4b-1 section 1.5), shown before Confirm."""
import sara.modules.work_order_rules.api as rules_api
from sara.core.models import Asset, AssetClass, ClassGroup, ClientClassCode

from . import models as cl_models

NAMES = 8


def _names(items):
    items = sorted(set(items))
    return items[:NAMES] + ([f"and {len(items) - NAMES} more"] if len(items) > NAMES else [])


def _chain(group):
    """The group ids whose rules cover a group: itself and every ancestor."""
    return [group.pk] + [g.pk for g in group.ancestors()] if group else []


def class_tree_impact(kind, node, to):
    """[{"label", "count", "names"}] for moving `node` (a ClassGroup or AssetClass) under group id `to` (None: top)."""
    if kind == "group":
        group_ids = {node.pk} | node.descendant_ids()
        class_ids = list(AssetClass.objects
                         .filter(group_id__in=group_ids).values_list("pk", flat=True))
        old_chain = _chain(node.parent)
    else:
        group_ids = set()
        class_ids = [node.pk]
        old_chain = _chain(node.group)
    new_group = ClassGroup.objects.filter(pk=to).first() if to else None
    new_chain = _chain(new_group)
    assets = Asset.objects.filter(asset_class_id__in=class_ids)
    sites = assets.values_list("site__name", flat=True).distinct()
    codes = ClientClassCode.objects.filter(asset_class_id__in=class_ids) | ClientClassCode.objects.filter(
        class_group_id__in=group_ids)
    tasks = cl_models.TaskList.objects.filter(asset_class_id__in=class_ids)

    def rules(chain):
        counts = rules_api.rule_counts_for_groups(chain)
        paths = {g.pk: g.path() for g in ClassGroup.objects.filter(pk__in=counts)}
        return sum(counts.values()), [f"{paths[k]} ({v})" for k, v in counts.items()]

    old_n, old_names = rules(old_chain)
    new_n, new_names = rules(new_chain)
    return [
        {"label": "Assets under it", "count": assets.count(), "names": []},
        {"label": "Sites with those assets", "count": len(set(sites)), "names": _names(sites)},
        {"label": "Client class codes", "count": codes.distinct().count(),
         "names": _names(f"{c.client.name}: {c.code}" for c in codes.distinct().select_related("client"))},
        {"label": "Task lists of its classes", "count": tasks.count(), "names": []},
        {"label": "Work order rules that cover it now (old parents)", "count": old_n, "names": old_names},
        {"label": "Work order rules that will cover it (new parents)", "count": new_n, "names": new_names},
    ]
