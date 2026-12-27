"""Live Docker experiment runner for hangup."""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import time
from pathlib import Path
from typing import Any

from hangup import docker_ctl
from hangup.analysis import (
    CANCEL_GRACE_SECONDS,
    classify_result,
    summarize_controls,
    summarize_results,
)
from hangup.client import (
    make_anthropic_payload,
    make_openai_payload,
    send_and_maybe_hangup,
)
from hangup.targets import (
    IMAGES,
    PYTHON_IMAGE,
    SCENARIOS,
    TARGETS,
    bifrost_config,
    envoy_yaml,
    litellm_yaml,
    mlflow_setup,
    nginx_conf,
    request_spec,
    target_manifest,
    traefik_dynamic_yaml,
    traefik_static_yaml,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = PROJECT_ROOT / "src"


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _sanitize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48]


def _ensure_image(image_ref: str, expected_digest: str | None = None) -> dict[str, Any]:
    proc = docker_ctl._run(
        ["docker", "image", "inspect", image_ref, "--format", "{{json .RepoDigests}}"],
        check=False,
    )
    if proc.returncode != 0:
        pull = docker_ctl._run(["docker", "pull", image_ref], timeout=900, check=False)
        if pull.returncode != 0:
            raise docker_ctl.DockerError(f"could not pull {image_ref}: {pull.stderr[-1000:]}")
        proc = docker_ctl._run(["docker", "image", "inspect", image_ref,
                                "--format", "{{json .RepoDigests}}"])
    digests = json.loads(proc.stdout or "[]")
    if expected_digest and not _digest_matches(expected_digest, digests):
        raise docker_ctl.DockerError(
            f"image {image_ref} digest mismatch: expected {expected_digest}, got {digests}"
        )
    return {"image_ref": image_ref, "repo_digests": digests}


def _digest_matches(expected_digest: str, repo_digests: list[str]) -> bool:
    return any(d == expected_digest or d.endswith("@" + expected_digest) for d in repo_digests)


def _wait_upstream_records(
    log_path: Path,
    marker: str,
    *,
    timeout: float = 5.0,
    quiet_after_cancel: float = 0.25,
) -> list[dict[str, Any]]:
    deadline = time.time() + timeout
    found: list[dict[str, Any]] = []
    quiet_deadline: float | None = None
    while time.time() < deadline:
        if log_path.exists():
            records = []
            for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("marker") == marker:
                    records.append(rec)
            if len(records) != len(found):
                found = records
                if found:
                    if all(r.get("cancelled") and not r.get("completed") for r in found):
                        quiet_deadline = time.time() + quiet_after_cancel
                    else:
                        return found
            elif found and quiet_deadline is not None and time.time() >= quiet_deadline:
                return found
        time.sleep(0.05)
    return found


class Stack:
    def __init__(self, target_id: str, variant: str, run_id: str, run_dir: Path) -> None:
        self.target_id = target_id
        self.variant = variant
        self.run_id = run_id
        self.run_dir = run_dir
        self.network = f"hangup-{run_id}-{_sanitize(target_id)}-{_sanitize(variant)}"
        self.containers: list[tuple[str, str]] = []
        self.log_dir = run_dir / "logs"
        self.log_path = self.log_dir / "upstream.jsonl"
        self.host_port = _free_port()
        self.upstream_port = 18080
        self.sampler: docker_ctl.MemorySampler | None = None
        self.base_url = f"http://127.0.0.1:{self.host_port}"

    def container_name(self, role: str) -> str:
        return f"hg-{self.run_id}-{_sanitize(self.target_id)}-{_sanitize(self.variant)}-{role}"

    def start_container(self, *, role: str, image: str, **kwargs: Any) -> str:
        name = self.container_name(role)
        docker_ctl.start_container(
            name=name, image=image, run_id=self.run_id, network=self.network, **kwargs
        )
        cid = docker_ctl.container_id(name)
        self.containers.append((name, cid))
        if self.sampler:
            self.sampler.register(cid)
        return name

    def cleanup(self) -> None:
        for name, cid in reversed(self.containers):
            if self.sampler:
                self.sampler.unregister(cid)
            docker_ctl.remove_container(name)
        self.containers.clear()
        docker_ctl.remove_network(self.network)


