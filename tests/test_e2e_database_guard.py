"""The e2e scenario must run on the test database even when it is the first thing to run (fix round 2)."""
import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
from django.conf import settings

ROOT = Path(__file__).resolve().parent.parent


def _connect(dbname):
    cfg = settings.DATABASES["default"]
    return psycopg.connect(
        dbname=dbname, user=cfg.get("USER") or None, password=cfg.get("PASSWORD") or None,
        host=cfg.get("HOST") or None, port=cfg.get("PORT") or None, autocommit=True)


def _url(name):
    cfg = settings.DATABASES["default"]
    auth = ""
    if cfg.get("USER"):
        auth = cfg["USER"] + (f":{cfg['PASSWORD']}" if cfg.get("PASSWORD") else "") + "@"
    port = f":{cfg['PORT']}" if cfg.get("PORT") else ""
    return f"postgres://{auth}{cfg.get('HOST') or ''}{port}/{name}"


# Not a django_db test: it talks to the server directly and runs the scenario in a child process.
def test_e2e_scenario_alone_on_a_fresh_database_never_touches_the_real_one():
    """Regression: `world` once rebuilt whatever database the connection pointed at when no test database
    existed yet. A throwaway 'real' database stands in for DATABASE_URL: the scenario's first step run alone must pass
    and leave it with no tables."""
    name = f"sara_guard_{uuid.uuid4().hex[:8]}"
    with _connect("postgres") as c:
        c.execute(f'CREATE DATABASE "{name}"')
    try:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("COV_CORE", "COVERAGE", "PYTEST_XDIST"))}
        env["DATABASE_URL"] = _url(name)
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/e2e/test_round_trip.py::test_1_setup", "-n", "0", "-q", "-p", "no:cov"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-1000:]
        with _connect(name) as c:
            tables = c.execute(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'").fetchone()[0]
        assert tables == 0, f"the throwaway real database was touched: {tables} tables"
    finally:
        with _connect("postgres") as c:
            for n in (name, f"test_{name}"):
                c.execute(f'DROP DATABASE IF EXISTS "{n}" WITH (FORCE)')
