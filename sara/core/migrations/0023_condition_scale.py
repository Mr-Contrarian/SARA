"""Stage 4a4 (brief section 10, clarification 11.1): the Condition list becomes the 1 to 5 scale, 1 best.

Only core.Asset.values is read. Values are stored as text, so round results and returned rows keep theirs
whatever happens to the items. Only the list with key `condition` and only the shipped items Good, Fair and
Poor are touched; items a user added stay as they are.
"""
from django.db import migrations
from django.utils import timezone

OLD = ["Good", "Fair", "Poor"]
NEW = ["1", "2", "3", "4", "5"]
LABEL = "Condition (1-5)"
HELP = "1 Very good, 2 Good, 3 Fair, 4 Poor, 5 Very poor (1 is best)."
OLD_LABEL = "Condition"


def _in_use(Asset) -> bool:
    return Asset.objects.filter(values__condition__in=OLD).exists()


def to_scale(apps, schema_editor):
    ValueList = apps.get_model("core", "ValueList")
    Item = apps.get_model("core", "ValueListItem")
    Asset = apps.get_model("core", "Asset")
    Field = apps.get_model("core", "Field")
    vl = ValueList.objects.filter(key="condition").first()
    if vl is not None:
        old = Item.objects.filter(value_list=vl, value__in=OLD)
        if _in_use(Asset):
            old.filter(retired_at__isnull=True).update(retired_at=timezone.now())
        else:
            # A deliberate exception to "items are never deleted": shipped items nobody used.
            old.delete()
        for order, value in enumerate(NEW):
            item, made = Item.objects.get_or_create(value_list=vl, value=value, defaults={"order": order})
            if not made:
                Item.objects.filter(pk=item.pk).update(order=order, retired_at=None)
    Field.objects.filter(key="condition").update(label=LABEL, help_text=HELP)


def from_scale(apps, schema_editor):
    ValueList = apps.get_model("core", "ValueList")
    Item = apps.get_model("core", "ValueListItem")
    Field = apps.get_model("core", "Field")
    vl = ValueList.objects.filter(key="condition").first()
    if vl is not None:
        for order, value in enumerate(OLD):
            item, made = Item.objects.get_or_create(value_list=vl, value=value, defaults={"order": order})
            if not made:
                Item.objects.filter(pk=item.pk).update(order=order, retired_at=None)
        Item.objects.filter(value_list=vl, value__in=NEW).update(retired_at=timezone.now())
    Field.objects.filter(key="condition").update(label=OLD_LABEL, help_text="")


class Migration(migrations.Migration):
    dependencies = [("core", "0022_severity_preset_ranks")]
    operations = [migrations.RunPython(to_scale, from_scale)]