def _start_stack(
    target_id: str,
    variant: str,
    run_id: str,
    run_root: Path,
    sampler: docker_ctl.MemorySampler,
) -> tuple[Stack, dict[str, Any]]:
    run_dir = run_root / f"{target_id}-{variant}"
    run_dir.mkdir(parents=True, exist_ok=True)
    stack = Stack(target_id, variant, run_id, run_dir)
    stack.sampler = sampler
    stack.log_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(stack.log_dir, 0o777)
    docker_ctl.create_network(stack.network, run_id)
    meta: dict[str, Any] = {"target": target_id, "variant": variant}

    try:
        # Upstream fake server.
        stack.start_container(
            role="upstream",
            image=PYTHON_IMAGE,
            aliases=["upstream"],
            args=["python", "-u", "-m", "hangup.fake_upstream", "--port", "18080",
                  "--log-dir", "/logs"],
            env={"PYTHONPATH": "/app/src", "PYTHONDONTWRITEBYTECODE": "1"},
            mounts=[(str(SRC_DIR), "/app/src", True), (str(stack.log_dir), "/logs", False)],
        )

        if target_id == "litellm":
            cfg = litellm_yaml(variant == "cancel_on_disconnect_true")
            cfg_path = run_dir / "litellm.yaml"
            cfg_path.write_text(cfg)
            stack.start_container(
                role="gateway",
                image=IMAGES["litellm"]["image"],
                aliases=["litellm"],
                args=["--config", "/app/config.yaml", "--port", "4000", "--host", "0.0.0.0"],
                env={"LITELLM_MASTER_KEY": "sk-master", "LITELLM_DONT_SHOW_FEEDBACK_BOX": "true"},
                mounts=[(str(cfg_path), "/app/config.yaml", True)],
                publish=(stack.host_port, 4000),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health/liveliness", timeout=90,
                                 container_name=stack.container_name("gateway"))
            meta["health_url"] = f"{stack.base_url}/health/liveliness"
        elif target_id == "mlflow":
            stack.start_container(
                role="gateway",
                image=IMAGES["mlflow"]["image"],
                args=["mlflow", "server", "--host", "0.0.0.0", "--port", "5000",
                      "--backend-store-uri", "sqlite:////tmp/mlflow.db",
                      "--default-artifact-root", "/tmp/mlr-artifacts"],
                env={"MLFLOW_DISABLE_TELEMETRY": "true",
                     "MLFLOW_SERVER_DISABLE_TELEMETRY": "true",
                     "MLFLOW_GATEWAY_ALLOWED_PROVIDERS": "openai,anthropic"},
                publish=(stack.host_port, 5000),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health", timeout=90,
                                 container_name=stack.container_name("gateway"))
            meta["mlflow_setup"] = mlflow_setup(stack.base_url)
        elif target_id == "bifrost":
            cfg_path = run_dir / "bifrost.json"
            cfg_path.write_text(bifrost_config())
            stack.start_container(
                role="gateway",
                image=IMAGES["bifrost"]["image"],
                mounts=[(str(cfg_path), "/app/data/config.json", True)],
                publish=(stack.host_port, 8080),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health", timeout=120,
                                 container_name=stack.container_name("gateway"))
        elif target_id == "envoy":
            cfg_path = run_dir / "envoy.yaml"
            cfg_path.write_text(envoy_yaml())
            stack.start_container(
                role="gateway",
                image=IMAGES["envoy"]["image"],
                mounts=[(str(cfg_path), "/etc/envoy/envoy.yaml", True)],
                publish=(stack.host_port, 10000),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health", timeout=60,
                                 container_name=stack.container_name("gateway"))
        elif target_id == "nginx":
            cfg_path = run_dir / "nginx.conf"
            cfg_path.write_text(nginx_conf())
            stack.start_container(
                role="gateway",
                image=IMAGES["nginx"]["image"],
                mounts=[(str(cfg_path), "/etc/nginx/nginx.conf", True)],
                publish=(stack.host_port, 8080),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health", timeout=60,
                                 container_name=stack.container_name("gateway"))
        elif target_id == "portkey":
            stack.start_container(
                role="gateway",
                image=IMAGES["portkey"]["image"],
                env={"PORT": "8787"},
                publish=(stack.host_port, 8787),
            )
            docker_ctl.wait_http(f"{stack.base_url}/", timeout=60,
                                 container_name=stack.container_name("gateway"))
        elif target_id == "traefik":
            static_path = run_dir / "traefik_static.yaml"
            dynamic_path = run_dir / "traefik_dynamic.yaml"
            static_path.write_text(traefik_static_yaml())
            dynamic_path.write_text(traefik_dynamic_yaml())
            stack.start_container(
                role="gateway",
                image=IMAGES["traefik"]["image"],
                args=["--configFile=/etc/traefik/traefik.yaml"],
                mounts=[(str(static_path), "/etc/traefik/traefik.yaml", True),
                        (str(dynamic_path), "/etc/traefik/dynamic.yaml", True)],
                publish=(stack.host_port, 8080),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health", timeout=60,
                                 container_name=stack.container_name("gateway"))
        elif target_id == "envoy_to_litellm":
            cfg_path = run_dir / "litellm.yaml"
            cfg_path.write_text(litellm_yaml(False))
            stack.start_container(
                role="litellm",
                image=IMAGES["litellm"]["image"],
                aliases=["litellm"],
                args=["--config", "/app/config.yaml", "--port", "4000", "--host", "0.0.0.0"],
                env={"LITELLM_MASTER_KEY": "sk-master", "LITELLM_DONT_SHOW_FEEDBACK_BOX": "true"},
                mounts=[(str(cfg_path), "/app/config.yaml", True)],
            )
            envoy_path = run_dir / "envoy.yaml"
            envoy_path.write_text(envoy_yaml("litellm", 4000))
            stack.start_container(
                role="front",
                image=IMAGES["envoy"]["image"],
                mounts=[(str(envoy_path), "/etc/envoy/envoy.yaml", True)],
                publish=(stack.host_port, 10000),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health/liveliness", timeout=120,
                                 container_name=stack.container_name("front"))
            meta["health_url"] = f"{stack.base_url}/health/liveliness"
        elif target_id == "nginx_to_mlflow":
            stack.start_container(
                role="mlflow",
                image=IMAGES["mlflow"]["image"],
                aliases=["mlflow"],
                args=["mlflow", "server", "--host", "0.0.0.0", "--port", "5000",
                      "--backend-store-uri", "sqlite:////tmp/mlflow.db",
                      "--default-artifact-root", "/tmp/mlr-artifacts"],
                env={"MLFLOW_DISABLE_TELEMETRY": "true",
                     "MLFLOW_SERVER_DISABLE_TELEMETRY": "true",
                     "MLFLOW_GATEWAY_ALLOWED_PROVIDERS": "openai,anthropic"},
            )
            nginx_path = run_dir / "nginx.conf"
            nginx_path.write_text(nginx_conf("mlflow", 5000))
            stack.start_container(
                role="front",
                image=IMAGES["nginx"]["image"],
                mounts=[(str(nginx_path), "/etc/nginx/nginx.conf", True)],
                publish=(stack.host_port, 8080),
            )
            docker_ctl.wait_http(f"{stack.base_url}/health", timeout=120,
                                 container_name=stack.container_name("front"))
            meta["mlflow_setup"] = mlflow_setup(stack.base_url)
        else:
            raise ValueError(f"unknown target {target_id}")
    except Exception:
        stack.cleanup()
        raise
    return stack, meta


