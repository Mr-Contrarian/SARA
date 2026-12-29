"""Stage 4a2: a site no longer has a contract, so the triggers that tied a rule's contract to its site's go."""
from django.db import migrations

DROP = """
DROP TRIGGER wor_site_contract_check ON core_site;
DROP FUNCTION wor_site_contract_check();
DROP TRIGGER wor_rule_contract_check ON work_order_rules_workorderrule;
DROP FUNCTION wor_rule_contract_check();
"""

RESTORE = """
CREATE FUNCTION wor_rule_contract_check() RETURNS trigger AS $$
BEGIN
    IF NEW.contract_id IS DISTINCT FROM (SELECT contract_id FROM core_site WHERE id = NEW.site_id) THEN
        RAISE EXCEPTION 'The rule''s contract must be its site''s contract.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER wor_rule_contract_check BEFORE INSERT OR UPDATE OF contract_id, site_id
    ON work_order_rules_workorderrule
    FOR EACH ROW EXECUTE FUNCTION wor_rule_contract_check();

CREATE FUNCTION wor_site_contract_check() RETURNS trigger AS $$
BEGIN
    IF NEW.contract_id IS DISTINCT FROM OLD.contract_id
       AND EXISTS (SELECT 1 FROM work_order_rules_workorderrule WHERE site_id = NEW.id) THEN
        RAISE EXCEPTION 'A site with work order rules cannot move to another contract.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER wor_site_contract_check BEFORE UPDATE OF contract_id ON core_site
    FOR EACH ROW EXECUTE FUNCTION wor_site_contract_check();
"""


class Migration(migrations.Migration):
    dependencies = [("work_order_rules", "0006_scope_link_check"), ("core", "0019_name_not_an_alias")]
    operations = [migrations.RunSQL(DROP, RESTORE)]
