# AGENTS.md — hangup

## Project

`hangup` measures whether LLM gateways abort upstream generation when a client
disconnects mid-request. It runs pinned open-source gateway images on private
Docker bridge networks against a deterministic fake OpenAI/Anthropic-style
upstream. No GPU, no real model, no paid APIs, no secrets.

## Layout

- `src/hangup/` — fake upstream, raw-socket hang-up client, classification,
  Docker runner, pinned target catalogue, CLI.
- `experiments/` — `run_experiment.py` (live benchmark), `make_report.py`
  (generates `reports/findings.md` + `reports/matrix.csv`), `check_gate.py`
  (recomputes `reports/gate.json` from checked-in raw evidence).
- `reports/` — checked-in evidence; do not hand-edit numbers.
- `tests/` — offline unit tests (default `pytest`), plus `live` tests behind
  the `live` marker (`pytest -o addopts="" -m live tests/test_live.py`).

## Commands

```bash
uv sync --frozen
uv run ruff check .
uv run pytest
uv run python experiments/check_gate.py
uv run python experiments/run_experiment.py --repeats 5
uv run python experiments/make_report.py
```

## Rules

- Keep all Docker ports bound to `127.0.0.1`; use private user-defined Docker
  networks; clean up containers and networks in `finally` (the runner does).
- Do not weaken `GATE.md` criteria. If a cited bug fails to reproduce or the
  gate fails, report failure rather than lowering thresholds.
- Runtime artifacts go under ignored `.runtime/`; files there may be root-owned
  inside containers, so log directories are pre-created and world-writable.
- No paid LLM calls, keys, GPU use or public listeners. Upstream is the fake
  server in `src/hangup/fake_upstream.py` (1.8 s, 18 tokens, 100 ms/token).
- Checked-in reports must be regenerated from real runs only.
- A run takes ~10–15 minutes for 350 target results + 60 direct controls.
