"""Stage 4b-2 fix 1: the Assets list and Home run a bounded number of queries, whatever the asset count."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext

from sara.core.fields import field_for_role
from sara.core.models import Asset, AssetClass, ClassGroup, Location
from sara.core.tests.helpers import make_site

pytestmark = pytest.mark.django_db


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(f"speed-{role}", password="***")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


def build(site, count):
    """`count` assets over four classes and three rooms; one container class with a barcode in each room."""
    group = ClassGroup.objects.get(name="CCTV")
    classes = [AssetClass.objects.get_or_create(group=group, name=f"Speed class {i}", defaults={
        "container": i == 0})[0] for i in range(4)]
    rooms = [Location.objects.get_or_create(site=site, level1="Block", level2=f"Room {i}")[0] for i in range(3)]
    key = {r: field_for_role(r).key for r in ("description", "manufacturer", "model", "barcode")}
    for i, room in enumerate(rooms):  # containers first: every other asset has one to suggest in its room
        Asset.objects.create(site=site, location=room, asset_class=classes[0], values={
            key["description"]: f"Box {i}", key["barcode"]: f"BX{i}"})
    made = []
    for n in range(count):
        made.append(Asset(site=site, location=rooms[n % 3], asset_class=classes[1 + n % 3], values={
            key["description"]: f"Camera {n}", key["manufacturer"]: f"Make{n % 7}", key["model"]: f"M{n % 5}",
            key["barcode"]: f"BC{n:05d}"}))
    for a in made:
        a.save()


def queries(client, url):
    with CaptureQueriesContext(connection) as ctx:
        assert client.get(url).status_code == 200
    return len(ctx)


@pytest.mark.parametrize("url", ["/contracts/assets/", "/"])
def test_query_count_does_not_grow_with_assets(client, url):
    login(client)
    site = make_site()
    build(site, 50)
    small = queries(client, url)
    build(site, 250)
    big = queries(client, url)
    assert Asset.objects.count() >= 300
    assert big <= small + 2, f"{url}: {small} queries for 50 assets, {big} for 300"


def test_bulk_suggestion_count_matches_suggest_parents():
    from sara.core import containers

    site = make_site()
    build(site, 40)
    boxes = list(Asset.objects.filter(asset_class__container=True).order_by("pk"))
    boxes[1].parent = boxes[0]  # a container inside another, in a different room: still unparented rules apply
    boxes[1].save()
    loose = Asset.objects.filter(status=Asset.Status.ACTIVE, parent__isnull=True).select_related("location")
    expected = sum(1 for a in loose if containers.suggest_parents(a))
    assert expected > 0
    assert containers.count_with_suggestion(loose) == expected


def test_assets_list_is_paged_at_100_and_filters_keep_working(client):
    login(client)
    site = make_site()
    build(site, 130)  # plus 3 boxes
    page = client.get("/contracts/assets/").content.decode()
    assert page.count("data-pk=") == 100
    assert "133 rows, page 1 of 2" in page
    assert "?page=2" in page
    page2 = client.get("/contracts/assets/?page=2").content.decode()
    assert page2.count("data-pk=") == 33
    assert "Previous" in page2
    filtered = client.get("/contracts/assets/?q=Camera+12").content.decode()
    assert filtered.count("data-pk=") == 11  # Camera 12 and Camera 120-129
    assert "page" not in filtered.split('id="list-note"')[1].split("</table>")[1].split("</nav>")[0] or "1 of 1" in filtered
    assert client.get("/contracts/assets/?page=99").status_code == 200  # clamped, no error
