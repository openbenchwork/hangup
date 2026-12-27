# hangup — findings (generated from reports/run.json)

- Run id: `98661985` at 2026-12-27T19:21:18Z; duration 616.72 s; repeats per group: 5; cancel grace: 0.6 s.
- Target-scenario results: 350 across 9 pinned targets/chains; direct-to-upstream controls: 60 with 0 misclassifications.
- Verdict stability over 5 repeats: 100.00% (350/350 identical to group majority; instability 0.00%).
- Peak sampled memory: 2.3259 GiB (2497388544 bytes; 6116 samples; max over 100ms samples of sum(cgroup v2 memory.current of active hangup target containers) + runner process RSS).

## Verdict matrix (majority of 5 repeats)

`LEAK` = upstream generated after the client hung up or cancelled later than the grace window; `CANCELLED` = upstream connection closed within grace; `COMPLETE` = no-hangup control returned a full response.

| Target | Variant | Scenario | Verdict | Repeats | Max leak tokens | Median cancel latency (ms) | Usage mismatches |
|---|---|---|---|---:|---:|---:|---:|
| bifrost | default | anthropic_nonstream_early | CANCELLED | 5 | 2 | 165.5 | 0 |
| bifrost | default | anthropic_stream_mid | CANCELLED | 5 | 3 | 361.2 | 0 |
| bifrost | default | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| bifrost | default | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| bifrost | default | openai_nonstream_early | CANCELLED | 5 | 2 | 165.2 | 0 |
| bifrost | default | openai_nonstream_late | CANCELLED | 5 | 1 | 114.6 | 0 |
| bifrost | default | openai_stream_mid | CANCELLED | 5 | 2 | 261.4 | 0 |
| envoy | default | anthropic_nonstream_early | CANCELLED | 5 | 0 | 1.6 | 0 |
| envoy | default | anthropic_stream_mid | CANCELLED | 5 | 0 | 20.5 | 0 |
| envoy | default | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| envoy | default | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| envoy | default | openai_nonstream_early | CANCELLED | 5 | 0 | 1.7 | 0 |
| envoy | default | openai_nonstream_late | CANCELLED | 5 | 0 | 12.6 | 0 |
| envoy | default | openai_stream_mid | CANCELLED | 5 | 0 | 20.4 | 0 |
| envoy_to_litellm | stock_backend | anthropic_nonstream_early | LEAK | 5 | 16 |  | 0 |
| envoy_to_litellm | stock_backend | anthropic_stream_mid | CANCELLED | 5 | 0 | 18.5 | 0 |
| envoy_to_litellm | stock_backend | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| envoy_to_litellm | stock_backend | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| envoy_to_litellm | stock_backend | openai_nonstream_early | LEAK | 5 | 17 |  | 0 |
| envoy_to_litellm | stock_backend | openai_nonstream_late | LEAK | 5 | 9 |  | 0 |
| envoy_to_litellm | stock_backend | openai_stream_mid | CANCELLED | 5 | 0 | 20.1 | 0 |
| litellm | cancel_on_disconnect_true | anthropic_nonstream_early | CANCELLED | 5 | 0 | 16.3 | 0 |
| litellm | cancel_on_disconnect_true | anthropic_stream_mid | CANCELLED | 5 | 0 | 18.3 | 0 |
| litellm | cancel_on_disconnect_true | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| litellm | cancel_on_disconnect_true | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| litellm | cancel_on_disconnect_true | openai_nonstream_early | CANCELLED | 5 | 0 | 11.1 | 0 |
| litellm | cancel_on_disconnect_true | openai_nonstream_late | CANCELLED | 5 | 0 | 4.1 | 0 |
| litellm | cancel_on_disconnect_true | openai_stream_mid | CANCELLED | 5 | 0 | 20.0 | 0 |
| litellm | stock | anthropic_nonstream_early | LEAK | 5 | 15 |  | 0 |
| litellm | stock | anthropic_stream_mid | CANCELLED | 5 | 0 | 18.1 | 0 |
| litellm | stock | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| litellm | stock | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| litellm | stock | openai_nonstream_early | LEAK | 5 | 16 |  | 0 |
| litellm | stock | openai_nonstream_late | LEAK | 5 | 9 |  | 0 |
| litellm | stock | openai_stream_mid | CANCELLED | 5 | 0 | 20.1 | 0 |
| mlflow | default | anthropic_nonstream_early | LEAK | 5 | 15 |  | 0 |
| mlflow | default | anthropic_stream_mid | CANCELLED | 5 | 0 | 19.9 | 0 |
| mlflow | default | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| mlflow | default | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| mlflow | default | openai_nonstream_early | LEAK | 5 | 18 |  | 0 |
| mlflow | default | openai_nonstream_late | LEAK | 5 | 10 |  | 0 |
| mlflow | default | openai_stream_mid | CANCELLED | 5 | 0 | 20.1 | 0 |
| nginx | default | anthropic_nonstream_early | CANCELLED | 5 | 0 | 1.7 | 0 |
| nginx | default | anthropic_stream_mid | CANCELLED | 5 | 0 | 20.4 | 0 |
| nginx | default | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| nginx | default | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| nginx | default | openai_nonstream_early | CANCELLED | 5 | 0 | 1.5 | 0 |
| nginx | default | openai_nonstream_late | CANCELLED | 5 | 0 | 12.5 | 0 |
| nginx | default | openai_stream_mid | CANCELLED | 5 | 0 | 20.3 | 0 |
| nginx_to_mlflow | default | anthropic_nonstream_early | LEAK | 5 | 16 |  | 0 |
| nginx_to_mlflow | default | anthropic_stream_mid | CANCELLED | 5 | 0 | 17.7 | 0 |
| nginx_to_mlflow | default | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| nginx_to_mlflow | default | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| nginx_to_mlflow | default | openai_nonstream_early | LEAK | 5 | 18 |  | 0 |
| nginx_to_mlflow | default | openai_nonstream_late | LEAK | 5 | 9 |  | 0 |
| nginx_to_mlflow | default | openai_stream_mid | CANCELLED | 5 | 0 | 20.1 | 0 |
| portkey | default | anthropic_nonstream_early | LEAK | 5 | 15 |  | 0 |
| portkey | default | anthropic_stream_mid | LEAK | 5 | 16 |  | 0 |
| portkey | default | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| portkey | default | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| portkey | default | openai_nonstream_early | LEAK | 5 | 15 |  | 0 |
| portkey | default | openai_nonstream_late | LEAK | 5 | 9 |  | 0 |
| portkey | default | openai_stream_mid | LEAK | 5 | 15 |  | 0 |
| traefik | default | anthropic_nonstream_early | CANCELLED | 5 | 1 | 3.6 | 0 |
| traefik | default | anthropic_stream_mid | CANCELLED | 5 | 0 | 20.4 | 0 |
| traefik | default | control_complete_nonstream | COMPLETE | 5 | 0 |  | 0 |
| traefik | default | control_complete_stream | COMPLETE | 5 | 0 |  | 0 |
| traefik | default | openai_nonstream_early | CANCELLED | 5 | 1 | 2.2 | 0 |
| traefik | default | openai_nonstream_late | CANCELLED | 5 | 0 | 14.6 | 0 |
| traefik | default | openai_stream_mid | CANCELLED | 5 | 0 | 20.5 | 0 |

