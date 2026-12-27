import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


def _load(name):
    return json.loads((REPORTS / name).read_text())


def test_checked_in_reports_exist():
    for name in (
        "results.json", "controls.json", "targets.json", "memory.json", "run.json",
        "summary.json", "gate.json", "findings.md", "matrix.csv",
    ):
        path = REPORTS / name
        assert path.exists(), name
        assert path.stat().st_size > 0, name


def test_checked_in_results_have_no_errors():
    results = _load("results.json")
    controls = _load("controls.json")
    assert len(results) >= 150
    assert len(controls) >= 50
    assert not [r for r in results if r["verdict"] == "ERROR"]
    assert not [c for c in controls if c["verdict"] == "ERROR"]


def test_targets_are_pinned_by_digest():
    targets = _load("targets.json")
    assert len(targets) >= 6
    for tid, spec in targets.items():
        assert spec["images"], tid
        for img in spec["images"]:
            assert img["pinned_by_digest"] is True, tid
            assert img["digest_verified"] is True, tid
            assert img["digest"].startswith("sha256:")
            assert any(img["digest"] in d for d in img["resolved_repo_digests"])


def test_gate_check_script_reproduces_checked_in_gate_json():
    checked_in = (REPORTS / "gate.json").read_text()
    proc = subprocess.run(
        [sys.executable, str(ROOT / "experiments" / "check_gate.py")],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (REPORTS / "gate.json").read_text() == checked_in


def test_gate_passed_and_schema_complete():
    gate = _load("gate.json")
    assert gate["project"] == "hangup"
    assert gate["all_success_passed"] is True
    assert gate["kill_triggered"] is False
    assert gate["gate_passed"] is True
    ids = [c["id"] for c in gate["criteria"]]
    assert ids == ["S1", "S2", "S3", "S4", "S5", "S6"]
    for c in gate["criteria"]:
        assert set(c) >= {"id", "description", "threshold", "observed", "passed"}
        assert c["passed"] is True
    kids = [k["id"] for k in gate["kill_criteria"]]
    assert kids == ["K1", "K2", "K3"]
    for k in gate["kill_criteria"]:
        assert set(k) >= {"id", "description", "observed", "triggered"}
        assert k["triggered"] is False


def test_gate_observed_values_trace_to_raw_evidence():
    gate = _load("gate.json")
    results = _load("results.json")
    controls = _load("controls.json")
    memory = _load("memory.json")
    by_id = {c["id"]: c for c in gate["criteria"]}
    assert by_id["S1"]["observed"]["target_scenario_results"] == len(results)
    assert by_id["S1"]["observed"]["targets"] >= 6
    assert by_id["S2"]["observed"]["cited_reproduced"] == 2
    assert by_id["S3"]["observed"]["fix_flip"] is True
    assert by_id["S4"]["observed"]["controls"] == len(controls)
    assert by_id["S4"]["observed"]["control_errors"] == 0
    assert by_id["S5"]["observed"]["stability"] >= 0.98
    assert by_id["S5"]["observed"]["all_groups_have_5_repeats"] is True
    assert by_id["S6"]["observed"]["peak_bytes"] == memory["peak_bytes"]
    assert memory["peak_bytes"] <= 8 * 1024 ** 3
    for name, digest in gate["evidence_sha256"].items():
        actual = hashlib.sha256((REPORTS / name).read_bytes()).hexdigest()
        assert actual == digest, name


def test_kill_criterion_k3_reports_at_least_three_targets():
    gate = _load("gate.json")
    k3 = {k["id"]: k for k in gate["kill_criteria"]}["K3"]
    assert k3["observed"]["targets_with_leak_or_spend_mismatch"] >= 3
    assert k3["triggered"] is False


def test_stability_over_five_repeats():
    gate = _load("gate.json")
    s5 = {c["id"]: c for c in gate["criteria"]}["S5"]["observed"]
    assert s5["verdicts_total"] == len(_load("results.json"))
    assert s5["stability"] >= 0.98
    assert s5["instability"] <= 0.05
    assert s5["all_groups_have_5_repeats"] is True
    assert s5["groups"] >= 20
