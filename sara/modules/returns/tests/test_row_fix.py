"""Stage 4a5-1e sections 1 and 2: fix rows on the review page (fictional data)."""
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import override_settings

from sara.core.models import AuditEntry, ClassGroup, Field
from sara.modules.returns import api
from sara.modules.returns.models import ReturnException, ReturnRow
from sara.modules.returns.tests.test_api import W

pytestmark = pytest.mark.django_db
TODAY = date.today()
FAIL = {"result": "Fail - defect raised", "tech_initials": "DT1", "date_serviced": TODAY,
        "defect_description": "bent", "defect_severity": "Critical"}
LABOUR_MSG = "Labour required is required, or set Needs inspection to Yes."


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        amps = Field.objects.create(key="t_amps", label="Amps", type=Field.Type.NUMBER, order=200,
                                    audience=Field.Audience.CUSTOMER)
        amps.applies_to_groups.set(ClassGroup.objects.filter(parent__isnull=True))
        yield W()


def row_of(w, index):
    return ReturnRow.objects.get(return_ref_id=w.ret, asset__asset_ref=w.refs[index])


def open_kinds(w):
    return sorted((e["kind"], e["message"].split(": ", 1)[1]) for e in api.review(w.ret)["exceptions"]
                  if not e["resolution"])


def exc_of(w, index, kind="missing_required"):
    return ReturnException.objects.get(return_ref_id=w.ret, row=row_of(w, index), kind=kind)


def test_correct_row_fills_a_value_and_clears_the_exception(w):
    w.stage([(w.refs[0], FAIL)])
    assert ("missing_required", LABOUR_MSG) in open_kinds(w)
    row = row_of(w, 0)
    assert api.correct_row(row.pk, {"defect_labour": " 2 hours "}, w.user) == 1
    row.refresh_from_db()
    assert row.cells["defect_labour"] == "2 hours"
    assert ("missing_required", LABOUR_MSG) not in open_kinds(w)
    entry = AuditEntry.objects.get(model="returns.ReturnRow", object_id=str(row.pk), action="update",
                                   after={"defect_labour": "2 hours"})
    assert entry.before == {"defect_labour": ""} and entry.user == w.user
    # an empty value removes the key; an unchanged value is no change at all
    assert api.correct_row(row.pk, {"defect_labour": "2 hours"}, w.user) == 0
    assert api.correct_row(row.pk, {"defect_labour": ""}, w.user) == 1
    row.refresh_from_db()
    assert "defect_labour" not in row.cells and ("missing_required", LABOUR_MSG) in open_kinds(w)


def test_unknown_column_and_refusals_store_nothing(w):
    w.stage([(w.refs[0], {**FAIL, "defect_labour": "1 hour"})])
    row = row_of(w, 0)
    before = dict(row.cells)
    with pytest.raises(ValidationError, match=r"nope is not a column of this return\."):
        api.correct_row(row.pk, {"nope": "x"}, w.user)
    cases = [
        ({"t_amps": "lots"}, "Amps: not a number"),
        ({"defect_severity": "Enormous"}, "Defect severity: 'Enormous' is not a valid Defect severity."),
        ({"date_serviced": "yesterday"}, "Date serviced: 'yesterday' is not a valid Date serviced."),
        ({"result": "Maybe"}, "Result: 'Maybe' is not a valid Result."),
    ]
    for values, text in cases:
        with pytest.raises(ValidationError) as err:
            api.correct_row(row.pk, {**values, "defect_labour": "9 hours"}, w.user)
        assert any(text in m for m in err.value.messages), (text, err.value.messages)
        row.refresh_from_db()
        assert row.cells == before  # the good value beside the refused one is not stored either
    assert not AuditEntry.objects.filter(model="returns.ReturnRow", object_id=str(row.pk), action="update",
                                         after__defect_labour="9 hours").exists()
    assert api.correct_row(row.pk, {"t_amps": "12.5"}, w.user) == 1


def test_apply_to_similar_touches_only_look_alikes(w):
    w.stage([(w.refs[0], FAIL), (w.refs[1], FAIL), (w.refs[2], FAIL), (w.refs[3], FAIL),
             (w.refs[4], {**FAIL, "defect_needs_inspection": "No", "defect_labour": "1 hour"})])
    api.resolve(exc_of(w, 3).pk, "skip_row", w.user)  # a skipped row is left alone
    first = exc_of(w, 0)
    assert api.similar_count(first.pk) == 2
    assert api.correct_row(row_of(w, 0).pk, {"defect_labour": "3 hours"}, w.user, apply_to_similar_of=first.pk) == 3
    for i, want in enumerate(("3 hours", "3 hours", "3 hours", None, "1 hour")):
        assert row_of(w, i).cells.get("defect_labour") == want
    assert AuditEntry.objects.filter(model="returns.ReturnRow", action="update",
                                     after={"defect_labour": "3 hours"}).count() == 3


