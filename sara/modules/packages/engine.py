"""Build, preview and apply packages through the providers in the registry (stage 4d brief 1.2, 1.3).

Import rule: new rows are added; a clash is left alone unless the file's values are chosen for it; nothing is
deleted. The whole import is one transaction, with one audit entry per section carrying the counts; a row that
fails names itself and rolls everything back.
"""
from django.db import transaction

from sara.core import audit, registry
from sara.core.models import AuditEntry
from sara.core.packages import CLIENT, DEFINITIONS, PackageError

from . import format as fmt

AUDIT_MODEL = "package import"


def providers():
    """{section key: provider} in registry order."""
    return {p.key: p for p in registry.package_providers()}


def order(keys, available=None):
    """`keys` ordered so that a section comes after the sections it depends on (registry order otherwise)."""
    provs = providers()
    wanted = set(keys)
    available = set(provs) if available is None else set(available)
    done, out = set(), []

    def visit(key, trail=()):
        if key in done or key not in wanted:
            return
        if key in trail:
            raise PackageError(f"The sections {' -> '.join(trail + (key,))} depend on each other.")
        for dep in provs[key].depends:
            if dep in wanted and dep in available:
                visit(dep, trail + (key,))
        done.add(key)
        out.append(key)

    for key in provs:
        visit(key)
    return out


def with_dependencies(keys):
    """(ordered keys, notes): the chosen sections plus everything they refer to. A note is (added, needed by)."""
    provs = providers()
    for key in keys:
        if key not in provs:
            raise PackageError(f"There is no package section '{key}'.")
    wanted, notes = set(keys), []
    frontier = list(keys)
    while frontier:
        key = frontier.pop()
        for dep in provs[key].depends:
            if dep not in wanted:
                wanted.add(dep)
                notes.append((dep, key))
                frontier.append(dep)
    notes.sort()
    return order(wanted), notes


def build(keys, *, name, description="", layer=DEFINITIONS, scope=None, created_by=""):
    """The bytes of a package of these sections (their dependencies are added). `scope` is {"client": code}."""
    provs = providers()
    ordered, _ = with_dependencies(keys)
    if layer == DEFINITIONS:
        bad = [k for k in ordered if provs[k].layer != DEFINITIONS]
        if bad:
            raise PackageError(f"'{bad[0]}' is client setup; it cannot go in a definitions package.")
    sections, labels, files = {}, {}, {}
    for key in ordered:
        prov = provs[key]
        sections[key] = prov.export(scope if prov.layer == CLIENT else None)
        labels[key] = prov.label
        export_files = getattr(prov, "export_files", None)
        if export_files:
            files.update(export_files(scope))
    return fmt.write(
        layer=layer, name=name, description=description, sections=sections, labels=labels, files=files,
        scope=scope, created_by=created_by)


def _install(package):
    return {"scope": package.scope, "files": package.files}


def preview(package):
    """One dict per section of the file, in dependency order:
    {"key", "label", "known", "rows": [...], "new", "same", "clash"} (rows as Provider.preview gives them)."""
    provs = providers()
    install = _install(package)
    out = []
    known = order([k for k in package.sections if k in provs], available=package.sections)
    # a section this install does not know is listed last, in file order, and cannot be applied
    for key in known + [k for k in package.sections if k not in provs]:
        prov = provs.get(key)
        meta = package.manifest["sections"][key]
        if prov is None:
            out.append({"key": key, "label": meta.get("label", key), "known": False, "rows": [], "new": 0,
                        "same": 0, "clash": 0, "count": len(package.sections[key]), "layer": ""})
            continue
        rows = prov.preview(package.sections[key], install)
        out.append({
            "key": key, "label": prov.label, "known": True, "rows": rows, "layer": prov.layer,
            "count": len(rows), **{s: sum(1 for r in rows if r["status"] == s) for s in ("new", "same", "clash")},
        })
    # a section the install does not know sorts last, in file order
    return out


def apply(package, selected=None, choices=None, user=None):
    """Apply the chosen sections (default: all) with `choices` {section: {row key or "*": "file" | "mine"}}.

    Sections the chosen ones depend on that are in the file are applied too (added rows only, unless chosen).
    Returns [{"key", "label", "new", "updated", "kept", "same"}]. Raises PackageError (ImportFailure for a row)
    and leaves the database as it was."""
    provs = providers()
    choices = choices or {}
    keys = list(package.sections) if selected is None else list(selected)
    for key in keys:
        if key not in package.sections:
            raise PackageError(f"The file has no section '{key}'.")
        if key not in provs:
            raise PackageError(f"This SARA does not know the section '{key}' ({package.manifest['sections'][key].get('label', key)}).")
    wanted = set(keys)
    frontier = list(keys)
    while frontier:
        for dep in provs[frontier.pop()].depends:
            if dep in package.sections and dep not in wanted:
                wanted.add(dep)
                frontier.append(dep)
    install = _install(package)
    results = []
    with transaction.atomic(), audit.single_entry():
        for key in order(wanted, available=package.sections):
            prov = provs[key]
            counts = prov.apply(package.sections[key], choices.get(key), install)
            AuditEntry.objects.create(
                user=user if getattr(user, "is_authenticated", False) else None,
                action=AuditEntry.Action.CREATE, model=AUDIT_MODEL, object_id=key,
                after={"package": package.manifest.get("name", ""), "section": key, **counts})
            results.append({"key": key, "label": prov.label, **counts})
    return results
