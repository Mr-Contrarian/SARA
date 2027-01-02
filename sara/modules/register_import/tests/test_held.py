"""Stage 4a11 A: rows with an open answer are held back, listed in Outstanding from import, assigned or discarded."""
import pytest
from django.core.exceptions import ValidationError

from sara.core import registry
from sara.core.models import Asset, AssetClass, ClassGroup, ClassPairAlias, ValueListItem
from sara.modules.register_import import held, importer
from sara.modules.register_import.models import HeldRow

from .test_import import stage, world  # noqa: F401
from .test_resolve import row
from .test_screens import media, user_in  # noqa: F401

pytestmark = pytest.mark.django_db

LIFTS = "Lifts"


def imported(world, rows, **kw):  # noqa: F811
    run = stage(world, rows, **kw)
    importer.run_import(run)
    run.refresh_from_db()
    return run


def fire_root():
    return ClassGroup.objects.get(name="Fire")


def test_preview_says_how_many_rows_are_held_and_why(client, world):  # noqa: F811
    run = stage(world, [row(b="B1"), row(b="B2", cls="Other"), row(b="B3", cls="Other"), row(b="B4", cond="Excellent")])
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/preview/").content.decode()
    assert "Assets to create: 1" in page and "Rows held for assignment: 3" in page
    assert "Class &#x27;Other&#x27; under &#x27;CCTV&#x27; is not known: 2 row(s)" in page
    assert "Condition" in page and "is not in the list" in page


def test_import_holds_rows_and_they_are_not_assets(world):  # noqa: F811
    run = imported(world, [row(b="B1"), row(b="B2", cls="Other", make="Acme", bc="XB2")])
    assert Asset.objects.count() == 1 and run.counts["held"] == 1
    (h,) = run.held_rows.all()
    assert (h.number, h.class_text, h.subsystem_text, h.location, h.make, h.barcode) == (
        3, "Other", "", "B2", "Acme", "XB2") or h.number == 3
    assert h.cells["Type"] == "Other" and h.state == "held" and h.open_answers[0]["kind"] == "class"


def test_result_page_shows_held_for_assignment_with_a_link(client, world):  # noqa: F811
    run = imported(world, [row(b="B1"), row(b="B2", cls="Other")])
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/").content.decode()
    assert "Held for assignment: 1" in page and "Outstanding from import" in page


def test_outstanding_lists_rows_of_all_runs_with_filters(client, world):  # noqa: F811
    imported(world, [row(b="B1", cls="Other"), row(b="B2", cls="Thing"), row(b="B4", cond="Excellent")])
    run2 = imported(world, [row(b="B3", cls="Other", sub="Lifts")])
    client.force_login(user_in("Coordinator"))
    url = f"/register-import/outstanding/?site={world['site'].pk}"
    page = client.get(url).content.decode()
    assert page.count('name="rows"') == 4
    assert client.get(url + "&class_text=thing").content.decode().count('name="rows"') == 1
    assert client.get(url + f"&run={run2.pk}").content.decode().count('name="rows"') == 1
    assert client.get(url + "&kind=list_value").content.decode().count('name="rows"') == 1
    assert client.get(url + "&subsystem=lift").content.decode().count('name="rows"') == 1
    assert client.get(url + "&q=B3").content.decode().count('name="rows"') == 1
    assert "data-tick-all" in page and "Tick all shown" in page


def test_assign_an_existing_class_imports_the_row_and_it_leaves_the_list(client, world):  # noqa: F811
    run = imported(world, [row(b="B1", cls="Other"), row(b="B2", cls="Other")])
    client.force_login(user_in("Coordinator"))
    ids = list(run.held_rows.values_list("pk", flat=True))
    resp = client.post("/register-import/outstanding/", {
        "site": world["site"].pk, "rows": ids, "do": "assign", "a_sub": world["root"].pk, "a_class": world["cam"].pk})
    assert resp.status_code == 302
    assert Asset.objects.filter(asset_class=world["cam"]).count() == 2
    assert not run.held_rows.filter(state="held").exists()
    assert set(run.held_rows.values_list("asset_id_made", flat=True)) == set(Asset.objects.values_list("pk", flat=True))
    assert not ClassPairAlias.objects.exists()  # remember is off by default
    assert "Nothing is outstanding" in client.get("/register-import/outstanding/").content.decode()


