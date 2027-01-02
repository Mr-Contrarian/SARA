"""Stage 3a: roles, registry, needs-you, layout, static scan, screens (brief section 10, items 1-7)."""
import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.checks import run_checks
from django.test import override_settings

import sara
from sara.core import registry, roles, screens
from sara.core.models import GridPreference, UserProfile

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[2]


def make_user(name, role=None, superuser=False):
    user = get_user_model().objects.create_user(name, password="pw-for-tests-1", is_superuser=superuser)
    if role:
        user.groups.add(Group.objects.get(name=role))
    return user


@pytest.fixture
def viewer():
    return make_user("v", "Viewer")


@pytest.fixture
def coord():
    return make_user("c", "Coordinator")


@pytest.fixture
def admin_user():
    return make_user("a", "Admin")


def codenames(group):
    return {p.codename for p in Group.objects.get(name=group).permissions.all()}


# ---- 1. roles ---------------------------------------------------------------------------

def test_viewer_has_only_view_and_no_audit():
    v = codenames("Viewer")
    assert v and all(c.startswith("view_") for c in v)
    assert "view_asset" in v and "view_auditentry" not in v


def test_coordinator_is_viewer_plus_edit_except_admin_only():
    c = codenames("Coordinator")
    assert codenames("Viewer") <= c
    for ok in ("add_contract", "change_round", "delete_site", "change_workbookcopy"):
        assert ok in c, ok
    for banned in ("change_assetclass", "add_field", "delete_valuelist", "change_userprofile", "change_helptopic"):
        assert banned not in c, banned


def test_admin_has_all_but_edit_of_audit_and_help_topic():
    a = codenames("Admin")
    assert {"change_assetclass", "add_user", "change_user", "view_user", "view_group", "view_auditentry"} <= a
    for banned in ("add_auditentry", "change_auditentry", "delete_auditentry", "change_helptopic", "delete_helptopic"):
        assert banned not in a, banned
    assert "delete_user" not in a


def test_sync_roles_is_idempotent_and_removes_extras():
    before = {g: codenames(g) for g in roles.ROLE_GROUPS}
    roles.sync_roles()
    assert {g: codenames(g) for g in roles.ROLE_GROUPS} == before
    Group.objects.get(name="Viewer").permissions.add(Permission.objects.get(codename="delete_asset"))
    roles.sync_roles()
    assert codenames("Viewer") == before["Viewer"]


def test_superuser_passes_require_perm(client):
    client.force_login(make_user("s", superuser=True))
    assert client.get("/rounds/").status_code == 200


# ---- 2. registry ------------------------------------------------------------------------

def test_section_order_is_fixed(admin_user):
    keys = [s["key"] for s in registry.menu(make_user("s2", superuser=True))]
    order = [k for k, _ in registry.SECTIONS]
    assert keys == [k for k in order if k in keys]
    assert [k for k, _ in registry.SECTIONS] == ["setup", "contracts", "rounds", "returns", "quotes", "reports", "admin"]


def test_viewer_sees_no_admin_section(viewer):
    keys = [s["key"] for s in registry.menu(viewer)]
    assert "admin" not in keys and "rounds" in keys


def test_coordinator_sections_exclude_admin_and_reports(coord):
    keys = [s["key"] for s in registry.menu(coord)]
    assert "admin" not in keys
    assert keys == [k for k, _ in registry.SECTIONS if k in keys]


def test_superuser_entry_only_for_superusers(coord):
    def labels(user):
        return [e["label"] for s in registry.menu(user) for e in s["entries"]]

    assert "System administration" not in labels(coord)
    assert "System administration" in labels(make_user("root", superuser=True))


def test_catalogues_sit_under_setup_and_customer_data_under_contracts():
    by_section = {s["key"]: [e["label"] for e in s["entries"]]
                  for s in registry.menu(make_user("root2", superuser=True))}
    setup = by_section["setup"]
    assert setup.index("Technicians") == setup.index("Severity scales") + 1
    for label in ("Labour classes", "Labour roles", "Work types"):
        assert label in setup
    assert setup.index("Labour classes") < setup.index("Labour roles") < setup.index("Work types")
    contracts = by_section["contracts"]
    for label in ("Rate lines", "Contract labour rates"):
        assert label in contracts
    for label in ("Technicians", "Labour classes", "Labour roles", "Work types"):
        assert label not in contracts


