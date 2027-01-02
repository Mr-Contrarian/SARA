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


class RateColumnMapping(Timestamped):
    """Which file column feeds each rate card field, remembered per client (stage 4c section 1)."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="rate_column_mappings")
    target = models.CharField(max_length=30)
    heading = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["client", "target"], name="uniq_rate_column_mapping")]

    def __str__(self):
        return f"{self.target}: {self.heading}"


class RateClassMapping(Timestamped):
    """A class text of a client's rate card sheet -> a SARA class (blank = skip those rows)."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="rate_class_mappings")
    source_text = models.CharField(max_length=200)
    asset_class = models.ForeignKey("core.AssetClass", null=True, blank=True, on_delete=models.CASCADE,
                                    related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["client", "source_text"], name="uniq_rate_class_mapping")]

    def __str__(self):
        return self.source_text


class RateFrequencyMapping(Timestamped):
    """A frequency text of a client's rate card sheet -> a SARA frequency (blank = skip those rows)."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="rate_frequency_mappings")
    source_text = models.CharField(max_length=100)
    frequency = models.ForeignKey("core.Frequency", null=True, blank=True, on_delete=models.CASCADE,
                                  related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["client", "source_text"], name="uniq_rate_frequency_mapping")]

    def __str__(self):
        return self.source_text


class AssetIdColumnMapping(Timestamped):
    """Which file column feeds each field of the client asset ID import, remembered per client (stage 4c-2)."""

    client = models.ForeignKey("core.Client", on_delete=models.CASCADE, related_name="asset_id_column_mappings")
    target = models.CharField(max_length=30)
    heading = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["client", "target"], name="uniq_asset_id_column_mapping")]

    def __str__(self):
        return f"{self.target}: {self.heading}"
