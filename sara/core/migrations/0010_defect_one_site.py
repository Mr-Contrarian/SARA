from django.db import migrations

FORWARD = """
CREATE FUNCTION core_defect_site_check() RETURNS trigger AS $$
DECLARE
    asset_site bigint;
    loc_site bigint;
    round_site bigint;
BEGIN
    IF NEW.asset_id IS NOT NULL THEN
        SELECT site_id INTO asset_site FROM core_asset WHERE id = NEW.asset_id;
    END IF;
    IF NEW.location_id IS NOT NULL THEN
        SELECT site_id INTO loc_site FROM core_location WHERE id = NEW.location_id;
    END IF;
    IF NEW.round_id IS NOT NULL THEN
        SELECT site_id INTO round_site FROM core_round WHERE id = NEW.round_id;
    END IF;
    IF (asset_site IS NOT NULL AND loc_site IS NOT NULL AND asset_site <> loc_site)
       OR (round_site IS NOT NULL AND COALESCE(asset_site, loc_site) IS NOT NULL
           AND round_site <> COALESCE(asset_site, loc_site)) THEN
        RAISE EXCEPTION 'A defect''s asset, location and round must be on one site.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER core_defect_site_check BEFORE INSERT OR UPDATE OF asset_id, location_id, round_id ON core_defect
    FOR EACH ROW EXECUTE FUNCTION core_defect_site_check();
"""

REVERSE = """
DROP TRIGGER core_defect_site_check ON core_defect;
DROP FUNCTION core_defect_site_check();
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0009_asset_site_matches_location")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
