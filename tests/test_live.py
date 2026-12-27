"""Live Docker tests. Marked `live`; CI runs them in a separate job."""
import pytest

from hangup.runner import run_experiment

pytestmark = pytest.mark.live


def test_live_direct_upstream_controls(tmp_path):
    report = run_experiment(
        out_dir=tmp_path / "reports",
        runtime_dir=tmp_path / "runtime",
        repeats=1,
        targets=[],
        scenarios=[],
        include_controls=True,
    )
    assert len(report["controls"]) == 12
    assert report["controls_summary"]["control_errors"] == 0
    assert report["controls_summary"]["max_tokens_after_hangup"] == 0
    assert report["controls_summary"]["verdicts"] == {"CANCELLED": 8, "COMPLETE": 4}


def test_live_litellm_and_mlflow_cited_reproduction(tmp_path):
    report = run_experiment(
        out_dir=tmp_path / "reports",
        runtime_dir=tmp_path / "runtime",
        repeats=1,
        targets=["litellm", "mlflow"],
        scenarios=["openai_nonstream_early", "openai_stream_mid",
                   "control_complete_nonstream"],
        include_controls=False,
    )
    rows = {
        (r["target"], r["variant"], r["scenario"]): r
        for r in report["results"]
    }
    # LiteLLM 1.113.2 stock: nonstream leaks, stream cancels, control completes.
    assert rows[("litellm", "stock", "openai_nonstream_early")]["verdict"] == "LEAK"
    assert rows[("litellm", "stock", "openai_stream_mid")]["verdict"] == "CANCELLED"
    assert rows[("litellm", "stock", "control_complete_nonstream")]["verdict"] == "COMPLETE"
    # cancel_on_disconnect: true flips the nonstream verdict.
    assert rows[("litellm", "cancel_on_disconnect_true",
                 "openai_nonstream_early")]["verdict"] == "CANCELLED"
    # MLflow 3.16.0: nonstream leaks, stream cancels, control completes.
    assert rows[("mlflow", "default", "openai_nonstream_early")]["verdict"] == "LEAK"
    assert rows[("mlflow", "default", "openai_stream_mid")]["verdict"] == "CANCELLED"
    assert rows[("mlflow", "default", "control_complete_nonstream")]["verdict"] == "COMPLETE"
