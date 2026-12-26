from django.db import migrations

FORWARD = """
CREATE FUNCTION core_asset_site_check() RETURNS trigger AS $$
BEGIN
    IF NEW.site_id IS DISTINCT FROM (SELECT site_id FROM core_location WHERE id = NEW.location_id) THEN
        RAISE EXCEPTION 'The asset''s site must be its location''s site.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER core_asset_site_check BEFORE INSERT OR UPDATE OF site_id, location_id ON core_asset
    FOR EACH ROW EXECUTE FUNCTION core_asset_site_check();

CREATE FUNCTION core_location_site_check() RETURNS trigger AS $$
BEGIN
    IF NEW.site_id IS DISTINCT FROM OLD.site_id
       AND EXISTS (SELECT 1 FROM core_asset WHERE location_id = NEW.id) THEN
        RAISE EXCEPTION 'A location with assets on it cannot move to another site.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER core_location_site_check BEFORE UPDATE OF site_id ON core_location
    FOR EACH ROW EXECUTE FUNCTION core_location_site_check();
"""

REVERSE = """
DROP TRIGGER core_location_site_check ON core_location;
DROP FUNCTION core_location_site_check();
DROP TRIGGER core_asset_site_check ON core_asset;
DROP FUNCTION core_asset_site_check();
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0008_integrity_protect")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
