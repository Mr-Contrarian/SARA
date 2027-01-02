from types import SimpleNamespace

from sara.modules.customer_reports import render


def _col(source, **kw):
    base = dict(value_map={}, output_type="text", fixed_text="", source_key=source, parts=None, join_with="",
                skip_blanks=False, remove_repeats=False)
    return SimpleNamespace(**{**base, **kw})


def test_sort_desc_and_numbers_by_value():
    rows = [{"n": 10}, {"n": 9}, {"n": 100}]
    out = render.sort_rows(rows, [{"source": "n", "desc": True}])
    assert [r["n"] for r in out] == [100, 10, 9]


def test_sort_text_ignores_case_and_blank_first():
    rows = [{"t": "b"}, {"t": ""}, {"t": "A"}]
    assert [r["t"] for r in render.sort_rows(rows, [{"source": "t"}])] == ["", "A", "b"]


def test_group_headings_and_total_row():
    layout = SimpleNamespace(sort=[], group_by="site_code", kind="service_summary")
    columns = [{"key": k, "heading": k, "column": _col(k)} for k in ("site_code", "serviced")]
    rows = [{"site_code": "A", "serviced": 2}, {"site_code": "A", "serviced": 3}, {"site_code": "B", "serviced": 4}]
    section = render.build_section(layout, columns, rows)
    assert [r[0] for r in section["rows"]] == ["A (2)", "A", "A", "B (1)", "B", "Total"]
    assert section["rows"][0][1] == 5 and section["rows"][-1][1] == 9
    assert section["bold"] == {0, 3, 5}
