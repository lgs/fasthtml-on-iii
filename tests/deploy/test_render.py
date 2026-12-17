"""Guard the disposable preview and persistent production storage boundary."""
from pathlib import Path
import ast
import yaml

ROOT = Path(__file__).resolve().parents[2]

def test_render_blueprint_is_explicitly_ephemeral():
    service = yaml.safe_load((ROOT / "render.yaml").read_text())["services"][0]
    env = {item["key"]: item for item in service["envVars"]}
    assert service["plan"] == "free"
    assert service["dockerfilePath"] == "./Dockerfile.railway"
    assert service["healthCheckPath"] == "/readyz"
    assert env["PORT"]["value"] == "3111"
    assert env["TASKFLOW_ALLOW_EPHEMERAL_STORAGE"]["value"] == "1"
    assert env["TASKFLOW_SESSION_SECRET"]["generateValue"] is True
    assert env["TASKFLOW_INVITE_SECRET"]["generateValue"] is True
    assert env["TASKFLOW_ADMIN_PASSWORD"]["sync"] is False
    assert env["TASKFLOW_PUBLIC_BASE_URL"]["value"] == "https://taskflow-preview.onrender.com"
    assert env["GITHUB_CLIENT_ID"]["sync"] is False
    assert env["GITHUB_CLIENT_SECRET"]["sync"] is False
    assert "disk" not in service

def test_storage_override_is_explicit_opt_in():
    tree = ast.parse((ROOT / "deploy/railway/start.py").read_text())
    main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
    guard = next(node for node in main.body if isinstance(node, ast.If) and "ismount" in ast.unparse(node.test))
    source = ast.unparse(guard)
    assert "TASKFLOW_ALLOW_EPHEMERAL_STORAGE" in source
    assert "!= '1'" in source
    assert "raise RuntimeError" in source
