.PHONY: bootstrap install test lint rust-check rust-test check smoke smoke-packaged run build docs docs-clean clean

bootstrap:
	python -m pip install --upgrade pip
	python -m pip install -e ".[dev,docs]"
	python -m pre_commit install --hook-type pre-commit
	python -m pre_commit install --hook-type pre-push

install:
	python -m pip install -e ".[dev]"

test:
	python -m pytest -q

lint:
	python -m ruff check src tests
	python -m ruff format --check src tests
	python -m ty check

rust-check:
	cargo fmt --all -- --check
	cargo clippy --workspace --all-targets -- -D warnings

rust-test:
	cargo test --workspace --exclude graphmatrix-gpui

check: lint rust-check rust-test test
	python docs/build_docs.py

smoke:
	python packaging/smoke_bridge.py --python-module
	python scripts/smoke_native.py --binary target/release/graphmatrix-gpui

smoke-packaged:
	python scripts/smoke_packaged_bridge.py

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
