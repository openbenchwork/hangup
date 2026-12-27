# hangup

**Does your LLM gateway stop upstream generation when the client leaves?**

`hangup` is a deterministic, CPU-only Docker harness that hangs up on
OpenAI- and Anthropic-style requests at scripted points and inspects a fake
upstream's timestamped log to see whether the gateway actually closed the
upstream connection. It covers non-streaming and streaming requests, reverse
proxies, multi-hop chains, and records both cancellation and spend/usage
mismatches.

No GPU, no real model, no paid APIs, no API keys. The upstream is a local
scripted server; gateway containers run on private Docker bridge networks with
only loopback (`127.0.0.1`) published ports.

## Gate result

Pre-registered criteria live in [`GATE.md`](GATE.md) (copied unchanged from
batch 06 before implementation). The automated check is
`uv run python experiments/check_gate.py`, which recomputes everything from
checked-in raw evidence and writes [`reports/gate.json`](reports/gate.json).

| ID | Criterion | Observed | Passed |
|---|---|---|---|
| S1 | >=6 targets pinned by digest, >=150 target-scenario results | 9 digest-pinned targets; 350 target-scenario results | yes |
| S2 | Both cited bugs reproduced (LiteLLM 1.113.2, MLflow 3.16.0) | `cited_reproduced = 2` (both non-streaming LEAK, streaming CANCELLED) | yes |
| S3 | LiteLLM `cancel_on_disconnect: true` flips verdict | stock early/late LEAK -> true early/late CANCELLED (`fix_flip = true`) | yes |
| S4 | 0 misclassifications in >=50 direct-to-upstream controls | 60 controls, 0 misclassifications (20 COMPLETE, 40 CANCELLED) | yes |
| S5 | >=98% identical verdicts over 5 repeats | 100.00% (350/350 identical across 70 groups x 5 repeats; instability 0.00%) | yes |
| S6 | Peak memory <=8 GB | 2.3259 GiB (2,497,388,544 bytes; 6,116 samples) | yes |

Kill criteria: K1 not triggered (both cited bugs reproduced); K2 not triggered
(instability 0.00%); K3 not triggered (7 targets show a leak or spend mismatch,
threshold <3). Automated result: **`gate_passed = true`**, all success criteria
passed and no kill criterion triggered (`reports/gate.json`).

## Snapshot findings

- **LiteLLM 1.113.2 (stock):** non-streaming client hang-ups leak in both
  OpenAI and Anthropic-style routes — the fake upstream generated all 18 tokens
  after the client closed (early/late majority `LEAK`, 5/5 repeats each, 9–16
  tokens after hang-up). Streaming hang-ups cancel in ~20 ms. Setting
  `general_settings.cancel_on_disconnect: true` flips the non-streaming early
  and late verdicts to `CANCELLED` (5/5 each; cancel latency ~4–16 ms).
- **MLflow 3.16.0 AI Gateway:** same split — non-streaming hang-ups leak
  (OpenAI early/late and Anthropic early all 5/5 `LEAK`, 9–18 tokens after
  hang-up); streaming hang-ups cancel (~20 ms). Reproduces issue #29305 on the
  pinned `v3.16.0` image.
- **Portkey Gateway 1.15.2:** leaks in both modes — all 25 hang-up rows
  (non-streaming early/late, streaming mid, both protocols) are `LEAK` with
  15–16 tokens generated after hang-up.
- **Bifrost v2.9.2:** cancels within the 0.6 s grace window (`CANCELLED` 25/25)
  but takes ~0.1–0.4 s to close upstream, so 1–3 tokens are generated after
  every hang-up (25/25 spend mismatches). Traefik v3.8.3 cancels in ~0–25 ms
  with 1 token after hang-up in 2 of 25 hang-up runs at the 0.35 s boundary.
  Envoy v1.35.13 and nginx 1.30.9 cancel with 0 tokens after hang-up.
- **Multi-hop chains:** Envoy -> stock LiteLLM and nginx -> MLflow both leak
  non-streaming work even though the front proxy closes its own client-facing
  socket (15/35 rows `LEAK` each, up to 17–18 tokens after hang-up). The inner
  gateway's missing disconnect watch undoes the front proxy's cancellation.
- **Controls and stability:** all complete controls across every target
  returned usage total 28, matching the upstream's 10 prompt + 18 completion
  tokens (0 usage mismatches); 60 direct-to-upstream controls had 0
  misclassifications (max 1 boundary-race token after hang-up); all 350
  target results repeated identically across 5 runs; peak sampled memory
  2.3259 GiB.

Full narrative: [`reports/findings.md`](reports/findings.md); per-group table:
[`reports/matrix.csv`](reports/matrix.csv); raw rows:
[`reports/results.json`](reports/results.json),
[`reports/controls.json`](reports/controls.json).

## Quick start

```bash
uv sync --frozen
uv run python -m hangup targets          # pinned images/digests
uv run pytest                            # offline tests
uv run pytest -o addopts="" -m live tests/test_live.py   # Docker live tests
uv run python experiments/run_experiment.py --repeats 5  # ~12 min full benchmark
uv run python experiments/make_report.py # reports/findings.md + matrix.csv
uv run python experiments/check_gate.py  # reports/gate.json
```

The full run creates a fresh private Docker network per target/variant, starts
the fake upstream plus the pinned gateway containers, runs 7 scenarios x 5
repeats for each of 9 target adapters plus 60 direct-to-upstream controls, and
removes containers/networks in `finally`. Runtime data stays under ignored
`.runtime/`.

## Targets (pinned by digest)

