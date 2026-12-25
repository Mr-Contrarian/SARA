from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Timestamped


class TaskList(Timestamped):
    """Ordered tasks for one asset class at one frequency (spec 5: one per pair)."""

    asset_class = models.ForeignKey("core.AssetClass", on_delete=models.CASCADE, related_name="task_lists")
    frequency = models.ForeignKey("core.Frequency", on_delete=models.PROTECT, related_name="task_lists")
    tasks = models.JSONField(default=list, help_text="Ordered tasks, a JSON list of text.")

    class Meta:
        ordering = ["asset_class__name", "frequency__months"]
        constraints = [
            models.UniqueConstraint(fields=["asset_class", "frequency"], name="uniq_tasklist_class_freq")
        ]

    def __str__(self):
        return f"{self.asset_class} / {self.frequency}"

    def clean(self):
        if not isinstance(self.tasks, list) or not all(isinstance(t, str) and t.strip() for t in self.tasks):
            raise ValidationError({"tasks": "Tasks must be a list of non-empty text values."})
