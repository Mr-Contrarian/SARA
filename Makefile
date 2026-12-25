BIN := .venv/bin

.PHONY: check test
check:
	$(BIN)/lint-imports
	$(BIN)/python manage.py check
	$(BIN)/python manage.py makemigrations --check --dry-run
	$(BIN)/python manage.py check_help
	$(BIN)/coverage erase
	$(BIN)/coverage run -m pytest
	$(BIN)/python scripts/check_coverage.py 85

test:
	$(BIN)/pytest
