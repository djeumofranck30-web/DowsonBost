"""The keys of the outside services, saved and paused in the administration space."""

from __future__ import annotations

import smtplib

import pytest
import requests

import config
from config import get_secret
from job_providers import configured_providers, provider_secrets_from_getter
from services import saved_keys, service_keys, two_factor
from services.service_keys import Trial
from tests.test_ai_services import EMAIL, Reply, admin  # noqa: F401 - fixture

SERPAPI = "a1b2" * 16
VALUES = {
    "france_travail": {"FRANCE_TRAVAIL_CLIENT_ID": "PAR_dowsonbost_123", "FRANCE_TRAVAIL_CLIENT_SECRET": "f" * 64},
    "serpapi": {"SERPAPI_API_KEY": SERPAPI},
    "careerjet": {"CAREERJET_API_KEY": "c" * 32},
    "jooble": {"JOOBLE_API_KEY": "0a1b2c3d-0a1b-0a1b-0a1b-0a1b2c3d4e5f"},
    "adzuna": {"ADZUNA_APP_ID": "ab12cd34", "ADZUNA_APP_KEY": "d" * 32},
    "apify": {"APIFY_API_TOKEN": "apify_api_" + "e" * 36},
    "hunter": {"HUNTER_API_KEY": "h" * 40},
    "resend": {"RESEND_API_KEY": "re_" + "r" * 30},
    "brevo": {"BREVO_API_KEY": "xkeysib-" + "b" * 64},
    "smtp": {"SMTP_HOST": "smtp.gmail.com", "SMTP_USER": "site@example.com", "SMTP_PASSWORD": "abcd efgh ijkl mnop"},
    "google": {"GOOGLE_CLIENT_ID": "1-a.apps.googleusercontent.com", "GOOGLE_CLIENT_SECRET": "GOCSPX-" + "g" * 28},
}


@pytest.fixture()
def keys(admin, monkeypatch):  # noqa: F811
    for name in config.OUTSIDE_SECRETS:
        monkeypatch.delenv(name, raising=False)
    admin.real_try = service_keys.try_key
    monkeypatch.setattr(service_keys, "try_key", lambda service, values=None: Trial(True, True, "ok"))
    return admin


def put(site, service, values=None, **more):
    body = {"values": values or VALUES[service], "code": "1", "agreed": True, **more}
    return site.put(f"/api/admin/service-keys/{service}/key", json=body)


def post(site, service, action, **body):
    return site.post(f"/api/admin/service-keys/{service}/{action}", json={"code": "1", **body})


def shown(site, service):
    return next(one for one in site.get("/api/admin/service-keys").json()["services"] if one["id"] == service)


def test_every_secret_belongs_to_one_service_and_none_to_the_server():
    assert config.OUTSIDE_SECRETS == set(service_keys._OWNER)
    assert not config.OUTSIDE_SECRETS & {"JWT_SECRET", "SECRET_KEY", "DATABASE_URL", "DATABASE_PASSWORD", "ADMIN_EMAIL", "ADMIN_PASSWORD"}
    assert set(VALUES) == set(service_keys.SERVICES) == set(service_keys._TRIALS)


@pytest.mark.parametrize("service", VALUES)
def test_a_key_is_used_paused_used_again_and_removed(keys, service):
    def values():
        return {name: get_secret(name) for name in VALUES[service]}

    nothing = dict.fromkeys(VALUES[service], "")
    assert values() == nothing and shown(keys, service)["key"] == ""
    assert put(keys, service).status_code == 200
    assert values() == VALUES[service] and shown(keys, service)["used"]
    assert post(keys, service, "pause", paused=True).status_code == 200
    one = shown(keys, service)
    assert values() == nothing and (one["key"], one["used"], one["paused"]["by"]) == ("admin", False, EMAIL)
    assert put(keys, service).status_code == 200 and values() == nothing  # a new key does not end the pause
    assert post(keys, service, "pause", paused=False).status_code == 200
    assert values() == VALUES[service]
    assert post(keys, service, "key/remove").status_code == 200
    assert values() == nothing and shown(keys, service)["key"] == ""


