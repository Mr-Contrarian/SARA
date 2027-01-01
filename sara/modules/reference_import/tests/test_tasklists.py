"""Stage 4a5-2 section 2: task list import from a client's job plan sheet."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile

import sara.modules.class_library.api as library
from sara.core.models import AssetClass, ClassGroup, Frequency
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.reference_import import tasklists as tl
from sara.modules.reference_import.models import TaskFrequencyMapping, TaskImportMapping
from sara.modules.register_import.tests.xlsx import workbook

pytestmark = pytest.mark.django_db

HEAD = ["Sub-System", "Asset Type", "Maintenance Type", "TaskNo", "Task Description", "Active Task"]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def world():
    contract = make_contract()
    site = make_site(contract)
    group = ClassGroup.objects.get(name="CCTV")
    reader = AssetClass.objects.get_or_create(group=group, name="Card Reader")[0]
    reader2 = AssetClass.objects.get_or_create(group=group, name="Card Reader Keypad")[0]
    lens = AssetClass.objects.get_or_create(group=group, name="Lens")[0]
    return site, group, reader, reader2, lens


def mk_user():
    u = get_user_model().objects.create_user("coord")
    u.groups.add(Group.objects.get(name="Coordinator"))
    return u


def parsed_of(rows):
    from sara.modules.register_import import api
    sd = api.read(workbook([HEAD, *rows]), "Register", 1)
    return tl.parse(sd, tl.guess_columns(sd.headings))


def test_normalising_names():
    assert tl.norm_name("Card  Readers") == tl.norm_name("card reader") == "card reader"
    assert tl.norm_subsystem("Access Control Systems") == tl.norm_subsystem("access  control") == "access control"
    assert tl.norm_space("A \u2013 B") == "a - b"


@pytest.mark.parametrize("text, months", [("6 Monthly", 6), ("12 monthly", 12), ("Annual", 12), ("3 months", 3)])
def test_frequency_guess(text, months):
    assert tl.guess_frequency(text, list(Frequency.objects.all())) == Frequency.objects.get(months=months).pk


def test_frequency_guess_unknown():
    assert tl.guess_frequency("fortnightly", list(Frequency.objects.all())) is None


def test_task_order_numbers_then_text_then_blank():
    keys = sorted(["10", "2", "", "b", "a"], key=tl.task_key)
    assert keys == ["2", "10", "a", "b", ""]


def test_preticked_matches_equal_or_prefix_and_slash_parts(world):
    _site, _g, reader, reader2, lens = world
    got = tl.preticked("Card Readers", [reader, reader2, lens])
    assert got == {reader.pk, reader2.pk}
    assert tl.preticked("Lens / Camera", [reader, lens]) == {lens.pk}


def test_one_source_goes_to_every_ticked_class_in_task_order_and_inactive_is_skipped(world):
    site, _g, reader, reader2, lens = world
    monthly = Frequency.objects.get(months=6)
    parsed = parsed_of([
        ["Access", "Card Readers", "6 Monthly", "2", "Clean", "Yes"],
        ["Access", "Card Readers", "6 Monthly", "1", "Test read", "Yes"],
        ["Access", "Card Readers", "6 Monthly", "3", "Old task", "No"],
        ["Access", "Card Readers", "6 Monthly", "1", "Repeat number", "Yes"],
        ["Access", "Mystery", "6 Monthly", "1", "Nowhere", "Yes"],
        ["Access", "Card Readers", "Weekly", "1", "Odd frequency", "Yes"],
        ["Access", "Card Readers", "6 Monthly", "5", "", "Yes"],
    ])
    choices = tl.Choices({("access", "card readers"): {reader.pk, reader2.pk}, ("access", "mystery"): set()},
                         {"6 monthly": monthly.pk, "weekly": None})
    p = tl.build_preview(parsed, choices, [site])
    assert [(pl.class_id, pl.tasks, pl.status) for pl in p.plans] == [
        (reader.pk, ["Test read", "Clean"], "new"), (reader2.pk, ["Test read", "Clean"], "new")]
    assert p.inactive == 1 and [d[0] for d in p.duplicates] == [5]
    assert sorted(why.split(" ")[0] for _n, why in p.left_out) == ["asset", "frequency", "no"]
    assert library.list_task_lists([reader.pk], site.pk) == []  # preview wrote nothing


def test_apply_new_unchanged_and_replace(world):
    site, _g, reader, *_ = world
    monthly = Frequency.objects.get(months=6)
    choices = tl.Choices({("access", "card readers"): {reader.pk}}, {"6 monthly": monthly.pk})
    rows = [["Access", "Card Readers", "6 Monthly", "1", "One", "Yes"]]
    counts = tl.apply(tl.build_preview(parsed_of(rows), choices, [site]), replace=False)
    assert counts["new"] == 1
    again = tl.build_preview(parsed_of(rows), choices, [site])
    assert again.plans[0].status == "unchanged"
    assert tl.apply(again, False)["unchanged"] == 1
    changed = tl.build_preview(parsed_of([["Access", "Card Readers", "6 Monthly", "1", "Two", "Yes"]]), choices, [site])
    assert changed.plans[0].status == "replaces" and changed.plans[0].status_text == "replaces 1 tasks"
    assert tl.apply(changed, replace=False)["kept"] == 1
    assert library.list_task_lists([reader.pk], site.pk)[0]["tasks"] == ["One"]
    assert tl.apply(changed, replace=True)["replaced"] == 1
    assert library.list_task_lists([reader.pk], site.pk)[0]["tasks"] == ["Two"]


def test_choices_are_remembered_per_client(world):
    site, _g, reader, *_ = world
    monthly = Frequency.objects.get(months=6)
    parsed = parsed_of([["Access", "Card Readers", "6 Monthly", "1", "One", "Yes"]])
    tl.save_choices(site.client_id, parsed, tl.Choices({("access", "card readers"): {reader.pk}},
                                                        {"6 monthly": monthly.pk}))
    assert tl.saved_classes(site.client_id, "access", "CARD READERS") == {reader.pk}
    assert tl.saved_frequency(site.client_id, "6  monthly") == (True, monthly.pk)
    assert tl.saved_classes(site.client_id, "x", "y") is None and tl.saved_frequency(site.client_id, "z") == (False, None)
    tl.save_choices(site.client_id, parsed, tl.Choices({("access", "card readers"): set()}, {"6 monthly": None}))
    assert tl.saved_classes(site.client_id, "access", "card readers") == set()
    assert TaskImportMapping.objects.count() == 1 and TaskFrequencyMapping.objects.count() == 1


def test_screen_end_to_end(client, world):
    site, _g, reader, reader2, lens = world
    client.force_login(mk_user())
    data = workbook([HEAD, ["Access", "Card Readers", "6 Monthly", "1", "Test", "Yes"],
                     ["Access", "Card Readers", "Annual", "1", "Deep clean", "Yes"]])
    resp = client.post("/reference-import/task-lists/", {"client": site.client_id, "site": [site.pk],
                                                         "file": SimpleUploadedFile("jp.xlsx", data)})
    assert resp.status_code == 302
    url = resp["Location"]
    assert "Asset type" in client.get(url).content.decode()
    post = {"columns_posted": "1", "client": site.client_id, "site": [site.pk], "sheet": "Register", "heading_row": "1",
            "col_subsystem": "Sub-System", "col_asset_type": "Asset Type", "col_frequency": "Maintenance Type",
            "col_task_no": "TaskNo", "col_task_text": "Task Description", "col_active": "Active Task"}
    page = client.post(url, {**post, "action": "resolve"}).content.decode()
    assert "Card Readers" in page and "Frequencies" in page
    assert f'name="cls_0" value="{reader.pk}" checked' in page and f'name="cls_0" value="{lens.pk}" checked' not in page  # pre-ticked by name
    pick = {**post, "resolve_posted": "1", "freq_0": Frequency.objects.get(months=6).pk,
            "freq_1": Frequency.objects.get(months=12).pk, "cls_0": [reader.pk]}
    page = client.post(url, {**pick, "action": "preview"}).content.decode()
    assert "new" in page and "Card Reader" in page
    assert library.list_task_lists([reader.pk], site.pk) == []
    resp = client.post(url, {**pick, "action": "apply"})
    assert resp.status_code == 302
    assert "2 new lists" in client.get(resp["Location"]).content.decode()
    assert len(library.list_task_lists([reader.pk], site.pk)) == 2
    assert TaskImportMapping.objects.filter(client=site.client).count() == 1


def test_screen_needs_columns_and_sites(client, world):
    site, *_ = world
    client.force_login(mk_user())
    resp = client.post("/reference-import/task-lists/", {"client": site.client_id, "file": SimpleUploadedFile(
        "jp.xlsx", workbook([HEAD]))})
    assert "Choose at least one site" in resp.content.decode()
    resp = client.post("/reference-import/task-lists/", {"client": site.client_id, "site": [site.pk],
                                                         "file": SimpleUploadedFile("jp.xlsx", workbook([HEAD]))})
    page = client.post(resp["Location"], {"columns_posted": "1", "client": site.client_id, "site": [site.pk],
                                           "action": "preview"}).content.decode()
    assert tl.NEEDS in page


def test_result_without_an_import_goes_back_and_permission_is_needed(client):
    client.force_login(mk_user())
    assert client.get("/reference-import/task-lists/result/").status_code == 302
    client.force_login(get_user_model().objects.create_user("plain"))
    assert client.get("/reference-import/task-lists/").status_code == 403
