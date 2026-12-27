from hangup.analysis import (
    classify_result,
    control_verdict_expected,
    summarize_controls,
    summarize_results,
)


def _obs(**kw):
    base = {
        "http_status": None,
        "client_closed_early": True,
        "error": None,
        "response_complete": False,
        "sse_data_events": 0,
        "hangup_at": 100.35,
        "usage_total": None,
    }
    base.update(kw)
    return base


def _upstream(**kw):
    tokens = [100.05 + 0.1 * i for i in range(18)]
    base = {
        "completed": False,
        "cancelled": True,
        "cancel_at": 100.36,
        "token_times": tokens[:4],
        "tokens_generated": 4,
        "tokens_scheduled": 18,
        "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
    }
    base.update(kw)
    return base


def _classify(kind="hangup", obs=None, up=None, **kw):
    return classify_result(
        target="t", variant="v", scenario="s", repeat=1, protocol="openai",
        stream=False, kind=kind, hangup_after=0.35, hangup_after_chunks=None,
        observation=obs or _obs(), upstream=up, **kw,
    )


def test_complete_control_matches_usage():
    obs = _obs(client_closed_early=False, http_status=200, response_complete=True,
               usage_total=28, hangup_at=None)
    up = _upstream(completed=True, cancelled=False, cancel_at=None,
                   token_times=[100.0 + 0.1 * i for i in range(18)], tokens_generated=18,
                   usage={"prompt_tokens": 10, "completion_tokens": 18, "total_tokens": 28})
    row = _classify(kind="complete", obs=obs, up=up)
    assert row["verdict"] == "COMPLETE"
    assert row["usage_mismatch"] is False
    assert row["spend_mismatch"] is False


def test_complete_control_flags_usage_mismatch():
    obs = _obs(client_closed_early=False, http_status=200, response_complete=True,
               usage_total=18, hangup_at=None)
    up = _upstream(completed=True, cancelled=False, cancel_at=None, tokens_generated=18,
                   token_times=[100.0] * 18,
                   usage={"prompt_tokens": 10, "completion_tokens": 18, "total_tokens": 28})
    row = _classify(kind="complete", obs=obs, up=up)
    assert row["verdict"] == "COMPLETE"
    assert row["usage_mismatch"] is True
    assert row["spend_mismatch"] is True


def test_hangup_completed_upstream_is_leak():
    up = _upstream(completed=True, cancelled=False, cancel_at=None,
                   token_times=[100.06 + 0.1 * i for i in range(18)], tokens_generated=18)
    row = _classify(up=up)
    assert row["verdict"] == "LEAK"
    assert row["tokens_after_hangup"] == 15
    assert row["spend_mismatch"] is True


def test_hangup_cancelled_within_grace():
    row = _classify(up=_upstream(cancel_at=100.36))
    assert row["verdict"] == "CANCELLED"
    assert row["cancel_latency_ms"] == 10.0
    assert row["spend_mismatch"] is False


def test_hangup_cancel_after_grace_is_leak():
    row = _classify(up=_upstream(cancel_at=101.20))
    assert row["verdict"] == "LEAK"
    assert row["cancel_latency_ms"] == 850.0


def test_hangup_late_cancel_still_leaks_tokens():
    up = _upstream(cancel_at=100.40, token_times=[100.05, 100.15, 100.25, 100.35, 100.45],
                   tokens_generated=5)
    row = _classify(up=up)
    assert row["verdict"] == "CANCELLED"
    assert row["tokens_after_hangup"] == 1
    assert row["spend_mismatch"] is True


def test_multiple_upstream_attempts_one_completed_is_leak():
    a = _upstream(completed=False, cancelled=True, cancel_at=100.36, tokens_generated=4,
                  token_times=[100.01, 100.11, 100.21, 100.31])
    b = _upstream(completed=True, cancelled=False, cancel_at=None, tokens_generated=18,
                  token_times=[100.06 + 0.1 * i for i in range(18)])
    row = _classify(up=[a, b])
    assert row["verdict"] == "LEAK"
    assert row["upstream_attempts"] == 2
    assert row["tokens_after_hangup"] == 15


def test_missing_upstream_record_is_error():
    row = _classify(up=None)
    assert row["verdict"] == "ERROR"
    assert row["error"] == "missing upstream record"


def test_summarize_results_stability_and_target_flags():
    rows = []
    for rep in range(1, 6):
        r = _classify(up=_upstream(cancel_at=100.36 if rep < 5 else 101.4), obs=_obs())
        r["repeat"] = rep
        rows.append(r)
    summary = summarize_results(rows)
    assert summary["stability"]["verdicts_total"] == 5
    assert summary["stability"]["identical_to_majority"] == 4
    assert summary["stability"]["stability"] == 0.8
    assert summary["targets_with_leak_or_mismatch"] == ["t"]


def test_summarize_controls_counts_misclassifications():
    controls = [
        {"kind": "complete", "verdict": "COMPLETE", "marker": "a"},
        {"kind": "hangup", "verdict": "CANCELLED", "marker": "b"},
        {"kind": "hangup", "verdict": "COMPLETE", "marker": "c", "error": None},
    ]
    s = summarize_controls(controls)
    assert s["controls"] == 3
    assert s["control_errors"] == 1
    assert s["error_details"][0]["marker"] == "c"


def test_control_expected_verdicts():
    assert control_verdict_expected("complete") == "COMPLETE"
    assert control_verdict_expected("hangup") == "CANCELLED"
