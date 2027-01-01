"""The uploaded file between screens: a temporary file named by a token in the page address (as completed_import).

Nothing is written to SARA until Apply."""
from __future__ import annotations

import re
import uuid

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

import sara.modules.register_import.api as reader

TOKEN = re.compile(r"^[0-9a-f]{32}$")


def _path(token):
    return f"reference_import/tmp/{token}.xlsx"


def store(request, upload) -> str:
    token = uuid.uuid4().hex
    default_storage.save(_path(token), ContentFile(upload.read()))
    request.session[f"ri:{token}"] = upload.name
    return token


def load(request, token):
    """(bytes, file name) or (None, "")."""
    name = request.session.get(f"ri:{token}")
    if not TOKEN.match(token or "") or not name or not default_storage.exists(_path(token)):
        return None, ""
    with default_storage.open(_path(token), "rb") as handle:
        return handle.read(), name


def drop(request, token):
    if TOKEN.match(token or ""):
        default_storage.delete(_path(token))
    request.session.pop(f"ri:{token}", None)


def check(upload) -> str:
    """"" when the upload is a readable workbook, else the message to show."""
    if upload is None:
        return "Choose the file (.xlsx or .xlsm)."
    try:
        reader.check_name(upload.name)
        reader.sheet_names(upload.read())
        upload.seek(0)
    except ValidationError as exc:
        return exc.messages[0]
    return ""


def sheets(data, requested):
    """Every sheet name, and the one to show: the requested sheet if it exists, else the first."""
    names = reader.sheet_names(data)
    return names, requested if requested in names else names[0]


def read(data, sheet, heading_row):
    """(SheetData or None, error text)."""
    try:
        return reader.read(data, sheet, heading_row), ""
    except ValidationError as exc:
        return None, exc.messages[0]


def to_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