| Target id | Product | Version | Scenario coverage |
|---|---|---|---|
| `litellm` | LiteLLM Proxy | 1.113.2 | stock `cancel_on_disconnect: false` + `cancel_on_disconnect: true` variant |
| `mlflow` | MLflow AI Gateway | 3.16.0 | SQLite server, v3 REST-created secrets/model definitions/endpoints |
| `bifrost` | Bifrost | v2.9.2 | OpenAI + Anthropic providers, loopback gateway auth disabled |
| `envoy` | Envoy | v1.35.13 | static HTTP connection manager reverse proxy |
| `nginx` | nginx | 1.30.9 | `proxy_buffering off`, HTTP/1.1 reverse proxy |
| `portkey` | Portkey Gateway | 1.15.2 | provider/custom-host via `x-portkey-*` headers |
| `traefik` | Traefik | v3.8.3 | file provider reverse proxy |
| `envoy_to_litellm` | Envoy -> LiteLLM | v1.35.13 -> 1.113.2 | multi-hop |
| `nginx_to_mlflow` | nginx -> MLflow | 1.30.9 -> 3.16.0 | multi-hop |

Each row is backed by digest-pinned image references verified with
`docker image inspect` before running; see
[`reports/targets.json`](reports/targets.json) for digests and canonical refs.

## Scenarios

Per target variant, five repeats each: OpenAI non-streaming hang-up at 0.35 s
and 0.90 s, OpenAI streaming hang-up after 4 SSE events, Anthropic
non-streaming hang-up at 0.35 s, Anthropic streaming hang-up after 4 SSE
events, and two no-hang-up complete controls. Complete controls also compare
gateway-reported token usage with upstream usage.

Verdicts: `CANCELLED` (upstream connection closed within 0.6 s of client
hang-up), `LEAK` (upstream completed or cancelled later), `COMPLETE` (control
full response). See [`docs/methodology.md`](docs/methodology.md) for the exact
rules, fake-upstream timing (18 tokens at 100 ms), spend/usage definitions,
and memory measurement.

## CLI and API

```bash
# Run the Docker benchmark (supports --targets/--scenarios/--repeats subsets)
hangup run --repeats 5

# Probe your own gateway pointed at hangup's fake upstream:
# 1) run the fake upstream with a log dir, 2) configure your gateway to call it,
# 3) run the probes through your gateway.
python -m hangup.fake_upstream --port 18080 --log-dir /tmp/hangup-upstream
hangup check --base-url http://127.0.0.1:4000 \
  --openai-model your-model --upstream-log /tmp/hangup-upstream/upstream.jsonl \
  --header 'x-api-key: dummy'
# exit code 0 = no leak/usage mismatch on probes, 1 = leak/error

hangup targets   # print pinned target manifest
```

Python API: `hangup.runner.run_experiment(out_dir=..., repeats=5, targets=None,
scenarios=None, include_controls=True)` returns the report dict and writes
`run.json`, `results.json`, `controls.json`, `targets.json`, `memory.json`,
`summary.json`.

## Prior art and honesty

- **Closest prior art:** Sorami Consulting (2026), *vLLM Keeps Generating After
  Cancel Unless the Client Closes the Connection* —
  <https://sorami.com.au/research/llm-tokens-after-cancel/> and data/evidence at
  <https://github.com/Sorami-Consulting-AU/llm-tokens-after-cancel>. It measured
  scheduler-accepted tokens after **streaming** cancellations on vLLM 0.31.0,
  SGLang 0.5.21, LiteLLM 1.105.1 and Bifrost (v2.3.0) on real GPUs in
  Kubernetes. The repository describes itself as data/evidence only, not a
  reusable arbitrary-gateway harness; its published arms are streaming-only.
  We do not claim novelty over the streaming leak finding; we add
  non-streaming tests, reverse proxies, multi-hop chains, a scripted fake
  upstream, Anthropic-style requests, and an automated gate.
- **Cited bugs:** LiteLLM issue #58558 (non-streaming client hang-up does not
  abort upstream; open) and MLflow issue #29305 (MLflow 3.16.0 AI Gateway
  non-streaming requests continue after disconnect; closed). LiteLLM PR #54755
  documents the read-on-vs-cancel billing trade-off that motivates recording
  both cancellation and spend/usage. Reproductions here are on pinned images
  with a fake upstream and match the issue descriptions; they are not
  maintainer confirmations and do not measure GPU time or money.
- **Distinct from `fieldproof`:** `fieldproof` tests dropped response fields;
  this project tests client-disconnect cancellation.

## Limitations

- Upstream is a deterministic Python fake (18 tokens, 100 ms/token, 1.8 s).
  Tokens counted after hang-up are fake token ticks, not GPU work or dollars.
- Spend mismatch means unread upstream tokens generated after client hang-up,
  or complete-control usage disagreeing with upstream; gateway billing
  databases were not queried.
- One configuration per gateway version; retry policies, worker counts, TLS,
  and production auth were not swept.
- The 8 GiB memory metric covers only hangup's active containers plus runner
  RSS sampled every 100 ms, not the whole host or Docker daemon.
- The benchmark is bounded: 9 target adapters x 7 scenarios x 5 repeats = 350
  target-scenario rows plus 60 direct controls, from the run recorded in
  `reports/`.

## Development

```bash
uv run ruff check .
uv run pytest
uv build
```

CI (`.github/workflows/ci.yml`) runs offline lint/tests, `uv build`, the gate
check with a freshness diff on `reports/gate.json`, and a separate `live` job
that runs Docker-backed real-gateway tests (no secrets, pinned images).

## License

Apache-2.0. See [`LICENSE`](LICENSE).
