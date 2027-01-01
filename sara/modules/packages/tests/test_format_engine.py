"""Package file format and the engine, with in-memory providers (stage 4d brief 5.1, 5.2)."""
import io
import json
import zipfile

import pytest

from sara.core import registry
from sara.core.models import AuditEntry
from sara.core.packages import CLIENT, DEFINITIONS, ImportFailure, PackageError, Provider
from sara.modules.packages import engine
from sara.modules.packages import format as fmt

pytestmark = pytest.mark.django_db


class Memory(Provider):
    """A section kept in a dict shared by the test."""

    layer = DEFINITIONS

    def __init__(self, key, store, depends=(), fail_on=None, layer=DEFINITIONS):
        self.key, self.label, self.store, self.depends, self.fail_on, self.layer = key, key.title(), store, depends, fail_on, layer
        self.written = []

    def export(self, scope=None):
        return [dict(v) for _, v in sorted(self.store.items())]

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        if row["name"] == self.fail_on:
            raise PackageError("cannot be stored")
        self.store[row["name"]] = dict(row)
        self.written.append(row["name"])


@pytest.fixture
def world(monkeypatch):
    stores = {"freq": {}, "classes": {}, "tasks": {}}
    provs = [Memory("freq", stores["freq"]), Memory("classes", stores["classes"]),
             Memory("tasks", stores["tasks"], depends=("classes", "freq")),
             Memory("site", {}, layer=CLIENT)]
    monkeypatch.setattr(registry, "package_providers", lambda: provs)
    return stores, {p.key: p for p in provs}


def make(sections, **kw):
    kw.setdefault("layer", DEFINITIONS)
    return fmt.write(name="Test", description="d", sections=sections, **kw)


# -- format ------------------------------------------------------------------------------------------------------
def test_round_trip_manifest_and_sections():
    data = make({"a": [{"name": "x", "v": 1}], "b": []}, labels={"a": "Aye"}, files={"t.xlsx": b"123"}, created_by="cal")
    pkg = fmt.read(data)
    m = pkg.manifest
    assert (m["format"], m["layer"], m["name"], m["created_by"]) == (1, "definitions", "Test", "cal")
    assert m["sections"] == {"a": {"label": "Aye", "count": 1}, "b": {"label": "b", "count": 0}}
    assert pkg.sections == {"a": [{"name": "x", "v": 1}], "b": []} and pkg.files == {"t.xlsx": b"123"}
    assert list(pkg.sections) == ["a", "b"] and m["sara_version"]


def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return buf.getvalue()


def _manifest(**over):
    m = {"format": 1, "layer": "definitions", "name": "n", "sections": {"a": {"label": "A", "count": 0}}, "files": []}
    m.update(over)
    return json.dumps(m)


def test_not_a_zip_and_no_manifest_refused():
    with pytest.raises(PackageError, match="not a zip"):
        fmt.read(b"hello")
    with pytest.raises(PackageError, match="no manifest"):
        fmt.read(_zip([("sections/a.json", "[]")]))


def test_newer_format_refused_with_message():
    with pytest.raises(PackageError, match="format version 2"):
        fmt.read(_zip([("manifest.json", _manifest(format=2)), ("sections/a.json", "[]")]))


def test_unknown_layer_refused():
    with pytest.raises(PackageError, match="layer"):
        fmt.read(_zip([("manifest.json", _manifest(layer="other")), ("sections/a.json", "[]")]))


@pytest.mark.parametrize("name", ["../evil.txt", "sections/../../evil.json", "extra.json", "/abs.json"])
def test_unlisted_or_traversal_names_refused(name):
    with pytest.raises(PackageError, match="does not list"):
        fmt.read(_zip([("manifest.json", _manifest()), ("sections/a.json", "[]"), (name, "x")]))


def test_traversal_in_manifest_file_names_refused():
    for bad in ("../x", "a/b", ".hidden", ""):
        with pytest.raises(PackageError):
            fmt.read(_zip([("manifest.json", _manifest(files=[bad])), ("sections/a.json", "[]")]))
    with pytest.raises(PackageError):
        make({"a": []}, files={"../x": b"1"})


