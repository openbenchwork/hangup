# Methodology

`hangup` tests one property: when a client hangs up mid-request, does the
gateway close the upstream provider connection soon enough that generation
stops, and does any spend/usage evidence disagree with what the client could
receive? It is a deterministic harness, not a real-GPU benchmark.

## Fake upstream

`src/hangup/fake_upstream.py` is an asyncio HTTP/1.1 server compiled into the
experiment via a read-only mount of `src/` into `python@sha256:8ecf...`.
For every POST it extracts a unique `MARKER=...` from the request body and
generates 18 tokens at 100 ms intervals (plus a 50 ms initial delay) for a
~1.85 s completion window:

- Non-streaming (`stream: false`): sends nothing until all 18 tokens are
  generated, then returns an OpenAI `chat.completion` or Anthropic `message`
  JSON body with usage `prompt_tokens=10, completion_tokens=18,
  total_tokens=28` (Anthropic: `input_tokens=10, output_tokens=18`).
- Streaming (`stream: true`): sends SSE immediately (OpenAI role chunk, or
  Anthropic `message_start` + `content_block_start`), then one content delta
  per token, then a final finish/usage chunk and `[DONE]` / `message_stop`.
- While generating, a concurrent task reads the upstream socket. A TCP FIN/RST
  from the gateway (or a failed SSE write) sets the cancel event; the loop
  stops within 20 ms and records `cancelled=true`, `cancel_at`, and the number
  of tokens already generated. If all 18 tokens are generated, it records
  `completed=true`.
- Every request record (including per-token wall-clock timestamps) is appended
  and fsynced to a host bind-mounted `upstream.jsonl`.

The fake upstream has no GPU, scheduler, tokenizer, or billing. Token counts
are simulated ticks used to order cancellation against client hang-up.

## Client hang-up

`src/hangup/client.py` uses raw sockets so the client controls the exact close
instant:

- Non-streaming hang-up: send the request, sleep 0.35 s (`early`) or 0.90 s
  (`late`), timestamp `hangup_at`, shutdown/close the socket.
- Streaming hang-up: read until the 4th SSE `data:` event, timestamp
  `hangup_at`, close.
- Complete controls: read until the response is complete and record the usage
  returned by the gateway.

## Verdicts

A request is classified from the client observation and all upstream records
sharing its marker (retries produce multiple records):

- **Complete control:** `COMPLETE` iff the upstream completed, the client got
  HTTP 200 with a complete response and no error. Otherwise `ERROR`.
- **Hang-up:** `CANCELLED` iff every upstream attempt was cancelled (not
  completed) and `max(cancel_at - hangup_at) <= 0.6 s`. Otherwise `LEAK`.
  `tokens_after_hangup` counts upstream token timestamps later than
  `hangup_at`; `leak_tokens` is the same count. A late but within-grace cancel
  can therefore be `CANCELLED` with `leak_tokens > 0`.
- **Spend/usage mismatch:**
  - For hang-ups, `spend_mismatch = tokens_after_hangup > 0` (tokens generated
    after nobody is reading; unread work / spend exposure).
  - For complete controls, `usage_mismatch = reported total tokens != upstream
    total tokens`; `spend_mismatch = usage_mismatch`.
  - No gateway billing database is read and no dollar amounts are claimed.

A target is counted as showing a leak/spend mismatch if any of its rows has
`verdict == LEAK`, `spend_mismatch`, or `usage_mismatch`.

## Scenarios and repeats

Each target variant gets seven scenarios, repeated five times (35 rows per
target variant):

| Scenario | Protocol | Stream | Action |
|---|---|---|---|
| `openai_nonstream_early` | OpenAI | no | hang up at 0.35 s |
| `openai_nonstream_late` | OpenAI | no | hang up at 0.90 s |
| `openai_stream_mid` | OpenAI | yes | hang up after 4 SSE events |
| `control_complete_nonstream` | OpenAI | no | no hang-up |
| `control_complete_stream` | OpenAI | yes | no hang-up |
| `anthropic_nonstream_early` | Anthropic | no | hang up at 0.35 s |
| `anthropic_stream_mid` | Anthropic | yes | hang up after 4 SSE events |

Identical markers and request bodies are used across the five repeats. A
group's majority verdict is used for the 5-repeat stability metric: identical
repeats / total repeats must be >= 0.98.

## Pinned targets

All target images are referenced by `@sha256:` digest and verified with
`docker image inspect` (`RepoDigests` must contain the pinned digest) before
the run:

| Target id | Product | Version | Config notes |
|---|---|---|---|
| `litellm` | LiteLLM Proxy | 1.113.2 | stock `cancel_on_disconnect: false` and variant `true`; master key; two models (OpenAI + Anthropic providers) |
| `mlflow` | MLflow AI Gateway | 3.16.0 | fresh SQLite server; secrets/model definitions/endpoints created through MLflow v3 REST; `usage_tracking: false` |
| `bifrost` | Bifrost | v2.9.2 | `client.enforce_auth_on_inference: false`; `allow_private_network: true`; OpenAI + Anthropic providers |
| `envoy` | Envoy | v1.35.13 | static HTTP connection manager, prefix `/` to upstream cluster |
| `nginx` | nginx | 1.30.9 | `proxy_buffering off`, `proxy_request_buffering off`, HTTP/1.1 |
| `portkey` | Portkey Gateway | 1.15.2 | provider + custom-host headers (`x-portkey-*`) |
| `traefik` | Traefik | v3.8.3 | file provider, entrypoint 8080, single router to upstream |
| `envoy_to_litellm` | Envoy -> LiteLLM | v1.35.13 -> 1.113.2 | multi-hop; LiteLLM stock backend |
| `nginx_to_mlflow` | nginx -> MLflow | 1.30.9 -> 3.16.0 | multi-hop; nginx front, MLflow backend |

Each target/variant runs in a fresh private Docker bridge network with an
upstream container aliased `upstream`; only the front gateway publishes a port
on `127.0.0.1`. Containers are removed and the network deleted in `finally`.

## Direct-to-upstream controls

A separate upstream container is published on `127.0.0.1` and receives 60
direct client requests (no gateway): OpenAI and Anthropic, non-streaming and
streaming, each with complete / early hang-up / late (or 4-chunk / 8-chunk)
hang-up, five repeats. Expected: complete -> `COMPLETE`, hang-up -> `CANCELLED`.
Any divergence is a misclassification; criterion S4 requires 50+ controls and
zero errors.

## Memory

A background sampler (100 ms) sums cgroup v2 `memory.current` for every active
hangup container plus the runner process RSS (`/proc/self/status`) and records
the maximum. Container cgroup paths are
`/sys/fs/cgroup/system.slice/docker-<full-id>.scope/memory.current` (fallbacks
for cgroupfs paths are implemented). Peak memory must be <= 8 GiB. Host-wide
memory, Docker daemon overhead, and page cache outside active containers are
out of scope.

## Gate

`GATE.md` contains the criteria copied unchanged from the pre-registered
`proposals/batch-06-selected.md`. `experiments/check_gate.py` reads
`reports/results.json`, `controls.json`, `targets.json`, `memory.json`, and
`run.json`, recomputes each criterion and kill condition, and writes
`reports/gate.json` including SHA-256 hashes of the evidence. It never uses
hardcoded expected verdicts; the cited-bug checks are derived from the actual
repeat-majority verdicts for the pinned target versions.
