from sara.core.tests.helpers import contract_for  # noqa: E402
"""Stage 3b-1 section 2: integrity rules 1 to 5 (spec 5). Several modules, so these live in tests/."""
import pytest
from django.contrib.auth import get_user_model
from django.db.models import ProtectedError
from django.urls import reverse

from tests.evidence import build_evidence

pytestmark = pytest.mark.django_db


# (what is deleted, what depends on it): every PROTECT of brief 2.1
PROTECTED = [
    ("client", "Contract.client"), ("contract", "Site.contract"), ("site", "Location.site"),
    ("asset", "Asset.site via site"), ("round", "Round.site via site"), ("asset", "Defect.asset"),
    ("location", "Defect.location"), ("round", "Defect.round"), ("round", "WorkbookCopy.round"),
    ("asset", "CopyAsset.asset"), ("copy", "Return.copy"), ("round", "RoundResult.round"),
    ("asset", "RoundResult.asset"), ("return", "RoundResult.source_return"), ("contract", "WorkOrderRule.contract"),
    ("site", "WorkOrderRule.site"), ("contract", "Quote.contract"), ("defect", "QuoteLine.defect"),
]


@pytest.mark.parametrize("parent,why", PROTECTED, ids=[f"{p}-{w}" for p, w in PROTECTED])
def test_deleting_a_parent_of_evidence_is_refused(parent, why):
    world = build_evidence()
    with pytest.raises(ProtectedError):
        world[parent].delete()
    world[parent].refresh_from_db()  # still there


def test_nothing_depending_on_a_record_means_it_can_be_deleted():
    world = build_evidence()
    world["line"].delete()
    world["defect"].delete()
    world["result"].delete()
    world["return"].delete()
    world["copy_asset"].delete()
    world["copy"].delete()
    world["round"].delete()
    world["quote"].delete()
    world["rule"].delete()
    world["asset"].delete()
    world["location"].delete()
    world["site"].delete()
    world["contract"].delete()
    world["client"].delete()


@pytest.fixture
def admin_client(client):
    user = get_user_model().objects.create_superuser("adm", "a@example.invalid", "pw")
    client.force_login(user)
    return client


def test_admin_refused_delete_shows_the_message_and_keeps_the_record(admin_client):
    world = build_evidence()
    url = reverse("admin:core_site_delete", args=[world["site"].pk])
    resp = admin_client.post(url, {"post": "yes"}, follow=True)
    assert "This record has service evidence or dependent records. Make it inactive instead." in resp.content.decode()
    world["site"].refresh_from_db()


def test_admin_make_inactive_for_clients_and_contracts_and_no_bulk_delete(admin_client):
    world = build_evidence()
    for model, obj in (("client", world["client"]), ("contract", world["contract"])):
        resp = admin_client.get(reverse(f"admin:core_{model}_changelist"))
        actions = [c[0] for c in resp.context["action_form"].fields["action"].choices]
        assert "make_inactive" in actions and "delete_selected" not in actions
        admin_client.post(reverse(f"admin:core_{model}_changelist"), {
            "action": "make_inactive", "_selected_action": [obj.pk]})
    world["client"].refresh_from_db()
    world["contract"].refresh_from_db()
    assert world["client"].active is False and world["contract"].status == "closed"


def test_admin_deletes_a_record_with_nothing_depending_on_it(admin_client):
    from sara.core.tests.helpers import make_site

    site = make_site()
    resp = admin_client.post(reverse("admin:core_site_delete", args=[site.pk]), {"post": "yes"}, follow=True)
    assert resp.status_code == 200
    from sara.core.models import Site
    assert not Site.objects.filter(pk=site.pk).exists()


# ---- 2.2 no disagreeing copies --------------------------------------------------------------

from django.core.exceptions import ValidationError  # noqa: E402
from django.db import IntegrityError, connection, transaction  # noqa: E402

from sara.core.models import Asset, Location, Site  # noqa: E402
from sara.core.tests.helpers import make_asset, make_site  # noqa: E402

ASSET_MSG = "The asset's site must be its location's site."
RULE_MSG = "The rule's contract must be its site's contract."


def test_asset_site_must_be_its_locations_site_through_the_orm():
    world = build_evidence()
    other = make_site(world["contract"])
    with pytest.raises(IntegrityError, match="must be its location's site"):
        with transaction.atomic():
            make_asset(other, location=world["location"])
    with pytest.raises(IntegrityError, match=ASSET_MSG.replace("'", "'")):
        with transaction.atomic():
            Asset.objects.filter(pk=world["asset"].pk).update(site=other)
    with pytest.raises(IntegrityError, match="must be its location's site"):
        with transaction.atomic():
            Asset.objects.filter(pk=world["asset"].pk).update(location=Location.objects.create(site=other, level1="X"))


def test_asset_site_check_through_raw_sql():
    world = build_evidence()
    other = make_site(world["contract"])
    with pytest.raises(IntegrityError, match="must be its location's site"):
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("UPDATE core_asset SET site_id = %s WHERE id = %s", [other.pk, world["asset"].pk])


