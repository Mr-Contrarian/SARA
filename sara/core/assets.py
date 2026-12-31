"""Creating assets from outside core (stage 4a4 brief 9.10). Returns approval does not use this yet."""
from .models import Asset


def create_asset(site_id, location_id, class_id, values, user=None, rate_variant=""):
    """Validate (field values, container barcode rule, location on the site) and create one active asset.

    Raises ValidationError with every problem found; nothing is written then. `user` is recorded on the audit
    entry when given. Returns the saved Asset (its ref set)."""
    from .audit import acting_user

    asset = Asset(
        site_id=site_id, location_id=location_id, asset_class_id=class_id, values=dict(values or {}),
        rate_variant=rate_variant or "", status=Asset.Status.ACTIVE,
    )
    asset.full_clean()  # Asset.clean runs clean_values for the class and the container barcode rule
    with acting_user(user):
        asset.save()
    return asset


BATCH = 500


def create_locations(site_id, levels_list, user=None):
    """Create one Location per (level1..level4) tuple on the site, in order, with their audit entries, in batches
    (no queries per location). The caller has checked the tuples are new for the site and filled left to right.
    Returns the saved Locations in the same order."""
    from .audit import write_created
    from .models import Location

    made = Location.objects.bulk_create(
        [Location(site_id=site_id, level1=lv[0], level2=lv[1], level3=lv[2], level4=lv[3]) for lv in levels_list],
        batch_size=BATCH,
    )
    write_created(made, user)
    return made


def create_assets(rows, user=None):
    """Create many active assets at once. `rows` are (site_id, location_id, class_id, values, rate_variant) whose
    values the caller has already cleaned (the register import does it in memory); nothing is validated here, so
    use `create_asset` for a single asset. Refs come as one block from the sequence; audit entries are written
    explicitly because bulk_create sends no signals. Returns the saved Assets in row order."""
    from .audit import write_created
    from .models import next_asset_refs

    refs = next_asset_refs(len(rows))
    assets = [
        Asset(site_id=site_id, location_id=location_id, asset_class_id=class_id, values=dict(values or {}),
              rate_variant=variant or "", status=Asset.Status.ACTIVE, asset_ref=ref)
        for (site_id, location_id, class_id, values, variant), ref in zip(rows, refs)
    ]
    made = Asset.objects.bulk_create(assets, batch_size=BATCH)
    write_created(made, user)
    return made
