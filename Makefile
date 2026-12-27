BIN := .venv/bin
# Tests run across all cores; `make check XDIST='-n 0'` runs the same suite serially.
XDIST ?= -n auto

.PHONY: check test
check:
	$(BIN)/lint-imports
	$(BIN)/python manage.py check
	$(BIN)/python manage.py makemigrations --check --dry-run
	$(BIN)/python manage.py check_help
	$(BIN)/coverage erase
	$(BIN)/pytest $(XDIST) --cov --cov-report=
	$(BIN)/python scripts/check_coverage.py 85

test:
	$(BIN)/pytest $(XDIST)
