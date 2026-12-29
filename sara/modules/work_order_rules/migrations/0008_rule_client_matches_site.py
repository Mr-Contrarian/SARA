"""Stage 4a2: a rule's site must belong to its contract's client (database backstop for WorkOrderRule.clean)."""
from django.db import migrations

FORWARD = """
CREATE FUNCTION wor_rule_client_check() RETURNS trigger AS $$
BEGIN
    IF (SELECT client_id FROM core_contract WHERE id = NEW.contract_id)
       IS DISTINCT FROM (SELECT client_id FROM core_site WHERE id = NEW.site_id) THEN
        RAISE EXCEPTION 'The site belongs to a different client than the contract.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER wor_rule_client_check BEFORE INSERT OR UPDATE OF contract_id, site_id
    ON work_order_rules_workorderrule
    FOR EACH ROW EXECUTE FUNCTION wor_rule_client_check();
"""

REVERSE = """
DROP TRIGGER wor_rule_client_check ON work_order_rules_workorderrule;
DROP FUNCTION wor_rule_client_check();
"""


class Migration(migrations.Migration):
    dependencies = [("work_order_rules", "0007_drop_site_contract_triggers"), ("core", "0020_site_client_round_contract")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
