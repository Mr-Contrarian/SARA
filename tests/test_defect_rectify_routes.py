"""Stage 4a9 B2: the three Mark rectified routes: the defect record, the Defect Report ticks, a quote."""
import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from sara.core.models import AuditEntry, Defect
from sara.modules.quotes import builder
from tests.test_quote_builder import defect, rate, world

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff(client):
    user = get_user_model().objects.create_superuser("coord2", "c2@example.test", "pw")
    client.force_login(user)
    return user


def test_record_route_marks_reopens_and_closes(client, staff):
    _c, site, level = world()
    d = defect(site, level)
    page = client.get(reverse("defect_record", args=[d.pk])).content.decode()
    assert f"D{d.pk}" in page and "Mark rectified" in page
    client.post(reverse("defect_action", args=[d.pk, "rectify"]), {"on": "2027-01-05", "note": "Swapped"})
    d.refresh_from_db()
    assert (d.status, str(d.rectified_on), d.rectified_by, d.rectified_note) == ("rectified", "2027-01-05", staff, "Swapped")
    page = client.get(reverse("defect_record", args=[d.pk])).content.decode()
    assert "Swapped" in page and "Reopen" in page
    client.post(reverse("defect_action", args=[d.pk, "reopen"]), {"reason": ""})
    d.refresh_from_db()
    assert d.status == "rectified"  # no reason, no reopen
    client.post(reverse("defect_action", args=[d.pk, "reopen"]), {"reason": "Leaks again"})
    d.refresh_from_db()
    assert d.status == "open"
    client.post(reverse("defect_action", args=[d.pk, "close"]), {"reason": "Closed without rectification"})
    d.refresh_from_db()
    assert (d.status, d.closed_by, d.closed_reason) == ("closed", staff, "Closed without rectification")
    assert AuditEntry.objects.filter(model="core.Defect", object_id=str(d.pk), user=staff).count() >= 3


def test_record_actions_need_the_change_permission(client):
    _c, site, level = world()
    d = defect(site, level)
    viewer = get_user_model().objects.create_user("viewer2", password="pw")
    client.force_login(viewer)
    assert client.post(reverse("defect_action", args=[d.pk, "rectify"]), {}).status_code in (302, 403)
    d.refresh_from_db()
    assert d.status == "open"


def test_defect_report_ticks_mark_several_rectified(client, staff):
    _c, site, level = world()
    a, b = defect(site, level), defect(site, level, description="Other")
    page = client.get(reverse("reports:defects"), {"site": site.pk}).content.decode()
    assert "Mark ticked rectified" in page and f"D{a.pk}" in page
    resp = client.post(reverse("defects_rectify"), {"defect": [a.pk, b.pk], "note": "Done", "next": "/reports/"})
    assert resp.status_code == 302 and resp["Location"] == "/reports/"
    assert set(Defect.objects.filter(pk__in=[a.pk, b.pk]).values_list("status", flat=True)) == {"rectified"}
    assert client.post(reverse("defects_rectify"), {"next": "https://evil.example/"}).headers["Location"] == "/"


def test_quote_route_marks_the_quotes_defects_rectified_and_keeps_the_link(client, staff):
    contract, site, level = world()
    rl = rate(contract)
    d = defect(site, level)
    quote = builder.create_quote(contract, site, [d.pk])
    builder.add_line(quote, "remedial", defect_id=d.pk, qty="1", rate_line_id=rl.pk)
    builder.issue(quote)
    builder.approve(quote)
    client.post(reverse("quotes:quote_record", args=[quote.pk]), {"_action": "rectify"})
    d.refresh_from_db()
    assert d.status == "rectified" and d.rectified_by == staff
    assert quote.quote_defects.filter(defect=d).exists()  # a rectified defect keeps its quote link
