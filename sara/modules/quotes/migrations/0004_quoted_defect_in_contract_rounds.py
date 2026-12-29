"""Stage 4a2: a quoted defect belongs to the quote's contract through its round; a defect with no round
belongs to the contract's client (sites no longer have a contract)."""
from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION quotes_line_defect_check() RETURNS trigger AS $$
BEGIN
    IF NEW.defect_id IS NOT NULL AND NOT EXISTS (
        SELECT 1
        FROM core_defect d
        LEFT JOIN core_asset a ON a.id = d.asset_id
        LEFT JOIN core_location l ON l.id = d.location_id
        JOIN core_site s ON s.id = COALESCE(a.site_id, l.site_id)
        JOIN quotes_quote q ON q.id = NEW.quote_id
        JOIN core_contract c ON c.id = q.contract_id
        LEFT JOIN core_round r ON r.id = d.round_id
        WHERE d.id = NEW.defect_id
          AND CASE WHEN d.round_id IS NOT NULL THEN r.contract_id = q.contract_id
                   ELSE s.client_id = c.client_id END
    ) THEN
        RAISE EXCEPTION 'A quoted defect must belong to the quote''s contract.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

REVERSE = """
CREATE OR REPLACE FUNCTION quotes_line_defect_check() RETURNS trigger AS $$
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
"""


class Migration(migrations.Migration):
    dependencies = [("quotes", "0003_quoted_defect_in_contract"), ("core", "0020_site_client_round_contract")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
