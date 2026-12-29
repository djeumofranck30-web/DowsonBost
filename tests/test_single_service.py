"""Free single-service hosting (Render): one process serves the interface and the API."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.single_host import PAGE_POLICY, PROTECTION, SingleHostApp

ROOT = Path(__file__).resolve().parents[1]


def _client(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>interface</html>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    api = FastAPI()

    @api.get("/health")
    def health():
        return {"status": "ok"}

    @api.get("/api/admin/stats")
    def admin_stats():
        return {"admin": True}

    @api.get("/dashboard")
    def dashboard():
        return {"dashboard": True}

    return TestClient(SingleHostApp(api, tmp_path))


def test_api_is_served_under_api_without_the_prefix(tmp_path):
    client = _client(tmp_path)
    assert client.get("/api/health").json() == {"status": "ok"}


def test_admin_routes_keep_their_prefix(tmp_path):
    client = _client(tmp_path)
    assert client.get("/api/admin/stats").json() == {"admin": True}
    assert client.get("/dashboard").json() == {"dashboard": True}


def test_interface_routes_fall_back_to_index(tmp_path):
    client = _client(tmp_path)
    page = client.get("/profil")
    assert page.status_code == 200
    assert "interface" in page.text
    assert page.headers["cache-control"] == "no-cache"


def test_assets_are_cached_for_a_long_time(tmp_path):
    client = _client(tmp_path)
    asset = client.get("/assets/app.js")
    assert asset.text == "console.log(1)"
    assert "immutable" in asset.headers["cache-control"]


def test_files_outside_the_build_are_not_served(tmp_path):
    secret = tmp_path.parent / "secret.txt"
    secret.write_text("secret", encoding="utf-8")
    client = _client(tmp_path)
    assert "secret" not in client.get("/../secret.txt").text
    assert "secret" not in client.get("/%2e%2e/secret.txt").text


def test_old_app_links_redirect(tmp_path):
    client = _client(tmp_path)
    response = client.get("/app/profil", follow_redirects=False)
    assert response.status_code == 301
    assert response.headers["location"] == "/profil"


def test_api_wakes_a_worker_in_the_same_process(monkeypatch):
    from services import analysis_worker

    monkeypatch.delenv("ANALYSIS_WORKER_WAKE_URL", raising=False)
    analysis_worker._wake_event.clear()
    analysis_worker.wake_analysis_worker()
    assert analysis_worker._wake_event.is_set()


def test_render_blueprint_uses_the_free_single_service():
    blueprint = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "plan: free" in blueprint
    assert "dockerfilePath: ./Dockerfile.render" in blueprint
    assert "healthCheckPath: /api/health" in blueprint
    dockerfile = (ROOT / "Dockerfile.render").read_text(encoding="utf-8")
    assert "scripts/run_single_service.py" in dockerfile
    assert "npm run build" in dockerfile


def test_frontend_sources_reach_the_render_build():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "frontend" not in ignored
    assert "frontend/node_modules" in ignored


def test_migration_workflow_never_publishes_the_export():
    workflow = (ROOT / ".github" / "workflows" / "migrate-to-neon.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch" in workflow
    assert "deploy/migrate_to_neon.sh" in workflow
    assert "upload-artifact" not in workflow
    assert "secrets.OLD_DATABASE_URL" in workflow and "secrets.NEON_DATABASE_URL" in workflow


@pytest.mark.parametrize("path", ["/", "/analyse", "/api/health", "/dashboard"])
def test_every_answer_carries_the_protections_of_caddy(tmp_path, path):
    headers = _client(tmp_path).get(path).headers
    caddy = (Path(__file__).resolve().parents[1] / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    for name, value in PROTECTION.items():
        assert headers[name] == value
        assert f'{name} "{value}"' in caddy
    assert headers["content-security-policy"] == PAGE_POLICY
    assert f'?Content-Security-Policy "{PAGE_POLICY}"' in caddy


def test_the_interface_has_no_script_that_its_protection_refuses():
    shell = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "<script>" not in shell
    assert "unsafe" not in PAGE_POLICY.split("script-src")[1].split(";")[0]


def test_the_dashboard_only_runs_its_own_scripts(tmp_path):
    from api.main import app

    policy = TestClient(SingleHostApp(app, tmp_path)).get("/dashboard").headers["content-security-policy"]
    scripts = policy.split("script-src ")[1].split(";")[0]
    assert scripts.count("sha256-") == 2 and "unsafe" not in scripts
    page = (ROOT / "admin" / "static" / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"\son(click|change|input|submit|error|load)=", page)
