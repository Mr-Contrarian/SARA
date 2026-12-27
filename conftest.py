import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--update-golden", action="store_true", default=False,
        help="Rewrite golden files instead of failing on a difference.",
    )


def _is_transactional(item):
    marker = item.get_closest_marker("django_db")
    return bool((marker and marker.kwargs.get("transaction")) or "transactional_db" in item.fixturenames)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item, nextitem):
    """A transactional test flushes the database, which also removes the migrated data (ready-made
    fields, class groups, presets) that later tests read. Rebuild once its own teardown has run, so no
    test depends on which tests ran before it on the same worker (parallel runs, any order)."""
    yield
    if _is_transactional(item):
        from pytest_django.plugin import blocking_manager_key

        from sara.core.tests.helpers import rebuild_database

        with item.config.stash[blocking_manager_key].unblock():
            rebuild_database()


@pytest.fixture
def update_golden(request):
    return request.config.getoption("--update-golden")
