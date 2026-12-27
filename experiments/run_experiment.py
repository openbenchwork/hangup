#!/usr/bin/env python3
"""Run the live Docker hangup experiment and write checked-in reports."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hangup.runner import run_experiment  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "reports"))
    ap.add_argument("--runtime-dir", default=str(ROOT / ".runtime" / "run"))
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--targets", default="", help="comma-separated subset for smoke runs")
    ap.add_argument("--scenarios", default="", help="comma-separated subset for smoke runs")
    ap.add_argument("--skip-controls", action="store_true")
    ap.add_argument("--keep-runtime", action="store_true")
    args = ap.parse_args()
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
        f"run {report['run_id']} complete: {len(report['results'])} target results, "
        f"{len(report['controls'])} controls, peak {report['memory']['peak_gib']} GiB, "
        f"{report['duration_seconds']} s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
