from sara.core.tests.helpers import contract_for  # noqa: E402
import pytest
from django.db import IntegrityError, transaction

from sara.core.models import Round
from sara.core.tests.helpers import freq, make_asset
from sara.modules.returns import api
from sara.modules.returns.models import Return, RoundResult
from sara.modules.rounds import api as rounds_api

pytestmark = pytest.mark.django_db


def test_result_values_match_spec_order():
    assert api.result_values() == [
        "Pass", "Fail - defect raised", "Not tested - no access", "Not tested - other", "Removed", "New asset"]


def test_one_result_per_asset_per_round():
    asset = make_asset()
    rnd = Round.objects.create(site=asset.site, contract=contract_for(asset.site), period_label="R")
    ret = Return.objects.create(copy_id=rounds_api.create_copy(rnd.pk, 1), file="returns/x.xlsx")
    RoundResult.objects.create(round=rnd, asset=asset, source_return=ret, result="Pass")
    with pytest.raises(IntegrityError), transaction.atomic():
        RoundResult.objects.create(round=rnd, asset=asset, source_return=ret, result="Removed")
    assert str(ret).startswith("Return ")
    from sara.core.models import AuditEntry

    assert AuditEntry.objects.get(model="returns.Return", action="create").after["file"] == "returns/x.xlsx"
