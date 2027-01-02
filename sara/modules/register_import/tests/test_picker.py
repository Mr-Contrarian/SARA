"""Stage 4a11 B: subsystem-then-class answers, pair aliases, blank subsystem."""
import pytest

from sara.core.models import Asset, AssetClass, AssetClassAlias, ClassGroup, ClassPairAlias
from sara.modules.register_import import importer, picker

from .test_held import imported  # noqa: F401
from .test_import import stage, world  # noqa: F401
from .test_resolve import row
from .test_screens import user_in

pytestmark = pytest.mark.django_db


@pytest.fixture
def fire(world):  # noqa: F811
    root = ClassGroup.objects.get(name="Fire")
    sub = ClassGroup.objects.create(name="Panels", parent=root)
    return {"root": root, "smoke": AssetClass.objects.get_or_create(group=root, name="Smoke detector")[0],
            "panel": AssetClass.objects.create(group=sub, name="Main panel")}


def test_class_map_labels_carry_the_group_path_and_cost_two_queries(fire, django_assert_num_queries):
    with django_assert_num_queries(2):
        subsystems, by_sub = picker.class_map()
    labels = dict(by_sub[fire["root"].pk])
    assert labels[fire["panel"].pk] == "Panels / Main panel" and labels[fire["smoke"].pk] == "Smoke detector"
    assert fire["root"] in subsystems


def test_resolve_shows_two_linked_lists_and_the_script_with_a_map(client, world, fire):  # noqa: F811
    run = stage(world, [row(cls="Other")])
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/resolve/").content.decode()
    assert 'name="c0_sub"' in page and 'name="c0_class"' in page and 'id="class-map"' in page
    assert "class_picker.js" in page and "style=" not in page
    assert "Show classes" in page  # the no-script button; the script hides it


def test_without_script_show_classes_fills_the_second_list_and_keeps_the_action(client, world, fire):  # noqa: F811
    run = stage(world, [row(cls="Other")])
    client.force_login(user_in("Coordinator"))
    page = client.post(f"/register-import/{run.pk}/resolve/", {
        "n_classes": 1, "c0_key": "cctv|other", "c0_text": "Other", "c0_action": "use", "c0_sub": fire["root"].pk,
        "pick": "c0"}).content.decode()
    assert f'<option value="{fire["panel"].pk}">Panels / Main panel</option>' in page
    assert f'<option value="{world["cam"].pk}"' not in page.split('name="c0_class"')[1].split("</select>")[0]
    assert '<option value="use" selected>' in page
    run.refresh_from_db()
    assert not run.answers.get("classes")  # nothing saved until a class is chosen


def test_any_subsystem_may_be_chosen_and_the_row_moves_to_it(client, world, fire):  # noqa: F811
    run = stage(world, [row(cls="Other", bc="X1")])
    client.force_login(user_in("Coordinator"))
    client.post(f"/register-import/{run.pk}/resolve/", {
        "n_classes": 1, "c0_key": "cctv|other", "c0_text": "Other", "c0_action": "use", "c0_sub": fire["root"].pk,
        "c0_class": fire["smoke"].pk})
    run.refresh_from_db()
    done = importer.run_import(run)
    asset = Asset.objects.get(pk=done.asset_ids[0])
    assert asset.asset_class == fire["smoke"] and asset.asset_class.group.root == fire["root"]
    plan = importer.plan_for(stage(world, [row(cls="Other")], run.answers))[1]
    assert plan.rows[0].subsystem_name == "Fire"


def test_pair_alias_is_keyed_on_subsystem_and_class_text(world, fire):  # noqa: F811
    ClassPairAlias.objects.create(asset_class=fire["smoke"], subsystem_text="CCTV", class_text="Other")
    run = stage(world, [row(b="B1", sub="CCTV", cls="Other"), row(b="B2", sub="Fire", cls="Other")])
    plan = importer.plan_for(run)[1]
    assert plan.rows[0].cls == fire["smoke"] and not plan.rows[0].held
    assert plan.rows[1].cls is None and plan.rows[1].held[0]["kind"] == "class"  # 'Other' elsewhere is not remapped


def test_pair_alias_wins_over_a_global_alias(world, fire):  # noqa: F811
    AssetClassAlias.objects.create(asset_class=world["cam"], alias="Other")
    ClassPairAlias.objects.create(asset_class=fire["smoke"], subsystem_text="Fire", class_text="Other")
    plan = importer.plan_for(stage(world, [row(b="B1", sub="Fire", cls="Other"), row(b="B2", sub="CCTV", cls="Other")]))[1]
    assert [r.cls for r in plan.rows] == [fire["smoke"], world["cam"]]  # global still works elsewhere


def test_a_pair_alias_is_unique_ignoring_case_and_spaces(fire):
    from django.core.exceptions import ValidationError
    ClassPairAlias.objects.create(asset_class=fire["smoke"], subsystem_text="CCTV", class_text="Other")
    with pytest.raises(ValidationError):
        ClassPairAlias.objects.create(asset_class=fire["smoke"], subsystem_text=" cctv ", class_text="other")
    ClassPairAlias.objects.create(asset_class=fire["smoke"], subsystem_text="", class_text="Other")  # blank is a pair too


def test_rows_with_a_blank_subsystem_are_answered_the_same_way(client, world, fire):  # noqa: F811
    run = stage(world, [row(b="B1", sub="", cls="Gizmo", bc="Z1")])
    client.force_login(user_in("Coordinator"))
    client.post(f"/register-import/{run.pk}/resolve/", {
        "n_classes": 1, "c0_key": "|gizmo", "c0_text": "Gizmo", "c0_action": "use", "c0_sub": fire["root"].pk,
        "c0_class": fire["smoke"].pk})
    run.refresh_from_db()
    assert run.answers["classes"]["|gizmo"]["class_id"] == fire["smoke"].pk
    done = importer.run_import(run)
    assert Asset.objects.get(pk=done.asset_ids[0]).asset_class == fire["smoke"]


def test_remembered_answer_is_a_pair_alias_with_the_typed_subsystem(world, fire):  # noqa: F811
    answers = {"classes": {"cctv|other": {"action": "use", "class_id": fire["smoke"].pk, "text": "Other"}}}
    importer.run_import(stage(world, [row(cls="Other")], answers))
    alias = ClassPairAlias.objects.get()
    assert (alias.subsystem_text.lower(), alias.class_text, alias.asset_class) == ("cctv", "Other", fire["smoke"])
    assert not AssetClassAlias.objects.exists()


def test_class_setup_page_lists_and_removes_pair_aliases(client, world, fire):  # noqa: F811
    alias = ClassPairAlias.objects.create(asset_class=fire["smoke"], subsystem_text="CCTV", class_text="Other")
    client.force_login(user_in("Admin"))
    url = "/class-library/class-tree/"
    page = client.get(f"{url}?panel={fire['smoke'].pk}").content.decode()
    assert "CCTV / Other" in page and "remove_pair_aliases" in page
    # saving the panel without ticking it keeps the alias
    client.post(url, {"_action": "panel", "pk": fire["smoke"].pk, "name": "Smoke detector", "billable": "on"})
    assert ClassPairAlias.objects.filter(pk=alias.pk).exists()
    client.post(url, {"_action": "panel", "pk": fire["smoke"].pk, "name": "Smoke detector", "billable": "on",
                      "remove_pair_aliases": [alias.pk]})
    assert not ClassPairAlias.objects.exists()
