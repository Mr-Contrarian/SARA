from django.conf import settings
from django.db import models

from sara.core.models import Timestamped


class Return(Timestamped):
    class Status(models.TextChoices):
        STAGED = "staged", "Staged"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    copy = models.ForeignKey("rounds.WorkbookCopy", on_delete=models.PROTECT, related_name="returns")
    file = models.FileField(upload_to="returns/")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.STAGED)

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
