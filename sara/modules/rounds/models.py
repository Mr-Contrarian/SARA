from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Timestamped

# Keys a template can never hide (brief stage 2, section 2). A catalogue key with no
# TemplateField row in a template counts as hidden.
LOCKED_KEYS = ("building", "subsystem", "asset_class", "result")


def hidden_key_message(key):
    return f"The field '{key}' cannot be hidden."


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

    def missing_locked_keys(self):
        """Locked keys that are absent or hidden in this (saved) template, in catalogue order."""
        shown = set(self.fields.filter(hidden=False).values_list("key", flat=True))
        return [k for k in LOCKED_KEYS if k not in shown]

    def clean(self):
        if self.active and self.pk:
            missing = self.missing_locked_keys()
            if missing:
                raise ValidationError(" ".join(hidden_key_message(k) for k in missing))


class TemplateField(Timestamped):
    class Key(models.TextChoices):
        BUILDING = "building", "Building"
        LEVEL = "level", "Level"
        AREA = "area", "Area"
        SUBSYSTEM = "subsystem", "Subsystem"
        ASSET_CLASS = "asset_class", "Asset class"
        DESCRIPTION = "description", "Description"
        MANUFACTURER = "manufacturer", "Manufacturer"
        MODEL = "model", "Model"
        SERIAL = "serial", "Serial"
        BARCODE = "barcode", "Barcode"
        RATE_VARIANT = "rate_variant", "Rate variant"
        RESULT = "result", "Result"
        CONDITION = "condition", "Condition"
        DEFECT_DESCRIPTION = "defect_description", "Defect description"
        DEFECT_SEVERITY = "defect_severity", "Defect severity"
        NOTES = "notes", "Notes"
        TECH_INITIALS = "tech_initials", "Tech initials"
        DATE_SERVICED = "date_serviced", "Date serviced"

    template = models.ForeignKey(SheetTemplate, on_delete=models.CASCADE, related_name="fields")
    key = models.CharField(max_length=30, choices=Key.choices)
    label = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0)
    hidden = models.BooleanField(default=False)
    required = models.BooleanField(default=False)

    class Meta:
        ordering = ["template_id", "order"]
        constraints = [models.UniqueConstraint(fields=["template", "key"], name="uniq_field_key_per_template")]

    def __str__(self):
        return f"{self.key} ({self.label})"

    def clean(self):
        if self.hidden and self.key in LOCKED_KEYS:
            raise ValidationError({"hidden": hidden_key_message(self.key)})

    def save(self, *args, **kwargs):
        self.clean()  # the rule also holds for code paths that skip full_clean()
        super().save(*args, **kwargs)


class WorkbookCopy(Timestamped):
    class Status(models.TextChoices):
        ISSUED = "issued", "Issued"
        RETURNED = "returned", "Returned"
        IMPORTED = "imported", "Imported"
        VOID = "void", "Void"

    round = models.ForeignKey("core.Round", on_delete=models.CASCADE, related_name="copies")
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
    asset = models.ForeignKey("core.Asset", on_delete=models.CASCADE, related_name="copy_assets")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["copy", "asset"], name="uniq_asset_per_copy")]

    def __str__(self):
        return f"{self.copy} / {self.asset}"