def test_missing_section_or_file_refused():
    with pytest.raises(PackageError, match="file is missing"):
        fmt.read(_zip([("manifest.json", _manifest())]))
    with pytest.raises(PackageError, match="it is missing"):
        fmt.read(_zip([("manifest.json", _manifest(files=["f.bin"])), ("sections/a.json", "[]")]))


def test_duplicate_member_names_refused():
    with pytest.warns(UserWarning):
        data = _zip([("manifest.json", _manifest()), ("sections/a.json", "[]"), ("sections/a.json", "[]")])
    with pytest.raises(PackageError, match="twice"):
        fmt.read(data)


def test_section_must_be_a_list_of_objects():
    with pytest.raises(PackageError, match="list of rows"):
        fmt.read(_zip([("manifest.json", _manifest()), ("sections/a.json", "[1]")]))
    with pytest.raises(PackageError, match="not readable"):
        fmt.read(_zip([("manifest.json", _manifest()), ("sections/a.json", "{")]))


def test_size_limits(monkeypatch):
    monkeypatch.setattr(fmt, "MAX_FILE", 100)
    big = _zip([("manifest.json", _manifest()), ("sections/a.json", json.dumps([{"name": "x" * 500}]))])
    with pytest.raises(PackageError, match="larger than"):
        fmt.read(big)
    monkeypatch.setattr(fmt, "MAX_FILE", 20 * 1024 * 1024)
    monkeypatch.setattr(fmt, "MAX_TOTAL", 200)
    with pytest.raises(PackageError, match="50 MB"):
        fmt.read(big)


def test_declared_size_is_not_trusted(monkeypatch):
    """The read stops at the limit whatever the zip header says."""
    monkeypatch.setattr(fmt, "MAX_FILE", 50)
    monkeypatch.setattr(fmt, "MAX_TOTAL", 10_000_000)
    data = _zip([("manifest.json", _manifest()), ("sections/a.json", "[" + "1," * 100 + "1]")])
    with pytest.raises(PackageError):
        fmt.read(data)


def test_natural_keys_only_on_write():
    for row in ({"id": 3}, {"group_id": 3}, {"x": {"pk": 1}}, {"x": [{"class_id": 1}]}):
        with pytest.raises(PackageError, match="natural keys"):
            make({"a": [row]})


# -- engine ------------------------------------------------------------------------------------------------------
def test_duplicate_section_keys_refused(monkeypatch):
    dup = [Memory("k", {}), Memory("k", {})]
    monkeypatch.setattr(registry, "package_providers", lambda: dup)
    # the real registry function does the check; call it with CORE_PROVIDERS patched
    monkeypatch.undo()
    from sara.core import packages
    monkeypatch.setattr(packages, "CORE_PROVIDERS", [Memory("k", {}), Memory("k", {})])
    with pytest.raises(ValueError, match="share the section key"):
        registry.package_providers()


def test_dependencies_are_added_with_a_note_and_ordered(world):
    keys, notes = engine.with_dependencies(["tasks"])
    assert keys == ["freq", "classes", "tasks"]
    assert sorted(notes) == [("classes", "tasks"), ("freq", "tasks")]
    with pytest.raises(PackageError, match="no package section"):
        engine.with_dependencies(["nope"])


def test_dependency_cycle_refused(monkeypatch):
    provs = [Memory("a", {}, depends=("b",)), Memory("b", {}, depends=("a",))]
    monkeypatch.setattr(registry, "package_providers", lambda: provs)
    with pytest.raises(PackageError, match="depend on each other"):
        engine.order(["a", "b"])


def test_build_adds_dependencies_and_refuses_client_sections_in_definitions(world):
    stores, _ = world
    stores["freq"]["6M"] = {"name": "6M", "months": 6}
    pkg = fmt.read(engine.build(["tasks"], name="P"))
    assert list(pkg.sections) == ["freq", "classes", "tasks"]
    assert pkg.sections["freq"] == [{"name": "6M", "months": 6}]
    with pytest.raises(PackageError, match="client setup"):
        engine.build(["site"], name="P")
    assert fmt.read(engine.build(["site"], name="P", layer=CLIENT, scope={"client": "C1"})).scope == {"client": "C1"}


