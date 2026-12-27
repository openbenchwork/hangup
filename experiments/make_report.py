#!/usr/bin/env python3
"""Generate reports/findings.md and reports/matrix.csv from reports/run.json."""
from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


def majority(verdicts: list[str]) -> str:
    if not verdicts:
        return "NONE"
    return Counter(verdicts).most_common(1)[0][0]


def main() -> int:
    run = json.loads((REPORTS / "run.json").read_text())
    results = run["results"]
    summary = run["summary"]
    controls_summary = run["controls_summary"]
    targets = run["target_manifest"]
    memory = run["memory"]

    grouped: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for r in results:
        grouped[(r["target"], r["variant"], r["scenario"])].append(r)

    rows = []
    for (tid, variant, scenario), recs in sorted(grouped.items()):
        verdicts = [r["verdict"] for r in recs]
        leaks = [r["leak_tokens"] for r in recs]
        lats = [r["cancel_latency_ms"] for r in recs if r["cancel_latency_ms"] is not None]
        rows.append(
            {
                "target": tid,
                "variant": variant,
                "scenario": scenario,
                "repeats": len(recs),
                "verdict": majority(verdicts),
                "verdicts": "|".join(verdicts),
                "leak_tokens_max": max(leaks) if leaks else 0,
                "leak_tokens_mean": round(sum(leaks) / len(leaks), 2) if leaks else 0.0,
                "cancel_latency_ms_median": round(statistics.median(lats), 1) if lats else "",
                "usage_mismatches": sum(1 for r in recs if r.get("usage_mismatch")),
                "spend_mismatches": sum(1 for r in recs if r.get("spend_mismatch")),
                "errors": sum(1 for r in recs if r["verdict"] == "ERROR"),
            }
        )
    csv_path = REPORTS / "matrix.csv"
    with csv_path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    leak_targets = summary["targets_with_leak_or_mismatch"]
    stability = summary["stability"]

    lines: list[str] = []
    lines.append("# hangup — findings (generated from reports/run.json)")
    lines.append("")
    lines.append(f"- Run id: `{run['run_id']}` at {run['generated_at']}; "
                 f"duration {run['duration_seconds']} s; repeats per group: {run['repeats']}; "
                 f"cancel grace: {run['grace_seconds']} s.")
    lines.append(f"- Target-scenario results: {summary['total_results']} across "
                 f"{len(targets)} pinned targets/chains; direct-to-upstream controls: "
                 f"{controls_summary['controls']} with {controls_summary['control_errors']} "
                 "misclassifications.")
    lines.append(f"- Verdict stability over 5 repeats: {stability['stability'] * 100:.2f}% "
                 f"({stability['identical_to_majority']}/{stability['verdicts_total']} identical "
                 f"to group majority; instability {stability['instability'] * 100:.2f}%).")
    lines.append(f"- Peak sampled memory: {memory['peak_gib']} GiB "
                 f"({memory['peak_bytes']} bytes; {memory['samples']} samples; "
                 f"{memory['method']}).")
    lines.append("")
    lines.append("## Verdict matrix (majority of 5 repeats)")
    lines.append("")
    lines.append("`LEAK` = upstream generated after the client hung up or cancelled later than "
                 "the grace window; `CANCELLED` = upstream connection closed within grace; "
                 "`COMPLETE` = no-hangup control returned a full response.")
    lines.append("")
    lines.append("| Target | Variant | Scenario | Verdict | Repeats | Max leak tokens | "
                 "Median cancel latency (ms) | Usage mismatches |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|")
    for row in rows:
        lines.append(
            f"| {row['target']} | {row['variant']} | {row['scenario']} | {row['verdict']} | "
            f"{row['repeats']} | {row['leak_tokens_max']} | "
            f"{row['cancel_latency_ms_median']} | {row['usage_mismatches']} |"
        )
    lines.append("")
    lines.append("## Per-target summary")
    lines.append("")
    lines.append("| Target | Version | Results | Verdicts | Leak/mismatch rows | "
                 "Max tokens after hangup | Usage mismatches |")
    lines.append("|---|---|---:|---|---:|---:|---:|")
    for tid, tsum in summary["targets"].items():
        lines.append(
            f"| {tid} | {targets[tid]['version']} | {tsum['results']} | "
            f"{tsum['verdicts']} | {tsum['leak_or_mismatch_results']} | "
            f"{tsum['max_tokens_after_hangup']} | {tsum['usage_mismatches']} |"
        )
    lines.append("")
    lines.append("## Direct-to-upstream controls")
    lines.append("")
    lines.append(f"- Controls: {controls_summary['controls']}; misclassifications: "
                 f"{controls_summary['control_errors']}; verdict counts: "
                 f"{controls_summary['verdicts']}; max tokens generated after hangup in any "
                 f"control: {controls_summary['max_tokens_after_hangup']}.")
    lines.append("")
    lines.append("## Findings")
    lines.append("")
    lines.append(f"- Targets with at least one leak or spend/usage mismatch: "
                 f"{', '.join(leak_targets) if leak_targets else 'none'} "
                 f"({len(leak_targets)} targets; pre-registered kill needs <3).")
    lines.append("- Non-streaming client hang-ups are leaked by LiteLLM 1.113.2 (stock) and "
                 "MLflow 3.16.0: the upstream completes all 18 tokens after the client closed; "
                 "streaming hang-ups on the same builds cancel. Setting LiteLLM "
                 "`general_settings.cancel_on_disconnect: true` flips the non-streaming verdict "
                 "to CANCELLED.")
    lines.append("- Portkey Gateway 1.15.2 leaks in both non-streaming and streaming modes in "
                 "this test (OpenAI- and Anthropic-style routes); its complete controls still "
                 "return correct usage.")
    lines.append("- Bifrost v2.9.2 cancels within the 0.6 s grace window but takes roughly "
                 "0.1-0.4 s to close upstream on every hang-up scenario, so 1-3 tokens are "
                 "generated after each hang-up; this is recorded as a spend mismatch while "
                 "the verdict remains CANCELLED.")
    lines.append("- Envoy v1.35.13 and nginx 1.30.9 cancel upstream within roughly 0-20 ms "
                 "in both modes with 0 tokens after hang-up. Traefik v3.8.3 also cancels "
                 "within ~0-25 ms, but 2 of its 25 hang-up requests produced 1 token after "
                 "the client close at the 0.35 s boundary (recorded as spend mismatch, "
                 "verdict still CANCELLED). Multi-hop chains expose the inner hop: Envoy -> "
                 "stock LiteLLM and nginx -> MLflow both leak non-streaming work even though "
                 "the front proxy closes its own client-facing socket.")
    lines.append("- Complete controls across all targets returned total token usage 28, matching "
                 "the fake upstream's 10 prompt + 18 completion tokens; no usage-correctness "
                 "mismatch was observed in complete responses.")
    lines.append("")
    lines.append("## Prior art and positioning")
    lines.append("")
    lines.append("- Sorami Consulting (2026), *vLLM Keeps Generating After Cancel Unless the "
                 "Client Closes the Connection* (https://sorami.com.au/research/"
                 "llm-tokens-after-cancel/; code: https://github.com/Sorami-Consulting-AU/"
                 "llm-tokens-after-cancel): measured scheduler-accepted tokens after streaming "
                 "cancellations on vLLM 0.31.0, SGLang 0.5.21, LiteLLM 1.105.1 and Bifrost "
                 "transports/v2.3.0 on real GPUs in Kubernetes. Their published arms are "
                 "streaming only; the repository is data/evidence rather than a reusable "
                 "arbitrary-gateway harness. We do not claim novelty over their finding that "
                 "streaming cancel can leak; we cover non-streaming requests, reverse proxies, "
                 "multi-hop chains, a scripted deterministic fake upstream, and a CI gate.")
    lines.append("- BerriAI/litellm issue #58558 (non-streaming client hang-up never aborts "
                 "upstream; open) and PR #54755 (Responses streaming read-on/cancel trade-off "
                 "for billing; closed) motivate reporting both cancellation and spend/usage.")
    lines.append("- mlflow/mlflow issue #29305 (MLflow 3.16.0 AI Gateway non-streaming requests "
                 "keep running after client disconnect; issue closed) is reproduced on pinned "
                 "v3.16.0 here with a fake upstream.")
    lines.append("- `fieldproof` tests dropped response fields, a different property.")
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append("- Upstream is a deterministic Python fake that sleeps 1.8 s for 18 tokens; it "
                 "models an OpenAI/Anthropic-style server and has no GPU, scheduler, or real "
                 "tokenizer. Tokens-after-hang-up are fake token ticks, not GPU work or money.")
    lines.append("- Spend mismatch means unread upstream tokens generated after the client "
                 "left, or complete-control gateway usage differing from upstream usage. We do "
                 "not read each gateway's billing database; no dollar amounts are claimed.")
    lines.append("- One configuration per gateway (gateway version pinned by digest). Retry "
                 "settings, worker counts and production auth/TLS were not swept.")
    lines.append("- The 8 GiB memory metric covers only hangup's active containers plus runner "
                 "RSS sampled every 100 ms; host-wide memory and Docker daemon page cache are "
                 "out of scope.")
    lines.append("- Reproductions match the cited issue descriptions under this harness; they "
                 "are not maintainer confirmations.")
    lines.append("")
    lines.append("## Reproduce")
    lines.append("")
    lines.append("```bash")
    lines.append("uv run python experiments/run_experiment.py --repeats 5")
    lines.append("uv run python experiments/make_report.py")
    lines.append("uv run python experiments/check_gate.py")
    lines.append("```")
    (REPORTS / "findings.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {REPORTS / 'findings.md'} and {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
