"""Public api of customer_reports (stage 4a3). Nothing but the demo imports this module (brief 10.9)."""
from __future__ import annotations

import re

from django.db import transaction

from . import filler, rows
from .errors import FillRefused
from .models import CustomerTemplate, TemplateFill

__all__ = ["fill", "file_name", "delete_client_templates", "FillRefused"]


def file_name(template: CustomerTemplate, name_parts: tuple[str, str]) -> str:
    """`<template name>_<site code or client code>_<period or date>.xlsx`, spaces and `/` to `-`."""
    stem = "_".join([template.name, *[p for p in name_parts if p]])
    return re.sub(r"[ /]", "-", stem) + ".xlsx"


def fill(template_id: int, scope: dict, user=None) -> tuple[bytes, dict]:
    """Fill the customer's template from the scope; returns (xlsx bytes, fill report).

    Scope per kind: round_handover {round_id}; asset_register {site_id, contract_id=None};
    defects {site_id, contract_id=None, group_id=None, building='', status='open', max_rank=None};
    billing {round_id}. Raises FillRefused with a message fit to show.
    """
    template = CustomerTemplate.objects.select_related("client").filter(pk=template_id).first()
    if template is None:
        raise FillRefused("That template does not exist.")
    data = rows.build(template.kind, scope)
    if data.client_id != template.client_id:
        raise FillRefused("The template belongs to another client than the scope.")
    blob, report = filler.fill_template(template, data)
    report["file_name"] = file_name(template, data.name_parts)
    with transaction.atomic():
        TemplateFill.objects.create(
            template=template, template_version=template.version, user=user if getattr(user, "pk", None) else None,
            scope=scope, report=report)
    return blob, report


def delete_client_templates(client_id: int) -> int:
    """Delete a client's templates with their files (demo reset); returns how many."""
    count = 0
    for template in CustomerTemplate.objects.filter(client_id=client_id):
        file = template.file
        template.delete()
        if file:
            file.delete(save=False)
        count += 1
    return count
