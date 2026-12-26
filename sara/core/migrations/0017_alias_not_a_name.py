from django.db import migrations

# Integrity rule 5 in the database (spec 2.5): an alias may not equal (case-insensitive, trimmed) any
# class name, or any manufacturer name for manufacturer aliases.
FORWARD = """
CREATE FUNCTION core_asset_class_alias_check() RETURNS trigger AS $$
DECLARE
    other text;
BEGIN
    SELECT name INTO other FROM core_assetclass WHERE lower(btrim(name)) = lower(btrim(NEW.alias)) LIMIT 1;
    IF other IS NOT NULL THEN
        RAISE EXCEPTION '''%'' is already a name or alias of %.', btrim(NEW.alias), other
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER core_asset_class_alias_check BEFORE INSERT OR UPDATE OF alias ON core_assetclassalias
    FOR EACH ROW EXECUTE FUNCTION core_asset_class_alias_check();

CREATE FUNCTION core_manufacturer_alias_check() RETURNS trigger AS $$
DECLARE
    other text;
BEGIN
    SELECT name INTO other FROM core_manufacturer WHERE lower(btrim(name)) = lower(btrim(NEW.alias)) LIMIT 1;
    IF other IS NOT NULL THEN
        RAISE EXCEPTION '''%'' is already a name or alias of %.', btrim(NEW.alias), other
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER core_manufacturer_alias_check BEFORE INSERT OR UPDATE OF alias ON core_manufactureralias
    FOR EACH ROW EXECUTE FUNCTION core_manufacturer_alias_check();
"""

REVERSE = """
DROP TRIGGER core_manufacturer_alias_check ON core_manufactureralias;
DROP FUNCTION core_manufacturer_alias_check();
DROP TRIGGER core_asset_class_alias_check ON core_assetclassalias;
DROP FUNCTION core_asset_class_alias_check();
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0016_alias_unique_trimmed")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
