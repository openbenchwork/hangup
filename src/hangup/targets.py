"""Pinned gateway target catalogue and configuration generators."""
from __future__ import annotations

import json
from typing import Any

PYTHON_IMAGE = (
    "python@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f"
)

IMAGES: dict[str, dict[str, str]] = {
    "litellm": {
        "name": "LiteLLM",
        "version": "1.113.2",
        "image": "mirror.gcr.io/litellm/litellm@sha256:"
                 "c4f105ce8091b5db83d35af2a6774002e446ee72b5969761be475cb9f096993a",
        "canonical": "litellm/litellm:1.113.2",
        "digest": "sha256:c4f105ce8091b5db83d35af2a6774002e446ee72b5969761be475cb9f096993a",
    },
    "mlflow": {
        "name": "MLflow AI Gateway",
        "version": "3.16.0",
        "image": "ghcr.io/mlflow/mlflow@sha256:"
                 "470607da2a70fa38724d3d7db0a54a78b50fac708f7291bfebe1935fa95259ae",
        "canonical": "ghcr.io/mlflow/mlflow:v3.16.0",
        "digest": "sha256:470607da2a70fa38724d3d7db0a54a78b50fac708f7291bfebe1935fa95259ae",
    },
    "bifrost": {
        "name": "Bifrost",
        "version": "v2.9.2",
        "image": "maximhq/bifrost@sha256:"
                 "1d0a243bf1d1c3e52c4673e0b8a0fca937774c3172e46023d1b5865cde76352e",
        "canonical": "maximhq/bifrost:v2.9.2",
        "digest": "sha256:1d0a243bf1d1c3e52c4673e0b8a0fca937774c3172e46023d1b5865cde76352e",
    },
    "envoy": {
        "name": "Envoy",
        "version": "v1.35.13",
        "image": "envoyproxy/envoy@sha256:"
                 "a707c3821b4cecb5db43d8e86e983e0f57b81010fefbabc01feeb071fb8cc08e",
        "canonical": "envoyproxy/envoy:v1.35.13",
        "digest": "sha256:a707c3821b4cecb5db43d8e86e983e0f57b81010fefbabc01feeb071fb8cc08e",
    },
    "nginx": {
        "name": "nginx",
        "version": "1.30.9",
        "image": "mirror.gcr.io/library/nginx@sha256:"
                 "3365b0811db5367912f2591c660ec6b4ec3795f3a9e02f675104d1bd25bbb652",
        "canonical": "nginx:1.30.9",
        "digest": "sha256:3365b0811db5367912f2591c660ec6b4ec3795f3a9e02f675104d1bd25bbb652",
    },
    "portkey": {
        "name": "Portkey Gateway",
        "version": "1.15.2",
        "image": "portkeyai/gateway@sha256:"
                 "97f094d9c8a764cbfaa2a7138c0017b247ca923bb06db1b4c13b7f8a33b5200d",
        "canonical": "portkeyai/gateway:1.15.2",
        "digest": "sha256:97f094d9c8a764cbfaa2a7138c0017b247ca923bb06db1b4c13b7f8a33b5200d",
    },
    "traefik": {
        "name": "Traefik",
        "version": "v3.8.3",
        "image": "mirror.gcr.io/library/traefik@sha256:"
                 "1b619d8d1a5b81c0669c88bb131d09e8fbf578f5105e6d4bc516121ef7db0a09",
        "canonical": "traefik:v3.8.3",
        "digest": "sha256:1b619d8d1a5b81c0669c88bb131d09e8fbf578f5105e6d4bc516121ef7db0a09",
    },
}

SCENARIOS: dict[str, dict[str, Any]] = {
    "openai_nonstream_early": {
        "protocol": "openai", "stream": False, "kind": "hangup", "hangup_after": 0.35,
    },
    "openai_nonstream_late": {
        "protocol": "openai", "stream": False, "kind": "hangup", "hangup_after": 0.90,
    },
    "openai_stream_mid": {
        "protocol": "openai", "stream": True, "kind": "hangup", "hangup_after_chunks": 4,
    },
    "control_complete_nonstream": {
        "protocol": "openai", "stream": False, "kind": "complete",
    },
    "control_complete_stream": {
        "protocol": "openai", "stream": True, "kind": "complete",
    },
    "anthropic_nonstream_early": {
        "protocol": "anthropic", "stream": False, "kind": "hangup", "hangup_after": 0.35,
    },
    "anthropic_stream_mid": {
        "protocol": "anthropic", "stream": True, "kind": "hangup", "hangup_after_chunks": 4,
    },
}


def _standalone_target(image_key: str) -> dict[str, Any]:
    return {
        "name": IMAGES[image_key]["name"],
        "version": IMAGES[image_key]["version"],
        "image_keys": [image_key],
        "variants": ["default"],
        "scenarios": list(SCENARIOS),
    }


