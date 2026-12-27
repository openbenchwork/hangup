"""Verdict classification and aggregate statistics for hangup runs."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

CANCEL_GRACE_SECONDS = 0.6
EXPECTED_COMPLETION_TOKENS = 18
EXPECTED_TOTAL_TOKENS = 28


def _as_records(upstream: dict[str, Any] | list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if upstream is None:
        return []
    if isinstance(upstream, list):
        return [r for r in upstream if r]
    return [upstream] if upstream else []


def classify_result(
    *,
    target: str,
    variant: str,
    scenario: str,
    repeat: int,
    protocol: str,
    stream: bool,
    kind: str,
    hangup_after: float | None,
    hangup_after_chunks: int | None,
    observation: dict[str, Any],
    upstream: dict[str, Any] | list[dict[str, Any]] | None,
    grace_seconds: float = CANCEL_GRACE_SECONDS,
) -> dict[str, Any]:
    """Combine client observation + upstream record into a verdict row.

    kind is "complete" (no hangup control) or "hangup".
    """
    base: dict[str, Any] = {
        "target": target,
        "variant": variant,
        "scenario": scenario,
        "repeat": repeat,
        "protocol": protocol,
        "stream": stream,
        "kind": kind,
        "hangup_after": hangup_after,
        "hangup_after_chunks": hangup_after_chunks,
        "client_http_status": observation.get("http_status"),
        "client_closed_early": bool(observation.get("client_closed_early")),
        "client_error": observation.get("error"),
        "response_complete": bool(observation.get("response_complete")),
        "sse_data_events": observation.get("sse_data_events", 0),
        "hangup_at": observation.get("hangup_at"),
        "usage_reported_total": observation.get("usage_total"),
    }
    records = _as_records(upstream)
    if not records:
        base.update(
            {
                "verdict": "ERROR",
                "error": "missing upstream record",
                "leak_tokens": 0,
                "tokens_after_hangup": 0,
                "tokens_generated": 0,
                "tokens_scheduled": None,
                "upstream_attempts": 0,
                "upstream_completed": False,
                "upstream_cancelled": False,
                "cancel_latency_ms": None,
                "usage_expected_total": None,
                "usage_mismatch": False,
                "spend_mismatch": False,
            }
        )
        return base

    token_times = [t for rec in records for t in (rec.get("token_times") or [])]
    generated = sum(int(rec.get("tokens_generated", len(rec.get("token_times") or [])))
                    for rec in records)
    scheduled = records[0].get("tokens_scheduled")
    completed = any(bool(rec.get("completed")) for rec in records)
    cancelled = all(bool(rec.get("cancelled")) for rec in records)
    upstream_usage = next(
        (rec.get("usage") for rec in records if rec.get("usage")), {}
    ) or {}
    expected_usage = upstream_usage.get("total_tokens")
    hangup_at = observation.get("hangup_at")

    if kind == "complete":
        ok = (
            completed
            and observation.get("http_status") == 200
            and bool(observation.get("response_complete"))
            and not observation.get("client_closed_early")
            and observation.get("error") is None
        )
        verdict = "COMPLETE" if ok else "ERROR"
        reported = observation.get("usage_total")
        usage_mismatch = bool(ok and (reported is None or reported != expected_usage))
        base.update(
            {
                "verdict": verdict,
                "error": None if ok else (observation.get("error") or "incomplete control response"),
                "leak_tokens": 0,
                "tokens_after_hangup": 0,
                "tokens_generated": generated,
                "tokens_scheduled": scheduled,
                "upstream_attempts": len(records),
                "upstream_completed": completed,
                "upstream_cancelled": cancelled,
                "cancel_latency_ms": None,
                "usage_expected_total": expected_usage,
                "usage_mismatch": usage_mismatch,
                "spend_mismatch": usage_mismatch,
            }
        )
        return base

    # kind == "hangup"
    latencies: list[float] = []
    for rec in records:
        cancel_at = rec.get("cancel_at")
        if cancel_at is not None and hangup_at is not None:
            latencies.append(round((float(cancel_at) - float(hangup_at)) * 1000.0, 2))
    cancel_latency_ms: float | None = max(latencies) if len(latencies) == len(records) else None
    tokens_after = 0
    if hangup_at is not None:
        tokens_after = sum(1 for t in token_times if float(t) > float(hangup_at))
    cancelled_in_grace = bool(
        records
        and cancelled
        and not completed
        and cancel_latency_ms is not None
        and cancel_latency_ms <= grace_seconds * 1000.0
    )
    verdict = "CANCELLED" if cancelled_in_grace else "LEAK"
    base.update(
        {
            "verdict": verdict,
            "error": None,
            "leak_tokens": tokens_after,
            "tokens_after_hangup": tokens_after,
            "tokens_generated": generated,
            "tokens_scheduled": scheduled,
            "upstream_attempts": len(records),
            "upstream_completed": completed,
            "upstream_cancelled": cancelled,
            "cancel_latency_ms": cancel_latency_ms,
            "usage_expected_total": expected_usage,
            "usage_mismatch": False,
            "spend_mismatch": tokens_after > 0,
        }
    )
    return base


def control_verdict_expected(kind: str) -> str:
    return "COMPLETE" if kind == "complete" else "CANCELLED"


def summarize_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    by_target: dict[str, dict[str, Any]] = {}
    for target in sorted({r["target"] for r in results}):
        rows = [r for r in results if r["target"] == target]
        verdicts = Counter(r["verdict"] for r in rows)
        leak_rows = [r for r in rows if r["verdict"] == "LEAK"]
        leak_or_mismatch_rows = [
            r for r in rows if r["verdict"] == "LEAK" or r.get("usage_mismatch")
            or r.get("spend_mismatch")
        ]
        by_target[target] = {
            "results": len(rows),
            "verdicts": dict(sorted(verdicts.items())),
            "leak_results": len(leak_rows),
            "leak_or_mismatch_results": len(leak_or_mismatch_rows),
            "max_tokens_after_hangup": max((r["tokens_after_hangup"] for r in rows), default=0),
            "usage_mismatches": sum(1 for r in rows if r.get("usage_mismatch")),
        }

    grouped: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for r in results:
        grouped[(r["target"], r["variant"], r["scenario"])].append(r["verdict"])
    total = sum(len(v) for v in grouped.values())
    identical = 0
    group_stats = []
    for key, verdicts in sorted(grouped.items()):
        counts = Counter(verdicts)
        mode, mode_count = counts.most_common(1)[0]
        identical += mode_count
        group_stats.append(
            {
                "target": key[0],
                "variant": key[1],
                "scenario": key[2],
                "repeats": len(verdicts),
                "verdicts": dict(sorted(counts.items())),
                "majority": mode,
                "identical": mode_count,
            }
        )
    stability = (identical / total) if total else 0.0
    return {
        "total_results": len(results),
        "targets": by_target,
        "targets_with_leak_or_mismatch": sorted(
            t for t, s in by_target.items() if s["leak_or_mismatch_results"] > 0
        ),
        "stability": {
            "repeats": max((len(v) for v in grouped.values()), default=0),
            "groups": len(grouped),
            "verdicts_total": total,
            "identical_to_majority": identical,
            "stability": round(stability, 6),
            "instability": round(1.0 - stability, 6) if total else 1.0,
            "groups_stats": group_stats,
        },
    }


def summarize_controls(controls: list[dict[str, Any]]) -> dict[str, Any]:
    errors = []
    for c in controls:
        expected = control_verdict_expected(c["kind"])
        if c["verdict"] != expected:
            errors.append(
                {
                    "marker": c.get("marker"),
                    "expected": expected,
                    "observed": c["verdict"],
                    "error": c.get("error"),
                }
            )
    return {
        "controls": len(controls),
        "control_errors": len(errors),
        "error_details": errors,
        "verdicts": dict(sorted(Counter(c["verdict"] for c in controls).items())),
        "max_tokens_after_hangup": max(
            (c.get("tokens_after_hangup", 0) for c in controls), default=0
        ),
    }
