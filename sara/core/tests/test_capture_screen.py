"""Stage 4a9 A4: the Capture next visit screen, its filters, export and Home tile."""
import io

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from openpyxl import load_workbook

from sara.core import shell
from sara.core.models import ClientClassCode, Field, Location
from sara.core.tests.helpers import make_asset, make_contract, make_site

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(client):
    user = get_user_model().objects.create_superuser("cap", "c@example.test", "pw")
    client.force_login(user)
    site = make_site(make_contract())
    loc = Location.objects.create(site=site, level1="B1", level2="L1", level3="A1", level4="R1")
    a = make_asset(site, location=loc, values={"barcode": "BC1"})
    b = make_asset(site, location=loc, values={"serial": "S2"})
    Field.objects.filter(role__in=["serial", "barcode"], active=True).update(capture_on_site=True)  # 4a12 A2
    ClientClassCode.objects.create(client=site.client, asset_class=a.asset_class, code="CC",
                                   serial_required=True, barcode_required=True)
    return {"site": site, "a": a, "b": b, "user": user}


def test_list_filters_counts_and_export(client, world):
    url = reverse("capture_next_visit")
    page = client.get(url, {"site": world["site"].pk}).content.decode()
    assert world["a"].asset_ref in page or "2 asset(s) need capture" in page
    assert "Serial: 1" in page and "Barcode: 1" in page
    only = client.get(url, {"site": world["site"].pk, "missing": "Barcode"}).content.decode()
    assert "1 asset(s) need capture" in only
    xlsx = client.get(url, {"site": world["site"].pk, "export": "xlsx"})
    ws = load_workbook(io.BytesIO(xlsx.content)).active
    assert [c.value for c in ws[1]][-1] == "What is missing" and ws.max_row == 3


def test_value_arriving_removes_the_asset_and_the_home_tile_counts(world):
    assert shell.capture_next_visit(world["user"])[0]["label"].startswith("2 asset")
    a = world["a"]
    a.values = {**a.values, "serial": "S1"}
    a.save()
    b = world["b"]
    b.values = {**b.values, "barcode": "B2"}
    b.save()
    assert shell.capture_next_visit(world["user"]) == []


def test_role_keys_are_looked_up_once_per_request_not_per_asset(client, world):
    """4a10 fix 1: the Field role/key lookup ran once per asset row; it is now one query whatever the count."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    url = reverse("capture_next_visit")

    def field_queries():
        with CaptureQueriesContext(connection) as ctx:
            assert client.get(url, {"site": world["site"].pk}).status_code == 200
        return sum('SELECT "core_field"."role" AS "role"' in q["sql"] for q in ctx.captured_queries)

    few = field_queries()
    for i in range(10):
        make_asset(world["site"], values={"serial": f"X{i}"})
    many = field_queries()
    assert many == few <= 1, (few, many)
