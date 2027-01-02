"""Register import records (stage 4a4 brief 1, with clarifications 9.5, 9.8, 9.9)."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower

from sara.core.models import Timestamped

LEVELS = ("level1", "level2", "level3", "level4")
SINGLE_TARGETS = (*LEVELS, "subsystem", "class", "client_group_code", "client_class_code", "rate_variant")
NEEDS_LEVEL1_AND_CLASS = "Map a column to Level 1 and one to Class."
NEEDS_SUBSTITUTE_COLUMN = "Choose the column whose value replaces a repeated barcode."


def valid_target(target: str) -> bool:
    return target == "ignore" or target in SINGLE_TARGETS or (target.startswith("field:") and len(target) > 6)


BARCODE_CHOICES = {
    "blank": ("Leave blank", "A missing barcode stays blank. Where rows share a barcode, the first keeps it and the others are left blank."),
    "refuse": ("Refuse", "A barcode on more than one row is an error on those rows."),
    "substitute": ("Substitute", "A repeated or missing barcode is replaced by the value in the substitute column."),
}


class ImportMapping(Timestamped):
    """A client's saved column mapping, reused for its next sites."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="import_mappings")
    name = models.CharField(max_length=150)
    heading_row = models.PositiveIntegerField(default=1)
    gap_text = models.CharField(max_length=60, default="-")
    repeated_barcodes = models.CharField(
        max_length=10, choices=[(k, v[0]) for k, v in BARCODE_CHOICES.items()], default="blank",
        help_text="What to do with a barcode that appears on more than one row (brief 12).")
    substitute_column = models.CharField(
        max_length=300, blank=True, default="",
        help_text="The file column whose value replaces a repeated or missing barcode.")

    class Meta:
        ordering = ["client__code", "name"]
        constraints = [models.UniqueConstraint(fields=["client", "name"], name="uniq_import_mapping_name")]

    def __str__(self):
        return self.name

    def clean(self):
        if self.heading_row is not None and self.heading_row < 1:
            raise ValidationError({"heading_row": "The heading row must be 1 or more."})
        if self.repeated_barcodes == "substitute" and not (self.substitute_column or "").strip():
            raise ValidationError({"substitute_column": NEEDS_SUBSTITUTE_COLUMN})

    def mapped_columns(self):
        """The columns that are not ignored, in order."""
        return [c for c in self.columns.all() if c.target != "ignore"]

    def is_usable(self) -> bool:
        """Level 1 and Class are both mapped."""
        have = {c.target for c in self.columns.all()}
        return "level1" in have and "class" in have


class ImportColumn(Timestamped):
    mapping = models.ForeignKey(ImportMapping, on_delete=models.CASCADE, related_name="columns")
    heading = models.CharField(max_length=300)
    target = models.CharField(max_length=80, default="ignore")

    class Meta:
        ordering = ["mapping_id", "id"]
        constraints = [
            models.UniqueConstraint(fields=["mapping", "heading"], name="uniq_import_column_heading"),
            models.UniqueConstraint(
                fields=["mapping", "target"],
                condition=~models.Q(target="ignore") & ~models.Q(target__startswith="field:"),
                name="uniq_import_column_target",
                violation_error_message="That target is already mapped to another column.",
            ),
        ]

    def __str__(self):
        return f"{self.heading} -> {self.target}"

    def clean(self):
        self.heading = (self.heading or "").strip()
        if not self.heading:
            raise ValidationError({"heading": "A heading cannot be blank."})
        if not valid_target(self.target or ""):
            raise ValidationError({"target": f"'{self.target}' is not a target."})

    def save(self, *args, **kwargs):
        self.heading = (self.heading or "").strip()
        super().save(*args, **kwargs)