def test_a_refusal_on_one_look_alike_saves_nothing(w):
    w.stage([(w.refs[0], {**FAIL, "defect_severity": "Enormous"}), (w.refs[1], {**FAIL, "defect_severity": "Enormous"})])
    exc = exc_of(w, 0, "bad_value")
    with pytest.raises(ValidationError):
        api.correct_row(row_of(w, 0).pk, {"defect_severity": "Enormous2"}, w.user, apply_to_similar_of=exc.pk)
    assert api.correct_row(row_of(w, 0).pk, {"defect_severity": "Critical"}, w.user, apply_to_similar_of=exc.pk) == 2
    assert row_of(w, 1).cells["defect_severity"] == "Critical"


def test_mark_no_access_moves_the_description_and_clears_the_defect(w):
    w.stage([(w.refs[0], {**FAIL, "defect_description": "No access to cell", "tech_notes": "locked",
                          "defect_material": "key", "defect_plant": "ladder", "defect_needs_inspection": "No"}),
             (w.refs[1], {**FAIL, "defect_description": "  no ACCESS to cell "}),
             (w.refs[2], {**FAIL, "defect_description": "Something else"}),
             (w.refs[3], {"result": "Pass", "tech_initials": "DT1", "date_serviced": TODAY})])
    first = exc_of(w, 0)
    with pytest.raises(ValidationError, match=r"Only a failed row can be changed to no access\."):
        api.mark_no_access(row_of(w, 3).pk, w.user)
    assert api.mark_no_access(row_of(w, 0).pk, w.user, apply_to_similar_of=first.pk) == 2
    a, b, c = (row_of(w, i).cells for i in range(3))
    assert a["result"] == "Not tested - no access" and a["tech_notes"] == "locked; No access to cell"
    assert b["result"] == "Not tested - no access" and b["tech_notes"] == "no ACCESS to cell"
    assert not any(k in a or k in b for k in api.DEFECT_KEYS)
    assert c["result"] == "Fail - defect raised" and c["defect_description"] == "Something else"
    audit = AuditEntry.objects.get(model="returns.ReturnRow", object_id=str(row_of(w, 0).pk), action="update",
                                   after__result="Not tested - no access")
    assert set(audit.after) == {"result", "tech_notes", "defect_description", "defect_severity", "defect_material",
                                "defect_plant", "defect_needs_inspection"}
    assert audit.before["defect_description"] == "No access to cell"
    with pytest.raises(ValidationError, match="Only a failed row"):
        api.mark_no_access(row_of(w, 0).pk, w.user)  # already changed


def test_no_access_counts(w):
    w.stage([(w.refs[0], {**FAIL, "defect_description": "No access"}), (w.refs[1], {**FAIL, "defect_description": "no access"}),
             (w.refs[2], {**FAIL, "defect_description": "bent"})])
    counts = api.no_access_counts(w.ret)
    assert counts[exc_of(w, 0).pk] == 1 and counts[exc_of(w, 1).pk] == 1 and counts[exc_of(w, 2).pk] == 0


def test_staged_only(w):
    w.stage([(w.refs[0], FAIL)])
    row, exc = row_of(w, 0), exc_of(w, 0)
    api.reject(w.ret, w.user)
    with pytest.raises(ValidationError, match="already rejected"):
        api.correct_row(row.pk, {"defect_labour": "1"}, w.user)
    with pytest.raises(ValidationError, match="already rejected"):
        api.mark_no_access(row.pk, w.user, apply_to_similar_of=exc.pk)


def test_history_lines(w):
    w.stage([(w.refs[0], {**FAIL, "tech_notes": "locked"})])
    row = row_of(w, 0)
    api.correct_row(row.pk, {"defect_labour": "2 hours"}, w.user)
    api.mark_no_access(row.pk, w.user)
    lines = [h["text"] for h in api.row_history(w.ret)]
    n = row.row_number
    assert f"Row {n}: Labour required '(blank)' -> '2 hours'" in lines
    assert f"Row {n}: Result 'Fail - defect raised' -> 'Not tested - no access'" in lines
    assert f"Row {n}: Defect description 'bent' -> '(blank)'" in lines
    assert all(h["user"] == w.user.get_username() for h in api.row_history(w.ret))
