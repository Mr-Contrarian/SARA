from sara.core.tests.helpers import contract_for  # noqa: E402
"""One site with the whole evidence chain under it, for integrity tests (spec 5, integrity rules)."""
from datetime import date

from django.core.files.base import ContentFile

from sara.core.models import Defect, Round, SeverityLevel, SeverityScale
from sara.core.tests.helpers import freq, make_asset, make_contract, make_site
from sara.modules.quotes.models import Quote, QuoteLine
from sara.modules.returns.models import Return, RoundResult
from sara.modules.rounds.models import CopyAsset, WorkbookCopy
from sara.modules.work_order_rules.models import WorkOrderRule


def build_evidence():
    contract = make_contract()
    scale = SeverityScale.objects.create(name="Ev scale", contract=contract)
    level = SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    site = make_site(contract)
    asset = make_asset(site)
    rnd = Round.objects.create(site=site, contract=contract_for(site), period_label="EV-1", planned_start=date(2027, 1, 1))
    copy = WorkbookCopy.objects.create(round=rnd, copy_number=1)
    copy_asset = CopyAsset.objects.create(copy=copy, asset=asset)
    ret = Return.objects.create(copy=copy)
    ret.file.save("r.xlsx", ContentFile(b"x"))
    rule = WorkOrderRule.objects.create(
        contract=contract, site=site, class_group=asset.asset_class.group, frequency=freq("6M"),
        valid_from=date(2026, 1, 1))
    result = RoundResult.objects.create(
        round=rnd, asset=asset, source_return=ret, result=RoundResult.Result.PASS)
    result.frequencies.add(freq("6M"))
    defect = Defect.objects.create(asset=asset, location=asset.location, round=rnd, description="d", severity=level)
    quote = Quote.objects.create(contract=contract, number="Q1")
    line = QuoteLine.objects.create(quote=quote, kind="remedial", defect=defect, unit_price=1)
    return {
        "client": contract.client, "contract": contract, "site": site, "location": asset.location, "asset": asset,
        "round": rnd, "copy": copy, "copy_asset": copy_asset, "return": ret, "rule": rule, "result": result,
        "defect": defect, "quote": quote, "line": line,
    }
