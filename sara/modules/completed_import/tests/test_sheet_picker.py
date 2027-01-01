"""Stage 4a5-1c: the sheet picker survives a bad heading row (completed and numbers map steps)."""
import io
import re

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from openpyxl import Workbook

from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.tests.test_rounds import _media, world  # noqa: F401  (fixtures)

pytestmark = pytest.mark.django_db

BAD = "appears twice"


@pytest.fixture
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


def two_sheet_file():
    """Totals: a repeated heading on row 3. Site: valid on row 3."""
    wb = Workbook()
    totals = wb.active
    totals.title = "Totals"
    totals.append(["Totals"])
    totals.append([])
    totals.append(["Ref", "Ref", "Count"])
    site = wb.create_sheet("Site")
    site.append(["Site list"])
    site.append([])
    site.append(["Barcode", "System", "Interval"])
    site.append(["B1", "CCTV", "6M"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def coordinator():
    user = get_user_model().objects.create_user("ci_picker")
    user.groups.add(Group.objects.get(name="Coordinator"))
    c = Client()
    c.force_login(user)
    return c


def upload(c, url):
    resp = c.post(url, {"action": "upload", "file": SimpleUploadedFile("x.xlsx", two_sheet_file())})
    assert resp.status_code == 302
    return resp["Location"].split("?t=")[1]


def options(html, select_name):
    block = re.search(rf'<select name="{select_name}"[^>]*>(.*?)</select>', html, re.S).group(1)
    return re.findall(r"<option[^>]*>([^<]*)</option>", block)


def assert_headings(html, ref_select):
    if ref_select:
        assert options(html, ref_select) == ["", "Barcode", "System", "Interval"]
    else:  # the completed screen maps the site ref like any column (4a5-2 brief 3.3): no separate picker
        assert 'name="site_ref_heading"' not in html
        assert "ignored columns hidden" in html  # nothing is mapped yet, so all three are hidden


@pytest.mark.parametrize("page,ref_select", [("numbers", "subsystem"), ("completed", "")])
def test_bad_heading_row_keeps_the_sheet_list_and_reload_reads_the_other_sheet(world, page, ref_select):  # noqa: F811
    rid = world["rid"]
    if page == "completed":
        rounds_api.allocate(rid, [{"technicians": ["AA"], "by": "all", "values": []}])
    c = coordinator()
    base = f"/completed-import/round/{rid}/{page}/"
    url = upload(c, base)
    resp = c.get(base, {"t": url, "heading_row": 3})
    html = resp.content.decode()
    assert any(BAD in e for e in resp.context["errors"])
    assert options(html, "sheet") == ["Totals", "Site"]
    assert 'value="3"' in html
    if ref_select:
        assert options(html, ref_select) == [""]
    # choosing Site by GET
    html = c.get(base, {"t": url, "heading_row": 3, "sheet": "Site"}).content.decode()
    assert options(html, "sheet") == ["Totals", "Site"]
    assert "selected>Site<" in html.replace(" selected>", " selected>") or "<option selected>Site" in html
    assert_headings(html, ref_select)
    # a failed read with Site's name posted keeps it selected; reload of Site by POST reads it
    resp = c.post(f"{base}?t={url}", {"heading_row": 3, "sheet": "Site", "action": "reload", "form": "map"})
    assert_headings(resp.content.decode(), ref_select)
    # a bad sheet keeps the chosen sheet selected on a failing POST
    html = c.post(f"{base}?t={url}", {"heading_row": 3, "sheet": "Totals", "action": "reload", "form": "map"}).content.decode()
    assert BAD in html and "<option selected>Totals" in html and options(html, "sheet") == ["Totals", "Site"]
    assert 'value="reload"' in html