class ImportAlias(Timestamped):
    """A remembered answer "this spelling means that list item" (stage 4a4 9.9: list values only)."""

    class Kind(models.TextChoices):
        LIST_VALUE = "list_value", "List value"

    mapping = models.ForeignKey(ImportMapping, on_delete=models.CASCADE, related_name="aliases")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.LIST_VALUE)
    field_key = models.CharField(max_length=60, blank=True, default="")
    source_text = models.CharField(max_length=300)
    target = models.CharField(max_length=300, help_text="The list item's value.")

    class Meta:
        ordering = ["mapping_id", "field_key", "source_text"]
        constraints = [
            models.UniqueConstraint("mapping", "kind", "field_key", Lower("source_text"), name="uniq_import_alias")
        ]

    def __str__(self):
        return f"{self.source_text} -> {self.target}"

    def save(self, *args, **kwargs):
        self.source_text = (self.source_text or "").strip()
        super().save(*args, **kwargs)


class ImportRun(Timestamped):
    class Status(models.TextChoices):
        STAGED = "staged", "Staged"
        IMPORTED = "imported", "Imported"
        UNDONE = "undone", "Undone"

    mapping = models.ForeignKey(
        ImportMapping, null=True, blank=True, on_delete=models.PROTECT, related_name="runs",
        help_text="Set when the Map step is saved.",
    )
    site = models.ForeignKey("core.Site", on_delete=models.PROTECT, related_name="import_runs")
    file = models.FileField(upload_to="register_imports/", max_length=300)
    file_name = models.CharField(max_length=300)
    sheet_name = models.CharField(max_length=100)
    heading_row = models.PositiveIntegerField(default=1)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.STAGED)
    answers = models.JSONField(default=dict, blank=True, help_text="Resolve-step answers while staged.")
    skip_errors = models.BooleanField(default=False)
    counts = models.JSONField(default=dict, blank=True)
    skipped_rows = models.JSONField(default=list, blank=True)
    barcode_changes = models.JSONField(
        default=list, blank=True, help_text="Every barcode the import changed: row, asset_ref, old, new.")
    asset_ids = models.JSONField(default=list, blank=True)
    created_location_ids = models.JSONField(default=list, blank=True)
    created_class_ids = models.JSONField(
        default=list, blank=True, help_text="Classes this import created; only the demo reset reads it.")
    imported_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.file_name} -> {self.site.code} ({self.status})"


class HeldRow(Timestamped):
    """A row of an imported file that waits for an answer (subsystem, class or list value) before it becomes an
    asset (stage 4a11 A2). It is not an asset: no register, report, round, billing or count reads this table."""

    class State(models.TextChoices):
        HELD = "held", "Held"
        ASSIGNED = "assigned", "Assigned"
        DISCARDED = "discarded", "Discarded"

    run = models.ForeignKey(ImportRun, on_delete=models.CASCADE, related_name="held_rows")
    number = models.PositiveIntegerField(help_text="The row number in the sheet.")
    cells = models.JSONField(default=dict, help_text="The row as read: heading -> text (values only).")
    resolved = models.JSONField(default=dict, blank=True, help_text="Location path, subsystem, make, resolved values.")
    open_answers = models.JSONField(default=list, blank=True, help_text="What is open: dicts kind, key, label.")
    location = models.CharField(max_length=420, blank=True, default="")
    subsystem_text = models.CharField(max_length=300, blank=True, default="")
    class_text = models.CharField(max_length=300, blank=True, default="")
    description = models.CharField(max_length=500, blank=True, default="")
    make = models.CharField(max_length=300, blank=True, default="")
    model_text = models.CharField(max_length=300, blank=True, default="")
    barcode = models.CharField(max_length=300, blank=True, default="")
    serial = models.CharField(max_length=300, blank=True, default="")
    site_ref = models.CharField(max_length=300, blank=True, default="")
    state = models.CharField(max_length=10, choices=State.choices, default=State.HELD, db_index=True)
    asset_id_made = models.PositiveIntegerField(null=True, blank=True, help_text="The asset an assignment made.")
    assigned_at = models.DateTimeField(null=True, blank=True)
    discard_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["run_id", "number"]
        constraints = [models.UniqueConstraint(fields=["run", "number"], name="uniq_held_row_number")]

    def __str__(self):
        return f"row {self.number} of run {self.run_id} ({self.state})"