TARGETS: dict[str, dict[str, Any]] = {
    "litellm": {
        "name": "LiteLLM",
        "version": "1.113.2",
        "image_keys": ["litellm"],
        "variants": ["stock", "cancel_on_disconnect_true"],
        "variants_config": {"default": {"cancel_on_disconnect": False}},
        "scenarios": list(SCENARIOS),
    },
    "mlflow": _standalone_target("mlflow"),
    "bifrost": _standalone_target("bifrost"),
    "envoy": _standalone_target("envoy"),
    "nginx": _standalone_target("nginx"),
    "portkey": _standalone_target("portkey"),
    "traefik": _standalone_target("traefik"),
    "envoy_to_litellm": {
        "name": "Envoy -> LiteLLM",
        "version": "Envoy v1.35.13 -> LiteLLM 1.113.2",
        "image_keys": ["envoy", "litellm"],
        "variants": ["stock_backend"],
        "variants_config": {"cancel_on_disconnect": False},
        "scenarios": list(SCENARIOS),
    },
    "nginx_to_mlflow": {
        "name": "nginx -> MLflow",
        "version": "nginx 1.30.9 -> MLflow 3.16.0",
        "image_keys": ["nginx", "mlflow"],
        "variants": ["default"],
        "scenarios": list(SCENARIOS),
    },
}


def target_manifest() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for tid, spec in TARGETS.items():
        out[tid] = {
            "name": spec["name"],
            "version": spec["version"],
            "variants": spec["variants"],
            "scenarios": spec["scenarios"],
            "images": [
                {
                    "component": key,
                    "name": IMAGES[key]["name"],
                    "version": IMAGES[key]["version"],
                    "canonical_ref": IMAGES[key]["canonical"],
                    "digest": IMAGES[key]["digest"],
                    "image_ref": IMAGES[key]["image"],
                }
                for key in spec["image_keys"]
            ],
        }
    return out


def litellm_yaml(cancel_on_disconnect: bool, upstream_yaml: str = "upstream:18080") -> str:
    return f"""model_list:
  - model_name: fake-model
    litellm_params:
      model: openai/fake-model
      api_base: http://{upstream_yaml}/v1
      api_key: sk-dummy
  - model_name: fake-claude
    litellm_params:
      model: anthropic/claude-fake
      api_base: http://{upstream_yaml}
      api_key: sk-ant-dummy
general_settings:
  master_key: sk-master
  cancel_on_disconnect: {str(cancel_on_disconnect).lower()}
litellm_settings:
  drop_params: true
"""


def bifrost_config(upstream_host: str = "upstream", upstream_port: int = 18080) -> str:
    base = f"http://{upstream_host}:{upstream_port}"
    cfg = {
        "providers": {
            "openai": {
                "keys": [{"name": "openai-key", "value": "sk-dummy", "models": ["*"],
                          "weight": 1.0}],
                "network_config": {
                    "base_url": base,
                    "allow_private_network": True,
                    "default_request_timeout_in_seconds": 30,
                },
            },
            "anthropic": {
                "keys": [{"name": "anthropic-key", "value": "sk-ant-dummy", "models": ["*"],
                          "weight": 1.0}],
                "network_config": {
                    "base_url": base,
                    "allow_private_network": True,
                    "default_request_timeout_in_seconds": 30,
                },
            },
        },
        "client": {"enforce_auth_on_inference": False},
    }
    return json.dumps(cfg, indent=2)


def envoy_yaml(upstream_host: str = "upstream", upstream_port: int = 18080) -> str:
    return f"""static_resources:
  listeners:
  - name: listener_0
    address:
      socket_address: {{address: 0.0.0.0, port_value: 10000}}
    filter_chains:
    - filters:
      - name: envoy.filters.network.http_connection_manager
        typed_config:
          "@type": type.googleapis.com/envoy.extensions.filters.network.http_connection_manager.v3.HttpConnectionManager
          stat_prefix: ingress_http
          route_config:
            name: local_route
            virtual_hosts:
            - name: local_service
              domains: ["*"]
              routes:
              - match: {{prefix: "/"}}
                route:
                  cluster: upstream_cluster
                  timeout: 30s
          http_filters:
          - name: envoy.filters.http.router
            typed_config:
              "@type": type.googleapis.com/envoy.extensions.filters.http.router.v3.Router
  clusters:
  - name: upstream_cluster
    connect_timeout: 5s
    type: STRICT_DNS
    dns_lookup_family: V4_ONLY
    lb_policy: ROUND_ROBIN
    load_assignment:
      cluster_name: upstream_cluster
      endpoints:
      - lb_endpoints:
        - endpoint:
            address:
              socket_address: {{address: {upstream_host}, port_value: {upstream_port}}}
"""


def nginx_conf(upstream_host: str = "upstream", upstream_port: int = 18080) -> str:
    return f"""worker_processes auto;
error_log /var/log/nginx/error.log notice;
pid /var/run/nginx.pid;
events {{ worker_connections 1024; }}
http {{
  access_log off;
  client_body_temp_path /tmp/client_temp;
  proxy_temp_path /tmp/proxy_temp;
  fastcgi_temp_path /tmp/fastcgi_temp;
  uwsgi_temp_path /tmp/uwsgi_temp;
  scgi_temp_path /tmp/scgi_temp;
  upstream backend {{ server {upstream_host}:{upstream_port}; }}
  server {{
    listen 8080;
    location / {{
      proxy_pass http://backend;
      proxy_http_version 1.1;
      proxy_set_header Host $host;
      proxy_set_header Connection "";
      proxy_buffering off;
      proxy_request_buffering off;
    }}
  }}
}}
"""


