"""The layout editor (4a8 A6)."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import api
from sara.modules.customer_reports.models import CustomerTemplate
from sara.modules.reports import data

pytestmark = pytest.mark.django_db


@pytest.fixture
def site():
    return make_site(make_contract())


def login(client, group="Coordinator", superuser=False):
    make = get_user_model().objects.create_superuser if superuser else get_user_model().objects.create_user
    u = make("ed-" + group + str(superuser), password="x")
    if not superuser:
        u.groups.add(Group.objects.get(name=group))
    client.force_login(u)
    return u


def form(layout, **over):
    cols = api.ordered_columns(layout)
    post = {"count": str(len(cols)), "name": layout.name, "q": "", "do": "save", "group_by": layout.group_by}
    for i, c in enumerate(cols):
        post.update({f"id_{i}": str(c.pk), f"src_{i}": c.source_key, f"head_{i}": c.heading, f"type_{i}": c.output_type,
                     f"np_{i}": "0", f"join_{i}": c.join_with or "", f"skip_{i}": "on", f"rep_{i}": "on"})
    post.update(over)
    return post


def test_open_and_save_changes_heading_and_report_follows(client, site):
    login(client)
    layout = api.report_layout(site.client_id, "asset_register")
    url = f"/customer-reports/layout/{layout.pk}/"
    assert client.get(url).status_code == 200
    resp = client.post(url, form(layout, head_0="Where"))
    assert resp.status_code == 302
    assert data.asset_register(site.pk)["sections"][0]["columns"][0] == "Where"


def test_move_remove_add_buttons(client, site):
    login(client)
    layout = api.report_layout(site.client_id, "asset_register")
    url = f"/customer-reports/layout/{layout.pk}/"
    first, second = [c.source_key for c in api.ordered_columns(layout)[:2]]
    page = client.post(url, form(layout, do="down_0")).content.decode()
    assert page.index(f'value="{second}" selected') < page.index(f'value="{first}" selected')
    n = len(api.ordered_columns(layout))
    page = client.post(url, form(layout, do="remove_0")).content.decode()
    assert page.count('name="id_') == n - 1
    page = client.post(url, form(layout, do="add")).content.decode()
    assert page.count('name="id_') == n + 1


def test_bad_source_is_refused_beside_the_column_and_nothing_saved(client, site):
    login(client)
    layout = api.report_layout(site.client_id, "asset_register")
    before = [c.source_key for c in api.ordered_columns(layout)]
    resp = client.post(f"/customer-reports/layout/{layout.pk}/", form(layout, src_1="nonsense"))
    assert resp.status_code == 200 and 'role="alert"' in resp.content.decode()
    assert [c.source_key for c in api.ordered_columns(layout)] == before


def test_only_admin_may_add_asset_ref(client, site):
    layout = api.report_layout(site.client_id, "asset_register")
    url = f"/customer-reports/layout/{layout.pk}/"
    login(client, "Coordinator")
    resp = client.post(url, form(layout, src_1="asset_ref"))
    assert "Only an Admin" in resp.content.decode()
    assert 'value="asset_ref"' not in client.get(url).content.decode()
    client.logout()
    login(client, superuser=True)
    assert client.post(url, form(layout, src_1="asset_ref")).status_code == 302


def test_sort_group_and_filters_save_and_bad_group_refused(client, site):
    login(client)
    layout = api.report_layout(site.client_id, "asset_register")
    url = f"/customer-reports/layout/{layout.pk}/"
    client.post(url, form(layout, sort_0="class", desc_0="on", group_by="class", filters=["site", "status"]))
    layout.refresh_from_db()
    assert layout.sort == [{"source": "class", "desc": True}] and layout.group_by == "class"
    assert layout.offered_filters == ["site", "status"]
    resp = client.post(url, form(layout, group_by="nonsense"))
    assert resp.status_code == 200 and "group_by" not in CustomerTemplate.objects.filter(pk=layout.pk).values_list("group_by", flat=True)


def test_reset_and_save_as_new(client, site):
    login(client)
    layout = api.report_layout(site.client_id, "asset_register")
    url = f"/customer-reports/layout/{layout.pk}/"
    client.post(url, form(layout, head_0="Where"))
    client.post(url, form(layout, do="save_as", new_name="Mine", head_0="Elsewhere"))
    mine = CustomerTemplate.objects.get(client=site.client, name="Mine")
    assert not mine.is_default and api.ordered_columns(mine)[0].heading == "Elsewhere"
    assert api.ordered_columns(api.report_layout(site.client_id, "asset_register"))[0].heading == "Where"  # the original is untouched by Save as new
    client.post(url, form(layout, do="reset"))
    assert api.ordered_columns(api.report_layout(site.client_id, "asset_register"))[0].heading == "Location"
    dup = client.post(url, form(layout, do="save_as", new_name="Mine"))
    assert "already has" in dup.content.decode()


def test_preview_shows_first_rows_and_needs_a_site(client, site):
    login(client)
    make_asset(site, values={"description": "Lobby door"})
    layout = api.report_layout(site.client_id, "asset_register")
    url = f"/customer-reports/layout/{layout.pk}/"
    assert "Choose a site" in client.post(url, form(layout, do="preview")).content.decode()
    page = client.post(url, form(layout, do="preview", q=f"site={site.pk}")).content.decode()
    assert "Lobby door" in page and "layout-preview" in page


def test_viewer_cannot_open_and_report_page_links_the_editor(client, site):
    layout = api.report_layout(site.client_id, "asset_register")
    login(client, "Viewer")
    assert client.get(f"/customer-reports/layout/{layout.pk}/").status_code in (302, 403)
    client.logout()
    login(client)
    page = client.get(f"/reports/asset-register/?site={site.pk}").content.decode()
    assert f"/customer-reports/layout/{layout.pk}/" in page
