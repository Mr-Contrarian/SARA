from django.db import migrations, models


def to_links(apps, schema_editor):
    Rule = apps.get_model("work_order_rules", "WorkOrderRule")
    Location = apps.get_model("core", "Location")
    for rule in Rule.objects.all():
        nodes = []
        if rule.scope_level2 and len(rule.scope_level1) == 1:
            pairs = [(rule.scope_level1[0], rule.scope_level2)]
        else:
            pairs = [(level1, "") for level1 in rule.scope_level1]
        for level1, level2 in pairs:
            node, _ = Location.objects.get_or_create(
                site_id=rule.site_id, level1=level1, level2=level2, level3="", level4="")
            nodes.append(node)
        rule.scope_locations.set(nodes)


def to_text(apps, schema_editor):
    Rule = apps.get_model("work_order_rules", "WorkOrderRule")
    for rule in Rule.objects.all():
        nodes = list(rule.scope_locations.all())
        rule.scope_level1 = sorted({n.level1 for n in nodes})
        rule.scope_level2 = nodes[0].level2 if len(nodes) == 1 else ""
        rule.save(update_fields=["scope_level1", "scope_level2"])


class Migration(migrations.Migration):
    """Stage 3b-1: a rule's scope becomes links to scope nodes (spec 5, integrity rule 3)."""

    dependencies = [
        ("core", "0009_asset_site_matches_location"),
        ("work_order_rules", "0004_rule_contract_matches_site"),
    ]

    operations = [
        migrations.AddField(
            "workorderrule", "scope_locations",
            models.ManyToManyField(
                blank=True, related_name="work_order_rules", to="core.location",
                help_text="Scope nodes this rule covers. Blank means the whole site."),
        ),
        migrations.RunPython(to_links, to_text),
        migrations.RemoveField("workorderrule", "scope_level1"),
        migrations.RemoveField("workorderrule", "scope_level2"),
    ]