def traefik_static_yaml() -> str:
    return """entryPoints:
  web:
    address: ":8080"
providers:
  file:
    filename: /etc/traefik/dynamic.yaml
log:
  level: ERROR
"""


def traefik_dynamic_yaml(upstream_host: str = "upstream", upstream_port: int = 18080) -> str:
    return f"""http:
  routers:
    all:
      rule: "PathPrefix(`/`)"
      entryPoints: [web]
      service: upstream
  services:
    upstream:
      loadBalancer:
        servers:
          - url: "http://{upstream_host}:{upstream_port}"
"""


def request_spec(target_id: str, protocol: str) -> dict[str, Any]:
    """Return client path/model/headers for a target and protocol."""
    if target_id in ("litellm", "envoy_to_litellm"):
        if protocol == "openai":
            return {"path": "/v1/chat/completions", "model": "fake-model",
                    "api_key": "sk-master", "extra_headers": {}}
        return {"path": "/v1/messages", "model": "fake-claude",
                "api_key": "sk-master", "extra_headers": {}}
    if target_id in ("mlflow", "nginx_to_mlflow"):
        if protocol == "openai":
            return {"path": "/gateway/mlflow/v1/chat/completions", "model": "chat",
                    "api_key": "dummy", "extra_headers": {}}
        return {"path": "/gateway/anthropic/v1/messages", "model": "claude",
                "api_key": "dummy", "extra_headers": {}}
    if target_id == "bifrost":
        if protocol == "openai":
            return {"path": "/v1/chat/completions", "model": "openai/fake-model",
                    "api_key": "dummy", "extra_headers": {}}
        return {"path": "/anthropic/v1/messages", "model": "anthropic/claude-fake",
                "api_key": "dummy",
                "extra_headers": {"x-api-key": "dummy",
                                  "anthropic-version": "2023-06-01"}}
    if target_id == "portkey":
        if protocol == "openai":
            return {
                "path": "/v1/chat/completions", "model": "fake-model", "api_key": "dummy",
                "extra_headers": {
                    "x-portkey-provider": "openai",
                    "x-portkey-api-key": "sk-dummy",
                    "x-portkey-custom-host": "http://upstream:18080/v1",
                },
            }
        return {
            "path": "/v1/messages", "model": "claude-fake", "api_key": "dummy",
            "extra_headers": {
                "x-portkey-provider": "anthropic",
                "x-portkey-api-key": "sk-ant-dummy",
                "x-portkey-custom-host": "http://upstream:18080/v1",
                "anthropic-version": "2023-06-01",
            },
        }
    # Raw reverse proxies: Envoy, nginx, Traefik.
    if protocol == "openai":
        return {"path": "/v1/chat/completions", "model": "fake-model",
                "api_key": "dummy", "extra_headers": {}}
    return {"path": "/v1/messages", "model": "claude-fake", "api_key": "dummy",
            "extra_headers": {}}


def mlflow_setup(base_url: str) -> dict[str, Any]:
    """Create secrets, model definitions and endpoints on a fresh MLflow server."""
    out: dict[str, Any] = {}

    def post(path: str, body: dict[str, Any]) -> dict[str, Any]:
        from hangup.docker_ctl import http_json

        return http_json("POST", f"{base_url}/api/3.0/mlflow/{path}", body)

    for protocol, provider, model_name, endpoint_name, api_base in [
        ("openai", "openai", "fake-model", "chat", "http://upstream:18080/v1"),
        ("anthropic", "anthropic", "claude-fake", "claude", "http://upstream:18080/v1"),
    ]:
        secret = post("gateway/secrets/create", {
            "secret_name": f"fake-{protocol}",
            "secret_value": {"api_key": "sk-dummy" if protocol == "openai" else "sk-ant-dummy"},
            "provider": provider,
            "auth_config": {"api_base": api_base},
        })["secret"]
        model_def = post("gateway/model-definitions/create", {
            "name": f"fake-{protocol}-def",
            "secret_id": secret["secret_id"],
            "provider": provider,
            "model_name": model_name,
        })["model_definition"]
        endpoint = post("gateway/endpoints/create", {
            "name": endpoint_name,
            "model_configs": [{
                "model_definition_id": model_def["model_definition_id"],
                "linkage_type": "PRIMARY",
            }],
            "usage_tracking": False,
        })["endpoint"]
        out[protocol] = {
            "secret_id": secret["secret_id"],
            "model_definition_id": model_def["model_definition_id"],
            "endpoint_id": endpoint["endpoint_id"],
            "endpoint_name": endpoint_name,
        }
    return out
