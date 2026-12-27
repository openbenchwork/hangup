"""Deterministic fake OpenAI/Anthropic-style upstream for hangup experiments.

Records exactly when a request was cancelled (the gateway closed the upstream
TCP connection) and timestamped token generation so callers can count how many
tokens were generated after the client hung up.

Run standalone (inside a container or on loopback):
    python -m hangup.fake_upstream --port 18080 --log-dir /logs
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROMPT_TOKENS = 10
NUM_TOKENS = 18
TOKEN_INTERVAL = 0.1  # seconds -> 1.8 s generation window
POLL_INTERVAL = 0.02
MARKER_RE = re.compile(r"MARKER=([A-Za-z0-9_.:-]+)")


@dataclass
class RequestState:
    marker: str
    path: str
    stream: bool
    model: str
    t_start: float
    token_times: list[float] = field(default_factory=list)
    cancelled: bool = False
    cancel_at: float | None = None
    completed: bool = False
    t_end: float | None = None
    error: str | None = None


class Recorder:
    def __init__(self, log_dir: str | None) -> None:
        self.log_dir = Path(log_dir) if log_dir else None
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self.path = self.log_dir / "upstream.jsonl"
        else:
            self.path = None
        self.records: list[dict[str, Any]] = []

    def write(self, state: RequestState) -> None:
        rec = {
            "marker": state.marker,
            "path": state.path,
            "stream": state.stream,
            "model": state.model,
            "t_start": state.t_start,
            "t_end": state.t_end,
            "completed": state.completed,
            "cancelled": state.cancelled,
            "cancel_at": state.cancel_at,
            "cancel_after_start_ms": (
                round((state.cancel_at - state.t_start) * 1000, 2)
                if state.cancel_at is not None
                else None
            ),
            "tokens_scheduled": NUM_TOKENS,
            "tokens_generated": len(state.token_times),
            "token_times": [round(t, 6) for t in state.token_times],
            "usage": {
                "prompt_tokens": PROMPT_TOKENS,
                "completion_tokens": len(state.token_times),
                "total_tokens": PROMPT_TOKENS + len(state.token_times),
            },
            "error": state.error,
        }
        self.records.append(rec)
        if self.path:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
                fh.flush()
                os.fsync(fh.fileno())


def _find_marker(body: dict[str, Any]) -> str:
    def scan(obj: Any) -> str | None:
        if isinstance(obj, str):
            m = MARKER_RE.search(obj)
            return m.group(1) if m else None
        if isinstance(obj, dict):
            for v in obj.values():
                found = scan(v)
                if found:
                    return found
        if isinstance(obj, list):
            for v in obj:
                found = scan(v)
                if found:
                    return found
        return None

    return scan(body) or "unknown"


def _openai_chunk(marker: str, idx: int, model: str, content: str, finish: str | None = None,
                  usage: bool = False) -> bytes:
    payload: dict[str, Any] = {
        "id": f"chatcmpl-{marker}",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": content} if idx == 0
                else ({"content": content} if content else {}),
                "finish_reason": finish,
            }
        ],
    }
    if usage:
        payload["usage"] = {
            "prompt_tokens": PROMPT_TOKENS,
            "completion_tokens": NUM_TOKENS,
            "total_tokens": PROMPT_TOKENS + NUM_TOKENS,
        }
    return f"data: {json.dumps(payload)}\n\n".encode()


def _anthropic_chunk(marker: str, event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


async def _send(writer: asyncio.StreamWriter, data: bytes) -> None:
    writer.write(data)
    await writer.drain()


async def _send_chunk(writer: asyncio.StreamWriter, data: bytes) -> None:
    await _send(writer, f"{len(data):x}\r\n".encode() + data + b"\r\n")


async def _generate(state: RequestState, reader: asyncio.StreamReader,
                    writer: asyncio.StreamWriter, rec: Recorder, delay: float) -> None:
    loop = asyncio.get_running_loop()
    eof = asyncio.Event()

    async def watch() -> None:
        try:
            while True:
                chunk = await reader.read(1)
                if not chunk:
                    eof.set()
                    return
        except (ConnectionError, OSError, asyncio.CancelledError):
            eof.set()

    watcher = asyncio.create_task(watch())
    streaming_headers_sent = False
    try:
        if state.stream:
            headers = (
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: text/event-stream\r\n"
                b"Cache-Control: no-cache\r\n"
                b"Transfer-Encoding: chunked\r\n"
                b"Connection: close\r\n\r\n"
            )
            await _send(writer, headers)
            streaming_headers_sent = True
            if state.path.startswith("/v1/messages"):
                await _send_chunk(writer, _anthropic_chunk(
                    state.marker, "message_start",
                    {"type": "message_start", "message": {
                        "id": f"msg_{state.marker}", "type": "message", "role": "assistant",
                        "model": state.model, "content": [], "stop_reason": None,
                        "usage": {"input_tokens": PROMPT_TOKENS, "output_tokens": 0}}}))
                await _send_chunk(writer, _anthropic_chunk(
                    state.marker, "content_block_start",
                    {"type": "content_block_start", "index": 0,
                     "content_block": {"type": "text", "text": ""}}))
            else:
                await _send_chunk(writer, _openai_chunk(state.marker, 0, state.model, ""))

        started = loop.time()
        for i in range(NUM_TOKENS):
            # Generate token i at deadline started + delay + i*TOKEN_INTERVAL.
            target = started + delay + i * TOKEN_INTERVAL
            while True:
                now = loop.time()
                if now >= target:
                    break
                if eof.is_set():
                    state.cancelled = True
                    state.cancel_at = time.time()
                    return
                await asyncio.sleep(min(POLL_INTERVAL, max(0.0, target - now)))
            if eof.is_set():
                state.cancelled = True
                state.cancel_at = time.time()
                return
            state.token_times.append(time.time())
            if state.stream:
                text = f"tok{i} "
                if state.path.startswith("/v1/messages"):
                    chunk = _anthropic_chunk(state.marker, "content_block_delta", {
                        "type": "content_block_delta", "index": 0,
                        "delta": {"type": "text_delta", "text": text}})
                else:
                    chunk = _openai_chunk(state.marker, i, state.model, text)
                try:
                    await _send_chunk(writer, chunk)
                except (ConnectionError, OSError):
                    state.cancelled = True
                    state.cancel_at = time.time()
                    return

        # Full scheduled generation completed.
        state.completed = True
        state.t_end = time.time()
        content = " ".join(f"tok{i}" for i in range(NUM_TOKENS))
        if state.stream:
            try:
                if state.path.startswith("/v1/messages"):
                    await _send_chunk(writer, _anthropic_chunk(state.marker, "content_block_stop", {
                        "type": "content_block_stop", "index": 0}))
                    await _send_chunk(writer, _anthropic_chunk(state.marker, "message_delta", {
                        "type": "message_delta",
                        "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                        "usage": {"output_tokens": NUM_TOKENS}}))
                    await _send_chunk(writer, _anthropic_chunk(state.marker, "message_stop", {
                        "type": "message_stop"}))
                else:
                    final = _openai_chunk(state.marker, NUM_TOKENS, state.model, "",
                                          finish="stop", usage=True)
                    await _send_chunk(writer, final)
                    done = b"data: [DONE]\n\n"
                    await _send_chunk(writer, done)
                await _send(writer, b"0\r\n\r\n")
            except (ConnectionError, OSError):
                state.cancelled = True
                state.cancel_at = time.time()
                state.completed = False
                return
        else:
            if state.path.startswith("/v1/messages"):
                payload = {
                    "id": f"msg_{state.marker}", "type": "message", "role": "assistant",
                    "model": state.model,
                    "content": [{"type": "text", "text": content}],
                    "stop_reason": "end_turn", "stop_sequence": None,
                    "usage": {"input_tokens": PROMPT_TOKENS, "output_tokens": NUM_TOKENS},
                }
            else:
                payload = {
                    "id": f"chatcmpl-{state.marker}",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": state.model,
                    "choices": [{
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }],
                    "usage": {
                        "prompt_tokens": PROMPT_TOKENS,
                        "completion_tokens": NUM_TOKENS,
                        "total_tokens": PROMPT_TOKENS + NUM_TOKENS,
                    },
                }
            data = json.dumps(payload).encode()
            try:
                await _send(writer, (
                    "HTTP/1.1 200 OK\r\n"
                    "Content-Type: application/json\r\n"
                    f"Content-Length: {len(data)}\r\n"
                    "Connection: close\r\n\r\n"
                ).encode() + data)
            except (ConnectionError, OSError):
                state.cancelled = True
                state.cancel_at = time.time()
                state.completed = False
                return
    finally:
        watcher.cancel()
        try:
            await watcher
        except (asyncio.CancelledError, Exception):
            pass
        if state.t_end is None:
            state.t_end = time.time()
        rec.write(state)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        # streaming_headers_sent is intentionally only informational
        _ = streaming_headers_sent


async def _read_request(reader: asyncio.StreamReader) -> tuple[str, dict[str, str], bytes] | None:
    try:
        line = await asyncio.wait_for(reader.readline(), timeout=30)
    except (TimeoutError, ConnectionError):
        return None
    if not line:
        return None
    try:
        method, path, _ = line.decode("latin-1").strip().split(" ", 2)
    except ValueError:
        return None
    headers: dict[str, str] = {}
    while True:
        hline = await reader.readline()
        if not hline or hline in (b"\r\n", b"\n"):
            break
        k, _, v = hline.decode("latin-1").partition(":")
        headers[k.strip().lower()] = v.strip()
    body = b""
    if headers.get("transfer-encoding", "").lower() == "chunked":
        while True:
            size_line = await reader.readline()
            if not size_line:
                break
            size = int(size_line.strip().split(b";")[0] or b"0", 16)
            if size == 0:
                await reader.readline()
                break
            body += await reader.readexactly(size)
            await reader.readexactly(2)
    elif "content-length" in headers:
        body = await reader.readexactly(int(headers["content-length"]))
    return method, path, body


class FakeUpstream:
    def __init__(self, host: str = "0.0.0.0", port: int = 18080,
                 log_dir: str | None = None, delay: float = 0.05) -> None:
        self.host = host
        self.port = port
        self.rec = Recorder(log_dir)
        self.delay = delay
        self.server: asyncio.base_events.Server | None = None

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        parsed = await _read_request(reader)
        if parsed is None:
            writer.close()
            return
        method, path, body = parsed
        if method == "GET" and path.rstrip("/") in ("/health", "/_health"):
            data = b'{"ok":true}'
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                         b"Content-Length: 11\r\nConnection: close\r\n\r\n" + data)
            await writer.drain()
            writer.close()
            return
        if method != "POST":
            writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        marker = _find_marker(payload)
        state = RequestState(
            marker=marker,
            path=path,
            stream=bool(payload.get("stream", False)),
            model=str(payload.get("model", "")),
            t_start=time.time(),
        )
        await _generate(state, reader, writer, self.rec, self.delay)

    async def start(self) -> None:
        self.server = await asyncio.start_server(
            self.handle, self.host, self.port, reuse_address=True, backlog=256)
        sockets = self.server.sockets or []
        if sockets:
            self.port = sockets[0].getsockname()[1]

    async def serve_forever(self) -> None:
        await self.start()
        async with self.server:
            await self.server.serve_forever()


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--log-dir", default=None)
    ap.add_argument("--delay", type=float, default=0.05)
    args = ap.parse_args()
    up = FakeUpstream(host=args.host, port=args.port, log_dir=args.log_dir, delay=args.delay)
    asyncio.run(up.serve_forever())


if __name__ == "__main__":
    main()
