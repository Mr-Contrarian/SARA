"""Core-only builders for tests: no module imports here."""
import itertools
from datetime import date

from sara.core.models import (
    Asset, AssetClass, Client, Contract, Frequency, Location, Site, ClassGroup,
)


_n = itertools.count(1)


def make_contract(code=None):
    code = code or f"T{next(_n)}"
    client = Client.objects.create(name=f"Test {code}", code=code)
    return Contract.objects.create(
        client=client, name="Test contract", number=f"N-{code}", start_date=date(2026, 1, 1)
    )


def make_site(contract=None, code=None):
    code = code or f"S{next(_n)}"
    contract = contract or make_contract()
    return Site.objects.create(contract=contract, name=f"Site {code}", code=code)


def make_asset(site=None, **kwargs):
    site = site or make_site()
    location = kwargs.pop("location", None) or Location.objects.get_or_create(site=site, level1="B1")[0]
    cls = kwargs.pop("asset_class", None) or AssetClass.objects.get_or_create(
        group=ClassGroup.objects.get(name="CCTV"), name="Test camera"
    )[0]
    values = kwargs.pop("values", None)
    if values is None:
        values = {"description": "x"}
    return Asset.objects.create(site=site, location=location, asset_class=cls, values=values, **kwargs)


def freq(code="6M"):
    return Frequency.objects.get(code=code)


def migrate_latest():
    """Bring every app to its newest migration (migration tests leave older states behind)."""
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


def rebuild_database():
    """Drop every table and migrate from scratch: transactional tests that flush the database also
    remove migrated data (ready-made fields, presets), so migration and e2e tests rebuild around them."""
    from django.core.management import call_command
    from django.db import connection

    with connection.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    call_command("migrate", verbosity=0)
