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


def make_site(contract=None, code=None, client=None):
    """A site of `client`, else of the contract's client, else of a new client (sites belong to the client)."""
    code = code or f"S{next(_n)}"
    client = client or (contract or make_contract()).client
    return Site.objects.create(client=client, name=f"Site {code}", code=code)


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
    if ("core", "0020_site_client_round_contract") not in executor.loader.applied_migrations:
        # Old-state migration tests leave sites and rounds behind; 0020 refuses to run over them (4a2, 11.3).
        with connection.cursor() as cur:
            cur.execute("TRUNCATE core_round, core_site CASCADE")
    executor.migrate(executor.loader.graph.leaf_nodes())


def is_test_database():
    """True when the default connection points at a test database (Django names them `test_<name>`, and
    pytest-xdist adds `_gwN`). After the session's databases are torn down, the connection points at the
    real database again."""
    from django.db import connection

    return str(connection.settings_dict["NAME"]).startswith("test_")


def rebuild_database():
    """Drop every table and migrate from scratch: transactional tests that flush the database also
    remove migrated data (ready-made fields, presets), so migration and e2e tests rebuild around them.

    Refuses to run on anything but a test database: DROP SCHEMA on the real one would destroy its data."""
    from django.core.management import call_command
    from django.db import connection

    if not is_test_database():
        raise RuntimeError(
            f"rebuild_database refused: {connection.settings_dict['NAME']!r} is not a test database")
    with connection.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    call_command("migrate", verbosity=0)


def contract_for(site):
    """The first contract of the site's client, made when it has none (sites belong to the client, rounds to a contract)."""
    from sara.core.models import Contract

    found = Contract.objects.filter(client=site.client).order_by("pk").first()
    if found:
        return found
    return Contract.objects.create(
        client=site.client, name="Test contract", number=f"N-{site.client.code}", start_date=date(2026, 1, 1))