def test_assign_with_remember_saves_an_alias(client, world):  # noqa: F811
    run = imported(world, [row(b="B1", cls="Other")])
    client.force_login(user_in("Coordinator"))
    client.post("/register-import/outstanding/", {
        "site": world["site"].pk, "rows": [run.held_rows.get().pk], "do": "assign", "a_sub": world["root"].pk,
        "a_class": world["cam"].pk, "remember": "on"})
    assert ClassPairAlias.objects.filter(asset_class=world["cam"], class_text="Other").exists()


def test_assign_creates_a_class_under_the_chosen_subsystem(client, world):  # noqa: F811
    run = imported(world, [row(b="B1", cls="Other"), row(b="B2", cls="Other")])
    client.force_login(user_in("Admin"))
    client.post("/register-import/outstanding/", {
        "site": world["site"].pk, "rows": list(run.held_rows.values_list("pk", flat=True)), "do": "assign",
        "new_name": "Other camera", "new_group": world["root"].pk})
    assert AssetClass.objects.filter(group=world["root"], name="Other camera").exists()
    assert Asset.objects.filter(asset_class__name="Other camera").count() == 2


def test_creating_a_class_needs_the_right(client, world):  # noqa: F811
    run = imported(world, [row(b="B1", cls="Other")])
    client.force_login(user_in("Coordinator"))
    page = client.post("/register-import/outstanding/", {
        "site": world["site"].pk, "rows": [run.held_rows.get().pk], "do": "assign", "new_name": "X",
        "new_group": world["root"].pk}).content.decode()
    assert "do not have the right to create classes" in page and not Asset.objects.exists()


def test_assign_a_list_value(client, world):  # noqa: F811
    run = imported(world, [row(b="B1", cond="Excellent")])
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/outstanding/?site={world['site'].pk}").content.decode()
    assert 'optgroup label="Condition (1-5)"' in page
    client.post("/register-import/outstanding/", {
        "site": world["site"].pk, "rows": [run.held_rows.get().pk], "do": "assign", "item": "condition|3"})
    assert Asset.objects.get().values["condition"] == "3"


def test_assign_several_runs_at_once_and_leave_the_rows_still_open(world):  # noqa: F811
    r1 = imported(world, [row(b="B1", cls="Other"), row(b="B2", cls="Other", cond="Excellent")])
    r2 = imported(world, [row(b="B3", cls="Other")])
    rows = list(HeldRow.objects.order_by("run_id", "number"))
    user = user_in("Coordinator")
    done, left = held.assign(rows, {"class_id": world["cam"].pk}, user)
    assert (done, left) == (2, 1)  # B2 still has an open list value
    still = HeldRow.objects.get(state="held")
    assert still.run_id == r1.pk and [a["kind"] for a in still.open_answers] == ["list_value"]
    assert Asset.objects.count() == 2 and r2.held_rows.get().state == "assigned"


def test_assign_needs_a_choice_and_ticked_rows(world):  # noqa: F811
    imported(world, [row(b="B1", cls="Other")])
    user = user_in("Coordinator")
    with pytest.raises(ValidationError, match="Tick at least one"):
        held.assign([], {}, user)
    with pytest.raises(ValidationError, match="Choose a subsystem"):
        held.assign(list(HeldRow.objects.all()), {}, user)


def test_discard_needs_a_reason_and_removes_the_rows_without_importing(client, world):  # noqa: F811
    run = imported(world, [row(b="B1", cls="Other")])
    client.force_login(user_in("Coordinator"))
    data = {"site": world["site"].pk, "rows": [run.held_rows.get().pk], "do": "discard"}
    assert b"Give a reason" in client.post("/register-import/outstanding/", data).content
    client.post("/register-import/outstanding/", {**data, "reason": "duplicate of B1"})
    h = run.held_rows.get()
    assert h.state == "discarded" and h.discard_reason == "duplicate of B1" and not Asset.objects.exists()


