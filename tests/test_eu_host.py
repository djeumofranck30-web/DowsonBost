"""Self-hosted Docker deployment: no Streamlit, Fly.io or Supabase."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_fly_config_left():
    assert not (ROOT / "fly.toml").exists()


def test_compose_runs_full_stack_with_own_postgres():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for service in ("db:", "api:", "worker:", "frontend:", "scheduler:", "backup:", "caddy:"):
        assert service in compose
    assert "\n  web:" not in compose
    assert "8501" not in compose
    assert "image: postgres:17" in compose
    assert "@db:5432/" in compose
    assert "DATABASE_POOL_MODE: session" in compose
    assert "supabase.co" not in compose.lower()
    # The database port is never published on the host.
    db_block = compose.split("  db:", 1)[1].split("\n  api:", 1)[0]
    assert "ports:" not in db_block


def test_backend_image_runs_the_api():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "DATABASE_POOL_MODE=session" in dockerfile
    assert 'CMD ["python", "scripts/run_api.py"]' in dockerfile
    assert "STREAMLIT" not in dockerfile and "8501" not in dockerfile


def test_caddy_serves_react_at_root_and_api():
    caddy = (ROOT / "deploy/Caddyfile").read_text(encoding="utf-8")
    assert "{$APP_DOMAIN}" in caddy
    assert "handle_path /api/*" in caddy and "reverse_proxy frontend:80" in caddy
    assert "handle /dashboard*" in caddy and "handle /api/admin/*" in caddy
    assert "{$API_DOMAIN}" in caddy and "reverse_proxy api:8000" in caddy
    assert "web:8501" not in caddy
    vite = (ROOT / "frontend/vite.config.ts").read_text(encoding="utf-8")
    assert 'base: "/"' in vite
