# Changelog

## v0.1.0 — 2026-12-27

Initial release after passing the pre-registered gate in `GATE.md`.

- Deterministic fake OpenAI/Anthropic-style upstream that timestamp-logs token
  generation and cancellation when the upstream TCP connection closes.
- Raw-socket hang-up client with non-streaming and streaming close points.
- Pinned Docker adapters for LiteLLM 1.113.2, MLflow 3.16.0, Bifrost v2.9.2,
  Envoy v1.35.13, nginx 1.30.9, Portkey Gateway 1.15.2, Traefik v3.8.3, and
  two multi-hop chains (Envoy -> LiteLLM, nginx -> MLflow).
- Checked-in evidence (`reports/`), automated gate check emitting
  `reports/gate.json`, README/methodology/findings, tests, packaging, CI.
- CLI: `hangup run`, `hangup check` (for a user-configured gateway pointed at
  the fake upstream), `hangup targets`.
