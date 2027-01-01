"""Stage 4a5-1g: per-row messages still group as look-alikes (fictional data)."""
import pytest

from sara.modules.returns import api, evaluate
from sara.modules.returns.models import ReturnException, ReturnRow

from .test_field import excs, stage
from .test_screens import GOOD, login, world  # noqa: F401

pytestmark = pytest.mark.django_db
key = evaluate.look_alike_key


def test_key_drops_the_per_row_part_of_each_kind():
    assert key("unknown_asset", "asset A0001 is not on this copy.") == key(
        "unknown_asset", "asset A0099 is not on this copy.") == "is not on this copy"
    assert key("duplicate_row", "asset A0001 appears twice; this row is ignored unless you accept it instead.") == \
        "appears twice"
    assert key("duplicate_value", "Barcode X1 is also on row 4.", "barcode") == "barcode|duplicate"
    assert key("duplicate_value", "Barcode X9 is also on row 7.", "barcode") == key(
        "duplicate_value", "Barcode X1 is also on row 4.", "barcode")
    assert key("duplicate_value", "Serial S1 is also on row 4.", "serial") != key(
        "duplicate_value", "Barcode X1 is also on row 4.", "barcode")
    assert key("read_only_changed", "Make is read-only; the change to 'Z' will not be applied.", "make") == \
        "make|read-only"
    assert key("parent_unresolved", "parent barcode P1 is not a container on this site.") == "parent unresolved"
    assert key("container_has_children", "3 active assets are inside this container.") == "container has children"


def test_key_falls_back_to_the_bare_message():
    assert key("unknown_initials", "initials 'ZZ' are not known.") == "initials 'ZZ' are not known."
    assert key("unknown_asset", "something else entirely") == "something else entirely"
    assert key("class_changed", "from A to B") != key("class_changed", "from A to C")


def _unknown_asset_return(world, user, n=5):
    ret = stage(world, [GOOD], user)
    base = ReturnRow.objects.filter(return_ref_id=ret).first()
    ReturnRow.objects.bulk_create([
        ReturnRow(return_ref_id=ret, sheet=base.sheet, row_number=2000 + i, asset=None,
                  cells={**base.cells, "asset_ref": f"A{9000 + i}"}, checksum_ok=True, kind=ReturnRow.Kind.RESULT)
        for i in range(n)])
    api._refresh(api.Return.objects.get(pk=ret))
    return ret


def test_unknown_asset_rows_are_look_alikes_and_skip_together(world):
    client, user = login("Coordinator")
    ret = _unknown_asset_return(world, user)
    unknown = excs(ret, "unknown_asset")
    assert len(unknown) == 5 and len({e.message for e in unknown}) == 5
    assert api.similar_count(unknown[0].pk) == 4
    assert api.similar_counts(ret)[unknown[0].pk] == 4
    page = client.get(f"/returns/{ret}/").content.decode()
    assert page.count("Also apply to 4 like this") >= 5
    r = client.post(f"/returns/exception/{unknown[0].pk}/resolve/", {"action": "skip_row", "apply_to_similar": "1"})
    assert r.status_code == 302
    assert all(e.resolution == "skip_row" for e in excs(ret, "unknown_asset"))


def test_duplicate_value_on_different_labels_are_not_look_alikes(world):
    _, user = login("Coordinator")
    ret = stage(world, [GOOD, GOOD], user)
    rows = list(ReturnRow.objects.filter(return_ref_id=ret).order_by("pk")[:2])
    made = [ReturnException.objects.create(
        return_ref_id=ret, row=r, kind="duplicate_value", message=f"{r.sheet} row {r.row_number}: {label} V{i} is also on row 9.",
        actions=["skip_row"], column_key=col) for i, (r, label, col) in enumerate(zip(rows, ("Barcode", "Serial"), ("barcode", "serial")))]
    counts = api.similar_counts(ret)
    assert counts[made[0].pk] == 0 and counts[made[1].pk] == 0
