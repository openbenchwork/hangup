"""Command-line interface for hangup."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

from hangup import __version__
from hangup.analysis import classify_result
from hangup.client import (
    make_anthropic_payload,
    make_openai_payload,
    send_and_maybe_hangup,
)
from hangup.runner import _wait_upstream_records, run_experiment
from hangup.targets import target_manifest


def _cmd_run(args: argparse.Namespace) -> int:
    targets = [t for t in args.targets.split(",") if t] or None
    scenarios = [s for s in args.scenarios.split(",") if s] or None
    report = run_experiment(
        out_dir=args.out,
        runtime_dir=args.runtime_dir,
        repeats=args.repeats,
        targets=targets,
        scenarios=scenarios,
        include_controls=not args.skip_controls,
        keep_runtime=args.keep_runtime,
    )
    print(
        f"run {report['run_id']}: {len(report['results'])} target results, "
        f"{len(report['controls'])} controls, peak {report['memory']['peak_gib']} GiB, "
        f"{report['duration_seconds']} s"
    )
    return 0


def _parse_headers(raw_headers: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for item in raw_headers:
        key, sep, value = item.partition(":")
        if not sep:
            raise SystemExit(f"invalid --header {item!r}; expected 'Key: Value'")
        headers[key.strip()] = value.strip()
    return headers


def _cmd_check(args: argparse.Namespace) -> int:
    """Probe a user-configured gateway whose upstream is hangup's fake upstream.

    The user points their gateway at the fake upstream (writes upstream.jsonl)
    and passes --upstream-log. Probes run through the gateway; upstream timing
    decides CANCELLED/LEAK/COMPLETE just like the benchmark runner.
    """
    parsed = urllib.parse.urlparse(args.base_url)
    if not parsed.hostname or not parsed.port:
        raise SystemExit("--base-url must include host and port, e.g. http://127.0.0.1:4000")
    host, port = parsed.hostname, parsed.port
    log_path = Path(args.upstream_log)
    if not log_path.exists():
        raise SystemExit(f"upstream log does not exist: {log_path}")
    headers = _parse_headers(args.header)
    run_tag = uuid.uuid4().hex[:10]
    probes: list[tuple[str, str, str, bool, str, float | None, int | None]] = [
        ("openai", "complete", "/v1/chat/completions", False, args.openai_model, None, None),
        ("openai", "hangup", "/v1/chat/completions", False, args.openai_model, 0.35, None),
        ("openai", "hangup", "/v1/chat/completions", True, args.openai_model, None, 4),
    ]
    if args.anthropic_model:
        probes.append(
            ("anthropic", "hangup", args.anthropic_path, False, args.anthropic_model, 0.35, None)
        )
    rows: list[dict[str, Any]] = []
    for idx, (protocol, kind, path, stream, model, after, chunks) in enumerate(probes):
        marker = f"CHECK-{run_tag}-{idx}"
        if protocol == "openai":
            payload = make_openai_payload(model, marker, stream)
            if stream:
                payload["stream_options"] = {"include_usage": True}
        else:
            payload = make_anthropic_payload(model, marker, stream)
        if kind == "complete":
            mode, kwargs = "complete", {}
        elif stream:
            mode, kwargs = "hangup_after_chunks", {"hangup_after_chunks": chunks or 4}
        else:
            mode, kwargs = "hangup_after_seconds", {"hangup_after": after or 0.35}
        obs = send_and_maybe_hangup(
            host, port, path, payload, marker=marker, mode=mode, stream=stream,
            api_key=args.api_key, extra_headers=headers, timeout=args.timeout, **kwargs,
        )
        upstream = _wait_upstream_records(log_path, marker, timeout=args.timeout)
        row = classify_result(
            target="user_gateway", variant="user", scenario=f"{protocol}_{kind}_{idx}",
            repeat=1, protocol=protocol, stream=stream, kind=kind if not stream else "hangup",
            hangup_after=after, hangup_after_chunks=chunks, observation=obs, upstream=upstream,
        )
        row["marker"] = marker
        rows.append(row)
    passed = all(
        r["verdict"] in ("COMPLETE", "CANCELLED") and not r.get("usage_mismatch") for r in rows
    )
    print(json.dumps({"gateway": args.base_url, "passed": passed, "probes": rows}, indent=2))
    return 0 if passed else 1


def _cmd_targets(_args: argparse.Namespace) -> int:
    print(json.dumps(target_manifest(), indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="hangup", description="Client-disconnect cancellation audit")
    ap.add_argument("--version", action="version", version=f"hangup {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="run the Docker gateway benchmark")
    run_p.add_argument("--out", default="reports")
    run_p.add_argument("--runtime-dir", default=".runtime/run")
    run_p.add_argument("--repeats", type=int, default=5)
    run_p.add_argument("--targets", default="")
    run_p.add_argument("--scenarios", default="")
    run_p.add_argument("--skip-controls", action="store_true")
    run_p.add_argument("--keep-runtime", action="store_true")
    run_p.set_defaults(func=_cmd_run)

    check_p = sub.add_parser(
        "check", help="probe your own gateway pointed at hangup's fake upstream"
    )
    check_p.add_argument("--base-url", required=True)
    check_p.add_argument("--openai-model", required=True)
    check_p.add_argument("--anthropic-model", default="")
    check_p.add_argument("--anthropic-path", default="/v1/messages")
    check_p.add_argument("--api-key", default="sk-dummy")
    check_p.add_argument("--header", action="append", default=[])
    check_p.add_argument("--upstream-log", required=True)
    check_p.add_argument("--timeout", type=float, default=10.0)
    check_p.set_defaults(func=_cmd_check)

    targets_p = sub.add_parser("targets", help="print the pinned target catalogue")
    targets_p.set_defaults(func=_cmd_targets)

    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