def test_a_key_is_never_shown_again(keys):
    from database import connect

    answers = [put(keys, service).text for service in VALUES] + [keys.get("/api/admin/service-keys").text]
    with connect() as conn:
        stored = "".join(str(tuple(row)) for table in ("admin_settings", "admin_journal") for row in conn.execute(f"SELECT * FROM {table}"))
    assert "SerpApi, clé finissant par a1b2" in stored
    hidden = [f.secret for one in service_keys.SERVICES.values() for f in one.fields if f.hidden]
    for name in hidden:
        value = next(values[name] for values in VALUES.values() if name in values)
        assert not any(value in text for text in (stored, *answers)), name


def test_the_key_of_the_server_is_held_back_and_comes_back(keys, monkeypatch):
    monkeypatch.setenv("HUNTER_API_KEY", "s" * 40)
    assert shown(keys, "hunter")["key"] == "server"
    post(keys, "hunter", "pause", paused=True)
    assert get_secret("HUNTER_API_KEY") == ""
    put(keys, "hunter")
    post(keys, "hunter", "key/remove")
    assert get_secret("HUNTER_API_KEY") == "" and shown(keys, "hunter")["paused"]  # the pause holds
    post(keys, "hunter", "pause", paused=False)
    assert get_secret("HUNTER_API_KEY") == "s" * 40
    assert post(keys, "hunter", "key/remove").status_code == 404


def test_the_search_goes_on_without_the_paused_sources(keys):
    for service in ("serpapi", "jooble"):
        put(keys, service)
    found = lambda: configured_providers(secrets=provider_secrets_from_getter(get_secret))  # noqa: E731
    assert {"serpapi", "jooble", "indeed"} <= set(found())
    post(keys, "serpapi", "pause", paused=True)
    assert "jooble" in found() and not {"serpapi", "indeed"} & set(found())


def test_the_next_email_service_takes_over(keys, monkeypatch):
    import email_service

    monkeypatch.setattr(email_service, "_send_via_brevo", lambda **_k: (True, "brevo"))
    monkeypatch.setattr(email_service, "_send_via_smtp", lambda **_k: (True, "smtp"))
    put(keys, "brevo")
    assert shown(keys, "brevo")["last_mailer"]
    put(keys, "smtp")
    assert shown(keys, "smtp")["waiting"] and not shown(keys, "brevo")["last_mailer"]
    send = lambda: email_service._send("a@example.com", "Bonjour")[1]  # noqa: E731
    assert send() == "brevo"
    post(keys, "brevo", "pause", paused=True)
    assert send() == "smtp" and shown(keys, "smtp")["last_mailer"]
    post(keys, "smtp", "pause", paused=True)
    assert not email_service.email_configured()


def test_google_sign_in_follows(keys):
    put(keys, "google")
    assert keys.get("/meta/sign-in").json() == {"google": True}
    post(keys, "google", "pause", paused=True)
    assert keys.get("/meta/sign-in").json() == {"google": False}


def test_adzuna_asks_for_its_agreement(keys):
    assert put(keys, "adzuna", agreed=False).status_code == 409 and get_secret("ADZUNA_ENABLED", "0") == "0"
    put(keys, "adzuna")
    assert "adzuna" in configured_providers(secrets=provider_secrets_from_getter(get_secret))


@pytest.mark.parametrize(
    ("service", "values", "said"),
    [
        ("serpapi", {"SERPAPI_API_KEY": "court"}, "SerpApi complète"),
        ("france_travail", {"FRANCE_TRAVAIL_CLIENT_ID": "PAR_dowsonbost_123"}, "Clé secrète"),
        ("brevo", {"BREVO_API_KEY": "xsmtpsib-" + "b" * 64}, "clé SMTP"),
        ("smtp", {**VALUES["smtp"], "SMTP_HOST": "127.0.0.1"}, "Serveur"),
    ],
)
def test_a_wrong_value_is_explained(keys, service, values, said):
    found = put(keys, service, values)
    assert found.status_code == 400 and said in found.text


def test_a_change_needs_the_owner_and_a_right_code(keys, monkeypatch):
    monkeypatch.setattr(two_factor, "check_code", keys.real_check)
    assert put(keys, "hunter", code="000000").status_code == 400 and get_secret("HUNTER_API_KEY") == ""
    monkeypatch.setattr(two_factor, "is_enabled", lambda _account: False)
    assert put(keys, "hunter").status_code == 409
    assert post(keys, "hunter", "pause", paused=True).status_code == 409
    assert put(keys, "inconnu", {"A": "b"}).status_code == 409
    del keys.headers["Authorization"]
    assert keys.get("/api/admin/service-keys").status_code == 401


