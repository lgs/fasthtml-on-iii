"""Keep the cloud secret declaration linked to the UI without storing values."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_ui_session_secret_has_a_value_free_cloud_declaration():
    manifest = yaml.safe_load((ROOT / "worker-compose.yaml").read_text())
    assert ".env.taskflow" in manifest["containers"]["ui"]["env_file"]

    example = (ROOT / ".env.taskflow.example").read_text()
    assignments = [line.strip() for line in example.splitlines()
                   if line.strip() and not line.lstrip().startswith("#")]
    assert "TASKFLOW_SESSION_SECRET=" in assignments
    assert not any(line.startswith("TYPESAFE_API_KEY=") for line in assignments)
    assert all(line.endswith("=") and line.count("=") == 1 for line in assignments)


def test_cloud_can_override_both_http_probes_without_overriding_engine_address():
    manifest = yaml.safe_load((ROOT / "worker-compose.yaml").read_text())
    for name, local_host in [("ui", "100.96.0.1"), ("stream-edge", "127.0.0.1")]:
        env = manifest["containers"][name]["environment"]
        assert env["HTTP_EDGE_URL"] == "${HTTP_EDGE_URL:-http://" + local_host + ":3111}"
        assert "III_URL" not in env

    ui = yaml.safe_load((ROOT / "workers/ui/iii.worker.yaml").read_text())
    assert "HTTP_EDGE_URL" not in ui["env"]


def test_auth_bootstrap_does_not_require_a_copied_database_url():
    manifest = yaml.safe_load((ROOT / "worker-compose.yaml").read_text())
    auth = manifest["containers"]["auth"]
    assert "database" in auth["start_after"]
    assert "TASKFLOW_POSTGRES_URL" not in auth["environment"]
    assert "DATABASE_PRIMARY_DIRECT_URL" not in auth["environment"]


def test_open_registration_needs_no_invite_settings_and_cloud_declares_oauth():
    manifest = yaml.safe_load((ROOT / "worker-compose.yaml").read_text())
    auth = manifest["containers"]["auth"]["environment"]
    assert "TASKFLOW_SIGNUP_ENABLED" not in auth
    assert "TASKFLOW_INVITE_SECRET" not in auth
    example = (ROOT / ".env.taskflow.example").read_text().splitlines()
    assert {"TASKFLOW_PUBLIC_BASE_URL=", "GITHUB_CLIENT_ID=", "GITHUB_CLIENT_SECRET="} <= set(example)


def test_typesafe_key_is_bound_only_to_its_provider():
    containers = yaml.safe_load((ROOT / "worker-compose.yaml").read_text())["containers"]
    readers = {name for name, config in containers.items()
               if "TYPESAFE_API_KEY" in (config.get("environment") or {})}
    assert readers == {"judge-typesafe"}
    assert containers["judge-typesafe"]["environment"]["TYPESAFE_API_KEY"] == "${TYPESAFE_API_KEY}"
    assert not containers["judge-typesafe"].get("env_file")


def test_cloud_healthcheck_uses_public_liveness_endpoint():
    manifest = yaml.safe_load((ROOT / "worker-compose.yaml").read_text())
    assert manifest["cloud"]["healthcheck"]["path"] == "/healthz"
