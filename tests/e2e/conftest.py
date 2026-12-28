"""The e2e scenario uses the database through the module-scoped `world` fixture, not through the
`django_db` marker (a per-test transaction or flush would wipe the state the steps hand to each other).

pytest-django decides which databases to create by looking for that marker (or the `db` fixtures) on the
collected tests. With only e2e tests collected (`pytest tests/e2e/test_round_trip.py`) it finds none, creates
no test database, and `world` would run against the real DATABASE_URL database. So every item that uses
`world` is declared to need the default database, here, without the per-test wrapping."""
import pytest_django.fixtures as _fixtures

_original = _fixtures._get_databases_for_test


def _databases_for_test(test):
    if "world" in getattr(test, "fixturenames", ()):
        return ("default",), False
    return _original(test)


_fixtures._get_databases_for_test = _databases_for_test
