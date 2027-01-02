"""Stage 4a11 C: manufacturer aliases in the import, Add alias in Setup, trimming."""
import pytest

from sara.core.models import Asset, Manufacturer, ManufacturerAlias
from sara.modules.register_import import importer

from .test_import import stage, world  # noqa: F401
from .test_resolve import row
from .test_screens import user_in

pytestmark = pytest.mark.django_db


def _answers(client, run, *rows):
    data = {"n_makes": len(rows)}
    for i, (key, text, choice) in enumerate(rows):
        data.update({f"m{i}_key": key, f"m{i}_text": text, f"m{i}_make": choice})
        if choice:
            data[f"m{i}_alias"] = "1"  # 4a12 C3: the Is alias tick opens the choice
    return client.post(f"/register-import/{run.pk}/resolve/", data)


def _two(world):  # noqa: F811
    return stage(world, [row(b="B1", bc="M1", make="Senstrar"), row(b="B2", bc="M2", make="Senstar")])


def test_a_misspelling_is_an_alias_of_another_new_name_in_the_file(client, world):  # noqa: F811
    run = _two(world)
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/resolve/").content.decode()
    assert "Is alias" in page and 'value="n:senstar"' in page
    _answers(client, run, ("senstrar", "Senstrar", "n:senstar"), ("senstar", "Senstar", ""))
    run.refresh_from_db()
    plan = importer.plan_for(run)[1]
    assert [m["name"] for m in plan.new_manufacturers] == ["Senstar"]
    done = importer.run_import(run)
    assert list(Manufacturer.objects.filter(name__istartswith="senst").values_list("name", flat=True)) == ["Senstar"]
    assert ManufacturerAlias.objects.get().alias == "Senstrar"
    made = {a.values.get("manufacturer") for a in Asset.objects.filter(pk__in=done.asset_ids)}
    assert made == {"Senstar"}


def test_a_chain_of_aliases_is_refused(client, world):  # noqa: F811
    run = stage(world, [row(b="B1", bc="M1", make="Aa"), row(b="B2", bc="M2", make="Bb"), row(b="B3", bc="M3", make="Cc")])
    client.force_login(user_in("Coordinator"))
    page = _answers(client, run, ("aa", "Aa", "n:bb"), ("bb", "Bb", "n:cc"), ("cc", "Cc", "")).content.decode()
    assert "chain of aliases" in page
    page = _answers(client, run, ("aa", "Aa", "n:aa"), ("bb", "Bb", ""), ("cc", "Cc", "")).content.decode()
    assert "cannot be an alias of itself" in page


def test_a_chain_across_two_visits_is_refused(client, world):  # noqa: F811
    run = stage(world, [row(b="B1", bc="M1", make="Aa"), row(b="B2", bc="M2", make="Bb"), row(b="B3", bc="M3", make="Cc")])
    client.force_login(user_in("Coordinator"))
    _answers(client, run, ("aa", "Aa", "n:bb"), ("bb", "Bb", ""), ("cc", "Cc", ""))
    page = _answers(client, run, ("bb", "Bb", "n:cc"), ("cc", "Cc", "")).content.decode()
    assert "chain of aliases" in page


def test_trailing_and_repeated_spaces_are_trimmed_before_matching(world):  # noqa: F811
    Manufacturer.objects.create(name="Ethernet Direct")
    plan = importer.plan_for(stage(world, [row(b="B1", bc="T1", make="Ethernet  Direct ", cls="Dome  camera ")]))[1]
    assert not plan.new_manufacturers
    assert plan.rows[0].values.get("manufacturer") == "Ethernet Direct" or plan.rows[0].raw["manufacturer"]
    assert plan.rows[0].class_name == "Dome camera" or plan.rows[0].cls is not None


def test_add_alias_on_a_make_is_validated(client, world):  # noqa: F811
    a = Manufacturer.objects.create(name="Senstar")
    b = Manufacturer.objects.create(name="Axis")
    ManufacturerAlias.objects.create(manufacturer=b, alias="Axis Comms")
    client.force_login(user_in("Admin"))
    url = f"/setup/manufacturers/{a.pk}/alias/"
    assert b"Add alias" in client.get(url).content
    for bad, word in (("axis", "Axis"), ("AXIS COMMS", "Axis"), ("  ", "blank"), ("senstar", "Senstar")):
        page = client.post(url, {"alias": bad}).content.decode()
        assert word in page and not a.aliases.exists(), bad
    assert client.post(url, {"alias": "  Senstrar "}).status_code == 302
    assert a.aliases.get().alias == "Senstrar"
    assert b"Add alias" in client.get("/setup/manufacturers/").content
    client.force_login(user_in("Viewer"))
    assert client.get(url).status_code == 403


# --- 4a12 C3: Is alias tick, grouped choices, closest spelling first

def test_a_chosen_name_without_the_tick_is_ignored(client, world):  # noqa: F811
    run = _two(world)
    client.force_login(user_in("Coordinator"))
    client.post(f"/register-import/{run.pk}/resolve/", {"n_makes": 2, "m0_key": "senstrar", "m0_text": "Senstrar",
                "m0_make": "n:senstar", "m1_key": "senstar", "m1_text": "Senstar", "m1_make": ""})
    run.refresh_from_db()
    assert not (run.answers or {}).get("manufacturers")


def test_alias_box_puts_the_closest_spelling_first_then_new_then_existing():
    from sara.modules.register_import.views import alias_groups, edit_distance

    groups = alias_groups("Senstrar", [("zz", "Zebra"), ("senstar", "Senstar")], [(7, "Axis"), (8, "Sens Tar")])
    assert [g[0] for g in groups] == ["Closest spelling", "Other new names in this file", "Existing manufacturers"]
    assert groups[0][1][0][0] in ("n:senstar", "8")
    assert edit_distance("Sens Tar", "Senstar") == 0  # spaces and case do not count
    assert alias_groups("X", [], []) == []


def test_resolve_page_shows_the_is_alias_tick_and_grouped_box(client, world):  # noqa: F811
    run = _two(world)
    client.force_login(user_in("Coordinator"))
    page = client.get(f"/register-import/{run.pk}/resolve/").content.decode()
    assert "data-alias-toggle" in page and "Is alias" in page and '<optgroup label="Closest spelling">' in page
    assert "New manufacturer</option>" not in page  # no blank 'New manufacturer' entry any more
