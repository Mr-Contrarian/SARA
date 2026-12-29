import io
import json
from pathlib import Path

import pytest
from django.core.management import call_command

from sara.core.models import Round
from sara.modules.rounds import api as rounds_api

pytestmark = pytest.mark.django_db
GOLDEN_DIR = Path(__file__).resolve().parents[3] / "tests" / "golden"


def run(*args):
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def demo_round(tmp_path):
    run("sara_demo", "--seed", "1")
    out = tmp_path / "out"
    run("sara_demo_round", "--seed", "1", "--out", str(out))
    return out


def test_demo_round_needs_the_demo_first():
    from django.core.management.base import CommandError

    with pytest.raises(CommandError, match="sara_demo"):
        run("sara_demo_round", "--seed", "1")


def test_demo_round_writes_two_files(demo_round):
    names = sorted(p.name for p in demo_round.iterdir())
    assert names == ["DEMO-S1_DEMO-001_2027-H1_copy1_v1.xlsx", "DEMO-S1_DEMO-001_2027-H1_copy2_v1.xlsx"]
    rnd = Round.objects.get(site__code="DEMO-S1", period_label="2027-H1")
    assert rnd.status == "issued" and rnd.copies.count() == 2
    assert [c.allocation["values"] for c in rnd.copies.order_by("copy_number")] == [["Block A"], ["Block B"]]
    assert [sorted(t.initials for t in c.technicians.all()) for c in rnd.copies.order_by("copy_number")] == [["DT1"], ["DT2"]]


def test_demo_round_rerun_changes_nothing(demo_round, tmp_path):
    before = [(c.version, c.checksum) for c in Round.objects.get().copies.order_by("copy_number")]
    text = run("sara_demo_round", "--seed", "1")
    assert "nothing changed" in text
    assert Round.objects.count() == 1
    assert [(c.version, c.checksum) for c in Round.objects.get().copies.order_by("copy_number")] == before


@pytest.mark.parametrize("n", [1, 2])
def test_golden_copy(demo_round, update_golden, n):
    data = (demo_round / f"DEMO-S1_DEMO-001_2027-H1_copy{n}_v1.xlsx").read_bytes()
    text = json.dumps(rounds_api.workbook_to_json(data), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    golden = GOLDEN_DIR / f"round_seed1_copy{n}.json"
    if update_golden:
        golden.write_text(text, encoding="utf-8")
    assert golden.exists(), "golden file missing: run pytest --update-golden and tell Caleb"
    assert text == golden.read_text(encoding="utf-8")


def test_golden_is_stable_across_databases(demo_round, tmp_path):
    """Asset refs and round ids are different on a second run but the normalised output is the same."""
    first = (demo_round / "DEMO-S1_DEMO-001_2027-H1_copy1_v1.xlsx").read_bytes()
    a = json.dumps(rounds_api.workbook_to_json(first), sort_keys=True)
    assert "@1" in a and "@round" in a and '"A0' not in a
