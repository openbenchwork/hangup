"""Docker CLI orchestration, health checks, and cgroup memory sampling."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


class DockerError(RuntimeError):
    pass


def _run(args: list[str], timeout: float = 120.0, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if check and proc.returncode != 0:
        raise DockerError(
            f"command failed ({proc.returncode}): {' '.join(args)}\n"
            f"stdout: {proc.stdout[-2000:]}\nstderr: {proc.stderr[-2000:]}"
        )
    return proc


def docker_available() -> bool:
    try:
        return _run(["docker", "info"], timeout=10, check=False).returncode == 0
    except Exception:
        return False


def image_digests(image_ref: str) -> list[str]:
    proc = _run(["docker", "image", "inspect", image_ref, "--format", "{{json .RepoDigests}}"])
    return json.loads(proc.stdout or "[]")


def create_network(name: str, run_id: str) -> None:
    _run(["docker", "network", "create", "--label", "hangup=true",
          "--label", f"hangup.run={run_id}", name])


def remove_network(name: str) -> None:
    _run(["docker", "network", "rm", name], timeout=30, check=False)


def start_container(
    *,
    name: str,
    image: str,
    run_id: str,
    network: str,
    aliases: list[str] | None = None,
    args: list[str] | None = None,
    env: dict[str, str] | None = None,
    mounts: list[tuple[str, str, bool]] | None = None,
    publish: tuple[int, int] | None = None,
) -> str:
    cmd = [
        "docker", "run", "-d", "--name", name,
        "--label", "hangup=true", "--label", f"hangup.run={run_id}",
        "--network", network,
    ]
    for alias in aliases or []:
        cmd += ["--network-alias", alias]
    for key, value in (env or {}).items():
        cmd += ["-e", f"{key}={value}"]
    for host_path, container_path, read_only in mounts or []:
        suffix = ":ro" if read_only else ""
        cmd += ["-v", f"{host_path}:{container_path}{suffix}"]
    if publish:
        host_port, container_port = publish
        cmd += ["-p", f"127.0.0.1:{host_port}:{container_port}"]
    cmd.append(image)
    cmd += args or []
    proc = _run(cmd, timeout=120)
    return proc.stdout.strip()


def container_id(name: str) -> str:
    return _run(["docker", "inspect", name, "--format", "{{.Id}}"]).stdout.strip()


def container_status(name: str) -> str:
    proc = _run(["docker", "inspect", name, "--format", "{{.State.Status}}"], check=False)
    return proc.stdout.strip() if proc.returncode == 0 else "missing"


def container_logs(name: str, tail: int = 80) -> str:
    proc = _run(["docker", "logs", "--tail", str(tail), name], timeout=20, check=False)
    return (proc.stdout or "") + (proc.stderr or "")


def remove_container(name: str) -> None:
    _run(["docker", "rm", "-f", name], timeout=30, check=False)


def remove_run_containers(run_id: str, prefix: str = "hg-") -> None:
    proc = _run(["docker", "ps", "-aq", "--filter", f"label=hangup.run={run_id}",
                 "--filter", f"name={prefix}"], check=False)
    ids = [x for x in proc.stdout.split() if x]
    if ids:
        _run(["docker", "rm", "-f", *ids], timeout=60, check=False)


def wait_http(
    url: str,
    timeout: float = 90.0,
    *,
    container_name: str | None = None,
    expect_status: int = 200,
) -> bool:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        if container_name and container_status(container_name) not in ("running",):
            raise DockerError(
                f"container {container_name} exited while waiting for {url}\n"
                + container_logs(container_name)
            )
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=2) as resp:
                if resp.status == expect_status:
                    return True
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(1.0)
    raise DockerError(f"timeout waiting for {url} (last error: {last})")


def http_json(method: str, url: str, body: dict[str, Any] | None = None,
              timeout: float = 20.0) -> dict[str, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise DockerError(f"HTTP {exc.code} {method} {url}: {detail[:1000]}") from exc


class MemorySampler:
    """Sample sum of active container cgroup memory.current + runner RSS."""

    def __init__(self, interval: float = 0.1) -> None:
        self.interval = interval
        self._lock = threading.Lock()
        self._active: dict[str, str] = {}
        self._per_container_peak: dict[str, int] = {}
        self._per_container_last: dict[str, int] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.samples = 0
        self.peak_bytes = 0
        self.peak_time: float | None = None
        self.peak_breakdown: dict[str, int] = {}
        self.degraded_samples = 0

    @staticmethod
    def _cgroup_memory_current(cid: str) -> int | None:
        candidates = [
            f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/memory.current",
            f"/sys/fs/cgroup/docker/{cid}/memory.current",
            f"/sys/fs/cgroup/memory/docker/{cid}/memory.current",
        ]
        for path in candidates:
            try:
                return int(Path(path).read_text().strip())
            except OSError:
                continue
        return None

    @staticmethod
    def _cgroup_memory_peak(cid: str) -> int | None:
        candidates = [
            f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/memory.peak",
            f"/sys/fs/cgroup/docker/{cid}/memory.peak",
        ]
        for path in candidates:
            try:
                return int(Path(path).read_text().strip())
            except OSError:
                continue
        return None

    @staticmethod
    def _self_rss() -> int:
        try:
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
        except OSError:
            pass
        return 0

    def register(self, cid: str) -> None:
        with self._lock:
            self._active[cid] = cid

    def unregister(self, cid: str) -> None:
        peak = self._cgroup_memory_peak(cid)
        current = self._cgroup_memory_current(cid)
        with self._lock:
            if peak is not None:
                self._per_container_peak[cid] = max(self._per_container_peak.get(cid, 0), peak)
            if current is not None:
                self._per_container_peak[cid] = max(
                    self._per_container_peak.get(cid, 0), current
                )
            self._active.pop(cid, None)

    def _sample_once(self) -> None:
        with self._lock:
            active = list(self._active)
        breakdown: dict[str, int] = {}
        for cid in active:
            cur = self._cgroup_memory_current(cid)
            if cur is None:
                self.degraded_samples += 1
                continue
            breakdown[cid] = cur
            with self._lock:
                self._per_container_peak[cid] = max(self._per_container_peak.get(cid, 0), cur)
                self._per_container_last[cid] = cur
        breakdown["runner"] = self._self_rss()
        total = sum(breakdown.values())
        self.samples += 1
        if total > self.peak_bytes:
            self.peak_bytes = total
            self.peak_time = time.time()
            self.peak_breakdown = breakdown

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._sample_once()
            except Exception:  # noqa: BLE001
                pass
            self._stop.wait(self.interval)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._sample_once()

    def report(self) -> dict[str, Any]:
        return {
            "method": (
                "max over 100ms samples of sum(cgroup v2 memory.current of active hangup "
                "target containers) + runner process RSS"
            ),
            "samples": self.samples,
            "degraded_samples": self.degraded_samples,
            "peak_bytes": self.peak_bytes,
            "peak_gib": round(self.peak_bytes / (1024 ** 3), 4),
            "peak_time": self.peak_time,
            "peak_breakdown_bytes": self.peak_breakdown,
            "container_peaks_bytes": self._per_container_peak,
            "runner_rss_bytes": self._self_rss(),
            "os_pid": os.getpid(),
        }