## Per-target summary

| Target | Version | Results | Verdicts | Leak/mismatch rows | Max tokens after hangup | Usage mismatches |
|---|---|---:|---|---:|---:|---:|
| bifrost | v2.9.2 | 35 | {'CANCELLED': 25, 'COMPLETE': 10} | 25 | 3 | 0 |
| envoy | v1.35.13 | 35 | {'CANCELLED': 25, 'COMPLETE': 10} | 0 | 0 | 0 |
| envoy_to_litellm | Envoy v1.35.13 -> LiteLLM 1.113.2 | 35 | {'CANCELLED': 10, 'COMPLETE': 10, 'LEAK': 15} | 15 | 17 | 0 |
| litellm | 1.113.2 | 70 | {'CANCELLED': 35, 'COMPLETE': 20, 'LEAK': 15} | 15 | 16 | 0 |
| mlflow | 3.16.0 | 35 | {'CANCELLED': 10, 'COMPLETE': 10, 'LEAK': 15} | 15 | 18 | 0 |
| nginx | 1.30.9 | 35 | {'CANCELLED': 25, 'COMPLETE': 10} | 0 | 0 | 0 |
| nginx_to_mlflow | nginx 1.30.9 -> MLflow 3.16.0 | 35 | {'CANCELLED': 10, 'COMPLETE': 10, 'LEAK': 15} | 15 | 18 | 0 |
| portkey | 1.15.2 | 35 | {'COMPLETE': 10, 'LEAK': 25} | 25 | 16 | 0 |
| traefik | v3.8.3 | 35 | {'CANCELLED': 25, 'COMPLETE': 10} | 2 | 1 | 0 |