def test_location_cannot_change_site_while_assets_are_on_it():
    world = build_evidence()
    other = make_site(world["contract"])
    with pytest.raises(IntegrityError, match="cannot move to another site"):
        with transaction.atomic():
            Location.objects.filter(pk=world["location"].pk).update(site=other)
    empty = Location.objects.create(site=world["site"], level1="Empty")
    Location.objects.filter(pk=empty.pk).update(site=other)  # nothing on it: allowed


def test_rule_contract_must_be_its_sites_contract_through_the_orm_and_raw_sql():
    from sara.modules.work_order_rules.models import WorkOrderRule

    world = build_evidence()
    other_contract = contract_for(make_site())
    with pytest.raises(IntegrityError, match="must be its site's contract"):
        with transaction.atomic():
            WorkOrderRule.objects.filter(pk=world["rule"].pk).update(contract=other_contract)
    with pytest.raises(IntegrityError, match="must be its site's contract"):
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("UPDATE work_order_rules_workorderrule SET contract_id = %s WHERE id = %s",
                        [other_contract.pk, world["rule"].pk])
    with pytest.raises(IntegrityError, match="must be its site's contract"):
        with transaction.atomic():
            WorkOrderRule.objects.create(
                contract=other_contract, site=world["site"], class_group=world["rule"].class_group,
                frequency=world["rule"].frequency, valid_from=world["rule"].valid_from)


def test_site_cannot_change_contract_while_rules_exist():
    world = build_evidence()
    other_contract = contract_for(make_site())
    with pytest.raises(IntegrityError, match="cannot move to another contract"):
        with transaction.atomic():
            Site.objects.filter(pk=world["site"].pk).update(contract=other_contract)


def test_trigger_messages_are_exact():
    world = build_evidence()
    other = make_site(world["contract"])
    with pytest.raises(IntegrityError) as exc:
        with transaction.atomic():
            Asset.objects.filter(pk=world["asset"].pk).update(site=other)
    assert ASSET_MSG in str(exc.value)
    from sara.modules.work_order_rules.models import WorkOrderRule

    with pytest.raises(IntegrityError) as exc:
        with transaction.atomic():
            WorkOrderRule.objects.filter(pk=world["rule"].pk).update(contract=contract_for(make_site()))
    assert RULE_MSG in str(exc.value)


# ---- 2.4 defect and quote consistency -------------------------------------------------------

DEFECT_MSG = "A defect's asset, location and round must be on one site."
QUOTE_MSG = "A quoted defect must belong to the quote's contract."


def _other_site_world(world):
    from datetime import date

    from sara.core.models import Round

    other = make_site(world["contract"])
    other_loc = Location.objects.create(site=other, level1="Z")
    other_round = Round.objects.create(site=other, contract=contract_for(other), period_label="EV-2", planned_start=date(2027, 2, 1))
    return other, other_loc, other_round


def test_defect_triggers_refuse_mixed_sites_through_the_orm():
    from sara.core.models import Defect

    world = build_evidence()
    _, other_loc, other_round = _other_site_world(world)
    d = world["defect"]
    for change in ({"location": other_loc}, {"round": other_round}):
        with pytest.raises(IntegrityError) as exc:
            with transaction.atomic():
                Defect.objects.filter(pk=d.pk).update(**{f"{k}_id": v.pk for k, v in change.items()})
        assert DEFECT_MSG in str(exc.value)
    with pytest.raises(IntegrityError, match="one site"):
        with transaction.atomic():
            Defect.objects.create(location=other_loc, round=world["round"], description="x", severity=d.severity)
    # location only, round on the same site: fine
    Defect.objects.create(location=other_loc, description="x", severity=d.severity)


def test_defect_trigger_through_raw_sql_and_clean():
    from sara.core.models import Defect

    world = build_evidence()
    _, other_loc, other_round = _other_site_world(world)
    with pytest.raises(IntegrityError, match="one site"):
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("UPDATE core_defect SET round_id = %s WHERE id = %s", [other_round.pk, world["defect"].pk])
    for kw in ({"location": other_loc}, {"round": other_round}):
        bad = Defect(asset=world["asset"], location=world["location"], round=world["round"], description="x",
                     severity=world["defect"].severity)
        for k, v in kw.items():
            setattr(bad, k, v)
        with pytest.raises(ValidationError, match="one site"):
            bad.clean()
    world["defect"].clean()


def test_quote_line_defect_must_belong_to_the_quotes_contract():
    from sara.core.tests.helpers import make_site as ms
    from sara.modules.quotes.models import Quote, QuoteLine

    world = build_evidence()
    foreign_quote = Quote.objects.create(contract=ms().contract, number="Q2")
    with pytest.raises(IntegrityError) as exc:
        with transaction.atomic():
            QuoteLine.objects.create(quote=foreign_quote, kind="remedial", defect=world["defect"], unit_price=1)
    assert QUOTE_MSG in str(exc.value)
    with pytest.raises(IntegrityError, match="must belong to the quote's contract"):
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("UPDATE quotes_quoteline SET quote_id = %s WHERE id = %s", [foreign_quote.pk, world["line"].pk])
    QuoteLine.objects.create(quote=foreign_quote, kind="labour", unit_price=1)  # no defect: fine
    QuoteLine.objects.create(quote=world["quote"], kind="remedial", defect=world["defect"], unit_price=1)
