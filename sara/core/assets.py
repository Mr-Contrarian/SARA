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
