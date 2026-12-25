import pytest
from django.contrib.auth import get_user_model
from django.test import Client as HttpClient

from sara.core.models import AuditEntry, Client, HelpTopic, Technician, UserProfile

pytestmark = pytest.mark.django_db


def entries(model=None):
    qs = AuditEntry.objects.all()
    return qs.filter(model=model) if model else qs


def test_create_update_delete_each_write_one_entry():
    tech = Technician.objects.create(initials="ZZ", name="Zed")
    created = entries("core.Technician").get()
    assert created.action == "create" and created.before is None
    assert created.after["initials"] == "ZZ" and created.object_id == str(tech.pk)

    tech.name = "Zed Two"
    tech.save()
    assert entries("core.Technician").count() == 2
    updated = entries("core.Technician").first()
    assert updated.action == "update"
    assert updated.before["name"] == "Zed" and updated.after["name"] == "Zed Two"

    pk = tech.pk
    tech.delete()
    deleted = entries("core.Technician").first()
    assert deleted.action == "delete" and deleted.after is None
    assert deleted.before["name"] == "Zed Two" and deleted.object_id == str(pk)
    assert entries("core.Technician").count() == 3


def test_audit_entry_and_help_topic_not_audited():
    HelpTopic.objects.create(key="a.b", page="a", anchor="b", title="t")
    before = AuditEntry.objects.count()
    HelpTopic.objects.get(key="a.b").delete()
    assert AuditEntry.objects.count() == before
    assert not entries("core.AuditEntry").exists()
    assert not entries("core.HelpTopic").exists()


def test_no_user_when_no_request():
    Client.objects.create(name="n", code="c1")
    assert entries("core.Client").get().user is None


def test_user_recorded_from_request(client):
    User = get_user_model()
    user = User.objects.create_superuser("boss", "b@example.test", "pw-for-tests-1")
    client.force_login(user)
    response = client.post("/admin/core/client/add/", {"name": "Via admin", "code": "VA", "notes": ""})
    assert response.status_code == 302
    entry = entries("core.Client").get()
    assert entry.user_id == user.pk and entry.action == "create"


def test_user_creation_is_not_audited_but_gets_a_profile():
    user = get_user_model().objects.create_user("u1", password="pw-for-tests-1")
    assert UserProfile.objects.filter(user=user, help_mode=False).exists()
    assert not entries("auth.User").exists()


def test_audit_log_read_only_in_admin(client):
    user = get_user_model().objects.create_superuser("boss", "b@example.test", "pw-for-tests-1")
    client.force_login(user)
    Client.objects.create(name="n", code="c1")
    assert client.get("/admin/core/auditentry/").status_code == 200
    assert client.get("/admin/core/auditentry/add/").status_code == 403


def test_snapshot_is_json_safe_for_dates_and_decimals():
    from sara.core.tests.helpers import make_contract

    make_contract()
    after = entries("core.Contract").get().after
    assert after["start_date"] == "2026-01-01" and float(after["parts_markup_pct"]) == 0


def test_audit_entry_has_created_and_updated_timestamps():
    Client.objects.create(name="Ts test", code="TSX")
    entry = AuditEntry.objects.get(model="core.Client", action="create")
    assert entry.created_at is not None and entry.updated_at is not None
    assert entry.created_at <= entry.updated_at
    assert abs((entry.created_at - entry.at).total_seconds()) < 5
