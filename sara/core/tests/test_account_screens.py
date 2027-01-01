"""Stage 4b-2 section 3: Users and Audit log screens, and the menu keeping one /admin/ link."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone
from django.urls import reverse

from sara.core import registry
from sara.core.models import AuditEntry, Manufacturer

pytestmark = pytest.mark.django_db
User = get_user_model()


def login(client, role="Admin", name=None):
    user = User.objects.create_user(name or f"u-{role}", password="x")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)
    return user


def test_users_list_columns_and_search(client):
    login(client)
    other = User.objects.create_user("jsmith", first_name="Jo", last_name="Smith", email="jo@example.com")
    other.groups.add(Group.objects.get(name="Viewer"))
    User.objects.create_user("kbrown")
    body = client.get("/admin-area/users/").content.decode()
    assert "jsmith" in body and "Jo Smith" in body and "jo@example.com" in body and "Viewer" in body
    assert "Never" in body and "kbrown" in body
    found = client.get("/admin-area/users/", {"q": "smith"}).content.decode()
    assert "jsmith" in found and "kbrown" not in found


def test_add_user_in_panel_sets_role_and_unusable_password(client):
    login(client)
    r = client.post("/admin-area/users/", {"_action": "panel", "pk": "new", "username": "newbie", "first_name": "N",
                                           "last_name": "B", "email": "n@example.com", "role": "Coordinator",
                                           "is_active": "on"})
    assert r.status_code == 302
    user = User.objects.get(username="newbie")
    assert [g.name for g in user.groups.all()] == ["Coordinator"]
    assert not user.has_usable_password()


def test_edit_user_changes_role_only_among_role_groups(client):
    login(client)
    user = User.objects.create_user("ed", password="x")
    other = Group.objects.create(name="Something else")
    user.groups.add(Group.objects.get(name="Viewer"), other)
    from sara.core.account_views import UserForm
    form = UserForm({"username": "ed", "first_name": "", "last_name": "", "email": "", "role": "Admin",
                     "is_active": "on"}, instance=user)
    assert form.is_valid(), form.errors
    form.save()
    assert {g.name for g in user.groups.all()} == {"Admin", "Something else"}


def test_users_are_deactivated_not_deleted(client):
    login(client)
    user = User.objects.create_user("gone", password="x")
    client.post("/admin-area/users/", {"_action": "retire", "pk": user.pk})
    user.refresh_from_db()
    assert user.is_active is False
    assert client.post("/admin-area/users/", {"_action": "delete", "pk": user.pk}).status_code == 400
    assert User.objects.filter(pk=user.pk).exists()
    client.post("/admin-area/users/", {"_action": "restore", "pk": user.pk})
    user.refresh_from_db()
    assert user.is_active is True


def test_set_password_uses_validators_and_never_shows_it(client):
    login(client)
    user = User.objects.create_user("pw", password="x")
    page = f"/admin-area/users/{user.pk}/password/"
    assert client.get(page).status_code == 200
    bad = client.post(page, {"new_password1": "123", "new_password2": "123"})
    assert bad.status_code == 200
    user.refresh_from_db()
    assert not user.check_password("123")
    good = "Tr4vel-Lantern-Quietly-9"
    r = client.post(page, {"new_password1": good, "new_password2": good}, follow=True)
    user.refresh_from_db()
    assert user.check_password(good)
    assert good not in r.content.decode()
    assert not any(good in str(e.after) or good in str(e.before) for e in AuditEntry.objects.all())


def test_users_screens_are_admin_only(client):
    user = User.objects.create_user("target", password="x")
    for role in ("Coordinator", "Viewer"):
        login(client, role, name=f"r-{role}")
        assert client.get("/admin-area/users/").status_code == 403
        assert client.get(f"/admin-area/users/{user.pk}/password/").status_code == 403
        assert client.get("/admin-area/audit/").status_code == 403
        client.logout()


def test_audit_log_lists_newest_first_and_filters(client):
    admin = login(client)
    Manufacturer.objects.all().delete()
    AuditEntry.objects.all().delete()
    first = AuditEntry.objects.create(user=admin, action="create", model="core.Manufacturer", object_id="7",
                                      after={"name": "Acme"})
    second = AuditEntry.objects.create(user=None, action="update", model="core.Site", object_id="9",
                                       before={"name": "A"}, after={"name": "B"})
    body = client.get("/admin-area/audit/").content.decode()
    assert body.index("Site #9") < body.index("Manufacturer #7")
    assert "Manufacturer #7" not in client.get("/admin-area/audit/", {"model": "core.Site"}).content.decode()
    by_user = client.get("/admin-area/audit/", {"user": admin.pk}).content.decode()
    assert "Manufacturer #7" in by_user and "Site #9" not in by_user
    text = client.get("/admin-area/audit/", {"q": "9"}).content.decode()
    assert "Site #9" in text and "Manufacturer #7" not in text
    today = timezone.localtime(first.at).strftime("%Y-%m-%d")  # the filter reads local dates (fails 00:00-08:00 AWST otherwise)
    assert "Site #9" in client.get("/admin-area/audit/", {"from": today, "to": today}).content.decode()
    assert "Site #9" not in client.get("/admin-area/audit/", {"from": "2999-01-01"}).content.decode()
    assert second.pk and "Site #9" in client.get("/admin-area/audit/", {"from": "junk"}).content.decode()


def test_audit_entry_shows_changed_fields_and_log_is_read_only(client):
    login(client)
    e = AuditEntry.objects.create(action="update", model="core.Site", object_id="9",
                                  before={"name": "A", "same": 1}, after={"name": "B", "same": 1})
    page = client.get(f"/admin-area/audit/{e.pk}/").content.decode()
    assert "name" in page and ">A<" in page and ">B<" in page and "same" not in page
    for action in ("delete", "add", "panel", "cell"):  # the log offers no way to change an entry
        assert client.post("/admin-area/audit/", {"_action": action, "pk": e.pk}).status_code in (400, 403)
    assert AuditEntry.objects.filter(pk=e.pk).exists()


def test_menu_has_one_admin_link(client, settings):
    user = login(client)
    user.is_superuser = True
    user.save()
    pointing = [(e["label"], e["url"]) for s in registry.menu(user) for e in s["entries"] if e["admin"]]
    assert pointing == [("System administration", "/admin/")]
    assert "Users" in [e["label"] for s in registry.menu(user) if s["key"] == "admin" for e in s["entries"]]
    declared = [e["url"] for _, e in registry.declared_menus() if str(e["url"]).startswith("admin:")]
    assert declared == ["admin:index"]
    assert reverse("users") == "/admin-area/users/"


@pytest.mark.parametrize("role", ["Admin", "Coordinator", "Viewer"])
def test_every_menu_entry_except_system_administration_is_off_admin(client, role):
    """The stage 4b accept: no entry of any role's menu resolves to /admin/ but System administration."""
    user = login(client, role, name=f"menu-{role}")
    entries = [e for s in registry.menu(user) for e in s["entries"]]
    assert entries
    assert [e["label"] for e in entries if e["admin"]] in ([], ["System administration"])
    for e in entries:
        if not e["admin"]:
            assert not e["url"].startswith("/admin/")
    for s in registry.menu(user):  # and each linked page opens for that role
        for e in s["entries"]:
            if not e["admin"] and "?" not in e["url"]:
                assert client.get(e["url"]).status_code in (200, 302), (role, e)
