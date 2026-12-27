import asyncio
import json
import socket
import threading
import time

from hangup.client import (
    make_anthropic_payload,
    make_openai_payload,
    send_and_maybe_hangup,
)
from hangup.fake_upstream import FakeUpstream


def wait_records(srv, marker, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        recs = srv.records(marker)
        if recs:
            return recs
        time.sleep(0.02)
    return []


class LocalUpstream:
    def __init__(self, tmp_path):
        self.log_dir = tmp_path / "logs"
        self.up = FakeUpstream(host="127.0.0.1", port=0, log_dir=str(self.log_dir))
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.ready = threading.Event()

    def _serve(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self.up.start())
        self.ready.set()
        self.loop.run_forever()

    def __enter__(self):
        self.thread.start()
        assert self.ready.wait(timeout=3)
        return self

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=3)

    @property
    def port(self):
        return self.up.port

    def records(self, marker):
        path = self.log_dir / "upstream.jsonl"
        if not path.exists():
            return []
        out = []
        for line in path.read_text().splitlines():
            rec = json.loads(line)
            if rec["marker"] == marker:
                out.append(rec)
        return out


def test_direct_openai_nonstream_complete(tmp_path):
    with LocalUpstream(tmp_path) as srv:
        r = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/chat/completions",
            make_openai_payload("fake-model", "M-complete", False),
            marker="M-complete", mode="complete", stream=False,
        )
        assert r["http_status"] == 200
        assert r["usage_total"] == 28
        rec = wait_records(srv, "M-complete")[0]
        assert rec["completed"] is True and rec["cancelled"] is False
        assert rec["tokens_generated"] == 18


def test_direct_openai_nonstream_hangup_cancels_upstream(tmp_path):
    with LocalUpstream(tmp_path) as srv:
        t0 = time.time()
        r = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/chat/completions",
            make_openai_payload("fake-model", "M-hang", False),
            marker="M-hang", mode="hangup_after_seconds", hangup_after=0.35, stream=False,
        )
        assert r["client_closed_early"] is True
        rec = wait_records(srv, "M-hang")[0]
        assert rec["cancelled"] is True and rec["completed"] is False
        assert rec["cancel_at"] - r["hangup_at"] < 0.3
        assert rec["cancel_after_start_ms"] < 700
        assert time.time() - t0 < 1.5


def test_direct_openai_stream_complete(tmp_path):
    with LocalUpstream(tmp_path) as srv:
        payload = make_openai_payload("fake-model", "M-stream", True)
        payload["stream_options"] = {"include_usage": True}
        r = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/chat/completions", payload,
            marker="M-stream", mode="complete", stream=True,
        )
        assert r["http_status"] == 200
        assert r["response_complete"] is True
        assert r["usage_total"] == 28
        rec = wait_records(srv, "M-stream")[0]
        assert rec["completed"] is True and rec["tokens_generated"] == 18


def test_direct_openai_stream_hangup_cancels(tmp_path):
    with LocalUpstream(tmp_path) as srv:
        r = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/chat/completions",
            make_openai_payload("fake-model", "M-stream-hang", True),
            marker="M-stream-hang", mode="hangup_after_chunks", hangup_after_chunks=4,
            stream=True,
        )
        assert r["hangup_at"] is not None
        recs = wait_records(srv, "M-stream-hang")
        assert recs[0]["cancelled"] is True
        assert recs[0]["cancel_at"] - r["hangup_at"] < 0.4


def test_direct_anthropic_complete_and_stream_complete(tmp_path):
    with LocalUpstream(tmp_path) as srv:
        r = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/messages",
            make_anthropic_payload("claude-fake", "M-anth", False),
            marker="M-anth", mode="complete", stream=False,
        )
        assert r["http_status"] == 200 and r["usage_total"] == 28
        r2 = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/messages",
            make_anthropic_payload("claude-fake", "M-anth-s", True),
            marker="M-anth-s", mode="complete", stream=True,
        )
        assert r2["http_status"] == 200 and r2["response_complete"] is True
        assert r2["usage_total"] == 28


def test_direct_anthropic_stream_hangup_cancels(tmp_path):
    with LocalUpstream(tmp_path) as srv:
        r = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/messages",
            make_anthropic_payload("claude-fake", "M-anth-hang", True),
            marker="M-anth-hang", mode="hangup_after_chunks", hangup_after_chunks=4,
            stream=True,
        )
        assert r["hangup_at"] is not None
        recs = wait_records(srv, "M-anth-hang")
        assert recs[0]["cancelled"] is True


def test_fake_upstream_health_and_token_schedule(tmp_path):
    with LocalUpstream(tmp_path) as srv:
        s = socket.create_connection(("127.0.0.1", srv.port), timeout=2)
        s.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\n\r\n")
        data = s.recv(4096)
        s.close()
        assert b"200 OK" in data and b'"ok":true' in data
        r = send_and_maybe_hangup(
            "127.0.0.1", srv.port, "/v1/chat/completions",
            make_openai_payload("fake-model", "M-sched", False),
            marker="M-sched", mode="complete", stream=False,
        )
        assert r["usage_total"] == 28
        rec = wait_records(srv, "M-sched")[0]
        times = rec["token_times"]
        assert len(times) == 18
        assert 1.5 < times[-1] - rec["t_start"] < 2.3
