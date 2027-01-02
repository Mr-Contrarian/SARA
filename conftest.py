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
    test depends on which tests ran before it on the same worker (parallel runs, any order).

    The last test of a worker (`nextitem` is None) is torn down together with the session's databases, so by
    the time the code below runs, the connection points at the REAL database again. Rebuilding then would drop
    the real database's schema (and race with the other workers doing the same). Only a test database is
    rebuilt; at the end of the session the test database is destroyed anyway."""
    yield
    if _is_transactional(item):
        from pytest_django.plugin import blocking_manager_key

        from sara.core.tests.helpers import is_test_database, rebuild_database

        with item.config.stash[blocking_manager_key].unblock():
            if is_test_database():
                rebuild_database()


@pytest.fixture(autouse=True)
def _no_default_layouts(request):
    """A new client gets its default report layouts (4a8 A4). Most tests build clients and expect to start with no
    templates, so the receiver is off unless the test is marked `default_layouts`."""
    if request.node.get_closest_marker("default_layouts"):
        yield
        return
    from django.db.models.signals import post_save

    from sara.modules.customer_reports import receivers

    post_save.disconnect(receivers.client_created, sender="core.Client", dispatch_uid="customer_reports_client_layouts")
    try:
        yield
    finally:
        post_save.connect(receivers.client_created, sender="core.Client", dispatch_uid="customer_reports_client_layouts")


@pytest.fixture
def update_golden(request):
    return request.config.getoption("--update-golden")
