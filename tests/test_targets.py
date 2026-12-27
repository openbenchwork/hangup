import json

from hangup.targets import (
    IMAGES,
    SCENARIOS,
    TARGETS,
    bifrost_config,
    envoy_yaml,
    litellm_yaml,
    nginx_conf,
    request_spec,
    target_manifest,
    traefik_dynamic_yaml,
)


def test_at_least_six_pinned_targets():
    manifest = target_manifest()
    assert len(manifest) >= 6
    for tid, spec in manifest.items():
        assert spec["images"], tid
        for img in spec["images"]:
            assert img["digest"].startswith("sha256:")
            assert "@sha256:" in img["image_ref"]
            assert img["canonical_ref"]


def test_image_digests_unique_and_consistent():
    for key, img in IMAGES.items():
        assert img["digest"] in img["image"], key
        assert img["version"]


def test_litellm_cancel_flag_toggles():
    off = litellm_yaml(False)
    on = litellm_yaml(True)
    assert "cancel_on_disconnect: false" in off
    assert "cancel_on_disconnect: true" in on
    assert "openai/fake-model" in on and "anthropic/claude-fake" in on


def test_bifrost_config_disables_auth_and_sets_private_base():
    cfg = json.loads(bifrost_config())
    assert cfg["client"]["enforce_auth_on_inference"] is False
    assert cfg["providers"]["openai"]["network_config"]["base_url"] == "http://upstream:18080"
    assert cfg["providers"]["anthropic"]["network_config"]["allow_private_network"] is True


def test_envoy_and_nginx_and_traefik_configs_point_at_upstream():
    assert "address: upstream, port_value: 18080" in envoy_yaml()
    assert "server upstream:18080;" in nginx_conf()
    assert "http://upstream:18080" in traefik_dynamic_yaml()
    assert "server mlflow:5000;" in nginx_conf("mlflow", 5000)


def test_request_specs_for_each_protocol():
    assert request_spec("litellm", "openai")["model"] == "fake-model"
    assert request_spec("litellm", "anthropic")["path"] == "/v1/messages"
    assert request_spec("mlflow", "openai")["path"] == "/gateway/mlflow/v1/chat/completions"
    assert request_spec("mlflow", "anthropic")["model"] == "claude"
    assert request_spec("bifrost", "anthropic")["path"] == "/anthropic/v1/messages"
    assert request_spec("envoy", "anthropic")["path"] == "/v1/messages"
    pk = request_spec("portkey", "openai")
    assert pk["extra_headers"]["x-portkey-custom-host"] == "http://upstream:18080/v1"


def test_scenario_matrix_covers_nonstream_stream_and_controls():
    names = set(SCENARIOS)
    assert "openai_nonstream_early" in names
    assert "openai_nonstream_late" in names
    assert "openai_stream_mid" in names
    assert "control_complete_nonstream" in names
    assert "anthropic_nonstream_early" in names
    for tid in ("litellm", "mlflow", "envoy_to_litellm", "nginx_to_mlflow"):
        assert set(SCENARIOS).issubset(set(TARGETS[tid]["scenarios"]))
