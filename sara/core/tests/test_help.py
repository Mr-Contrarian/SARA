import io

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.template import Context, Template
from django.test import RequestFactory
from django.utils.text import slugify

from sara.core import guide
from sara.core.models import HelpTopic, UserProfile

pytestmark = pytest.mark.django_db

REQUIRED_PAGES = [
    "contract-builder", "class-library", "work-order-rules", "sheet-designer", "round-generator",
    "return-review", "asset-register", "rate-card", "labour-card", "severity-scales", "quote-builder",
    "reports", "help-mode", "user-accounts",
]


@pytest.fixture
def user():
    return get_user_model().objects.create_user("coord", password="pw-for-tests-1")


@pytest.fixture
def logged(client, user):
    client.force_login(user)
    return client


def test_all_required_guide_pages_exist_and_start_with_title():
    for page in REQUIRED_PAGES:
        text = guide.read_page(page)
        assert text is not None, page
        assert text.splitlines()[0].startswith("# "), page
        assert "## Overview" in text, page


def test_anchor_is_slugify_of_heading():
    assert guide.headings("# T\n\n## Overlapping rules\n\n## Clients and contracts\n") == [
        ("Overlapping rules", slugify("Overlapping rules")),
        ("Clients and contracts", "clients-and-contracts"),
    ]
    assert "work-order-rules.overlapping-rules" in guide.all_keys()


def test_headings_skip_fenced_code():
    assert guide.headings("# T\n\n```\n## not a heading\n```\n\n## Real\n") == [("Real", "real")]


def test_sync_help_builds_rows_and_is_idempotent():
    call_command("sync_help", stdout=io.StringIO())
    count = HelpTopic.objects.count()
    assert count == len(guide.all_keys()) > 14
    topic = HelpTopic.objects.get(key="work-order-rules.overlapping-rules")
    assert (topic.page, topic.anchor, topic.title) == ("work-order-rules", "overlapping-rules", "Overlapping rules")
    HelpTopic.objects.create(key="gone.x", page="gone", anchor="x", title="x")
    call_command("sync_help", stdout=io.StringIO())
    assert HelpTopic.objects.count() == count


def test_help_page_requires_login_and_renders_ids(client, logged):
    anon = type(client)()
    assert anon.get("/help/work-order-rules/").status_code == 302
    response = logged.get("/help/work-order-rules/")
    assert response.status_code == 200
    assert b'<h2 id="overlapping-rules">Overlapping rules</h2>' in response.content


def test_unknown_help_page_404(logged):
    assert logged.get("/help/no-such-page/").status_code == 404
    assert logged.get("/help/../../etc/passwd/").status_code == 404


def test_help_index_lists_pages(logged):
    body = logged.get("/help/").content.decode()
    assert "Work Order Rules" in body and "/help/rate-card/" in body


def test_help_mode_toggle_requires_post_and_login(client, logged, user):
    assert logged.get("/help/mode/").status_code == 405
    assert type(client)().post("/help/mode/").status_code == 302
    response = logged.post("/help/mode/", {"next": "/setup/"})
    assert response.status_code == 302 and response["Location"] == "/setup/"
    assert UserProfile.objects.get(user=user).help_mode is True
    logged.post("/help/mode/", HTTP_REFERER="http://testserver/help/")
    assert UserProfile.objects.get(user=user).help_mode is False


def test_help_mode_toggle_refuses_offsite_redirect(logged):
    response = logged.post("/help/mode/", {"next": "https://evil.example/x"})
    assert response["Location"] == "/setup/"


def render_icon(user, key):
    request = RequestFactory().get("/")
    request.user = user
    template = Template('{% load help %}{% help_icon "' + key + '" %}')
    return template.render(Context({"request": request}))


def test_help_icon_off_renders_nothing(user):
    assert render_icon(user, "work-order-rules.overlapping-rules") == ""


def test_help_icon_on_renders_link(user):
    UserProfile.objects.filter(user=user).update(help_mode=True)
    html = render_icon(user, "work-order-rules.overlapping-rules")
    assert html == (
        '<a class="help-icon" data-help-key="work-order-rules.overlapping-rules" '
        'href="/help/work-order-rules/#overlapping-rules">?</a>'
    )


def test_setup_shows_icons_only_in_help_mode(logged, user):
    page = logged.get("/setup/").content.decode()
    assert "help-icon" not in page.replace("a.help-icon", "")
    UserProfile.objects.filter(user=user).update(help_mode=True)
    page = logged.get("/setup/").content.decode()
    assert page.count('class="help-icon"') >= 11
    assert 'href="/help/work-order-rules/#overview"' in page
    assert 'href="/help/contract-builder/#clients-and-contracts"' in page
    assert "help-mode-toggle" in page


def test_setup_requires_login(client):
    assert client.get("/setup/").status_code == 302


def test_setup_has_one_section_per_module_and_core_sections(logged):
    page = logged.get("/setup/").content.decode()
    for name in ("Class Library", "Work Order Rules", "Return Review", "Rate Card and Labour Card", "Quote Builder",
                 "Reports", "Clients and contracts", "Sites and locations", "Assets", "Severity scales"):
        assert f'data-section="{name}"' in page, name


def test_setup_menu_links_resolve(logged):
    page = logged.get("/setup/").content.decode()
    assert "/admin/work_order_rules/workorderrule/" in page
    assert "/admin/core/asset/" in page


def test_check_help_passes_on_repo():
    call_command("check_help", stdout=io.StringIO())


def test_check_help_fails_on_bad_key(tmp_path, settings, capsys):
    from sara.core.management.commands import check_help

    bad = tmp_path / "templates"
    bad.mkdir()
    (bad / "x.html").write_text('{% load help %}{% help_icon "work-order-rules.no-such-heading" %}')
    settings.TEMPLATES[0]["DIRS"] = [str(bad)]
    found = check_help.problems()
    assert any("no-such-heading" in line for line in found)
    with pytest.raises(SystemExit) as exit_info:
        call_command("check_help", stdout=io.StringIO(), stderr=io.StringIO())
    assert exit_info.value.code == 1


def test_check_help_fails_on_missing_page(tmp_path, settings):
    from sara.core.management.commands import check_help

    (tmp_path / "contract-builder.md").write_text("# Contract Builder\n\n## Overview\n")
    settings.GUIDE_DIR = tmp_path
    found = check_help.problems()
    assert any("missing guide page: docs/guide/class-library.md" in line for line in found)


def test_login_page_renders(client):
    assert client.get("/accounts/login/").status_code == 200
