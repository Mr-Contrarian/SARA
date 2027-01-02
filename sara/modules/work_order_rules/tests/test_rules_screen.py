"""Stage 4b-2 section 1.7: work order rules on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import ClassGroup, Frequency
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.work_order_rules.models import WorkOrderRule

pytestmark = pytest.mark.django_db


def login(client, role="Coordinator"):
    user = get_user_model().objects.create_user(f"u-{role}", password="x")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


def make_rule(contract, site, wo):
    return WorkOrderRule.objects.create(
        contract=contract, site=site, class_group=ClassGroup.objects.get(name="CCTV"),
        frequency=Frequency.objects.get(code="6M"), valid_from="2026-01-01", client_wo=wo)


def test_rules_list_filters_by_client_contract_and_site(client):
    login(client)
    a, b = make_contract("R1"), make_contract("R2")
    sa, sb = make_site(a), make_site(b)
    make_rule(a, sa, "WO-ALPHA")
    make_rule(b, sb, "WO-BRAVO")
    html = client.get(f"/work-order-rules/?site={sa.pk}").content.decode()
    assert "WO-ALPHA" in html and "WO-BRAVO" not in html
    html = client.get(f"/work-order-rules/?client={b.client_id}").content.decode()
    assert "WO-BRAVO" in html and "WO-ALPHA" not in html
    html = client.get(f"/work-order-rules/?contract={a.pk}").content.decode()
    assert "WO-ALPHA" in html and "WO-BRAVO" not in html
    html = client.get("/work-order-rules/").content.decode()
    assert "WO-ALPHA" in html and "WO-BRAVO" in html


def test_rules_need_permission(client):
    assert client.get("/work-order-rules/").status_code in (302, 403)
    client.force_login(get_user_model().objects.create_user("nobody", password="x"))
    assert client.get("/work-order-rules/").status_code == 403
