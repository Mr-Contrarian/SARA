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
