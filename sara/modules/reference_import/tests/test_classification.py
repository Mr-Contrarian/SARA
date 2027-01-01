"""Stage 4a5-2 section 1: classification sheet import."""
import io

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile

from sara.core.models import AssetClass, ClassGroup, ClientClassCode
from sara.core.tests.helpers import make_contract
from sara.modules.register_import.tests.xlsx import workbook
from sara.modules.reference_import import classification as cl

pytestmark = pytest.mark.django_db

HEAD = ["Asset Class Structure ID", "System", "Sub-System", "Asset Type", "Group (Y/N)", "Barcode (Y/N)",
        "Make", "Model", "Serial No. "]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def world():
    client = make_contract().client
    group = ClassGroup.objects.get(name="CCTV")
    cls = AssetClass.objects.get_or_create(group=group, name="Reader")[0]
    other = AssetClass.objects.get_or_create(group=group, name="Lens")[0]
    a = ClientClassCode.objects.create(client=client, asset_class=cls, code="ACREADER")
    b = ClientClassCode.objects.create(client=client, asset_class=other, code="ONLYSARA", barcode_required=True)
    g = ClientClassCode.objects.create(client=client, class_group=group, code="ACSYS")
    return client, a, b, g


def user():
    u = get_user_model().objects.create_user("coord")
    u.groups.add(Group.objects.get(name="Coordinator"))
    return u


def sheet_of(rows, title_rows=0):
    return workbook([HEAD, *rows], title_rows=title_rows)


def read(data, heading_row=1):
    from sara.modules.register_import import api
    return api.read(data, "Register", heading_row)


def test_headings_are_picked_case_blind_and_trimmed():
    picked = cl.guess_columns(["asset class structure id", " Barcode (Y/N) ", "Serial No. ", "Make", "Remarks"])
    assert picked["code"] == "asset class structure id" and picked["barcode"] == " Barcode (Y/N) "
    assert picked["serial"] == "Serial No. " and picked["make"] == "Make" and picked["model"] == ""


@pytest.mark.parametrize("text, want", [("Y", True), (" yes ", True), ("True", True), ("N", False), ("No", False),
                                        ("", False), (None, False), ("maybe", False)])
def test_yes_no(text, want):
    assert cl.yes_no(text) is want


def test_matching_is_by_code_only_and_builds_the_three_lists(world):
    client, reader, only_sara, group = world
    data = sheet_of([
        [" acreader ", "Access", "Access Control Systems", "Card Reader", "N", "Y", "Y", "N", "Y"],  # names differ
        ["NEWCODE", "Access", "Access Control Systems", "Gate", "N", "Y", "", "", ""],
        ["ACSYS", "Access", "Access Control Systems", "", "Y", "", "", "", ""],
    ])
    sd = read(data)
    p = cl.build_preview(client.pk, sd, cl.guess_columns(sd.headings))
    by_code = {m.record.code: m for m in p.matched}
    assert set(by_code) == {"ACREADER", "ACSYS"}
    assert by_code["ACREADER"].change_text == "barcode N -> Y; make N -> Y; serial N -> Y"
    assert by_code["ACSYS"].change_text == "group N -> Y"
    assert [r.code for r in p.not_in_sara] == ["NEWCODE"]
    assert [r.code for r in p.not_in_file] == ["ONLYSARA"]


def test_unmapped_flag_columns_are_left_alone(world):
    client, reader, only_sara, group = world
    sd = read(sheet_of([["ONLYSARA", "", "", "", "", "N", "", "", ""]]))
    p = cl.build_preview(client.pk, sd, {"code": "Asset Class Structure ID"})
    assert p.matched[0].changes == []
    cols = {"code": "Asset Class Structure ID", "barcode": "Barcode (Y/N)"}
    assert cl.build_preview(client.pk, sd, cols).matched[0].change_text == "barcode Y -> N"


def test_repeated_code_first_row_counts_and_blank_code_is_skipped(world):
    client, *_ = world
    sd = read(sheet_of([["ACREADER", "", "", "", "", "Y", "", "", ""], ["acreader", "", "", "", "", "N", "", "", ""],
                        ["", "", "", "", "", "Y", "", "", ""]]))
    p = cl.build_preview(client.pk, sd, cl.guess_columns(sd.headings))
    assert len(p.matched) == 1 and len(p.duplicates) == 1 and p.blank_codes == 1
    assert p.matched[0].row.flags["barcode_required"] is True


def test_another_clients_codes_are_never_touched(world):
    client, *_ = world
    other = make_contract().client
    ClientClassCode.objects.create(client=other, class_group=ClassGroup.objects.get(name="CCTV"), code="ACREADER")
    sd = read(sheet_of([["ACREADER", "", "", "", "", "Y", "", "", ""]]))
    p = cl.build_preview(client.pk, sd, cl.guess_columns(sd.headings))
    assert [m.record.client_id for m in p.matched] == [client.pk]


def test_screen_previews_then_applies_in_one_go(client, world):
    cust, reader, only_sara, group = world
    client.force_login(user())
    data = sheet_of([["ACREADER", "", "", "", "N", "Y", "Y", "Y", "Y"], ["NEWCODE", "", "", "Gate", "", "", "", "", ""]],
                    title_rows=0)
    resp = client.post("/reference-import/classification/", {"client": cust.pk, "file": SimpleUploadedFile(
        "class.xlsx", data)})
    assert resp.status_code == 302
    url = resp["Location"]
    page = client.get(url).content.decode()
    assert "Asset Class Structure ID" in page
    post = {"columns_posted": "1", "client": cust.pk, "sheet": "Register", "heading_row": "1", "action": "preview",
            "col_code": "Asset Class Structure ID", "col_barcode": "Barcode (Y/N)", "col_make": "Make",
            "col_model": "Model", "col_serial": "Serial No."}
    page = client.post(url, post).content.decode()
    assert "barcode N -&gt; Y" in page and "not used by any class yet" in page and "ONLYSARA" in page
    reader.refresh_from_db()
    assert reader.barcode_required is False  # preview writes nothing
    resp = client.post(url, {**post, "action": "apply"})
    assert resp.status_code == 302
    reader.refresh_from_db()
    assert (reader.barcode_required, reader.make_required, reader.model_required, reader.serial_required) == (
        True,) * 4
    assert ClientClassCode.objects.filter(client=cust).count() == 3  # nothing created
    assert "1 code changed" in client.get(resp["Location"]).content.decode()
    assert "Classification sheet (.xlsx" in client.get(url).content.decode()  # the upload is gone


def test_code_column_is_required(client, world):
    cust, *_ = world
    client.force_login(user())
    resp = client.post("/reference-import/classification/", {"client": cust.pk, "file": SimpleUploadedFile(
        "c.xlsx", sheet_of([["ACREADER", "", "", "", "", "Y", "", "", ""]]))})
    page = client.post(resp["Location"], {"columns_posted": "1", "client": cust.pk, "action": "preview"})
    assert "Map one column to Code." in page.content.decode()


def test_needs_the_permission(client, world):
    u = get_user_model().objects.create_user("plain")
    client.force_login(u)
    assert client.get("/reference-import/classification/").status_code == 403
