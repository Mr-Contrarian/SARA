"""Choosing and saving a client's column mapping (stage 4a4 brief 2.3)."""
from django.core.exceptions import ValidationError
from django.db import transaction

from sara.core.models import Field

from .models import BARCODE_CHOICES, NEEDS_LEVEL1_AND_CLASS, NEEDS_SUBSTITUTE_COLUMN, SINGLE_TARGETS, ImportColumn, ImportMapping, valid_target

DEFAULT_TARGET = "ignore"
TARGET_LABELS = {
    "level1": "Level 1", "level2": "Level 2", "level3": "Level 3", "level4": "Level 4",
    "subsystem": "Subsystem", "class": "Class", "client_group_code": "Client group code",
    "client_class_code": "Client class code", "rate_variant": "Rate variant", "ignore": "Ignore",
}


def target_choices():
    """[(target, label)] for the picker: the fixed targets, then one `field:<key>` per active field."""
    out = [(t, TARGET_LABELS[t]) for t in (*SINGLE_TARGETS, "ignore")]
    out += [(f"field:{f.key}", f"Field: {f.label}") for f in Field.objects.filter(active=True).order_by("label")]
    return out


def find_mapping(client, headings):
    """The first saved mapping of the client (by name) that is usable and whose every mapped heading is in
    `headings`; None when there is none. Matching is by heading text only."""
    present = set(headings)
    for mapping in client.import_mappings.prefetch_related("columns"):
        used = {c.heading for c in mapping.mapped_columns()}
        if used and used <= present and mapping.is_usable():
            return mapping
    return None


def prepick(headings):
    """{heading: target} for a new mapping: a heading whose text equals a target's label (trimmed, case-blind)
    picks it, each target once; everything else is `ignore` (4a5-2 brief 3.2)."""
    by_text = {}
    for target, label in target_choices():
        if target != DEFAULT_TARGET:
            by_text.setdefault(label.strip().lower(), target)
            by_text.setdefault(label.strip().lower().removeprefix("field:").strip(), target)
    out, used = {}, set()
    for h in headings:
        target = by_text.get(h.strip().lower(), DEFAULT_TARGET)
        if target in used:
            target = DEFAULT_TARGET
        used.add(target)
        out[h] = target
    return out


def default_assignments(headings, mapping=None):
    """{heading: target} for the map screen: the mapping's own targets, `ignore` for everything else; a new
    mapping (none given) is pre-picked by heading text."""
    if mapping is None:
        return prepick(headings)
    known = {c.heading: c.target for c in mapping.columns.all()}
    return {h: known.get(h, DEFAULT_TARGET) for h in headings}


@transaction.atomic
def save_mapping(client, name, heading_row, gap_text, assignments, mapping=None, *,
                 repeated_barcodes="blank", substitute_column=""):
    """Create the client's mapping `name`, or update `mapping` (same client). `assignments` is
    {heading: target}. `repeated_barcodes` is `blank` (4a12 default), `refuse` or `substitute`; `substitute` needs `substitute_column`,
    one of the mapped (not ignored) headings. Raises ValidationError with one message per problem; nothing is
    saved then."""
    name = (name or "").strip()
    errors = []
    if not name:
        errors.append("Name the mapping.")
    elif client.import_mappings.filter(name__iexact=name).exclude(pk=getattr(mapping, "pk", None)).exists():
        errors.append(f"This client already has a mapping named '{name}'.")
    if not isinstance(heading_row, int) or heading_row < 1:
        errors.append("The heading row must be 1 or more.")
    active = set(Field.objects.filter(active=True).values_list("key", flat=True))
    seen = {}
    for heading, target in assignments.items():
        if not valid_target(target):
            errors.append(f"'{target}' is not a target (heading '{heading}').")
        elif target.startswith("field:") and target[6:] not in active:
            errors.append(f"Field '{target[6:]}' is not an active field (heading '{heading}').")
        elif target != "ignore" and not target.startswith("field:"):
            if target in seen:
                errors.append(
                    f"{TARGET_LABELS[target]} is mapped to both '{seen[target]}' and '{heading}'; map it once."
                )
            seen[target] = heading
    if "level1" not in seen or "class" not in seen:
        errors.append(NEEDS_LEVEL1_AND_CLASS)
    substitute_column = (substitute_column or "").strip()
    if repeated_barcodes not in BARCODE_CHOICES:
        errors.append(f"'{repeated_barcodes}' is not a way to treat repeated barcodes.")
    elif repeated_barcodes == "substitute" and (
            not substitute_column or assignments.get(substitute_column, "ignore") == "ignore"):
        errors.append(NEEDS_SUBSTITUTE_COLUMN)
    if errors:
        raise ValidationError(errors)
    if mapping is None:
        mapping = ImportMapping(client=client)
    mapping.name, mapping.heading_row, mapping.gap_text = name, heading_row, gap_text or "-"
    mapping.repeated_barcodes = repeated_barcodes
    mapping.substitute_column = substitute_column if repeated_barcodes == "substitute" else ""
    mapping.full_clean(exclude=["client"])
    mapping.save()
    mapping.columns.all().delete()
    for heading, target in assignments.items():
        ImportColumn.objects.create(mapping=mapping, heading=heading, target=target)
    return mapping
