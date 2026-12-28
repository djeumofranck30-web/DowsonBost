"""The real site for the browser tests: an empty database, no network, a fake AI and a fake mailbox.

Started by playwright.config.ts, after « npm run build ». Every e-mail is written in ``MAILS_DIR``.
"""

from __future__ import annotations

import email
import json
import os
import re
import smtplib
import sys
import tempfile
import threading
import time
from email import policy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
MAILS = Path(os.environ["MAILS_DIR"])
MAILS.mkdir(parents=True, exist_ok=True)
for old in MAILS.glob("*.json"):
    old.unlink()

PORT = int(os.environ["PORT"])
os.environ.update(
    DATABASE_URL="",
    JWT_SECRET="browser-tests-only-" * 3,
    APP_BASE_URL=f"http://localhost:{PORT}",
    ADMIN_EMAIL="admin@example.com",
    ADMIN_PASSWORD="AdminPass123!",
    SMTP_HOST="localhost",
    SMTP_PORT="2525",
    SMTP_USER="site@example.com",
    SMTP_PASSWORD="none",
    EMAIL_FROM="DowsonBost <site@example.com>",
    SMTP_FROM="DowsonBost <site@example.com>",
    GROQ_API_KEY="gsk_" + "a" * 52,
    PRIVACY_CONTACT_EMAIL="contact@example.com",
    PRIVACY_OPERATOR_NAME="DowsonBost",
    ANALYSIS_WORKER_CONCURRENCY="1",
    VIDEO_ROOMS="1",
    OFFER_STORE_ENABLED="1",
)


class Mailbox:
    """Stands for smtplib.SMTP."""

    def __init__(self, *_: object, **__: object) -> None: ...

    def __enter__(self) -> Mailbox:
        return self

    def __exit__(self, *_: object) -> None: ...

    def starttls(self, *_: object, **__: object) -> None: ...

    def login(self, *_: object) -> None: ...

    def sendmail(self, _sender: str, to: list[str], message: str) -> None:
        read = email.message_from_string(message, policy=policy.default)
        body = read.get_body(("plain", "html"))
        found = {"to": list(to), "subject": str(read["subject"]), "text": body.get_content() if body else ""}
        path = MAILS / f"{time.time_ns()}.json"
        path.with_suffix(".part").write_text(json.dumps(found), encoding="utf-8")
        path.with_suffix(".part").rename(path)  # never read half written


smtplib.SMTP = Mailbox  # type: ignore[misc, assignment]

import requests  # noqa: E402


def no_network(_self: object, method: str, url: str, *_: object, **__: object) -> None:
    raise requests.ConnectionError(f"No network in the browser tests: {method} {url}")


requests.sessions.Session.request = no_network  # type: ignore[method-assign, assignment]

import france_geo  # noqa: E402

france_geo.fetch_commune_names = lambda code, *_, **__: ("Lyon", "Villeurbanne") if code == "69" else ("Paris",)

import services.llm  # noqa: E402

LETTER = "Madame, Monsieur,\n\nVotre offre correspond à mon parcours. Je tiens l'accueil d'un atelier lyonnais.\n\nCamille Durand"
CV = """NOM: Camille Durand
TITRE: Assistante administrative

## COMPETENCES
Accueil | Facturation | Excel

## EXPERIENCE
POSTE: Assistante administrative
ENTREPRISE: Atelier Rivoire
PERIODE: 03/2021 - aujourd'hui
- Accueil des visiteurs
"""


def fake_ai(_provider: str, system: str, user: str, **_: object) -> str:
    text = system + user
    if "--- OFFRE 1 ---" in user:
        scores = {f"score_{name}": 90 for name in ("correspondance", "competences", "experiences", "titre", "localisation")}
        count = len(re.findall(r"--- OFFRE \d+ ---", user))
        return json.dumps({"resultats": [{"offre": n + 1, **scores, "synthese_ats": "Bon profil."} for n in range(count)]})
    if "competences_techniques" in system or "query_recherche" in text:
        return json.dumps(
            {
                "metier": "Assistante administrative",
                "query_recherche": "Assistante administrative",
                "variantes": [],
                "competences_techniques": ["Accueil", "Excel"],
                "outils": ["Excel"],
                "experiences": [],
                "niveau_experience": "confirme",
                "mots_cles": ["Accueil"],
            }
        )
    return LETTER if "lettre" in system.lower()[:400] else CV


services.llm._call_llm_backend = fake_ai

import database  # noqa: E402

folder = tempfile.TemporaryDirectory(prefix="dowsonbost-e2e-")
database.SQLITE_PATH = Path(folder.name) / "site.db"

import uvicorn  # noqa: E402

from api.main import app  # noqa: E402
from api.single_host import SingleHostApp  # noqa: E402
from auth import init_db  # noqa: E402
from services.analysis_worker import run_analysis_worker_forever  # noqa: E402

database.configure_database("", password="")
init_db()
threading.Thread(target=run_analysis_worker_forever, daemon=True).start()
uvicorn.run(SingleHostApp(app, ROOT / "frontend" / "dist"), host="127.0.0.1", port=PORT, log_level="warning")
