from django.db import migrations

SUBSYSTEMS = ["Intruder Detection", "Access Control", "CCTV", "Intercom", "Fire"]
FREQUENCIES = [("1M", 1), ("3M", 3), ("6M", 6), ("12M", 12), ("60M", 60)]
GROUPS = ["Admin", "Coordinator", "Viewer"]

# Spec 8a presets: (name, [(name, description, target_response_hours, colour)])
PRESETS = [
    ("Critical / Non-critical / Recommendation", [
        ("Critical", "Fault that stops a system doing its job.", None, "#c0392b"),
        ("Non-critical", "Fault that does not stop the system working.", None, "#e67e22"),
        ("Recommendation", "Improvement suggested, no fault.", None, "#2980b9"),
    ]),
    ("Priority 1-4 with response times", [
        ("Priority 1", "Immediate risk to people or property.", 4, "#c0392b"),
        ("Priority 2", "Major loss of function.", 24, "#e67e22"),
        ("Priority 3", "Minor loss of function.", 72, "#f1c40f"),
        ("Priority 4", "Cosmetic or planned work.", 168, "#27ae60"),
    ]),
    ("Critical defect / Non-critical defect / Non-conformance", [
        ("Critical defect", "Defect that stops the system performing its function.", None, "#c0392b"),
        ("Non-critical defect", "Defect that does not stop the system performing its function.", None, "#e67e22"),
        ("Non-conformance", "Does not meet the applicable standard or design.", None, "#8e44ad"),
    ]),
]


def load(apps, schema_editor):
    Subsystem = apps.get_model("core", "Subsystem")
    Frequency = apps.get_model("core", "Frequency")
    Scale = apps.get_model("core", "SeverityScale")
    Level = apps.get_model("core", "SeverityLevel")
    Group = apps.get_model("auth", "Group")
    for name in SUBSYSTEMS:
        Subsystem.objects.get_or_create(name=name)
    for code, months in FREQUENCIES:
        Frequency.objects.get_or_create(code=code, defaults={"months": months})
    for name, levels in PRESETS:
        scale, _ = Scale.objects.get_or_create(name=name, is_preset=True, contract=None)
        for order, (lname, desc, hours, colour) in enumerate(levels, start=1):
            Level.objects.get_or_create(
                scale=scale, order=order,
                defaults={"name": lname, "description": desc, "target_response_hours": hours, "colour": colour},
            )
    for name in GROUPS:
        Group.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_asset_ref_sequence"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
