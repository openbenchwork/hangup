.PHONY: run report gate test live-test lint build

run:
	uv run python experiments/run_experiment.py --repeats 5

report:
	uv run python experiments/make_report.py

gate:
	uv run python experiments/check_gate.py

test:
	uv run pytest

live-test:
	uv run pytest -o addopts="" -m live tests/test_live.py

lint:
	uv run ruff check .

build:
	uv build
