"""Stage 4b-1 sections 2.5 to 2.9: severity scales and levels, technicians, company details on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile

from sara.core.models import CompanyDetails, SeverityLevel, SeverityScale, Technician

pytestmark = pytest.mark.django_db


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(f"u-{role}", password="***")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


def post(client, url, **data):
    return client.post(url, data)


@pytest.fixture
def preset():
    p = SeverityScale.objects.create(name="SS Preset", is_preset=True)
    SeverityLevel.objects.create(scale=p, rank=1, name="Urgent", target_response_hours=4, colour="red")
    SeverityLevel.objects.create(scale=p, rank=2, name="Normal", target_response_hours=48)
    return p


def test_scale_add_copies_preset_levels(client, preset):
    login(client)
    r = post(client, "/setup/severity-scales/", _action="add", name="SS Copy", source_preset=preset.pk)
    assert r.status_code == 302
    s = SeverityScale.objects.get(name="SS Copy")
    assert s.source_preset == preset and not s.is_preset and s.contract_id is None
    assert [(lv.rank, lv.name, lv.target_response_hours) for lv in s.levels.all()] == [(1, "Urgent", 4), (2, "Normal", 48)]
    assert preset.levels.count() == 2


def test_scale_add_blank_and_rename_and_delete(client):
    login(client)
    url = "/setup/severity-scales/"
    assert post(client, url, _action="add", name="SS Blank").status_code == 302
    s = SeverityScale.objects.get(name="SS Blank")
    assert post(client, url, _action="cell", pk=s.pk, field="name", name="SS Renamed").status_code == 302
    s.refresh_from_db()
    assert s.name == "SS Renamed"
    post(client, url, _action="delete", pk=s.pk)
    assert not SeverityScale.objects.filter(pk=s.pk).exists()


def test_preset_is_read_only(client, preset):
    login(client)
    url = "/setup/severity-scales/"
    r = post(client, url, _action="cell", pk=preset.pk, field="name", name="Hacked")
    assert r.status_code != 302
    preset.refresh_from_db()
    assert preset.name == "SS Preset"
    post(client, url, _action="delete", pk=preset.pk)
    assert SeverityScale.objects.filter(pk=preset.pk).exists()
    lv = preset.levels.first()
    post(client, f"/setup/severity-scales/{preset.pk}/", _action="cell", pk=lv.pk, field="name", name="X")
    lv.refresh_from_db()
    assert lv.name == "Urgent"
    r = post(client, f"/setup/severity-scales/{preset.pk}/", _action="add", rank=3, name="New")
    assert not SeverityLevel.objects.filter(scale=preset, rank=3).exists()


def test_levels_add_edit_and_limits(client):
    login(client)
    s = SeverityScale.objects.create(name="SS Own")
    url = f"/setup/severity-scales/{s.pk}/"
    assert post(client, url, _action="add", rank=1, name="High", target_response_hours=2, colour="red").status_code == 302
    lv = SeverityLevel.objects.get(scale=s, rank=1)
    assert post(client, url, _action="cell", pk=lv.pk, field="target_response_hours",
                target_response_hours=6).status_code == 302
    lv.refresh_from_db()
    assert lv.target_response_hours == 6
    assert post(client, url, _action="add", rank=1, name="Dup").status_code == 200  # rank taken
    assert post(client, url, _action="add", rank=6, name="Too high").status_code == 200
    assert SeverityLevel.objects.filter(scale=s).count() == 1


def test_levels_unknown_scale_404(client):
    login(client)
    assert client.get("/setup/severity-scales/999999/").status_code == 404


def test_scales_viewer_read_only(client):
    login(client, "Viewer")
    assert client.get("/setup/severity-scales/").status_code == 200
    assert post(client, "/setup/severity-scales/", _action="add", name="SS V").status_code == 403


def test_technicians_crud(client):
    login(client)
    url = "/setup/technicians/"
    assert post(client, url, _action="add", initials="SX", name="Sam X").status_code == 302
    t = Technician.objects.get(initials="SX")
    assert post(client, url, _action="cell", pk=t.pk, field="name", name="Samantha X").status_code == 302
    t.refresh_from_db()
    assert t.name == "Samantha X"
    r = post(client, url, _action="add", initials="SX", name="Other")
    assert r.status_code == 200 and "already exists" in r.content.decode()
    post(client, url, _action="delete", pk=t.pk)
    assert not Technician.objects.filter(pk=t.pk).exists()


def test_coordinator_can_manage_scales_and_technicians(client):
    login(client, "Coordinator")
    assert post(client, "/setup/technicians/", _action="add", initials="CZ", name="Cee Zed").status_code == 302
    assert post(client, "/setup/severity-scales/", _action="add", name="SS Coord").status_code == 302


def test_company_details_save_and_header(client, settings):
    login(client)
    settings.SARA_COMPANY_NAME = "Fallback Pty"
    assert "Fallback Pty" in client.get("/").content.decode()
    r = client.post("/setup/company/", {"name": "Acme Security", "abn": "12 345", "address": "1 Road", "phone": "1",
                                        "email": "a@example.com", "quote_prefix": "AQ-", "quote_validity_days": 14})
    assert r.status_code == 302
    c = CompanyDetails.load()
    assert (c.pk, c.name, c.quote_prefix, c.quote_validity_days) == (1, "Acme Security", "AQ-", 14)
    assert "Acme Security" in client.get("/").content.decode()
    assert CompanyDetails.objects.count() == 1


def test_company_logo_validation_and_clear(client, settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    login(client)
    base = {"name": "Acme", "quote_prefix": "Q-", "quote_validity_days": 30}
    bad = SimpleUploadedFile("x.exe", b"MZ", content_type="application/octet-stream")
    r = client.post("/setup/company/", {**base, "logo": bad})
    assert r.status_code == 200 and "PNG, JPG, GIF or WebP" in r.content.decode()
    good = SimpleUploadedFile("logo.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
    assert client.post("/setup/company/", {**base, "logo": good}).status_code == 302
    assert CompanyDetails.load().logo.name.startswith("company/")
    assert client.post("/setup/company/", {**base, "clear_logo": "on"}).status_code == 302
    assert not CompanyDetails.load().logo


def test_company_details_coordinator_edits_viewer_reads(client):
    login(client, "Coordinator")
    r = client.post("/setup/company/", {"name": "Coord Co", "quote_prefix": "Q-", "quote_validity_days": 30})
    assert r.status_code == 302 and CompanyDetails.load().name == "Coord Co"
    client.logout()
    login(client, "Viewer")
    assert client.get("/setup/company/").status_code == 200
    r = client.post("/setup/company/", {"name": "Nope", "quote_prefix": "Q-", "quote_validity_days": 30})
    assert r.status_code == 403
    assert CompanyDetails.load().name == "Coord Co"


def test_company_details_cannot_be_deleted():
    from django.core.exceptions import ValidationError
    with pytest.raises(ValidationError):
        CompanyDetails.load().delete()
