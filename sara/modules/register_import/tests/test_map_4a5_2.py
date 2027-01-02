"""Stage 4a5-2 section 3: the register import map screen pre-picks by heading text and hides ignored columns."""
import pytest

from sara.modules.register_import import mapping as mp

from .test_resolve import HEAD, row
from .test_screens import staged, user_in, world, media  # noqa: F401

pytestmark = pytest.mark.django_db


def test_prepick_matches_label_text_once_and_leaves_the_rest_ignored():
    labels = dict((t, l) for t, l in mp.target_choices())
    first = next(t for t in labels if t not in ("ignore",))
    picks = mp.prepick([labels[first], f"  {labels[first].upper()} ", "Unheard of"])
    assert picks[labels[first]] == first
    assert picks[f"  {labels[first].upper()} "] == "ignore"  # a target is taken once
    assert picks["Unheard of"] == "ignore"


def test_a_new_mapping_is_prepicked_a_saved_one_keeps_its_own(world):  # noqa: F811
    assert mp.default_assignments(["Unheard of"]) == {"Unheard of": "ignore"}
    saved = mp.save_mapping(world["client"], "m", 1, "-", {h: "ignore" for h in HEAD} | {HEAD[0]: "level1", HEAD[1]: "class"})
    assert mp.default_assignments(HEAD, saved)[HEAD[0]] == "level1"


def test_ignored_columns_fold_away_but_still_post(client, world):  # noqa: F811
    client.force_login(user_in("Coordinator"))
    run = staged(world, [row()])
    html = client.get(f"/register-import/{run.pk}/map/").content.decode()
    import re
    found = re.search(r"Show (\d+) ignored column", html)
    assert found and 0 < int(found.group(1)) < len(HEAD)  # the headings that match a target are picked, the rest fold
    assert "<details>" in html and 'name="n" value="%d"' % len(HEAD) in html
    assert all(f'name="heading-{i}"' in html for i in range(len(HEAD)))  # ignored rows are in the form, folded
    shown = client.get(f"/register-import/{run.pk}/map/", {"hide_posted": "1"}).content.decode()
    assert "<details>" not in shown and f'name="target-{len(HEAD) - 1}"' in shown


def test_map_screen_offers_three_barcode_choices_with_a_help_line_each_blank_first(client, world):  # noqa: F811
    """4a12 B2: one line of help per option; a new mapping is pre-set to Leave blank."""
    client.force_login(user_in("Coordinator"))
    run = staged(world, [row()])
    html = client.get(f"/register-import/{run.pk}/map/").content.decode()
    from sara.modules.register_import.models import BARCODE_CHOICES

    for key, (label, help_line) in BARCODE_CHOICES.items():
        assert f'<option value="{key}"' in html and f"<strong>{label}:</strong> {help_line}" in html
    assert html.index('<option value="blank"') < html.index('<option value="refuse"') < html.index('<option value="substitute"')
    assert '<option value="blank" selected>' in html
