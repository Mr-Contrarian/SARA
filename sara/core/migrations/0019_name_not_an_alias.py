from django.db import migrations

# Integrity rule 5 in the database, the other direction (stage 3b-2 brief 2.2): a class or manufacturer
# may not be created or renamed to a name equal (case-insensitive, trimmed) to an alias of any class
# (or, for manufacturers, any manufacturer alias).
FORWARD = """
CREATE FUNCTION core_asset_class_name_check() RETURNS trigger AS $$
DECLARE
    other text;
BEGIN
    SELECT c.name INTO other FROM core_assetclassalias a JOIN core_assetclass c ON c.id = a.asset_class_id
        WHERE lower(btrim(a.alias)) = lower(btrim(NEW.name)) LIMIT 1;
    IF other IS NOT NULL THEN
        RAISE EXCEPTION '''%'' is already a name or alias of %.', btrim(NEW.name), other
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER core_asset_class_name_check BEFORE INSERT OR UPDATE OF name ON core_assetclass
    FOR EACH ROW EXECUTE FUNCTION core_asset_class_name_check();

CREATE FUNCTION core_manufacturer_name_check() RETURNS trigger AS $$
DECLARE
    other text;
BEGIN
    SELECT m.name INTO other FROM core_manufactureralias a JOIN core_manufacturer m ON m.id = a.manufacturer_id
        WHERE lower(btrim(a.alias)) = lower(btrim(NEW.name)) LIMIT 1;
    IF other IS NOT NULL THEN
        RAISE EXCEPTION '''%'' is already a name or alias of %.', btrim(NEW.name), other
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER core_manufacturer_name_check BEFORE INSERT OR UPDATE OF name ON core_manufacturer
    FOR EACH ROW EXECUTE FUNCTION core_manufacturer_name_check();
"""

REVERSE = """
DROP TRIGGER core_manufacturer_name_check ON core_manufacturer;
DROP FUNCTION core_manufacturer_name_check();
DROP TRIGGER core_asset_class_name_check ON core_assetclass;
DROP FUNCTION core_asset_class_name_check();
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0018_field_audience_check")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