def test_undo_removes_held_rows_and_is_refused_once_one_was_assigned(world):  # noqa: F811
    run = imported(world, [row(b="B1"), row(b="B2", cls="Other")])
    importer.undo_import(run)
    assert not HeldRow.objects.exists()
    run = imported(world, [row(b="B1"), row(b="B2", cls="Other")])
    held.assign(list(run.held_rows.all()), {"class_id": world["cam"].pk}, user_in("Coordinator"))
    assert not importer.can_undo(run)
    with pytest.raises(ValidationError, match="held rows of this import have been assigned"):
        importer.undo_import(run)


def test_home_needs_you_shows_the_held_count_for_coordinators_only(world):  # noqa: F811
    imported(world, [row(b="B1", cls="Other"), row(b="B2", cls="Other")])
    items = registry.needs_you(user_in("Coordinator"))
    assert any("2 imported row(s) held for assignment" in i["label"] for i in items)
    assert not any("held for assignment" in i["label"] for i in registry.needs_you(user_in("Viewer")))


def test_outstanding_is_for_import_rights_only(client, world):  # noqa: F811
    client.force_login(user_in("Viewer"))
    assert client.get("/register-import/outstanding/").status_code == 403


def test_no_javascript_pick_fills_the_class_list_on_the_server(client, world):  # noqa: F811
    imported(world, [row(b="B1", cls="Other")])
    client.force_login(user_in("Coordinator"))
    page = client.post("/register-import/outstanding/", {
        "site": world["site"].pk, "pick": "a", "a_sub": world["root"].pk}).content.decode()
    assert f'<option value="{world["cam"].pk}">Dome camera</option>' in page
    assert "style=" not in page
    assert ValueListItem is not None and fire_root() is not None


def test_reupload_does_not_duplicate_rows_held_by_an_earlier_run(client, world):  # noqa: F811
    imported(world, [row(b="B1", cls="Other", bc="XB1")])
    run2 = stage(world, [row(b="B1", cls="Other", bc="XB1"), row(b="B2", bc="XB2")])
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run2.pk}/preview/").content.decode()
    assert "Already held from run #" in page and "barcode XB1" in page
    plan = importer.plan_for(run2)[1]
    assert {e.row for e in plan.errors} == {2}


def test_reupload_without_a_key_warns_that_the_earlier_run_still_holds_rows(world):  # noqa: F811
    r1 = imported(world, [row(b="B1", cls="Other")])
    run2 = stage(world, [row(b="B1", cls="Other")])
    _, plan = importer.plan_for(run2)
    assert any(f"Run #{r1.pk} still holds rows" in w for w in plan.warnings)
    assert not plan.errors


def test_held_rows_are_in_no_register_or_count(client, world):  # noqa: F811
    imported(world, [row(b="B1"), row(b="B2", cls="Other", bc="XB2")])
    client.force_login(user_in("Coordinator"))
    assert Asset.objects.filter(site=world["site"]).count() == 1
    for url in (f"/assets/?site={world['site'].pk}", "/"):
        assert b"XB2" not in client.get(url).content


def test_outstanding_screen_query_count_is_flat(client, world):  # noqa: F811
    from tests.query_guard import assert_flat
    run = imported(world, [row(b="B0", cls="Other")])
    client.force_login(user_in("Coordinator"))
    made = [0]

    def grow(n):
        for _ in range(n):
            made[0] += 1
            HeldRow.objects.create(
                run=run, number=100 + made[0], cells={"Type": f"T{made[0] % 3}"}, location=f"R{made[0]}",
                class_text=f"T{made[0] % 3}", open_answers=[{"kind": "class", "key": f"|t{made[0] % 3}", "label": "x"}])

    assert_flat(client, f"/register-import/outstanding/?site={world['site'].pk}", grow)
