from django.db import migrations

FORWARD = """
CREATE FUNCTION quotes_line_defect_check() RETURNS trigger AS $$
BEGIN
    IF NEW.defect_id IS NOT NULL AND NOT EXISTS (
        SELECT 1
        FROM core_defect d
        LEFT JOIN core_asset a ON a.id = d.asset_id
        LEFT JOIN core_location l ON l.id = d.location_id
        JOIN core_site s ON s.id = COALESCE(a.site_id, l.site_id)
        JOIN quotes_quote q ON q.id = NEW.quote_id
        WHERE d.id = NEW.defect_id AND s.contract_id = q.contract_id
    ) THEN
        RAISE EXCEPTION 'A quoted defect must belong to the quote''s contract.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER quotes_line_defect_check BEFORE INSERT OR UPDATE OF defect_id, quote_id ON quotes_quoteline
    FOR EACH ROW EXECUTE FUNCTION quotes_line_defect_check();
"""

REVERSE = """
DROP TRIGGER quotes_line_defect_check ON quotes_quoteline;
DROP FUNCTION quotes_line_defect_check();
"""


class Migration(migrations.Migration):
    dependencies = [("quotes", "0002_integrity_protect"), ("core", "0010_defect_one_site")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
