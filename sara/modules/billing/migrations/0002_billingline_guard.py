from django.db import migrations

# Brief 4.1 and 13.2: a billing line is never updated, except exported_at, and rate_line_id becoming NULL
# (the SET_NULL of a deleted rate line).
FORWARD = """
CREATE FUNCTION billing_billingline_guard() RETURNS trigger AS $$
BEGIN
    IF (to_jsonb(NEW) - 'exported_at' - 'rate_line_id') IS DISTINCT FROM (to_jsonb(OLD) - 'exported_at' - 'rate_line_id')
       OR (NEW.rate_line_id IS DISTINCT FROM OLD.rate_line_id AND NEW.rate_line_id IS NOT NULL) THEN
        RAISE EXCEPTION 'A billing line cannot be changed once written.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER billing_billingline_guard BEFORE UPDATE ON billing_billingline
    FOR EACH ROW EXECUTE FUNCTION billing_billingline_guard();
"""

REVERSE = """
DROP TRIGGER billing_billingline_guard ON billing_billingline;
DROP FUNCTION billing_billingline_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
