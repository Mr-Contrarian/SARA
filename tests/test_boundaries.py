"""Module-boundary checks that import-linter cannot express (brief 7)."""
import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "sara"
MODULES = ["class_library", "work_order_rules", "rounds", "returns", "pricing", "quotes", "billing", "reports", "register_import"]
ALLOWED_FILES = {"api", "events"}


def imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name


def production_files(package):
    for path in package.rglob("*.py"):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        yield path


@pytest.mark.parametrize("module", MODULES)
def test_module_touches_other_modules_only_through_api_or_events(module):
    for path in production_files(ROOT / "modules" / module):
        for name in imports(path):
            parts = name.split(".")
            if parts[:2] == ["sara", "modules"] and parts[2] != module:
                assert len(parts) >= 4 and parts[3] in ALLOWED_FILES, f"{path}: imports {name}"


def test_core_imports_no_module_or_demo():
    for path in production_files(ROOT / "core"):
        for name in imports(path):
            assert not name.startswith(("sara.modules", "sara.demo")), f"{path}: imports {name}"


def test_no_module_imports_demo():
    for path in production_files(ROOT / "modules"):
        for name in imports(path):
            assert not name.startswith("sara.demo"), path


def test_nothing_in_sara_imports_the_demo_except_its_own_package():
    for path in production_files(ROOT):
        if "demo" in path.relative_to(ROOT).parts:
            continue
        for name in imports(path):
            assert not name.startswith("sara.demo"), path


def test_linter_fails_on_a_throwaway_boundary_violation():
    """Brief 7: write a module file importing another module's models, expect lint-imports to fail."""
    import subprocess
    import sys

    repo = ROOT.parent
    linter = Path(sys.executable).parent / "lint-imports"
    clean = subprocess.run([str(linter)], cwd=repo, capture_output=True, text=True)
    assert clean.returncode == 0, clean.stdout
    probe = ROOT / "modules" / "quotes" / "_boundary_probe.py"
    probe.write_text("from sara.modules.pricing.models import RateLine\n", encoding="utf-8")
    try:
        broken = subprocess.run([str(linter)], cwd=repo, capture_output=True, text=True)
    finally:
        probe.unlink()
    assert broken.returncode != 0
    assert "_boundary_probe" in broken.stdout
    assert not probe.exists()


@pytest.mark.parametrize("probe_dir", [("modules", "quotes", "tests"), ("demo", "tests")])
def test_linter_fails_when_a_test_file_imports_another_modules_models(probe_dir):
    """Spec 11b.1: tests obey the module boundaries; the contracts do not exempt `tests`."""
    import subprocess
    import sys

    repo = ROOT.parent
    linter = Path(sys.executable).parent / "lint-imports"
    probe = ROOT.joinpath(*probe_dir) / "test_boundary_probe.py"
    probe.write_text("from sara.modules.pricing.models import RateLine\n", encoding="utf-8")
    try:
        broken = subprocess.run([str(linter)], cwd=repo, capture_output=True, text=True)
    finally:
        probe.unlink()
    assert broken.returncode != 0
    assert "test_boundary_probe" in broken.stdout
    assert not probe.exists()


def test_linter_fails_when_returns_tests_import_billing():
    """Brief 10.12: returns must not know billing, tests included."""
    import subprocess
    import sys

    repo = ROOT.parent
    linter = Path(sys.executable).parent / "lint-imports"
    probe = ROOT / "modules" / "returns" / "tests" / "test_boundary_probe.py"
    probe.write_text("from sara.modules.billing import api\n", encoding="utf-8")
    try:
        broken = subprocess.run([str(linter)], cwd=repo, capture_output=True, text=True)
    finally:
        probe.unlink()
    assert broken.returncode != 0
    assert "test_boundary_probe" in broken.stdout
