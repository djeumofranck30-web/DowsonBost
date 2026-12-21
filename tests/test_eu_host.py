"""Self-hosted Docker deployment: no Streamlit Cloud, Fly.io or Supabase."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_fly_config_left():
    assert not (ROOT / "fly.toml").exists()


def test_compose_runs_full_stack_with_own_postgres():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for service in ("db:", "web:", "api:", "worker:", "scheduler:", "backup:", "caddy:"):
        assert service in compose
    assert "image: postgres:17" in compose
    assert "@db:5432/" in compose
    assert "DATABASE_POOL_MODE: session" in compose
    assert 'ANALYSIS_WORKER_EMBEDDED: "0"' in compose
    assert "supabase.co" not in compose.lower()
    # The database port is never published on the host.
    db_block = compose.split("  db:", 1)[1].split("\n  web:", 1)[0]
    assert "ports:" not in db_block


def test_container_starts_streamlit_on_all_interfaces():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    start = (ROOT / "scripts/start_web.sh").read_text(encoding="utf-8")
    assert "DATABASE_POOL_MODE=session" in dockerfile
    assert "scripts/start_web.sh" in dockerfile
    assert "--server.address=0.0.0.0" in start


def test_caddy_serves_app_and_api_domains():
    caddy = (ROOT / "deploy/Caddyfile").read_text(encoding="utf-8")
    assert "{$APP_DOMAIN}" in caddy and "reverse_proxy web:8501" in caddy
    assert "handle_path /api/*" in caddy and "reverse_proxy frontend:80" in caddy
    assert "{$API_DOMAIN}" in caddy and "reverse_proxy api:8000" in caddy
