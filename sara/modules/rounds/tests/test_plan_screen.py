"""Stage 4a5-1b section 1: the Plan a round screen, the Plan button and the admin add refusal."""
import re

import pytest
from django.contrib.admin.sites import site as admin_site
from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory

from sara.core.models import Contract, Round
from sara.core.tests.helpers import contract_for, make_contract, make_site
from sara.modules.rounds.tests.test_round_screens import coord, login, viewer  # noqa: F401  (fixtures)
from sara.modules.rounds.tests.test_rounds import _media, world  # noqa: F401  (fixtures)
from sara.modules.work_order_rules import api as rules

pytestmark = pytest.mark.django_db


def active(world):
    contract = contract_for(world["site"])
    Contract.objects.filter(pk=contract.pk).update(status="active")
    return contract


def post(client, world, **over):
    data = {"site": world["site"].pk, "contract": contract_for(world["site"]).pk, "period_label": "2027 H2",
            "frequencies": ["6M"], "planned_start": "2027-03-01", "planned_end": "2027-03-31"}
    data.update(over)
    data = {k: v for k, v in data.items() if v is not None}
    return client.post("/rounds/new/", data)


def test_screen_title_fields_and_labels(world, coord):
    contract = active(world)
    other = make_contract("ZZ")  # draft contract: not offered
    page = coord.get("/rounds/new/")
    body = page.content.decode()
    assert page.status_code == 200
    assert "<title>Plan a round - SARA</title>" in body and "<h1>Plan a round" in body
    site = world["site"]
    assert f"{site.client.code} {site.code} {site.name}</option>" in body
    assert f"{contract.client.code} {contract.name}</option>" in body
    contract_block = re.search(r'<select name="contract">(.*?)</select>', body, re.S).group(1)
    assert f'<option value="{other.pk}"' not in contract_block  # that select only: a pk can recur in other inputs
    assert f'<option value="{contract.pk}"' in contract_block
    for name in ("site", "contract", "period_label", "frequencies", "planned_start", "planned_end"):
        assert f'name="{name}"' in body
    assert 'type="checkbox" name="frequencies" value="6M"' in body and 'value="12M"' in body


def test_success_redirects_with_the_count_message(world, coord):
    active(world)
    r = post(coord, world)
    assert r.status_code == 302
    rnd = Round.objects.get(period_label="2027 H2")
    assert r["Location"] == f"/rounds/{rnd.pk}/"
    n = len(rules.round_numbers(rnd.pk))
    assert n == 2  # two subsystems with a 6M rule
    page = coord.get(r["Location"])
    assert f"Round planned: {n} work order numbers set." in page.content.decode()
    assert list(rnd.frequencies.values_list("code", flat=True)) == ["6M"]


@pytest.mark.parametrize("over, message", [
    ({"site": ""}, "Choose the site."),
    ({"site": "99999"}, "Choose the site."),
    ({"contract": ""}, "Choose the contract."),
    ({"period_label": "  "}, "Give the round a period label."),
    ({"frequencies": []}, "Tick at least one frequency."),
    ({"frequencies": ["NOPE"]}, "Tick at least one frequency."),
    ({"planned_start": "2027-04-01", "planned_end": "2027-03-01"}, "Planned end is before the planned start."),
    ({"planned_start": "01/04/2027"}, "Planned start must be a date (YYYY-MM-DD)."),
    ({"period_label": "x" * 61}, "The period label is at most 60 characters."),
])
def test_refusals_show_on_the_form_and_save_nothing(world, coord, over, message):
    active(world)
    before = Round.objects.count()
    r = post(coord, world, **over)
    assert r.status_code == 200 and message in r.content.decode()
    assert Round.objects.count() == before


def test_draft_contract_is_refused_as_not_chosen(world, coord):
    contract = contract_for(world["site"])  # draft by default
    r = post(coord, world, contract=contract.pk)
    assert "Choose the contract." in r.content.decode()


def test_other_clients_contract_shows_the_api_message(world, coord):
    active(world)
    foreign = make_contract("FOR")
    Contract.objects.filter(pk=foreign.pk).update(status="active")
    before = Round.objects.count()
    r = post(coord, world, contract=foreign.pk)
    assert "The contract belongs to a different client than the site." in r.content.decode()
    assert Round.objects.count() == before


def test_posted_values_are_kept_on_a_refused_form(world, coord):
    active(world)
    r = post(coord, world, frequencies=["6M", "12M"], period_label="Keep me", planned_start="2027-04-01",
             planned_end="2027-03-01")
    body = r.content.decode()
    assert 'value="Keep me"' in body and 'value="2027-04-01"' in body and 'value="2027-03-01"' in body
    assert f'<option value="{world["site"].pk}" selected>' in body
    assert 'value="6M" checked' in body and 'value="12M" checked' in body


def test_plan_button_and_permission(world, coord, viewer):  # noqa: F811
    assert 'class="btn btn-primary" href="/rounds/new/">Plan a round' in coord.get("/rounds/").content.decode()
    assert "Plan a round" not in viewer.get("/rounds/").content.decode()
    assert viewer.get("/rounds/new/").status_code == 403
    assert viewer.post("/rounds/new/", {}).status_code == 403
    anon = Client().get("/rounds/new/")
    assert anon.status_code == 302 and "/accounts/login/" in anon["Location"]
    admin = login("Admin")[0]
    assert admin.get("/rounds/new/").status_code == 200


def test_admin_cannot_add_a_round_but_can_list_and_edit(world):
    model_admin = admin_site._registry[Round]
    user = get_user_model().objects.create_superuser("root", password="***")
    request = RequestFactory().get("/")
    request.user = user
    assert model_admin.has_add_permission(request) is False
    assert model_admin.has_change_permission(request) is True
    client = Client()
    client.force_login(user)
    assert client.get("/admin/core/round/").status_code == 200
    assert client.get("/admin/core/round/add/").status_code == 403
    assert client.get(f"/admin/core/round/{world['rid']}/change/").status_code == 200


def test_site_of_another_client_is_offered_and_checked(world, coord):
    """Every site is in the select; the api refuses a mismatched client (no narrowing by script)."""
    active(world)
    other = make_site(make_contract("OTH"))
    assert f"{other.client.code} {other.code} {other.name}</option>" in coord.get("/rounds/new/").content.decode()


def test_help_icon_points_at_the_plan_a_round_section(world, coord):
    from sara.core.models import UserProfile

    UserProfile.objects.update_or_create(
        user=get_user_model().objects.get(username="coordinator"), defaults={"help_mode": True})
    assert b'data-help-key="round-generator.plan-a-round"' in coord.get("/rounds/new/").content
