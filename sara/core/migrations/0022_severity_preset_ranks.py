from django.db import migrations

# Shipped data (spec 8a): preset name -> {level name: rank}
RANKS = {
    "Critical / Non-critical / Recommendation": {"Critical": 1, "Non-critical": 3, "Recommendation": 5},
    "Priority 1-4 with response times": {"Priority 1": 1, "Priority 2": 2, "Priority 3": 3, "Priority 4": 4},
    "Critical defect / Non-critical defect / Non-conformance": {
        "Critical defect": 1, "Non-critical defect": 3, "Non-conformance": 4},
}
NEW_PRESET = "Critical / Safety / Compliance / Non-critical / Recommendation"
NEW_LEVELS = [
    (1, "Critical", "Fault that stops a system doing its job.", "#c0392b"),
    (2, "Safety", "Risk to people or property that does not stop the system.", "#e74c3c"),
    (3, "Compliance", "Does not meet the applicable standard or regulation.", "#8e44ad"),
    (4, "Non-critical", "Fault that does not stop the system working.", "#e67e22"),
    (5, "Recommendation", "Improvement suggested, no fault.", "#2980b9"),
]


def rerank(apps, schema_editor):
    Scale = apps.get_model("core", "SeverityScale")
    Level = apps.get_model("core", "SeverityLevel")
    for name, ranks in RANKS.items():
        for scale in Scale.objects.filter(name=name, is_preset=True, contract=None):
            for level in sorted(scale.levels.all(), key=lambda lv: -lv.rank):  # high first: no clash
                if level.name in ranks and level.rank != ranks[level.name]:
                    level.rank = ranks[level.name]
                    level.save(update_fields=["rank"])
    scale, _ = Scale.objects.get_or_create(name=NEW_PRESET, is_preset=True, contract=None)
    for rank, lname, desc, colour in NEW_LEVELS:
        Level.objects.get_or_create(scale=scale, rank=rank, defaults={
            "name": lname, "description": desc, "colour": colour})


def back(apps, schema_editor):
    Scale = apps.get_model("core", "SeverityScale")
    Scale.objects.filter(name=NEW_PRESET, is_preset=True, contract=None).delete()
    for name in RANKS:
        for scale in Scale.objects.filter(name=name, is_preset=True, contract=None):
            for i, level in enumerate(sorted(scale.levels.all(), key=lambda lv: lv.rank), start=1):
                level.rank = i
                level.save(update_fields=["rank"])


class Migration(migrations.Migration):
    dependencies = [("core", "0021_severity_rank")]
    operations = [migrations.RunPython(rerank, back)]