def test_core_entries_come_before_module_entries():
    owners = [owner for owner, _ in registry.declared_menus()]
    assert owners[0] == "core"
    assert owners.index("core") < len(owners) - 1


@pytest.mark.parametrize("entry, text", [
    ({"section": "nope", "label": "X", "url": "/x/", "perm": "core.view_asset"}, "unknown section 'nope'"),
    ({"section": "rounds", "label": "X", "url": "no:such", "perm": "core.view_asset"}, "URL 'no:such' does not resolve"),
    ({"section": "rounds", "label": "X", "url": "/x/"}, "missing 'perm'"),
])
def test_entry_problems(entry, text):
    assert text in registry.entry_problems(entry)


def test_system_check_reports_bad_entry(monkeypatch):
    bad = {"section": "nope", "label": "Bad", "url": "/x/", "perm": "core.view_asset"}
    monkeypatch.setattr(registry, "declared_menus", lambda: [("Mod", bad)])
    errors = [e for e in run_checks() if e.id == "sara.E001"]
    assert [e.msg for e in errors] == ["Menu entry 'Bad' of Mod: unknown section 'nope'."]


def test_declared_entry_in_reports_appears_without_editing_core(monkeypatch, coord):
    extra = {"section": "reports", "label": "Test report", "url": "/x/", "perm": "core.view_asset"}
    base = registry.declared_menus()
    monkeypatch.setattr(registry, "declared_menus", lambda: base + [("Test module", extra)])
    section = next(s for s in registry.menu(coord) if s["key"] == "reports")
    labels = [e["label"] for e in section["entries"]]
    assert labels.index("Test report") < labels.index("Asset Register")  # declared entries first, then the report providers


# ---- 4. needs you -----------------------------------------------------------------------

def test_needs_you_order_and_failing_provider_skipped(monkeypatch, coord):
    def one(user):
        return [{"kind": "due", "label": "one", "url": "/1/"}]

    def boom(user):
        raise RuntimeError("x")

    def two(user):
        return [{"kind": "draft", "label": "two", "url": "/2/"}]

    import sara.core.shell as shell_mod

    monkeypatch.setattr(shell_mod, "CORE_NEEDS_YOU", [])
    monkeypatch.setattr(registry, "modules", lambda: [{"needs_you": [f"{__name__}.one", f"{__name__}.boom", f"{__name__}.two"]}])
    globals().update(one=one, boom=boom, two=two)
    assert [i["label"] for i in registry.needs_you(coord)] == ["one", "two"]


# ---- 5. layout --------------------------------------------------------------------------

def test_body_classes_follow_preferences(client, coord):
    client.force_login(coord)
    page = client.get("/").content.decode()
    assert 'class="ts-m"' in page
    UserProfile.objects.filter(user=coord).update(text_size="l", density="compact")
    page = client.get("/").content.decode()
    assert 'class="ts-l density-compact"' in page


def test_rail_footer_and_active_section(client, coord):
    client.force_login(coord)
    page = client.get("/rounds/").content.decode()
    assert f"SARA {sara.__version__}" in page
    assert 'data-section="rounds"' in page and 'data-section="admin"' not in page
    assert re.search(r'<a data-section="rounds"[^>]*class="active"', page)
    assert 'class="shell-flyout" data-section="rounds"' in page


def test_company_name_present_and_absent(client, coord, settings):
    client.force_login(coord)
    settings.SARA_COMPANY_NAME = "Fictional Pty Ltd"
    assert "Fictional Pty Ltd" in client.get("/").content.decode()
    settings.SARA_COMPANY_NAME = ""
    assert "shell-company" not in client.get("/").content.decode()


def test_prefs_form_saves_and_rejects_bad_values(client, coord):
    client.force_login(coord)
    r = client.post("/prefs/", {"text_size": "l", "density": "compact", "next": "/s/rounds/"})
    assert r.status_code == 302 and r["Location"] == "/s/rounds/"
    client.post("/prefs/", {"text_size": "huge", "density": "odd"})
    profile = UserProfile.objects.get(user=coord)
    assert (profile.text_size, profile.density) == ("l", "compact")


