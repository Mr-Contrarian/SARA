"""Stage 4a12 D: approving a big return (about 1,400 Pass rows, two frequencies, two work orders per row) stays fast and
runs a flat number of queries (fictional data)."""
import time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from sara.core.models import Asset, AuditEntry
from sara.modules.returns import api
from sara.modules.returns.models import Return, ReturnRow, RoundResult, ResultWorkOrder
from sara.modules.rounds.models import CopyAsset
from tests.timing import limit

from sara.modules.returns.tests.test_field import stage
from sara.modules.returns.tests.test_screens import GOOD, login, world  # noqa: F401

pytestmark = pytest.mark.django_db


def big_return(world, user, n):
    """A staged return of n Pass rows: one real row cloned onto n - 1 new assets of the same class and room."""
    ret = stage(world, [dict(GOOD)], user)
    base = ReturnRow.objects.filter(return_ref_id=ret).first()
    src = base.asset
    assets = [Asset.objects.create(site=src.site, location=src.location, asset_class=src.asset_class,
                                   values=dict(src.values or {})) for _ in range(n - 1)]
    CopyAsset.objects.bulk_create([CopyAsset(copy_id=world["cid"], asset=a) for a in assets])
    ReturnRow.objects.bulk_create([
        ReturnRow(return_ref_id=ret, sheet=base.sheet, row_number=1000 + i, asset=a, cells=dict(base.cells),
                  checksum_ok=base.checksum_ok, kind=base.kind) for i, a in enumerate(assets)])
    return ret


def approve_counted(world, user, n):
    ret = big_return(world, user, n)
    api._refresh(Return.objects.get(pk=ret))
    start = time.monotonic()
    with CaptureQueriesContext(connection) as q:
        counts = api.approve(ret, user)
    return time.monotonic() - start, len(q), counts, ret


def test_approve_1400_rows_is_fast(world):
    _, user = login("Coordinator")
    took, queries, counts, ret = approve_counted(world, user, 1400)
    assert counts["results"] == 1400 and counts["work_orders"] == 2800
    assert took < limit(5), f"{took:.1f}s for 1,400 rows"


@pytest.mark.parametrize("n", [20, 60])
def test_approve_query_count_is_flat(world, n):
    """N and 3N rows both stay under one fixed ceiling (the 4a10 rule for a write path). Each size needs its own
    copy, so the two runs are separate tests; before the bulk writes 20 rows ran 469 queries and 60 ran 1,229."""
    _, user = login("Coordinator")
    _, queries, _, _ = approve_counted(world, user, n)
    assert queries <= 150, queries


def test_approve_writes_what_it_did_before(world):
    """Bulk writing keeps every record: results, links, frequencies, technicians, billing lines and audit entries."""
    from sara.modules.billing.models import BillingLine

    _, user = login("Coordinator")
    _, _, counts, ret = approve_counted(world, user, 30)
    results = RoundResult.objects.filter(source_return_id=ret)
    assert results.count() == counts["results"] == 30
    assert ResultWorkOrder.objects.filter(result__source_return_id=ret).count() == counts["work_orders"] == 60
    one = results.first()
    assert one.technicians.count() == 1 and one.frequencies.count() == 2
    assert BillingLine.objects.filter(result__source_return_id=ret).count() == 60
    for model, n in (("returns.RoundResult", 30), ("returns.ResultWorkOrder", 60), ("billing.BillingLine", 60)):
        entries = AuditEntry.objects.filter(model=model, action="create", user=user)
        assert entries.count() == n, model
    entry = AuditEntry.objects.get(model="returns.RoundResult", object_id=str(one.pk))
    assert entry.after["asset_id"] == one.asset_id and entry.after["result"] == "Pass"
