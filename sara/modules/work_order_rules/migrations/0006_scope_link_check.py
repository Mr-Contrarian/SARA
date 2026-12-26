from django.db import migrations

# Integrity rule 3 in the database (stage 3b-2 brief 2.3): a scope link must point at a location on the
# rule's site that is a scope node (level 1, or level 1 + level 2, with levels 3 and 4 blank).
FORWARD = """
CREATE FUNCTION work_order_rules_scope_link_check() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM core_location l JOIN work_order_rules_workorderrule r ON r.site_id = l.site_id
        WHERE l.id = NEW.location_id AND r.id = NEW.workorderrule_id
          AND l.level1 <> '' AND l.level3 = '' AND l.level4 = ''
    ) THEN
        RAISE EXCEPTION 'A rule''s scope location must be a level 1 or level 2 location on the rule''s site.'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER work_order_rules_scope_link_check BEFORE INSERT OR UPDATE ON work_order_rules_workorderrule_scope_locations
    FOR EACH ROW EXECUTE FUNCTION work_order_rules_scope_link_check();
"""

REVERSE = """
DROP TRIGGER work_order_rules_scope_link_check ON work_order_rules_workorderrule_scope_locations;
DROP FUNCTION work_order_rules_scope_link_check();
"""


class Migration(migrations.Migration):
    dependencies = [("work_order_rules", "0005_scope_locations")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
