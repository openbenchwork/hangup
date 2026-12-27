"""Raw-socket hang-up client.

Uses stdlib sockets so the exact moment of client disconnect (TCP close) is
controlled and timestamped, both for non-streaming requests (sleep then close)
and streaming requests (close after N SSE data events).
"""
from __future__ import annotations

import json
import re
import socket
import time
from typing import Any


def _chunked_complete(body: bytes) -> bool:
    i = 0
    while i < len(body):
        j = body.find(b"\r\n", i)
        if j < 0:
            return False
        try:
            size = int(body[i:j].split(b";")[0].strip() or b"0", 16)
        except ValueError:
            return False
        if size == 0:
            return True
        i = j + 2 + size + 2
        if i > len(body):
            return False
    return False


def _response_complete_bytes(buf: bytes, stop_on_done: bool) -> bool:
    sep = buf.find(b"\r\n\r\n")
    if sep < 0:
        return False
    head = buf[:sep].decode("latin-1", errors="replace").split("\r\n")
    headers: dict[str, str] = {}
    for line in head[1:]:
        k, _, v = line.partition(":")
        headers[k.strip().lower()] = v.strip()
    body = buf[sep + 4:]
    if stop_on_done and (b"data: [DONE]" in body or b"event: message_stop" in body):
        return True
    if headers.get("transfer-encoding", "").lower() == "chunked":
        return _chunked_complete(body)
    if "content-length" in headers:
        try:
            return len(body) >= int(headers["content-length"])
        except ValueError:
            return False
    return False


def _recv_until_eof(sock: socket.socket, deadline: float, stop_on_done: bool = False) -> bytes:
    chunks: list[bytes] = []
    buf = b""
    while True:
        remaining = deadline - time.time()
        if remaining <= 0:
            raise TimeoutError("response timeout")
        sock.settimeout(min(remaining, 0.5))
        try:
            data = sock.recv(65536)
        except TimeoutError:
            continue
        if not data:
            break
        chunks.append(data)
        buf = b"".join(chunks)
        if _response_complete_bytes(buf, stop_on_done):
            break
    return buf


def _parse_http(raw: bytes) -> tuple[int | None, bytes, dict[str, str]]:
    sep = raw.find(b"\r\n\r\n")
    if sep < 0:
        return None, b"", {}
    head = raw[:sep].decode("latin-1", errors="replace").split("\r\n")
    status = None
    try:
        status = int(head[0].split(" ")[1])
    except Exception:
        pass
    headers: dict[str, str] = {}
    for line in head[1:]:
        k, _, v = line.partition(":")
        headers[k.strip().lower()] = v.strip()
    return status, raw[sep + 4:], headers


def _decode_chunked(body: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(body):
        j = body.find(b"\r\n", i)
        if j < 0:
            break
        try:
            size = int(body[i:j].split(b";")[0].strip() or b"0", 16)
        except ValueError:
            break
        if size == 0:
            break
        i = j + 2
        out += body[i:i + size]
        i += size + 2
    return bytes(out)


def _decode_http_body(body: bytes, headers: dict[str, str]) -> bytes:
    if headers.get("transfer-encoding", "").lower() == "chunked":
        return _decode_chunked(body)
    return body


def _extract_usage(status: int | None, headers: dict[str, str], decoded: bytes,
                   stream: bool) -> dict[str, Any] | None:
    ctype = headers.get("content-type", "")
    text = decoded.decode("utf-8", errors="replace")
    if not stream:
        if "json" in ctype or text.lstrip().startswith("{"):
            try:
                obj = json.loads(text)
            except Exception:
                return None
            usage = obj.get("usage")
            if isinstance(usage, dict):
                return usage
        return None
    # streaming: scan SSE data events
    last_usage: dict[str, Any] | None = None
    anthropic_in = 0
    anthropic_out = 0
    found_anthropic = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                obj = json.loads(data)
            except Exception:
                continue
            if isinstance(obj.get("usage"), dict):
                last_usage = obj["usage"]
            msg = obj.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("usage"), dict):
                u = msg["usage"]
                anthropic_in = int(u.get("input_tokens", 0) or 0)
                found_anthropic = True
            if obj.get("type") == "message_delta" and isinstance(obj.get("usage"), dict):
                anthropic_out = int(obj["usage"].get("output_tokens", 0) or 0)
                found_anthropic = True
    if found_anthropic:
        out = {"output_tokens": anthropic_out, "total_tokens": anthropic_in + anthropic_out}
        if anthropic_in:
            out["input_tokens"] = anthropic_in
        return out
    if last_usage:
        return last_usage
    return None


