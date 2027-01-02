from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Field, Timestamped

# Core columns (spec 5a.5) in default order, with their default labels. A blank label on a
# level column means "the site's level name"; on a Field column, the Field's label.
CORE_COLUMNS = [
    ("level1", ""),
    ("level2", ""),
    ("level3", ""),
    ("level4", ""),
    ("subsystem", "Subsystem"),
    ("asset_class", "Asset class"),
    ("parent_barcode", "Parent barcode"),
    ("rate_variant", "Rate variant"),
    ("result", "Result"),
    ("defect_description", "Defect description"),
    ("defect_severity", "Defect severity"),
    ("defect_category", "Defect category"),
    ("defect_needs_inspection", "Needs inspection"),
    ("tech_initials", "Tech initials"),
    ("date_serviced", "Date serviced"),
    ("tech_notes", "Tech notes (internal)"),
    ("defect_material", "Material required"),
    ("defect_labour", "Labour required"),
    ("defect_plant", "Plant / equipment required"),
    ("to_capture", "To capture"),  # 4a9: what the asset still needs captured on site; worked out, read-only
    ("open_defects", "Open defects"),  # 4a9: the asset's live defects, for the technician to check; read-only
]
CORE_KEYS = [k for k, _ in CORE_COLUMNS]
CORE_LABELS = dict(CORE_COLUMNS)
LEVEL_KEYS = ("level1", "level2", "level3", "level4")
# Columns SARA fills in for the technician to read; always locked, left out of the checksum, ignored by returns.
ROUND_INFO_KEYS = ("to_capture", "open_defects")
# The columns a technician fills in, plus the information columns (the checksum leaves them all out).
ROUND_ENTRY_KEYS = (
    "result", "defect_description", "defect_severity", "defect_category", "defect_needs_inspection", "tech_initials",
    "date_serviced", "tech_notes", "defect_material", "defect_labour", "defect_plant",
) + ROUND_INFO_KEYS
# Keys a template can never hide. A key with no TemplateField row in a template counts as hidden.
LOCKED_KEYS = ("level1", "subsystem", "asset_class", "result")
# Columns the technician must be able to type in, so they can never be read-only.
NEVER_READ_ONLY = (
    "subsystem", "result", "defect_description", "defect_severity", "defect_category", "defect_needs_inspection", "tech_initials",
    "date_serviced", "tech_notes", "defect_material", "defect_labour", "defect_plant",
)


def hidden_key_message(key):
    return f"The field '{key}' cannot be hidden."


def read_only_message(key):
    return f"The column '{key}' cannot be read-only."


class SheetTemplate(Timestamped):
    contract = models.ForeignKey("core.Contract", on_delete=models.CASCADE, related_name="sheet_templates")
    name = models.CharField(max_length=150)
    version = models.PositiveIntegerField(default=1)
    active = models.BooleanField(default=False)

    class Meta:
        ordering = ["contract_id", "name", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["contract"], condition=models.Q(active=True), name="one_active_template_per_contract"
            )
        ]

    def __str__(self):
        return f"{self.name} v{self.version}"

    def shown_fields(self, contract=None):
        """The template's columns in order, hidden ones left out. `defect_category` follows the contract: dropped when
        the contract has no defect category list, and shown after severity (unsaved row) when it has one and the
        template has no row for it (a template made before the column existed)."""
        rows = list(self.fields.order_by("order", "id"))
        has_list = bool((contract or self.contract).defect_category_list_id)
        rows = [f for f in rows if f.key != "defect_category" or (has_list and not f.hidden)]
        if has_list and not any(f.key == "defect_category" for f in rows) \
                and not self.fields.filter(key="defect_category", hidden=True).exists():
            extra = TemplateField(template=self, key="defect_category", label="")
            at = next((i + 1 for i, f in enumerate(rows) if f.key == "defect_severity"), None)
            if at is None:
                at = next((i + 1 for i, f in enumerate(rows) if f.key == "defect_description"), len(rows))
            rows.insert(at, extra)
        return [f for f in rows if not f.hidden]

    def missing_locked_keys(self):
        """Locked keys that are absent or hidden in this (saved) template, in column order."""
        shown = set(self.fields.filter(hidden=False).values_list("key", flat=True))
        return [k for k in LOCKED_KEYS if k not in shown]

    def clean(self):
        if self.active and self.pk:
            missing = self.missing_locked_keys()
            if missing:
                raise ValidationError(" ".join(hidden_key_message(k) for k in missing))


class TemplateField(Timestamped):
    template = models.ForeignKey(SheetTemplate, on_delete=models.CASCADE, related_name="fields")
    key = models.CharField(max_length=60, help_text="A core column key or the key of a field in the library.")
    label = models.CharField(max_length=100, blank=True, help_text="Blank uses the default label.")
    order = models.PositiveIntegerField(default=0)
    hidden = models.BooleanField(default=False)
    required = models.BooleanField(default=False)
    read_only = models.BooleanField(default=False)

    class Meta:
        ordering = ["template_id", "order"]
        constraints = [models.UniqueConstraint(fields=["template", "key"], name="uniq_field_key_per_template")]

    def __str__(self):
        return f"{self.key} ({self.label})" if self.label else self.key

    def clean(self):
        if self.key not in CORE_KEYS and not Field.objects.filter(key=self.key).exists():
            raise ValidationError({"key": f"unknown column key '{self.key}'"})
        if self.hidden and self.key in LOCKED_KEYS:
            raise ValidationError({"hidden": hidden_key_message(self.key)})
        if self.read_only and self.key in NEVER_READ_ONLY:
            raise ValidationError({"read_only": read_only_message(self.key)})

    def save(self, *args, **kwargs):
        self.clean()  # the rules also hold for code paths that skip full_clean()
        super().save(*args, **kwargs)


class WorkbookCopy(Timestamped):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        RETURNED = "returned", "Returned"
        IMPORTED = "imported", "Imported"
        VOID = "void", "Void"

    round = models.ForeignKey("core.Round", on_delete=models.PROTECT, related_name="copies")
    copy_number = models.PositiveIntegerField()
    technicians = models.ManyToManyField("core.Technician", related_name="copies", blank=True)
    allocation = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ISSUED)
    file = models.FileField(upload_to="workbooks/", blank=True)
    checksum = models.CharField(max_length=64, blank=True)
    generated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["round_id", "copy_number"]
        verbose_name_plural = "workbook copies"
        constraints = [models.UniqueConstraint(fields=["round", "copy_number"], name="uniq_copy_number_per_round")]

    def __str__(self):
        return f"{self.round} copy {self.copy_number}"


class CopyAsset(Timestamped):
    copy = models.ForeignKey(WorkbookCopy, on_delete=models.CASCADE, related_name="copy_assets")
    asset = models.ForeignKey("core.Asset", on_delete=models.PROTECT, related_name="copy_assets")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["copy", "asset"], name="uniq_asset_per_copy")]

    def __str__(self):
        return f"{self.copy} / {self.asset}"
