.PHONY: install test lint run build docs docs-clean clean

install:
	python -m pip install -e ".[dev]"

test:
	QT_QPA_PLATFORM=offscreen python -m pytest -q

lint:
	python -m ruff check src tests
	python -m ruff format --check src tests
	python -m ty check

run:
	PYTHONPATH=src python -m graphmatrix

build:
	bash packaging/build.sh

docs:
	python docs/build_docs.py

docs-clean:
	rm -rf docs/_build docs/auto_examples docs/sg_execution_times.rst

clean:
	rm -rf build dist .pytest_cache docs/_build docs/auto_examples docs/sg_execution_times.rst
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