def _usage_total(usage: dict[str, Any] | None) -> int | None:
    if not usage:
        return None
    if "total_tokens" in usage and usage["total_tokens"] is not None:
        return int(usage["total_tokens"])
    if "input_tokens" in usage or "output_tokens" in usage:
        return int(usage.get("input_tokens", 0) or 0) + int(usage.get("output_tokens", 0) or 0)
    if "prompt_tokens" in usage or "completion_tokens" in usage:
        return int(usage.get("prompt_tokens", 0) or 0) + int(usage.get("completion_tokens", 0) or 0)
    return None


def send_and_maybe_hangup(
    host: str,
    port: int,
    path: str,
    payload: dict[str, Any],
    *,
    marker: str,
    mode: str,
    stream: bool,
    hangup_after: float | None = None,
    hangup_after_chunks: int | None = None,
    timeout: float = 15.0,
    extra_headers: dict[str, str] | None = None,
    api_key: str = "sk-dummy",
) -> dict[str, Any]:
    """Send one request. Returns a JSON-serializable observation dict.

    mode is one of: complete, hangup_after_seconds, hangup_after_chunks.
    """
    body = json.dumps(payload).encode()
    headers = {
        "Host": f"{host}:{port}",
        "Content-Type": "application/json",
        "Content-Length": str(len(body)),
        "Connection": "keep-alive",
        "Authorization": f"Bearer {api_key}",
    }
    if path.startswith("/v1/messages"):
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    if extra_headers:
        headers.update(extra_headers)
    raw_req = (
        f"POST {path} HTTP/1.1\r\n"
        + "".join(f"{k}: {v}\r\n" for k, v in headers.items())
        + "\r\n"
    ).encode() + body

    result: dict[str, Any] = {
        "marker": marker,
        "path": path,
        "stream": stream,
        "mode": mode,
        "hangup_at": None,
        "t_send": time.time(),
        "client_closed_early": False,
        "http_status": None,
        "sse_data_events": 0,
        "bytes_received": 0,
        "response_complete": False,
        "usage": None,
        "usage_total": None,
        "error": None,
    }
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        sock.sendall(raw_req)
        result["t_sent"] = time.time()
        deadline = time.time() + timeout

        if mode == "hangup_after_seconds":
            assert hangup_after is not None
            time.sleep(hangup_after)
            # Capture any bytes that arrived before hang-up (do not block).
            sock.setblocking(False)
            try:
                while True:
                    data = sock.recv(65536)
                    if not data:
                        break
                    result["bytes_received"] += len(data)
            except BlockingIOError:
                pass
            except OSError:
                pass
            result["hangup_at"] = time.time()
            result["client_closed_early"] = True
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
            return result

        if mode == "hangup_after_chunks":
            assert hangup_after_chunks is not None
            buf = bytearray()
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    result["error"] = "timeout waiting for chunks"
                    break
                sock.settimeout(min(remaining, 0.5))
                try:
                    data = sock.recv(65536)
                except TimeoutError:
                    continue
                if not data:
                    result["error"] = "eof before chunk hangup"
                    break
                buf += data
                result["bytes_received"] = len(buf)
                # Count SSE data events (OpenAI chunks or Anthropic events).
                events = bytes(buf).count(b"data:")
                result["sse_data_events"] = events
                if events >= hangup_after_chunks:
                    result["hangup_at"] = time.time()
                    result["client_closed_early"] = True
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    sock.close()
                    return result

        # complete response
        raw = _recv_until_eof(sock, deadline, stop_on_done=stream)
        result["bytes_received"] = len(raw)
        result["sse_data_events"] = raw.count(b"data:")
        status, body_raw, resp_headers = _parse_http(raw)
        result["http_status"] = status
        decoded = _decode_http_body(body_raw, resp_headers)
        if status == 200:
            if stream:
                result["response_complete"] = bool(
                    b"[DONE]" in decoded
                    or b"event: message_stop" in decoded
                    or re.search(rb'"finish_reason"\s*:\s*"stop"', decoded)
                )
            else:
                try:
                    json.loads(decoded.decode("utf-8"))
                    result["response_complete"] = True
                except Exception:
                    result["response_complete"] = False
            usage = _extract_usage(status, resp_headers, decoded, stream)
            result["usage"] = usage
            result["usage_total"] = _usage_total(usage)
        else:
            preview = decoded[:500].decode("utf-8", errors="replace")
            result["error"] = f"http {status}: {preview}"
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return result


def make_openai_payload(model: str, marker: str, stream: bool, max_tokens: int = 24) -> dict[str, Any]:
    return {
        "model": model,
        "messages": [{"role": "user", "content": f"Say tokens. MARKER={marker}"}],
        "stream": stream,
        "max_tokens": max_tokens,
        "temperature": 0,
    }


def make_anthropic_payload(model: str, marker: str, stream: bool, max_tokens: int = 24) -> dict[str, Any]:
    return {
        "model": model,
        "max_tokens": max_tokens,
        "stream": stream,
        "messages": [{"role": "user", "content": f"Say tokens. MARKER={marker}"}],
    }
