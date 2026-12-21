import bcrypt
import pytest

import auth
import config


@pytest.fixture(autouse=True)
def _clear_jwt_env(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(config, "_ephemeral_jwt_secret", "")


def test_jwt_secret_missing_uses_random_per_process_key():
    first = config.get_jwt_secret()
    assert len(first) >= config.JWT_SECRET_MIN_LENGTH
    assert first != "change-me-in-production"
    assert config.get_jwt_secret() == first


@pytest.mark.parametrize("weak", ["change-me-in-production", "changez-moi-en-production", "short-secret"])
def test_jwt_secret_rejects_weak_values(monkeypatch, weak):
    monkeypatch.setenv("JWT_SECRET", weak)
    with pytest.raises(config.InsecureJwtSecretError):
        config.get_jwt_secret()


def test_jwt_secret_accepts_strong_value(monkeypatch):
    strong = "x" * 48
    monkeypatch.setenv("JWT_SECRET", strong)
    assert config.get_jwt_secret() == strong


def test_admin_password_bcrypt_hash():
    hashed = bcrypt.hashpw(b"un-mot-de-passe-solide", bcrypt.gensalt(rounds=4)).decode()
    assert auth._passwords_match("un-mot-de-passe-solide", hashed)
    assert not auth._passwords_match("mauvais", hashed)


def test_admin_password_plaintext_still_works():
    assert auth._passwords_match("ancien-mdp", "ancien-mdp")
    assert not auth._passwords_match("ancien-mdp", "autre")
    assert not auth._passwords_match("ancien", "ancien-mdp")


def test_authenticate_admin_with_hash(monkeypatch):
    hashed = bcrypt.hashpw(b"admin-secret-123", bcrypt.gensalt(rounds=4)).decode()
    monkeypatch.setattr(config, "get_admin_accounts", lambda: [("admin@example.com", hashed)])
    monkeypatch.setattr(auth, "get_user_by_email", lambda _email: None)
    ok, _msg, profile = auth.authenticate_admin("admin@example.com", "admin-secret-123")
    assert ok and profile["is_admin"]
    ok, _msg, _profile = auth.authenticate_admin("admin@example.com", "wrong")
    assert not ok
