"""The AI service and its keys, chosen in the administration space."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from config import collect_raw_provider_api_keys
from services import ai_services, llm, saved_keys, two_factor
from services.ai_turns import QuotaReached
from services.llm_usage import bind_usage_user_id

EMAIL = "boss@example.com"
GROQ = "gsk_" + "g" * 50
CLAUDE = "sk-ant-api03-" + "c" * 40
MISTRAL = "m" * 32
GEMINI = "AIza" + "a" * 35


@pytest.fixture()
def admin(sqlite_db, monkeypatch):
    from api.main import app
    from api.security import create_admin_token

    monkeypatch.setenv("JWT_SECRET", "s" * 48)
    monkeypatch.setenv("ADMIN_EMAIL", EMAIL)
    monkeypatch.setenv("ADMIN_PASSWORD", "Montagne-42-bleue")
    monkeypatch.delenv("GEMINI_ALLOWED")
    for name in ("GROQ", "ANTHROPIC", "MISTRAL", "GEMINI", "OPENAI"):
        monkeypatch.delenv(f"{name}_API_KEY", raising=False)
    monkeypatch.setattr(ai_services, "try_key", lambda service, key="": ai_services.OK)
    two_factor.begin(two_factor.admin_account(EMAIL), EMAIL)
    site = TestClient(app)
    site.headers["Authorization"] = f"Bearer {create_admin_token(EMAIL, two_factor=True)}"
    # Each code works once: the tests about codes use the real check.
    site.real_check = two_factor.check_code
    monkeypatch.setattr(two_factor, "is_enabled", lambda _account: True)
    monkeypatch.setattr(two_factor, "check_code", lambda _account, _code: None)
    return site


def put_key(admin, service, key, **more):
    return admin.put(f"/api/admin/ai-services/{service}/key", json={"key": key, "code": "123456", **more})


def test_a_key_is_used_at_once_and_never_shown_again(admin):
    found = put_key(admin, "groq", f" {GROQ}\n")
    assert found.status_code == 200, found.text
    groq = next(one for one in found.json()["services"] if one["id"] == "groq")
    assert (groq["key"], groq["ends_with"], groq["by"], groq["used"]) == ("admin", "gggg", EMAIL, True)
    assert collect_raw_provider_api_keys("groq") == [GROQ]
    assert llm.collect_parallel_llm_slots() == [("groq", GROQ)]

    from database import connect

    with connect() as conn:
        stored = "".join(str(tuple(row)) for table in ("admin_settings", "admin_journal") for row in conn.execute(f"SELECT * FROM {table}"))
    assert "clé finissant par gggg" in stored
    for text in (stored, found.text, admin.get("/api/admin/ai-services").text):
        assert GROQ[:20] not in text


def test_the_key_comes_before_the_one_of_the_server_and_leaves_it_back(admin, monkeypatch):
    server = "gsk_" + "s" * 50
    monkeypatch.setenv("GROQ_API_KEY", server)
    put_key(admin, "groq", GROQ)
    assert collect_raw_provider_api_keys("groq") == [GROQ]
    assert admin.post("/api/admin/ai-services/groq/key/remove", json={"code": "1"}).status_code == 200
    assert collect_raw_provider_api_keys("groq") == [server]


def test_only_the_chosen_service_receives_the_texts(admin):
    put_key(admin, "groq", GROQ)
    put_key(admin, "claude", CLAUDE)
    assert {name for name, _key in llm.collect_parallel_llm_slots()} == {"groq", "claude"}
    assert admin.put("/api/admin/ai-services", json={"service": "claude", "code": "1"}).status_code == 200
    assert llm.collect_parallel_llm_slots() == [("claude", CLAUDE)]
    facts = admin.get("/meta/privacy").json()
    assert (facts["ai_services"], facts["ai_services_in_europe"]) == (["Claude (Anthropic)"], [])
    # Its key cannot go while it is the one in use.
    assert admin.post("/api/admin/ai-services/claude/key/remove", json={"code": "1"}).status_code == 409
    assert admin.put("/api/admin/ai-services", json={"service": "mistral", "code": "1"}).status_code == 409


def test_gemini_needs_the_promise_of_a_site_for_adults(admin):
    put_key(admin, "gemini", GEMINI)
    assert llm.collect_parallel_llm_slots() == []
    assert admin.put("/api/admin/ai-services", json={"service": "gemini", "code": "1"}).status_code == 409
    assert admin.put("/api/admin/ai-services", json={"service": "gemini", "adults_only": True, "code": "1"}).status_code == 200
    assert llm.collect_parallel_llm_slots() == [("gemini", GEMINI)]
    admin.put("/api/admin/ai-services", json={"service": "", "adults_only": True, "code": "1"})
    assert llm.collect_parallel_llm_slots() == []


def test_a_service_imposed_on_an_account_is_the_only_one_asked(admin, monkeypatch):
    put_key(admin, "groq", GROQ)
    admin.put("/api/admin/ai-services", json={"service": "groq", "code": "1"})
    monkeypatch.setattr(ai_services, "imposed_service", lambda user_id: "mistral" if user_id == 7 else "")
    bind_usage_user_id(7)
    assert llm.collect_parallel_llm_slots() == [] and not llm.can_read_images()
    with pytest.raises(RuntimeError, match="Aucune clé"):
        llm.call_llm("s", "u")
    put_key(admin, "mistral", MISTRAL)
    assert llm.collect_parallel_llm_slots() == [("mistral", MISTRAL)]
    bind_usage_user_id(8)
    assert llm.collect_parallel_llm_slots() == [("groq", GROQ)]


def test_a_change_asks_for_two_factor_authentication_and_a_right_code(admin, monkeypatch):
    monkeypatch.setattr(two_factor, "check_code", admin.real_check)
    assert put_key(admin, "groq", GROQ, code="000000").status_code == 400
    assert admin.put("/api/admin/ai-services", json={"service": "", "code": ""}).status_code == 400
    monkeypatch.setattr(two_factor, "is_enabled", lambda _account: False)
    assert put_key(admin, "groq", GROQ).status_code == 409
    assert collect_raw_provider_api_keys("groq") == []


def pause(admin, service, paused=True):
    return admin.post(f"/api/admin/ai-services/{service}/pause", json={"paused": paused, "code": "1"})


def test_a_paused_service_keeps_its_key_and_is_never_asked(admin, monkeypatch):
    put_key(admin, "groq", GROQ)
    monkeypatch.setenv("MISTRAL_API_KEY", MISTRAL)  # a key of the server is held back too
    for service in ("groq", "mistral"):
        assert pause(admin, service).status_code == 200
        assert collect_raw_provider_api_keys(service) == []
    assert llm.collect_parallel_llm_slots() == []
    groq = ai_services.for_admin()["services"][0]
    assert (groq["key"], groq["ends_with"], groq["used"], groq["paused"]["by"]) == ("admin", "gggg", False, EMAIL)
    assert "en pause" in admin.put("/api/admin/ai-services", json={"service": "groq", "code": "1"}).text
    # A new key does not end the pause.
    put_key(admin, "groq", "gsk_" + "h" * 50)
    assert collect_raw_provider_api_keys("groq") == []
    assert pause(admin, "groq", False).status_code == 200
    assert collect_raw_provider_api_keys("groq") == ["gsk_" + "h" * 50]


def test_the_chosen_service_cannot_be_paused(admin):
    put_key(admin, "groq", GROQ)
    admin.put("/api/admin/ai-services", json={"service": "groq", "code": "1"})
    assert pause(admin, "groq").status_code == 409 and collect_raw_provider_api_keys("groq") == [GROQ]
    assert pause(admin, "openai").status_code == 409  # no key


def test_only_the_owner_reaches_the_keys():
    from services.admin_team import OWNER, ROLES, TABS, allowed

    assert allowed(OWNER, "PUT", "/ai-services/groq/key") and "ai" in TABS[OWNER]
    for role in ROLES:
        assert not {"ai", "keys"} & set(TABS[role])
        for method, path in (("GET", "/ai-services"), ("PUT", "/ai-services/groq/key"), ("GET", "/service-keys"), ("POST", "/service-keys/hunter/pause")):
            assert not allowed(role, method, path)


@pytest.mark.parametrize(
    ("service", "key", "said"),
    [
        ("groq", CLAUDE, "ressemble à une clé Claude"), ("claude", "sk-ant-admin01-" + "x" * 40, "pas une clé Claude"),
        ("groq", "gsk_court", "pas une clé Groq"), ("mistral", GROQ, "ressemble à une clé Groq"),
    ],
)
def test_a_wrong_key_is_explained(admin, service, key, said):
    found = put_key(admin, service, key)
    assert found.status_code == 400 and said in found.text and key not in found.text


def test_a_key_that_the_service_refuses_is_not_saved(admin, monkeypatch):
    monkeypatch.setattr(ai_services, "try_key", lambda service, key="": ai_services.REFUSED)
    assert put_key(admin, "groq", GROQ).status_code == 400
    assert collect_raw_provider_api_keys("groq") == []
    monkeypatch.setattr(ai_services, "try_key", lambda service, key="": ai_services.NO_CREDIT)
    assert "plus de crédit" in put_key(admin, "groq", GROQ).json()["result"]
    assert collect_raw_provider_api_keys("groq") == [GROQ]


def test_a_new_secret_of_the_server_asks_for_the_key_again(admin, monkeypatch):
    put_key(admin, "groq", GROQ)
    monkeypatch.setenv("JWT_SECRET", "t" * 48)
    assert collect_raw_provider_api_keys("groq") == []
    assert ai_services.for_admin()["services"][0]["key"] == "lost"


# --- The services themselves ---


@pytest.fixture()
def claude(monkeypatch, sqlite_db):
    """The real library of Anthropic, facing a local server."""
    replies: list[tuple[int, dict, dict]] = []
    asked: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            size = int(self.headers.get("content-length") or 0)
            asked.append({"path": self.path, "key": self.headers["authorization"].removeprefix("Bearer "), "body": json.loads(self.rfile.read(size) or "{}")})
            status, body, headers = replies.pop(0)
            self.send_response(status)
            for name, value in {"content-type": "application/json", **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        do_GET = do_POST = _answer

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield SimpleNamespace(replies=replies, asked=asked)
    server.shutdown()


def message(text='{"a": 1}', stop="end_turn"):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": llm.CLAUDE_MODEL, "stop_reason": stop, "stop_sequence": None,
        "content": [{"type": "text", "text": text}] if text else [], "usage": {"input_tokens": 1000, "output_tokens": 200},
    }


def test_claude_answers_without_thinking_and_is_counted(claude):
    claude.replies.append((200, message(), {}))
    assert llm.call_llm_direct("claude", "Système", "Question", api_key=CLAUDE) == '{"a": 1}'
    body = claude.asked[0]["body"]
    assert (body["model"], body["thinking"], claude.asked[0]["key"]) == ("claude-haiku-5-5", {"type": "disabled"}, CLAUDE)
    assert body["system"].startswith("Système") and not {"temperature", "top_p", "top_k"} & body.keys()
    from services import ai_costs

    model = ai_costs.costs()["models"][0]
    assert model["model"] == "claude-haiku-5-5"
    assert model["euros"] == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1e6 / ai_costs.DEFAULT_DOLLARS, abs=1e-4)


def test_claude_reads_an_image(claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", CLAUDE)
    claude.replies.append((200, message("Camille Durand"), {}))
    assert llm.can_read_images() and llm.read_image("Lis", "aW1n") == "Camille Durand"
    assert claude.asked[0]["body"]["messages"][0]["content"][0]["source"]["data"] == "aW1n"


def test_claude_limits_and_refusals(claude):
    def error(text):
        return {"type": "error", "error": {"type": "x", "message": text}}

    claude.replies += [
        (429, error("slow down"), {"retry-after": "7"}), (400, error("Your credit balance is too low"), {}),
        (529, error("Overloaded"), {}), (200, message("", "refusal"), {}),
    ]
    for wait, spent in ((7, False), (None, True), (None, False)):
        with pytest.raises(QuotaReached) as raised:
            llm.call_llm_direct("claude", "s", "u", api_key=CLAUDE)
        assert (raised.value.retry_after, raised.value.spent) == (wait, spent)
    with pytest.raises(RuntimeError, match="vide"):
        llm.call_llm_direct("claude", "s", "u", api_key=CLAUDE)


def test_the_trial_of_a_claude_key(claude):
    claude.replies.append((401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid"}}, {}))
    assert ai_services.try_key("claude", CLAUDE) == ai_services.REFUSED
    claude.replies += [(200, {"data": [], "has_more": False, "first_id": None, "last_id": None}, {}), (200, message(), {})]
    assert ai_services.try_key("claude", CLAUDE) == ai_services.OK


class Reply:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self.ok, self.headers = status, status < 400, headers or {}
        self._body, self.text = body, json.dumps(body)

    def json(self):
        return self._body


def test_mistral_answers_on_its_european_address(sqlite_db, monkeypatch):
    asked = []

    def post(url, **sent):
        asked.append((url, sent))
        return Reply(body={"choices": [{"message": {"content": '{"a": 1}'}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

    monkeypatch.setattr(llm.requests, "post", post)
    assert llm.call_llm_direct("mistral", "Système", "Question", api_key=MISTRAL) == '{"a": 1}'
    url, sent = asked[0]
    assert url == "https://api.mistral.ai/v1/chat/completions" and sent["headers"]["Authorization"] == f"Bearer {MISTRAL}"
    assert sent["json"]["model"] == "mistral-small-latest" and sent["json"]["response_format"] == {"type": "json_object"}


def test_the_trial_says_what_is_wrong(sqlite_db, monkeypatch):
    monkeypatch.setattr(ai_services.requests, "get", lambda *_a, **_k: Reply(401))
    assert ai_services.try_key("mistral", MISTRAL) == ai_services.REFUSED
    monkeypatch.setattr(ai_services.requests, "get", lambda *_a, **_k: Reply(200))
    for status, result in ((402, ai_services.NO_CREDIT), (429, ai_services.BUSY), (500, ai_services.AWAY)):
        monkeypatch.setattr(llm.requests, "post", lambda *_a, _status=status, **_k: Reply(_status))
        assert ai_services.try_key("mistral", MISTRAL) == result


def test_the_choice_holds_when_the_database_is_away(admin, monkeypatch):
    put_key(admin, "groq", GROQ)
    put_key(admin, "claude", CLAUDE)
    admin.put("/api/admin/ai-services", json={"service": "claude", "code": "1"})
    ai_services.saved()
    ai_services.ROW._cache = (time.monotonic() - 60, ai_services.ROW._cache[1])

    def away():
        raise RuntimeError("database away")

    monkeypatch.setattr(saved_keys, "connect", away)
    assert llm.collect_parallel_llm_slots() == [("claude", CLAUDE)]
