"""Reference sheet import records (stage 4a5-2 brief 2): the choices made when importing task lists, kept per client
so the next import of the same client's job plan is pre-filled."""
from django.db import models

from sara.core.models import Timestamped


class TaskImportMapping(Timestamped):
    """One source (subsystem, asset type) of a job plan sheet -> the SARA classes its tasks go to."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="task_import_mappings")
    source_subsystem = models.CharField(max_length=200, blank=True)
    source_type = models.CharField(max_length=200, blank=True)
    classes = models.ManyToManyField("core.AssetClass", blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["client", "source_subsystem", "source_type"],
                                               name="uniq_task_import_mapping")]

    def __str__(self):
        return f"{self.source_subsystem} / {self.source_type}"


class TaskFrequencyMapping(Timestamped):
    """One source frequency text of a job plan sheet -> a SARA frequency (blank = leave out)."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="task_frequency_mappings")
    source_text = models.CharField(max_length=100)
    frequency = models.ForeignKey("core.Frequency", null=True, blank=True, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["client", "source_text"], name="uniq_task_frequency_mapping")]

    def __str__(self):
        return self.source_text