def test_a_refused_key_is_not_saved(keys, monkeypatch):
    monkeypatch.setattr(service_keys, "try_key", lambda service, values=None: Trial(False, False, "Refusée."))
    assert "Rien n’a été enregistré" in put(keys, "hunter").text and get_secret("HUNTER_API_KEY") == ""


def test_a_new_secret_of_the_server_asks_for_the_key_again(keys, monkeypatch):
    put(keys, "hunter")
    monkeypatch.setenv("JWT_SECRET", "t" * 48)
    assert service_keys._opened("hunter", service_keys.ROW.read()) == {} and get_secret("HUNTER_API_KEY") == ""


def test_the_key_of_the_server_is_enough_when_the_database_is_away(monkeypatch):
    asked = []

    def away():
        asked.append(1)
        raise RuntimeError("database away")

    monkeypatch.setattr(saved_keys, "init_persistence_tables", away)
    monkeypatch.setenv("BREVO_API_KEY", "server")
    assert [get_secret("BREVO_API_KEY"), get_secret("BREVO_API_KEY")] == ["server", "server"]
    assert len(asked) == 1  # not asked again for each value


# --- The trial of each service ---


def trial(monkeypatch, service, reply):
    def answer(*_a, **_k):
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(requests, "get", answer)
    monkeypatch.setattr(requests, "post", answer)
    monkeypatch.setattr("job_providers._fetch_public_ip", lambda: "8.8.8.8")
    return service_keys.try_key(service, VALUES[service])


@pytest.fixture(autouse=True)
def _replies(monkeypatch):
    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(str(self.status_code))

    monkeypatch.setattr(Reply, "raise_for_status", raise_for_status, raising=False)


@pytest.mark.parametrize("service", [name for name in VALUES if name != "smtp"])
def test_the_trial_says_what_is_wrong(sqlite_db, monkeypatch, service):
    good = Reply(400, {"error": "invalid_grant"}) if service == "google" else Reply(200, {})
    bad = Reply(401, {"error": "invalid_client"})
    secret = list(VALUES[service].values())[-1]
    assert trial(monkeypatch, service, good)[:2] == (True, True)
    assert trial(monkeypatch, service, bad)[:2] == (False, False)
    assert trial(monkeypatch, service, Reply(429, {}))[:2] == (False, True)
    for broken in (Reply(500, {}), requests.ConnectionError(f"https://x/?api_key={secret}")):
        found = trial(monkeypatch, service, broken)
        assert not found.usable and "ne répond pas" in found.text and secret not in found.text


def test_the_trial_says_what_is_left(sqlite_db, monkeypatch):
    assert "Il reste 84 recherches" in trial(monkeypatch, "serpapi", Reply(200, {"total_searches_left": 84})).text
    assert trial(monkeypatch, "serpapi", Reply(200, {"total_searches_left": 0}))[:2] == (False, True)
    account = {"data": {"requests": {"searches": {"used": 10, "available": 50}}}}
    assert "Il reste 40 crédits" in trial(monkeypatch, "hunter", Reply(200, account)).text


def test_a_resend_key_that_only_sends_is_right(sqlite_db, monkeypatch):
    assert trial(monkeypatch, "resend", Reply(401, {"name": "restricted_api_key"})).works


def test_the_trial_of_a_mailbox(sqlite_db, monkeypatch):
    class Server:
        refuse = False

        def __init__(self, host, port, timeout):
            assert (host, port) == ("smtp.gmail.com", 587)

        def __enter__(self):
            return self

        def __exit__(self, *_a): ...

        def starttls(self): ...

        def login(self, *_a):
            if self.refuse:
                raise smtplib.SMTPAuthenticationError(535, b"no")

    monkeypatch.delenv("SMTP_PORT", raising=False)
    monkeypatch.setattr(smtplib, "SMTP", Server)
    assert service_keys.try_key("smtp", VALUES["smtp"]).works
    monkeypatch.setattr(Server, "refuse", True)
    found = service_keys.try_key("smtp", VALUES["smtp"])
    assert not found.usable and "mot de passe d’application" in found.text
