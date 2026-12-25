import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--update-golden", action="store_true", default=False,
        help="Rewrite golden files instead of failing on a difference.",
    )


@pytest.fixture
def update_golden(request):
    return request.config.getoption("--update-golden")
