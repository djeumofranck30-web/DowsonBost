"""Self-hosted Docker deployment: no Streamlit, Fly.io or Supabase."""

import subprocess
from pathlib import Path

import yaml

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
    assert "DATABASE_POOL_MODE: pool" in compose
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
    assert "{$API_DOMAIN}" in caddy and caddy.count("import api\n") == 8
    assert "reverse_proxy {$API_SERVERS:api:8000}" in caddy
    assert "web:8501" not in caddy
    vite = (ROOT / "frontend/vite.config.ts").read_text(encoding="utf-8")
    assert 'base: "/"' in vite


def test_neon_compose_has_no_local_database_and_lets_neon_sleep():
    compose = (ROOT / "docker-compose.neon.yml").read_text(encoding="utf-8")
    for service in ("api:", "worker:", "frontend:", "scheduler:", "backup:", "caddy:"):
        assert service in compose
    assert "\n  db:" not in compose and "pgdata" not in compose
    assert "DATABASE_URL: ${DATABASE_URL:?" in compose
    assert "DATABASE_POOL_MODE: pool" in compose
    assert "ANALYSIS_WORKER_WAKE_URL: http://worker:8001/wake" in compose
    assert 'ANALYSIS_WORKER_WAKE_PORT: "8001"' in compose
    assert "BACKUP_DATABASE_URL" in compose
    env_example = (ROOT / "deploy/.env.neon.example").read_text(encoding="utf-8")
    assert "neon.tech/neondb?sslmode=require" in env_example
    assert "POSTGRES_PASSWORD" not in env_example
    script = (ROOT / "deploy/migrate_to_neon.sh").read_text(encoding="utf-8")
    assert "déjà $EXISTING tables" in script


def test_video_relay_is_optional_and_never_open_to_everyone():
    for name in ("docker-compose.yml", "docker-compose.neon.yml"):
        block = (ROOT / name).read_text(encoding="utf-8").split("\n  turn:", 1)[1].split("\n  caddy:", 1)[0]
        assert 'profiles: ["video"]' in block
    script = (ROOT / "deploy" / "turn.sh").read_text(encoding="utf-8")
    assert "--use-auth-secret" in script
    assert "127.0.0.0-127.255.255.255" in script


def test_backups_are_read_again_and_can_leave_the_server():
    for name in ("docker-compose.yml", "docker-compose.neon.yml"):
        services = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))["services"]
        assert services["offsite"]["profiles"] == ["offsite"]
        assert "./deploy/offsite.sh:/offsite.sh:ro" in services["offsite"]["volumes"]
        assert "BACKUP_PASSPHRASE" in services["offsite"]["environment"]
    script = (ROOT / "deploy/backup.sh").read_text(encoding="utf-8")
    # Old copies are deleted only once the new one has been restored.
    backup = script.split("\nbackup() {", 1)[1].split("\n}\n", 1)[0]
    assert backup.index('check "$FILE"') < backup.index("-delete")
    for script_name in ("backup.sh", "offsite.sh"):
        subprocess.run(["sh", "-n", str(ROOT / "deploy" / script_name)], check=True)


def test_another_machine_shares_the_database_and_never_opens_it_to_the_internet():
    second = yaml.safe_load((ROOT / "docker-compose.machine2.yml").read_text(encoding="utf-8"))["services"]
    # One machine only sends the e-mails and keeps the data.
    assert set(second) == {"api", "worker", "frontend"}
    environment = second["api"]["environment"]
    assert environment["API_LIMITS_SHARED"] == "1" and "JWT_SECRET" in environment
    first = yaml.safe_load((ROOT / "docker-compose.network.yml").read_text(encoding="utf-8"))["services"]
    assert first["api"]["environment"] == {"API_LIMITS_SHARED": "1"}
    for ports in (second["api"]["ports"], first["db"]["ports"]):
        assert all(port.startswith("${PRIVATE_IP:?") for port in ports)