def test_section_page_and_unknown_section(client, coord):
    client.force_login(coord)
    assert client.get("/s/rounds/").status_code == 200
    assert client.get("/s/admin/").status_code == 404


def test_403_and_404_render_in_shell(client, viewer):
    client.force_login(viewer)
    r = client.get("/rounds/1/allocate/")
    assert r.status_code == 403 and b"<h1>No access</h1>" in r.content and b"shell-rail" in r.content
    r = client.get("/no/such/page/")
    assert r.status_code == 404 and b"<h1>Not found</h1>" in r.content


# ---- 6. static scan ---------------------------------------------------------------------

def _scan_files():
    for base in (ROOT, ROOT.parent / "docs" / "design"):
        pass
    for path in ROOT.rglob("*"):
        if path.is_file() and "/templates/" in str(path) and path.suffix == ".html":
            yield path
        if path.is_file() and "/static/" in str(path) and path.suffix in (".css", ".js"):
            yield path


def test_no_inline_styles_external_urls_or_imports():
    files = list(_scan_files())
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "<style" not in text, path
        assert not re.search(r"\sstyle\s*=", text), path
        assert "@import" not in text, path
        assert not re.search(r"""(src|href)\s*=\s*["']https?://""", text), path
        assert not re.search(r"url\(\s*['\"]?https?://", text), path


# ---- 7. screens -------------------------------------------------------------------------

COLS = [screens.Column("a", "A"), screens.Column("b", "B"), screens.Column("c", "C")]


@pytest.fixture
def lscreen():
    s = screens.ListScreen("t.list", "T", "getting-around.overview", COLS, ["a", "b"])
    screens.register(s)
    yield s
    screens.unregister("t.list")


def test_register_refusals(lscreen):
    with pytest.raises(ValueError, match="already registered"):
        screens.register(lscreen)
    with pytest.raises(ValueError, match="repeated column"):
        screens.register(screens.ListScreen("t.x", "T", "k", COLS + [COLS[0]], ["a"]))
    with pytest.raises(ValueError, match="not a column"):
        screens.register(screens.ListScreen("t.y", "T", "k", COLS, ["a", "z"]))
    with pytest.raises(ValueError, match="must start with"):
        screens.register(screens.ListScreen("t.z", "T", "k", COLS, ["b"]))
    with pytest.raises(ValueError, match="repeated panel"):
        screens.register(screens.RecordScreen("t.r", [screens.Panel("p", "P", "x"), screens.Panel("p", "P", "x")]))


def test_grid_preferences_save_clean_and_reset(client, coord, lscreen):
    client.force_login(coord)
    url = "/prefs/columns/t.list/"
    client.post(url, {"columns": "c,b,zzz,b"})
    assert GridPreference.objects.get(user=coord, screen_key="t.list").columns == ["a", "c", "b"]
    assert [c.key for c in screens.user_columns(coord, lscreen)] == ["a", "c", "b"]
    client.post(url, {"columns": ""})
    assert not GridPreference.objects.filter(user=coord).exists()
    assert [c.key for c in screens.user_columns(coord, lscreen)] == ["a", "b"]
    client.post(url, {"show": ["b", "c"], "pos-b": "2", "pos-c": "1"})
    assert GridPreference.objects.get(user=coord).columns == ["a", "c", "b"]


def test_grid_columns_unknown_screen_404(client, coord):
    client.force_login(coord)
    assert client.post("/prefs/columns/no.such/", {"columns": "a"}).status_code == 404


def test_record_panels_render_in_order_with_required(client, coord, tmp_path):
    from django.test import RequestFactory

    rec = screens.RecordScreen("t.rec", [
        screens.Panel("one", "One", "rounds/panels/history.html", required=True),
        screens.Panel("two", "Two", "rounds/panels/history.html"),
    ])
    request = RequestFactory().get("/")
    request.user = coord
    request.session = {}
    from django.contrib.messages.storage.fallback import FallbackStorage

    request._messages = FallbackStorage(request)
    html = screens.render_record(request, rec, {"history": []}, "Title").content.decode()
    assert html.index('data-panel="one"') < html.index('data-panel="two"')
    assert 'data-panel="one" data-required="1"' in html and 'data-panel="two" data-required' not in html


def test_setup_redirects_to_home(client):
    response = client.get("/setup/")
    assert response.status_code == 302
    assert response["Location"] == "/"