## Direct-to-upstream controls

- Controls: 60; misclassifications: 0; verdict counts: {'CANCELLED': 40, 'COMPLETE': 20}; max tokens generated after hangup in any control: 1.

## Findings

- Targets with at least one leak or spend/usage mismatch: bifrost, envoy_to_litellm, litellm, mlflow, nginx_to_mlflow, portkey, traefik (7 targets; pre-registered kill needs <3).
- Non-streaming client hang-ups are leaked by LiteLLM 1.113.2 (stock) and MLflow 3.16.0: the upstream completes all 18 tokens after the client closed; streaming hang-ups on the same builds cancel. Setting LiteLLM `general_settings.cancel_on_disconnect: true` flips the non-streaming verdict to CANCELLED.
- Portkey Gateway 1.15.2 leaks in both non-streaming and streaming modes in this test (OpenAI- and Anthropic-style routes); its complete controls still return correct usage.
- Bifrost v2.9.2 cancels within the 0.6 s grace window but takes roughly 0.1-0.4 s to close upstream on every hang-up scenario, so 1-3 tokens are generated after each hang-up; this is recorded as a spend mismatch while the verdict remains CANCELLED.
- Envoy v1.35.13 and nginx 1.30.9 cancel upstream within roughly 0-20 ms in both modes with 0 tokens after hang-up. Traefik v3.8.3 also cancels within ~0-25 ms, but 2 of its 25 hang-up requests produced 1 token after the client close at the 0.35 s boundary (recorded as spend mismatch, verdict still CANCELLED). Multi-hop chains expose the inner hop: Envoy -> stock LiteLLM and nginx -> MLflow both leak non-streaming work even though the front proxy closes its own client-facing socket.
- Complete controls across all targets returned total token usage 28, matching the fake upstream's 10 prompt + 18 completion tokens; no usage-correctness mismatch was observed in complete responses.

## Prior art and positioning

- Sorami Consulting (2026), *vLLM Keeps Generating After Cancel Unless the Client Closes the Connection* (https://sorami.com.au/research/llm-tokens-after-cancel/; code: https://github.com/Sorami-Consulting-AU/llm-tokens-after-cancel): measured scheduler-accepted tokens after streaming cancellations on vLLM 0.31.0, SGLang 0.5.21, LiteLLM 1.105.1 and Bifrost transports/v2.3.0 on real GPUs in Kubernetes. Their published arms are streaming only; the repository is data/evidence rather than a reusable arbitrary-gateway harness. We do not claim novelty over their finding that streaming cancel can leak; we cover non-streaming requests, reverse proxies, multi-hop chains, a scripted deterministic fake upstream, and a CI gate.
- BerriAI/litellm issue #58558 (non-streaming client hang-up never aborts upstream; open) and PR #54755 (Responses streaming read-on/cancel trade-off for billing; closed) motivate reporting both cancellation and spend/usage.
- mlflow/mlflow issue #29305 (MLflow 3.16.0 AI Gateway non-streaming requests keep running after client disconnect; issue closed) is reproduced on pinned v3.16.0 here with a fake upstream.
- `fieldproof` tests dropped response fields, a different property.

## Limitations

- Upstream is a deterministic Python fake that sleeps 1.8 s for 18 tokens; it models an OpenAI/Anthropic-style server and has no GPU, scheduler, or real tokenizer. Tokens-after-hang-up are fake token ticks, not GPU work or money.
- Spend mismatch means unread upstream tokens generated after the client left, or complete-control gateway usage differing from upstream usage. We do not read each gateway's billing database; no dollar amounts are claimed.
- One configuration per gateway (gateway version pinned by digest). Retry settings, worker counts and production auth/TLS were not swept.
- The 8 GiB memory metric covers only hangup's active containers plus runner RSS sampled every 100 ms; host-wide memory and Docker daemon page cache are out of scope.
- Reproductions match the cited issue descriptions under this harness; they are not maintainer confirmations.

## Reproduce

```bash
uv run python experiments/run_experiment.py --repeats 5
uv run python experiments/make_report.py
uv run python experiments/check_gate.py
```
