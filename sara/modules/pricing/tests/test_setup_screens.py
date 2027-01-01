"""Stage 4b-1 section 2.7: labour classes, labour roles and work types on the shell."""
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.modules.pricing.models import LabourClass, LabourRole, WorkType

pytestmark = pytest.mark.django_db


def login(client, role="Coordinator"):
    user = get_user_model().objects.create_user(f"u-{role}", password="***")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


def post(client, url, **data):
    return client.post(url, data)


def test_labour_classes_add_edit_duplicate_delete(client):
    login(client)
    url = "/pricing/labour-classes/"
    assert post(client, url, _action="add", name="LC Tech").status_code == 302
    c = LabourClass.objects.get(name="LC Tech")
    assert post(client, url, _action="cell", pk=c.pk, field="name", name="LC Senior").status_code == 302
    c.refresh_from_db()
    assert c.name == "LC Senior"
    r = post(client, url, _action="add", name="LC Senior")
    assert r.status_code == 200 and "already exists" in r.content.decode()
    post(client, url, _action="delete", pk=c.pk)
    assert not LabourClass.objects.filter(pk=c.pk).exists()


def test_labour_roles_add_edit_and_refused(client):
    login(client)
    url = "/pricing/labour-roles/"
    cls = LabourClass.objects.create(name="LR Class")
    r = post(client, url, _action="add", labour_class=cls.pk, name="Fitter", default_rate="85.50", min_charge_hours="2")
    assert r.status_code == 302
    role = LabourRole.objects.get(name="Fitter")
    assert role.default_rate == Decimal("85.50")
    assert post(client, url, _action="cell", pk=role.pk, field="default_rate", default_rate="90").status_code == 302
    role.refresh_from_db()
    assert role.default_rate == Decimal("90")
    r = post(client, url, _action="add", labour_class=cls.pk, name="Fitter", default_rate="1", min_charge_hours="0")
    assert r.status_code == 200 and "already exists" in r.content.decode()
    r = post(client, url, _action="cell", pk=role.pk, field="default_rate", default_rate="abc")
    assert r.status_code == 200
    role.refresh_from_db()
    assert role.default_rate == Decimal("90")


def test_work_types_add_edit(client):
    login(client)
    url = "/pricing/work-types/"
    assert post(client, url, _action="add", name="WT After hours", multiplier="1.5").status_code == 302
    w = WorkType.objects.get(name="WT After hours")
    assert post(client, url, _action="cell", pk=w.pk, field="multiplier", multiplier="2").status_code == 302
    w.refresh_from_db()
    assert w.multiplier == Decimal("2")


def test_viewer_is_read_only(client):
    login(client, "Viewer")
    for url in ("/pricing/labour-classes/", "/pricing/labour-roles/", "/pricing/work-types/"):
        assert client.get(url).status_code == 200
    assert post(client, "/pricing/work-types/", _action="add", name="X", multiplier="1").status_code == 403
