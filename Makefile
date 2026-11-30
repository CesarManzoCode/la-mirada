PYTHON ?= python3

.PHONY: check

# Single check command: syntax of package and tests, then the unit tests.
check:
	@for d in lamirada tests scripts; do if [ -d $$d ]; then $(PYTHON) -m compileall -q $$d || exit 1; fi; done
	@if ls tests/test_*.py >/dev/null 2>&1; then $(PYTHON) -m unittest discover -s tests; else echo "check: no tests yet"; fi
