"""Core-only builders for tests: no module imports here."""
import itertools
from datetime import date

from sara.core.models import (
    Asset, AssetClass, Client, Contract, Frequency, Location, Site, Subsystem,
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
    location = kwargs.pop("location", None) or Location.objects.get_or_create(site=site, building="B1")[0]
    cls = kwargs.pop("asset_class", None) or AssetClass.objects.get_or_create(
        subsystem=Subsystem.objects.get(name="CCTV"), name="Test camera"
    )[0]
    return Asset.objects.create(site=site, location=location, asset_class=cls, description="x", **kwargs)


def freq(code="6M"):
    return Frequency.objects.get(code=code)
