"""Stage 4b-2 fix 2: the asset record's History comes from returns through the registry, never a model import."""
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core import registry
from sara.core.models import Round
from sara.core.tests.helpers import contract_for, make_asset
from sara.modules.returns import api
from sara.modules.returns.models import Return, RoundResult
from sara.modules.rounds import api as rounds_api

pytestmark = pytest.mark.django_db


def two_results():
    asset = make_asset()
    contract = contract_for(asset.site)
    for label, result, day, notes in (("R-old", "Pass", date(2026, 1, 5), "fine"),
                                      ("R-new", "Fail - defect raised", date(2026, 7, 9), "lens cracked")):
        rnd = Round.objects.create(site=asset.site, contract=contract, period_label=label)
        ret = Return.objects.create(copy_id=rounds_api.create_copy(rnd.pk, 1), file="returns/x.xlsx")
        RoundResult.objects.create(round=rnd, asset=asset, source_return=ret, result=result, date_serviced=day,
                                   tech_initials="AB", tech_notes=notes)
    return asset


def test_asset_history_api_newest_first():
    asset = two_results()
    rows = api.asset_history(asset.pk)
    assert [r["result"] for r in rows] == ["Fail - defect raised", "Pass"]
    assert rows[0]["date"] == date(2026, 7, 9) and rows[0]["technician"] == "AB" and rows[0]["notes"] == "lens cracked"
    assert "R-new" in rows[0]["round"]


def test_registry_collects_the_providers():
    asset = two_results()
    assert [r["result"] for r in registry.asset_history(asset.pk)] == ["Fail - defect raised", "Pass"]
    assert registry.asset_history(make_asset().pk) == []


def test_record_history_panel_shows_round_date_result_technician_notes(client):
    user = get_user_model().objects.create_user("hist", password="***")
    user.groups.add(Group.objects.get(name="Admin"))
    client.force_login(user)
    asset = two_results()
    html = client.get(f"/contracts/assets/{asset.pk}/").content.decode()
    panel = html.split('data-panel="history"')[1].split("</section>")[0]
    for text in ("R-new", "R-old", "Fail - defect raised", "AB", "lens cracked"):
        assert text in panel
    assert panel.index("R-new") < panel.index("R-old")
