from django.core.exceptions import ValidationError
from django.db import models

from sara.core.models import Timestamped


class TaskList(Timestamped):
    """Ordered tasks for one asset class at one frequency.

    A preset (site is blank) belongs to the shipped library; a site's list is its own copy, which the
    site can edit (spec 5, TaskList; same pattern as severity scales)."""

    asset_class = models.ForeignKey("core.AssetClass", on_delete=models.CASCADE, related_name="task_lists")
    frequency = models.ForeignKey("core.Frequency", on_delete=models.PROTECT, related_name="task_lists")
    site = models.ForeignKey(
        "core.Site", null=True, blank=True, on_delete=models.PROTECT, related_name="task_lists",
        help_text="Leave blank for a preset; set it for the list one site uses.",
    )
    source_preset = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="copies",
        help_text="The preset this list was copied from.",
    )
    tasks = models.JSONField(default=list, help_text="Ordered tasks, a JSON list of text.")

    class Meta:
        ordering = ["asset_class__name", "frequency__months", "site_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["asset_class", "frequency"], condition=models.Q(site__isnull=True),
                name="uniq_tasklist_preset",
            ),
            models.UniqueConstraint(
                fields=["site", "asset_class", "frequency"], condition=models.Q(site__isnull=False),
                name="uniq_tasklist_site",
            ),
        ]

    def __str__(self):
        scope = self.site.name if self.site_id else "preset"
        return f"{self.asset_class} / {self.frequency} ({scope})"

    def clean(self):
        if not isinstance(self.tasks, list) or not all(isinstance(t, str) and t.strip() for t in self.tasks):
            raise ValidationError({"tasks": "Tasks must be a list of non-empty text values."})
