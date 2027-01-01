"""Stage 4a5-2 section 1.4: the fill report lists assets lacking details their class code requires."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import AssetClass, ClassGroup, ClientClassCode
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import api, rows
from sara.modules.customer_reports.models import TemplateColumn

from .helpers import make_template
from .pkg_helpers import build_package

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def register():
    site = make_site(make_contract())
    group = ClassGroup.objects.get(name="CCTV")
    cls = AssetClass.objects.get_or_create(group=group, name="Own code")[0]
    plain = AssetClass.objects.get_or_create(group=group, name="Group code")[0]
    ClientClassCode.objects.create(client=site.client, asset_class=cls, code="C1", make_required=True,
                                   serial_required=True)
    ClientClassCode.objects.create(client=site.client, class_group=group, code="G", barcode_required=True,
                                   model_required=True)
    full = make_asset(site, asset_class=cls, values={"manufacturer": "Acme", "serial": "S1"})
    bad = make_asset(site, asset_class=cls, values={"manufacturer": " ", "serial": "S2"})
    by_group = make_asset(site, asset_class=plain, values={"barcode": "B1"})
    return site, full, bad, by_group


def test_class_row_wins_and_group_row_is_the_fallback(register):
    site, full, bad, by_group = register
    data = rows.asset_register(site.pk)
    got = {m["asset_ref"]: m for m in data.missing}
    assert set(got) == {bad.asset_ref, by_group.asset_ref}
    assert got[bad.asset_ref]["missing"] == "make" and got[bad.asset_ref]["class"] == "Own code"
    assert got[by_group.asset_ref]["missing"] == "model"


def test_nothing_required_means_an_empty_list():
    site = make_site(make_contract())
    make_asset(site)
    assert rows.asset_register(site.pk).missing == []


def test_fill_reports_and_downloads_the_list_and_still_writes_every_row(client, register):
    site, *_ = register
    tpl = make_template(client=site.client, kind="asset_register", data=build_package(), first_data_row=5)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    u = get_user_model().objects.create_user("coord")
    u.groups.add(Group.objects.get(name="Coordinator"))
    client.force_login(u)
    resp = client.post("/customer-reports/fill/", {"kind": "asset_register", "site": site.pk, "template": tpl.pk})
    assert resp.status_code == 200 and resp["Content-Type"].startswith("application/vnd")
    page = client.get("/customer-reports/fill/?report=last&kind=asset_register").content.decode()
    assert "Missing required details: 2 assets" in page
    csv_text = client.get("/customer-reports/fill/missing/").content.decode()
    assert csv_text.splitlines()[0] == "Asset ref,Site asset ref,Class,Missing" and len(csv_text.splitlines()) == 3
    assert api.fill(tpl.pk, {"site_id": site.pk})[1]["rows_written"] == 3
