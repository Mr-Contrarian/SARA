"""Completed workbook import records (stage 4a5-1 brief 3.1)."""
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower

from sara.core.models import Timestamped


class CompletedMapping(Timestamped):
    """A client's saved reading of a contractor's completed workbook."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="completed_mappings")
    name = models.CharField(max_length=150)
    heading_row = models.PositiveIntegerField(default=1)
    site_ref_heading = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["client__code", "name"]
        constraints = [models.UniqueConstraint(fields=["client", "name"], name="uniq_completed_mapping_name")]

    def __str__(self):
        return self.name

    def clean(self):
        if self.heading_row is not None and self.heading_row < 1:
            raise ValidationError({"heading_row": "The heading row must be 1 or more."})


class CompletedColumn(Timestamped):
    """A heading of the file and the copy column key it fills; blank target = ignore the column."""

    mapping = models.ForeignKey(CompletedMapping, on_delete=models.CASCADE, related_name="columns")
    heading = models.CharField(max_length=300)
    target = models.CharField(max_length=80, blank=True, default="")

    class Meta:
        ordering = ["mapping_id", "id"]
        constraints = [models.UniqueConstraint(fields=["mapping", "heading"], name="uniq_completed_column_heading")]

    def __str__(self):
        return f"{self.heading} -> {self.target or 'ignore'}"


class CompletedValueMap(Timestamped):
    """The file's words for a column's values and the SARA words they mean (result values)."""

    mapping = models.ForeignKey(CompletedMapping, on_delete=models.CASCADE, related_name="value_maps")
    column_key = models.CharField(max_length=80)
    source = models.CharField(max_length=300, help_text="Trimmed; matched without regard to case.")
    target = models.CharField(max_length=300)

    class Meta:
        ordering = ["mapping_id", "column_key", "source"]
        constraints = [
            models.UniqueConstraint(Lower("source"), "mapping", "column_key", name="uniq_completed_value_source")]

    def __str__(self):
        return f"{self.column_key}: {self.source} -> {self.target}"

    def save(self, *args, **kwargs):
        self.source = (self.source or "").strip()
        super().save(*args, **kwargs)
