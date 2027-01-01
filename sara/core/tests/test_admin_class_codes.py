"""Stage 4a5-1f section 3: class codes are usable in the admin when several classes share a name (brief 3)."""
import re

import pytest
from django.contrib.auth import get_user_model

from sara.core.models import AssetClass, Client, ClassGroup, ClientClassCode

pytestmark = pytest.mark.django_db
URL = "/admin/core/clientclasscode/"


@pytest.fixture
def admin(client):
    user = get_user_model().objects.create_superuser("boss", "b@example.test", "pw-for-tests-1")
    client.force_login(user)
    return client


@pytest.fixture
def world():
    """Three subsystems each with a class named Controller, a sub-group, and two clients' codes."""
    groups = {n: ClassGroup.objects.get_or_create(name=n, parent=None)[0] for n in ("Intercom", "Access Control", "Lifts")}
    sub = ClassGroup.objects.create(name="Panels", parent=groups["Intercom"])
    classes = {n: AssetClass.objects.create(group=g, name="Controller") for n, g in groups.items()}
    deep = AssetClass.objects.create(group=sub, name="Master panel")
    a, b = Client.objects.create(name="Alpha", code="AAA"), Client.objects.create(name="Beta", code="BBB")
    for n, c in classes.items():
        ClientClassCode.objects.create(client=a, asset_class=c, code=f"CTL-{n[:2].upper()}")
    ClientClassCode.objects.create(client=a, class_group=groups["Intercom"], code="ICM", barcode_required=True)
    ClientClassCode.objects.create(client=a, asset_class=deep, code="MASTER")
    ClientClassCode.objects.create(client=b, asset_class=classes["Lifts"], code="LFT-CTL")
    return {"groups": groups, "classes": classes, "deep": deep, "a": a, "b": b}


def test_class_str_names_the_subsystem_and_the_name_stays_bare(world):
    assert str(world["classes"]["Intercom"]) == "Intercom / Controller"
    assert str(world["deep"]) == "Intercom / Master panel"  # the top-level group, not the sub-group
    assert world["deep"].name == "Master panel"


def test_list_columns_order_and_group_codes_first(admin, world):
    page = admin.get(URL).content.decode()
    head = re.findall(r'class="[^"]*column-(\w+)', page)
    assert head[:4] == ["client", "subsystem_name", "class_name", "code"]
    codes = re.findall(r'field-code">(?:<a[^>]*>)?([^<]+)', page)
    # client AAA first; inside Access Control then Intercom (group code first) then Lifts; BBB last
    assert codes == ["CTL-AC", "ICM", "CTL-IN", "MASTER", "CTL-LI", "LFT-CTL"]
    assert codes.index("ICM") < codes.index("CTL-IN") and codes.index("ICM") < codes.index("MASTER") and codes.index("CTL-IN") < codes.index("MASTER")
    assert codes.index("CTL-AC") < codes.index("ICM") < codes.index("CTL-LI") < codes.index("LFT-CTL")
    assert "Intercom" in page and "Access Control" in page


def test_search_finds_by_code_class_name_and_group_name(admin, world):
    def found(q):
        return set(re.findall(r'field-code">(?:<a[^>]*>)?([^<]+)', admin.get(URL, {"q": q}).content.decode()))
    assert found("MASTER") == {"MASTER"}
    assert found("Master panel") == {"MASTER"}
    assert found("Controller") == {"CTL-AC", "CTL-IN", "CTL-LI", "LFT-CTL"}
    assert found("Intercom") == {"ICM"}  # a group code is found by its group name


def test_subsystem_filter(admin, world):
    page = admin.get(URL, {"subsystem": "Intercom"}).content.decode()
    codes = set(re.findall(r'field-code">(?:<a[^>]*>)?([^<]+)', page))
    assert codes == {"CTL-IN", "ICM", "MASTER"}


def test_change_form_selects_are_ordered_by_subsystem_then_name(admin, world):
    page = admin.get(URL + "add/").content.decode()
    select = re.search(r'<select name="asset_class".*?</select>', page, re.S).group(0)
    labels = re.findall(r"<option[^>]*>([^<]*)</option>", select)
    labels = [x for x in labels if "/" in x]
    assert labels == sorted(labels, key=lambda x: (x.split(" / ")[0], x.split(" / ")[1]))
    assert "Intercom / Controller" in labels and "Access Control / Controller" in labels


def test_asset_class_list_has_subsystem_order_and_search(admin, world):
    page = admin.get("/admin/core/assetclass/", {"q": "Controller"}).content.decode()
    assert page.count("field-name") >= 3
    subs = re.findall(r'field-subsystem_name">([^<]+)', page)
    assert subs == sorted(subs) and {"Intercom", "Access Control", "Lifts"} <= set(subs)
    assert "Master panel" not in page