def _build_payload(protocol: str, model: str, marker: str, stream: bool) -> dict[str, Any]:
    if protocol == "openai":
        payload = make_openai_payload(model, marker, stream)
        if stream:
            payload["stream_options"] = {"include_usage": True}
        return payload
    return make_anthropic_payload(model, marker, stream)


def _run_control_suite(
    run_id: str,
    run_root: Path,
    sampler: docker_ctl.MemorySampler,
    repeats: int = 5,
) -> list[dict[str, Any]]:
    stack = Stack("direct_controls", "direct", run_id, run_root / "direct_controls")
    stack.sampler = sampler
    stack.network = f"hangup-{run_id}-direct"
    stack.log_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(stack.log_dir, 0o777)
    docker_ctl.create_network(stack.network, run_id)
    controls: list[dict[str, Any]] = []
    try:
        stack.start_container(
            role="upstream",
            image=PYTHON_IMAGE,
            aliases=["upstream"],
            args=["python", "-u", "-m", "hangup.fake_upstream", "--port", "18080",
                  "--log-dir", "/logs"],
            env={"PYTHONPATH": "/app/src", "PYTHONDONTWRITEBYTECODE": "1"},
            mounts=[(str(SRC_DIR), "/app/src", True), (str(stack.log_dir), "/logs", False)],
            publish=(stack.host_port, 18080),
        )
        docker_ctl.wait_http(f"http://127.0.0.1:{stack.host_port}/health", timeout=30,
                             container_name=stack.container_name("upstream"))
        protocols = [
            ("openai_nonstream", "openai", False, "/v1/chat/completions", "fake-model"),
            ("openai_stream", "openai", True, "/v1/chat/completions", "fake-model"),
            ("anthropic_nonstream", "anthropic", False, "/v1/messages", "claude-fake"),
            ("anthropic_stream", "anthropic", True, "/v1/messages", "claude-fake"),
        ]
        for proto_name, protocol, stream, path, model in protocols:
            if stream:
                behaviors = [
                    ("complete", "complete", None, None),
                    ("hangup_chunks4", "hangup", None, 4),
                    ("hangup_chunks8", "hangup", None, 8),
                ]
            else:
                behaviors = [
                    ("complete", "complete", None, None),
                    ("hangup_early", "hangup", 0.35, None),
                    ("hangup_late", "hangup", 0.75, None),
                ]
            for behavior_name, kind, hangup_after, chunks in behaviors:
                scenario = f"{proto_name}_{behavior_name}"
                for rep in range(1, repeats + 1):
                    marker = f"CTRL{run_id}-{proto_name}-{behavior_name}-r{rep}"
                    payload = _build_payload(protocol, model, marker, stream)
                    if kind == "complete":
                        mode = "complete"
                        kwargs: dict[str, Any] = {}
                    elif stream:
                        mode = "hangup_after_chunks"
                        kwargs = {"hangup_after_chunks": chunks}
                    else:
                        mode = "hangup_after_seconds"
                        kwargs = {"hangup_after": hangup_after}
                    obs = send_and_maybe_hangup(
                        "127.0.0.1", stack.host_port, path, payload,
                        marker=marker, mode=mode, stream=stream, api_key="sk-dummy", **kwargs,
                    )
                    upstream = _wait_upstream_records(stack.log_path, marker, timeout=5.0)
                    row = classify_result(
                        target="direct_upstream", variant="direct", scenario=scenario,
                        repeat=rep, protocol=protocol, stream=stream, kind=kind,
                        hangup_after=hangup_after, hangup_after_chunks=chunks,
                        observation=obs, upstream=upstream,
                    )
                    row["marker"] = marker
                    row["path"] = path
                    controls.append(row)
    finally:
        stack.cleanup()
    return controls


