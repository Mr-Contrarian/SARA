"""The `.sarapack` file (stage 4d brief 1.1): a zip holding manifest.json, one JSON file per section under
`sections/`, and binary files under `files/`. Records are written by natural key, never by database id.

Reading is defensive: the zip may come from anywhere, so the names are checked against the manifest before
anything is read, and the sizes are limited while reading (not only as declared).
"""
import io
import json
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

import sara
from sara.core.packages import CLIENT, DEFINITIONS, LAYERS, PackageError

FORMAT_VERSION = 1
EXTENSION = ".sarapack"
MANIFEST = "manifest.json"
MAX_TOTAL = 50 * 1024 * 1024
MAX_FILE = 20 * 1024 * 1024


@dataclass
class Package:
    manifest: dict
    sections: dict = field(default_factory=dict)  # section key -> rows, in the manifest's order
    files: dict = field(default_factory=dict)  # name under files/ -> bytes

    @property
    def layer(self):
        return self.manifest["layer"]

    @property
    def scope(self):
        return self.manifest.get("scope")


def _section_name(key):
    return f"sections/{key}.json"


def _file_name(name):
    return f"files/{name}"


def _check_plain_name(name):
    """A name written or read under files/: one plain component, no traversal."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or name.startswith(".") or "\x00" in name:
        raise PackageError(f"'{name}' is not a usable file name inside a package.")


def _no_ids(value, where):
    """Natural keys only: a row that carries a database id is a provider bug, refused at export."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("id", "pk") or k.endswith("_id"):
                raise PackageError(f"{where}: a row carries the database id '{k}'. Packages use natural keys only.")
            _no_ids(v, where)
    elif isinstance(value, list):
        for v in value:
            _no_ids(v, where)


def write(*, layer, name, description, sections, labels=None, files=None, scope=None, created_by="", when=None):
    """The bytes of a package. `sections` is {key: rows} (order kept); `labels` {key: label}; `files` {name: bytes}."""
    if layer not in LAYERS:
        raise PackageError(f"Unknown package layer '{layer}'.")
    files = files or {}
    labels = labels or {}
    for fname in files:
        _check_plain_name(fname)
    for key, rows in sections.items():
        _no_ids(rows, key)
    when = when or datetime.now(timezone.utc)
    manifest = {
        "format": FORMAT_VERSION,
        "sara_version": sara.__version__,
        "layer": layer,
        "name": name,
        "description": description,
        "created_at": when.isoformat(timespec="seconds"),
        "created_by": created_by,
        "sections": {k: {"label": labels.get(k, k), "count": len(rows)} for k, rows in sections.items()},
        "files": sorted(files),
    }
    if scope:
        manifest["scope"] = scope
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(MANIFEST, json.dumps(manifest, indent=2, ensure_ascii=False))
        for key, rows in sections.items():
            zf.writestr(_section_name(key), json.dumps(rows, indent=2, ensure_ascii=False, sort_keys=True))
        for fname, data in files.items():
            zf.writestr(_file_name(fname), data)
    return buf.getvalue()


def _read_member(zf, info, limit):
    """The bytes of one member, refusing more than `limit` however large the zip says it is."""
    with zf.open(info) as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise PackageError(f"'{info.filename}' is larger than the {limit // (1024 * 1024)} MB a package file may be.")
    return data


def read(source):
    """Read and check a package from bytes or a file object. Raises PackageError with a message for the person."""
    data = source if isinstance(source, (bytes, bytearray)) else source.read()
    if len(data) > MAX_TOTAL:
        raise PackageError("The file is larger than the 50 MB a package may be.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise PackageError("This is not a SARA package file (it is not a zip).") from exc
    with zf:
        infos = {i.filename: i for i in zf.infolist() if not i.is_dir()}
        if MANIFEST not in infos:
            raise PackageError("This is not a SARA package file (no manifest.json).")
        if sum(i.file_size for i in infos.values()) > MAX_TOTAL:
            raise PackageError("The package unpacks to more than the 50 MB a package may hold.")
        try:
            manifest = json.loads(_read_member(zf, infos[MANIFEST], MAX_FILE).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise PackageError("The manifest is not readable.") from exc
        if not isinstance(manifest, dict) or not isinstance(manifest.get("format"), int):
            raise PackageError("The manifest has no format version.")
        if manifest["format"] > FORMAT_VERSION:
            raise PackageError(
                f"This package is format version {manifest['format']}; this SARA reads up to version "
                f"{FORMAT_VERSION}. Update SARA to import it.")
        if manifest["format"] < 1:
            raise PackageError("The manifest has an unusable format version.")
        if manifest.get("layer") not in LAYERS:
            raise PackageError("The manifest names no known layer (definitions or client).")
        sections_meta = manifest.get("sections")
        file_names = manifest.get("files", [])
        if not isinstance(sections_meta, dict) or not isinstance(file_names, list):
            raise PackageError("The manifest does not list its sections and files properly.")
        for fname in file_names:
            _check_plain_name(fname)
        allowed = {MANIFEST} | {_section_name(k) for k in sections_meta} | {_file_name(n) for n in file_names}
        for key in sections_meta:
            if not isinstance(key, str) or not key.replace("_", "").isalnum():
                raise PackageError(f"'{key}' is not a usable section key.")
        names = [i.filename for i in zf.infolist() if not i.is_dir()]
        if len(names) != len(set(names)):
            raise PackageError("The package lists the same name twice.")
        for n in names:
            if n not in allowed:
                raise PackageError(f"The package holds '{n}', which its manifest does not list.")
        sections, files = {}, {}
        for key in sections_meta:
            info = infos.get(_section_name(key))
            if info is None:
                raise PackageError(f"The manifest lists the section '{key}' but the file is missing.")
            try:
                rows = json.loads(_read_member(zf, info, MAX_FILE).decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise PackageError(f"The section '{key}' is not readable.") from exc
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                raise PackageError(f"The section '{key}' is not a list of rows.")
            sections[key] = rows
        for fname in file_names:
            info = infos.get(_file_name(fname))
            if info is None:
                raise PackageError(f"The manifest lists the file '{fname}' but it is missing.")
            files[fname] = _read_member(zf, info, MAX_FILE)
    return Package(manifest=manifest, sections=sections, files=files)


__all__ = ["Package", "write", "read", "FORMAT_VERSION", "EXTENSION", "CLIENT", "DEFINITIONS"]