def test_preview_new_same_clash_with_differing_values(world):
    stores, _ = world
    stores["freq"]["1M"] = {"name": "1M", "months": 1}
    stores["freq"]["3M"] = {"name": "3M", "months": 3}
    pkg = fmt.read(make({"freq": [
        {"name": "1M", "months": 1}, {"name": "3M", "months": 4}, {"name": "6M", "months": 6}]}))
    [sec] = engine.preview(pkg)
    assert (sec["new"], sec["same"], sec["clash"]) == (1, 1, 1)
    by = {r["key"]: r for r in sec["rows"]}
    assert by["1M"]["status"] == "same" and by["6M"]["status"] == "new"
    assert by["3M"]["status"] == "clash" and by["3M"]["diff"] == [{"field": "months", "mine": "3", "file": "4"}]


def test_apply_adds_new_keeps_mine_by_default_and_uses_file_when_chosen(world):
    stores, _ = world
    stores["freq"]["3M"] = {"name": "3M", "months": 3}
    pkg = fmt.read(make({"freq": [{"name": "3M", "months": 4}, {"name": "6M", "months": 6}]}))
    [res] = engine.apply(pkg)
    assert (res["new"], res["kept"], res["updated"]) == (1, 1, 0)
    assert stores["freq"]["3M"]["months"] == 3 and "6M" in stores["freq"]
    [res] = engine.apply(pkg, choices={"freq": {"3M": "file"}})
    assert (res["updated"], res["same"]) == (1, 1) and stores["freq"]["3M"]["months"] == 4
    stores["freq"]["3M"]["months"] = 3
    engine.apply(pkg, choices={"freq": {"*": "file"}})
    assert stores["freq"]["3M"]["months"] == 4


def test_nothing_is_deleted(world):
    stores, _ = world
    stores["freq"]["9M"] = {"name": "9M", "months": 9}
    engine.apply(fmt.read(make({"freq": [{"name": "6M", "months": 6}]})), choices={"freq": {"*": "file"}})
    assert set(stores["freq"]) == {"9M", "6M"}


def test_apply_runs_dependencies_first_and_pulls_in_file_sections(world):
    stores, provs = world
    pkg = fmt.read(make({"freq": [{"name": "1M", "months": 1}], "classes": [{"name": "C"}], "tasks": [{"name": "T"}]}))
    res = engine.apply(pkg, selected=["tasks"])
    assert [r["key"] for r in res] == ["freq", "classes", "tasks"]
    assert set(stores["tasks"]) == {"T"} and set(stores["freq"]) == {"1M"}


def test_one_audit_entry_per_section_with_counts(world):
    pkg = fmt.read(make({"freq": [{"name": "1M", "months": 1}], "classes": [{"name": "C"}, {"name": "D"}]}))
    engine.apply(pkg)
    entries = {e.object_id: e for e in AuditEntry.objects.filter(model=engine.AUDIT_MODEL)}
    assert set(entries) == {"freq", "classes"}
    assert entries["classes"].after["new"] == 2 and entries["classes"].after["package"] == "Test"


def test_failed_row_rolls_back_and_names_the_row(world):
    stores, provs = world
    provs["tasks"].fail_on = "bad"
    pkg = fmt.read(make({"freq": [{"name": "1M", "months": 1}], "tasks": [{"name": "ok"}, {"name": "bad"}]}))
    audit_before = AuditEntry.objects.count()
    with pytest.raises(ImportFailure, match=r"Tasks, row 'bad': cannot be stored"):
        engine.apply(pkg)
    from django.db import transaction
    # the in-memory stores are not transactional; what must roll back is the audit trail of the database
    assert AuditEntry.objects.count() == audit_before
    assert transaction.get_connection().in_atomic_block  # the test transaction is intact


def test_unknown_section_is_reported_in_preview_and_refused_in_apply(world):
    pkg = fmt.read(make({"mystery": [{"name": "x"}]}))
    [sec] = engine.preview(pkg)
    assert sec["known"] is False and sec["count"] == 1
    with pytest.raises(PackageError, match="does not know"):
        engine.apply(pkg)


def test_duplicate_row_in_file_refused(world):
    pkg = fmt.read(make({"freq": [{"name": "1M"}, {"name": "1M"}]}))
    with pytest.raises(PackageError, match="twice"):
        engine.preview(pkg)