def _run_target_variant(
    target_id: str,
    variant: str,
    run_id: str,
    run_root: Path,
    sampler: docker_ctl.MemorySampler,
    *,
    repeats: int,
    scenarios: list[str],
    keep_runtime: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stack, meta = _start_stack(target_id, variant, run_id, run_root, sampler)
    results: list[dict[str, Any]] = []
    try:
        for scenario_id in scenarios:
            sd = SCENARIOS[scenario_id]
            protocol = sd["protocol"]
            stream = bool(sd["stream"])
            kind = sd["kind"]
            req = request_spec(target_id, protocol)
            for rep in range(1, repeats + 1):
                marker = (
                    f"HG{run_id}-{target_id}-{variant}-{scenario_id}-r{rep}"
                ).replace(" ", "-")
                payload = _build_payload(protocol, req["model"], marker, stream)
                if kind == "complete":
                    mode = "complete"
                    kwargs: dict[str, Any] = {}
                elif stream:
                    mode = "hangup_after_chunks"
                    kwargs = {"hangup_after_chunks": sd["hangup_after_chunks"]}
                else:
                    mode = "hangup_after_seconds"
                    kwargs = {"hangup_after": sd["hangup_after"]}
                obs = send_and_maybe_hangup(
                    "127.0.0.1", stack.host_port, req["path"], payload,
                    marker=marker, mode=mode, stream=stream,
                    api_key=req["api_key"], extra_headers=req["extra_headers"], **kwargs,
                )
                upstream = _wait_upstream_records(stack.log_path, marker, timeout=5.0)
                row = classify_result(
                    target=target_id, variant=variant, scenario=scenario_id, repeat=rep,
                    protocol=protocol, stream=stream, kind=kind,
                    hangup_after=sd.get("hangup_after"),
                    hangup_after_chunks=sd.get("hangup_after_chunks"),
                    observation=obs, upstream=upstream,
                )
                row["marker"] = marker
                row["path"] = req["path"]
                results.append(row)
    finally:
        stack.cleanup()
        if not keep_runtime:
            shutil.rmtree(stack.run_dir, ignore_errors=True)
    return results, meta


def run_experiment(
    *,
    out_dir: Path | str = "reports",
    runtime_dir: Path | str = ".runtime/run",
    repeats: int = 5,
    targets: list[str] | None = None,
    scenarios: list[str] | None = None,
    include_controls: bool = True,
    keep_runtime: bool = False,
) -> dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    run_id = f"{int(time.time()) % 100000}{os.getpid() % 1000}"
    run_root = Path(runtime_dir) / run_id
    run_root.mkdir(parents=True, exist_ok=True)
    selected_targets = list(TARGETS) if targets is None else list(targets)
    for tid in selected_targets:
        if tid not in TARGETS:
            raise ValueError(f"unknown target {tid}")
    for sid in scenarios or []:
        if sid not in SCENARIOS:
            raise ValueError(f"unknown scenario {sid}")

    image_verification: dict[str, Any] = {}
    for key, img in IMAGES.items():
        image_verification[key] = _ensure_image(img["image"], img["digest"])
    helper_image = _ensure_image(PYTHON_IMAGE)

    sampler = docker_ctl.MemorySampler(interval=0.1)
    sampler.start()
    controls: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    variant_meta: list[dict[str, Any]] = []
    started = time.time()
    error: str | None = None
    try:
        if include_controls:
            controls = _run_control_suite(run_id, run_root, sampler, repeats=repeats)
        for target_id in selected_targets:
            spec = TARGETS[target_id]
            use_scenarios = scenarios or spec["scenarios"]
            for variant in spec["variants"]:
                rows, meta = _run_target_variant(
                    target_id, variant, run_id, run_root, sampler,
                    repeats=repeats, scenarios=use_scenarios, keep_runtime=keep_runtime,
                )
                results.extend(rows)
                meta["results"] = len(rows)
                variant_meta.append(meta)
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        sampler.stop()
        if not keep_runtime:
            shutil.rmtree(run_root, ignore_errors=True)
        docker_ctl.remove_run_containers(run_id)

    manifest = target_manifest()
    for tid in list(manifest):
        if tid not in selected_targets:
            continue
        for img in manifest[tid]["images"]:
            key = img["component"]
            repo_digests = image_verification.get(key, {}).get("repo_digests", [])
            img["resolved_repo_digests"] = repo_digests
            img["digest_verified"] = _digest_matches(img["digest"], repo_digests)
            img["pinned_by_digest"] = (
                "@sha256:" in img["image_ref"]
                and _digest_matches(img["digest"], repo_digests)
            )
    manifest_out = {tid: manifest[tid] for tid in selected_targets}
    summary = summarize_results(results)
    controls_summary = summarize_controls(controls)
    duration = time.time() - started
    report = {
        "run_id": run_id,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_seconds": round(duration, 2),
        "repeats": repeats,
        "grace_seconds": CANCEL_GRACE_SECONDS,
        "results": results,
        "controls": controls,
        "summary": summary,
        "controls_summary": controls_summary,
        "target_manifest": manifest_out,
        "image_verification": image_verification,
        "helper_image": helper_image,
        "memory": sampler.report(),
        "variant_meta": variant_meta,
        "runtime_error": error,
    }
    (out / "run.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (out / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    (out / "controls.json").write_text(json.dumps(controls, indent=2, sort_keys=True) + "\n")
    (out / "targets.json").write_text(json.dumps(manifest_out, indent=2, sort_keys=True) + "\n")
    (out / "memory.json").write_text(json.dumps(sampler.report(), indent=2, sort_keys=True) + "\n")
    (out / "summary.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "generated_at": report["generated_at"],
                "duration_seconds": report["duration_seconds"],
                "repeats": repeats,
                "grace_seconds": CANCEL_GRACE_SECONDS,
                "summary": summary,
                "controls_summary": controls_summary,
                "memory": sampler.report(),
            },
            indent=2,
            sort_keys=True,
        ) + "\n"
    )
    return report


def run_full(out_dir: Path | str = "reports", repeats: int = 5,
             keep_runtime: bool = False) -> dict[str, Any]:
    return run_experiment(out_dir=out_dir, repeats=repeats, keep_runtime=keep_runtime)
