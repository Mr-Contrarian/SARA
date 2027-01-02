"""Stage 4a5-2 section 5: an unknown subsystem can be created in the resolve step; apply-to-all markup."""
import pytest

from sara.core.models import AssetClass, ClassGroup, ClientClassCode
from sara.modules.register_import import importer, resolve
from sara.modules.register_import.models import ImportRun

from .test_resolve import row, run, world  # noqa: F401
from .test_screens import staged, user_in

pytestmark = pytest.mark.django_db


def test_a_use_answer_maps_the_text_to_an_existing_subsystem(world):  # noqa: F811
    answers = {"subsystems": {"nope": {"action": "use", "group_id": world["root"].pk}}}
    plan = run(world, [row(sub="Nope")], answers)
    assert not plan.pending_subsystems and not plan.errors and plan.kept[0].class_id == world["cam"].pk


def test_a_create_answer_lets_classes_under_it_be_created_in_the_same_pass(world):  # noqa: F811
    created = {"subsystems": {"lifts": {"action": "create", "name": "Lifts"}}}
    plan = run(world, [row(sub="Lifts", cls="Detector")], created)
    assert not plan.pending_subsystems and plan.new_subsystems == [{"group_id": -1, "name": "Lifts", "rows": 0}]  # its row is held
    (pending,) = plan.pending_classes
    assert pending["group_ids"] == [-1] and len(plan.held_rows) == 1
    created["classes"] = {resolve.class_key("Lifts", "Detector"): {"action": "create", "name": "Detector", "group_id": -1}}
    plan = run(world, [row(sub="Lifts", cls="Detector"), row(b="B2", sub=" lifts ", cls="Detector")], created)
    assert plan.can_import and plan.new_subsystems[0]["rows"] == 2 and len(plan.new_subsystems) == 1
    assert plan.new_classes == [{"group_id": -1, "name": "Detector", "rows": 2}]


def test_the_import_makes_the_subsystem_once_then_its_class_and_assets(world):  # noqa: F811
    answers = {"subsystems": {"lifts": {"action": "create", "name": "Lifts"}},
               "classes": {resolve.class_key("Lifts", "Detector"): {"action": "create", "name": "Detector", "group_id": -1}}}
    run_ = staged(world, [row(sub="Lifts", cls="Detector", g="LIFT1"), row(b="B2", sub="lifts", cls="Detector", g="LIFT1")],
                  mapping=world["mapping"], answers=answers)
    importer.run_import(run_)
    groups = ClassGroup.objects.filter(parent__isnull=True, name__iexact="lifts")
    assert groups.count() == 1
    cls = AssetClass.objects.get(name="Detector")
    assert cls.group_id == groups.get().pk and ImportRun.objects.get(pk=run_.pk).asset_ids.__len__() == 2
    assert ClientClassCode.objects.filter(class_group=groups.get(), code="LIFT1").count() == 1


def test_an_existing_name_is_never_created_twice(world):  # noqa: F811
    answers = {"subsystems": {"cctv": {"action": "create", "name": "CCTV"}}}
    plan = run(world, [row(sub="cctv ")], answers)  # case-blind and trimmed: it is the existing subsystem
    assert not plan.pending_subsystems and not plan.new_subsystems and plan.kept[0].class_id == world["cam"].pk


def test_the_screen_offers_create_apply_to_all_and_saves_the_answer(client, world):  # noqa: F811
    client.force_login(user_in("Admin"))
    run_ = staged(world, [row(sub="Lifts", cls="Detector"), row(b="B2", sub="CCTV", cls="Unknown cam")],
                  mapping=world["mapping"])
    url = f"/register-import/{run_.pk}/resolve/"
    html = client.get(url).content.decode()
    assert "Create subsystem Lifts" in html and "Subsystems not known" in html
    assert 'data-apply-table="resolve-classes"' in html and 'id="resolve-classes"' in html
    assert html.count("Apply to all") >= 1
    resp = client.post(url, {"n_subsystems": "1", "s0_key": "lifts", "s0_text": "Lifts", "s0_action": "create"})
    assert resp.status_code == 302
    run_.refresh_from_db()
    assert run_.answers["subsystems"]["lifts"] == {"action": "create", "name": "Lifts", "text": "Lifts"}
    again = client.get(url).content.decode()
    assert "create subsystem &#x27;Lifts&#x27;" in again or "create subsystem 'Lifts'" in again
    assert "Lifts / Detector" in again or "Lifts" in again
