from django.conf import settings
from django.db import models

from sara.core.models import Timestamped


class Return(Timestamped):
    class Status(models.TextChoices):
        STAGED = "staged", "Staged"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class Source(models.TextChoices):
        GENERATED = "generated", "SARA workbook"
        COMPLETED = "completed", "Completed workbook"

    copy = models.ForeignKey("rounds.WorkbookCopy", on_delete=models.PROTECT, related_name="returns")
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.GENERATED)
    sheet_keys = models.JSONField(
        default=list, blank=True, help_text="The column keys a completed workbook was mapped to (stage 4a5-1).")
    file = models.FileField(upload_to="returns/")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.STAGED)
    checked_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    rejected_at = models.DateTimeField(null=True, blank=True)
    original_name = models.CharField(max_length=255, blank=True, help_text="The uploaded file's name.")
    sent_back_file = models.FileField(upload_to="sent_back/", blank=True)
    sent_back_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sent_back_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"Return {self.pk} of {self.copy}"


class RoundResult(Timestamped):
    class Result(models.TextChoices):
        PASS = "Pass", "Pass"
        FAIL = "Fail - defect raised", "Fail - defect raised"
        NOT_TESTED_ACCESS = "Not tested - no access", "Not tested - no access"
        NOT_TESTED_OTHER = "Not tested - other", "Not tested - other"
        REMOVED = "Removed", "Removed"
        NEW_ASSET = "New asset", "New asset"

    round = models.ForeignKey("core.Round", on_delete=models.PROTECT, related_name="results")
    asset = models.ForeignKey("core.Asset", on_delete=models.PROTECT, related_name="results")
    source_return = models.ForeignKey(Return, on_delete=models.PROTECT, related_name="results")
    frequencies = models.ManyToManyField(
        "core.Frequency", blank=True, related_name="+", help_text="The frequencies serviced.")
    technicians = models.ManyToManyField(
        "core.Technician", blank=True, related_name="+", help_text="Resolved from the initials.")
    result = models.CharField(max_length=40, choices=Result.choices)
    values = models.JSONField(default=dict, blank=True, help_text="Recorded values keyed by field key: condition, notes.")
    tech_initials = models.CharField(max_length=40, blank=True)
    date_serviced = models.DateField(null=True, blank=True)
    tech_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["round_id", "asset_id"]
        constraints = [models.UniqueConstraint(fields=["round", "asset"], name="uniq_result_per_asset_round")]

    def __str__(self):
        return f"{self.asset} {self.result}"


class ReturnRow(Timestamped):
    """One row read from a returned sheet (staging only; approval writes the register from these)."""

    class Kind(models.TextChoices):
        RESULT = "result", "Result"
        CHANGED_ONLY = "changed_only", "Changed only"
        NEW = "new", "New"
        BLANK = "blank", "Blank"

    # `return` is a Python keyword, so the field is return_ref; the column is return_id (data model).
    return_ref = models.ForeignKey(Return, on_delete=models.CASCADE, related_name="rows", db_column="return_id")
    sheet = models.CharField(max_length=100)
    row_number = models.PositiveIntegerField(help_text="The Excel row.")
    asset = models.ForeignKey(
        "core.Asset", null=True, blank=True, on_delete=models.PROTECT, related_name="return_rows",
        help_text="Blank for a new row.")
    cells = models.JSONField(default=dict, blank=True, help_text="Column key to value as text; blank cells left out.")
    checksum_ok = models.BooleanField(null=True, blank=True, help_text="Blank for a new row.")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    skipped = models.BooleanField(default=False)

    class Meta:
        ordering = ["return_ref_id", "id"]
        constraints = [
            models.UniqueConstraint(fields=["return_ref", "sheet", "row_number"], name="uniq_return_row")]

    def __str__(self):
        return f"{self.sheet} row {self.row_number}"


class ReturnException(Timestamped):
    class Resolution(models.TextChoices):
        ACCEPT = "accept", "Accept"
        SKIP_ROW = "skip_row", "Skip row"
        PICK = "pick", "Pick"

    return_ref = models.ForeignKey(
        Return, on_delete=models.CASCADE, related_name="exceptions", db_column="return_id")
    row = models.ForeignKey(ReturnRow, null=True, blank=True, on_delete=models.CASCADE, related_name="exceptions")
    kind = models.CharField(max_length=40)
    message = models.TextField()
    column_key = models.CharField(
        max_length=100, blank=True, help_text="Row-1 key of the cell this is about; blank for the whole row.")
    actions = models.JSONField(default=list, help_text="The allowed actions.")
    resolution = models.CharField(max_length=20, blank=True, choices=Resolution.choices)
    picked_id = models.IntegerField(null=True, blank=True, help_text="Id of the picked class, location or manufacturer.")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["return_ref_id", "id"]

    def __str__(self):
        return self.message


class ResultWorkOrder(Timestamped):
    """The work order each serviced frequency falls under; stage 4 bills from it."""

    result = models.ForeignKey(RoundResult, on_delete=models.PROTECT, related_name="work_orders")
    frequency = models.ForeignKey("core.Frequency", on_delete=models.PROTECT, related_name="+")
    rule = models.ForeignKey("work_order_rules.WorkOrderRule", on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["result_id", "frequency__months"]
        constraints = [models.UniqueConstraint(fields=["result", "frequency"], name="uniq_result_work_order")]

    def __str__(self):
        return f"{self.result} / {self.frequency}"
