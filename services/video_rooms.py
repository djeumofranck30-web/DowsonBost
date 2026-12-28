"""Video interview inside DowsonBost. The browsers talk to each other directly (WebRTC).

The server only passes their first messages along, so that they find each other: neither the picture nor the sound
goes through it, and nothing is recorded. When two networks cannot reach each other, the encrypted stream goes
through the relay of the installation (``TURN_URL``, see deploy/README.md).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend
from services.companies import CompanyError, now_iso
from services.company_roles import check_offer

# Written as the place of the interview.
IN_SITE = "dowsonbost"
OPENS_BEFORE = timedelta(minutes=15)
CLOSES_AFTER = timedelta(hours=2)
# Candidate, and the recruiters who join.
MAX_PEOPLE = 4
_AWAY = timedelta(seconds=15)
MAX_SIGNAL = 60_000
_RELAY_SECONDS = 4 * 3600


def available() -> bool:
    """Without a relay, some networks cannot join: the installation says when it is ready."""
    return bool(os.getenv("TURN_URL", "").strip()) or os.getenv("VIDEO_ROOMS", "").strip() == "1"


def ice_servers(user_id: int) -> list[dict[str, Any]]:
    """The relay, with a password that lasts for the interview (shared secret of coturn)."""
    servers: list[dict[str, Any]] = []
    if stun := [url.strip() for url in os.getenv("STUN_URL", "").split(",") if url.strip()]:
        servers.append({"urls": stun})
    turn, secret = [url.strip() for url in os.getenv("TURN_URL", "").split(",") if url.strip()], os.getenv("TURN_SECRET", "")
    if turn and secret:
        name = f"{int(time.time()) + _RELAY_SECONDS}:{int(user_id)}"
        password = base64.b64encode(hmac.new(secret.encode(), name.encode(), hashlib.sha1).digest()).decode()
        servers.append({"urls": turn, "username": name, "credential": password})
    return servers


def ensure_room_tables(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    for sql in (
        """
        CREATE TABLE IF NOT EXISTS video_people (
            application_id INTEGER NOT NULL REFERENCES company_applications(id) ON DELETE CASCADE,
            peer TEXT NOT NULL,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            seen_at TEXT NOT NULL,
            PRIMARY KEY (application_id, peer)
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS video_signals (
            id {pk},
            application_id INTEGER NOT NULL REFERENCES company_applications(id) ON DELETE CASCADE,
            sender TEXT NOT NULL,
            receiver TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS video_signals_receiver_idx ON video_signals (application_id, receiver, id)",
    ):
        conn.execute(sql)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _room(user: dict[str, Any], application_id: int) -> dict[str, Any]:
    """The agreed interview, when it takes place in the site and this account is one of its two sides."""
    company = user["account_type"] == "company"
    owner, owner_id = ("company_id", user["company_id"]) if company else ("user_id", user["id"])
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                f"""
                SELECT i.starts_at, i.duration, i.place, i.mode, i.status, a.offer_id, a.id, o.title,
                    c.name AS company, u.full_name AS candidate
                FROM company_interviews i
                JOIN company_applications a ON a.id = i.application_id
                JOIN company_offers o ON o.id = a.offer_id
                JOIN companies c ON c.user_id = a.company_id
                JOIN users u ON u.id = a.user_id
                WHERE i.application_id = ? AND i.{owner} = ?
                """
            ),
            (int(application_id), int(owner_id)),
        ).fetchone()
    if not row or row["status"] != "accepted" or row["mode"] != "video" or row["place"] != IN_SITE:
        raise CompanyError("company.error.no_room", status=404)
    if company:
        check_offer(user, int(row["offer_id"]))
    return dict(row)


def read_room(user: dict[str, Any], application_id: int) -> dict[str, Any]:
    room = _room(user, application_id)
    starts = datetime.fromisoformat(room["starts_at"])
    opens, closes = starts - OPENS_BEFORE, starts + timedelta(minutes=int(room["duration"])) + CLOSES_AFTER
    now = datetime.now(timezone.utc)
    return {
        "title": room["title"],
        "company": room["company"],
        "candidate": room["candidate"],
        "starts_at": room["starts_at"],
        "duration": int(room["duration"]),
        "opens_at": _iso(opens),
        "state": "early" if now < opens else "over" if now > closes else "open",
        "ice_servers": ice_servers(int(user["id"])) if opens <= now <= closes else [],
    }


def exchange(
    user: dict[str, Any], application_id: int, peer: str, *, after: int, signals: list[dict[str, str]], leaving: bool
) -> dict[str, Any]:
    """Says « I am here », leaves messages for the others, and reads those left for ``peer``."""
    if read_room(user, application_id)["state"] != "open":
        raise CompanyError("company.error.room_closed", status=403)
    if not re.fullmatch(r"[A-Za-z0-9-]{8,40}", peer):
        raise CompanyError("company.error.no_room", status=404)
    now = datetime.now(timezone.utc)
    with connect() as conn:
        known = conn.execute(
            adapt_sql("SELECT user_id FROM video_people WHERE application_id = ? AND peer = ?"),
            (int(application_id), peer),
        ).fetchone()
        if known and int(known["user_id"]) != int(user["id"]):
            raise CompanyError("company.error.no_room", status=404)
        # Those who closed their page, and messages that nobody will read any more.
        conn.execute(
            adapt_sql("DELETE FROM video_people WHERE application_id = ? AND (seen_at < ? OR (peer = ? AND ? = 1))"),
            (int(application_id), _iso(now - _AWAY), peer, int(leaving)),
        )
        conn.execute(
            adapt_sql("DELETE FROM video_signals WHERE created_at < ?"), (_iso(now - timedelta(minutes=5)),)
        )
        if leaving:
            return {"people": [], "signals": [], "last": after}
        others = conn.execute(
            adapt_sql(
                """
                SELECT p.peer, u.full_name, u.account_type FROM video_people p JOIN users u ON u.id = p.user_id
                WHERE p.application_id = ? AND p.peer <> ? ORDER BY p.peer
                """
            ),
            (int(application_id), peer),
        ).fetchall()
        if not known and len(others) >= MAX_PEOPLE:
            raise CompanyError("company.error.room_full", status=409)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO video_people (application_id, peer, user_id, seen_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (application_id, peer) DO UPDATE SET seen_at = EXCLUDED.seen_at
                """
            ),
            (int(application_id), peer, int(user["id"]), _iso(now)),
        )
        present = {row["peer"] for row in others}
        for signal in signals:
            if signal["to"] in present and len(signal["body"]) <= MAX_SIGNAL:
                conn.execute(
                    adapt_sql(
                        """
                        INSERT INTO video_signals (application_id, sender, receiver, body, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """
                    ),
                    (int(application_id), peer, signal["to"], signal["body"], now_iso()),
                )
        rows = conn.execute(
            adapt_sql(
                "SELECT id, sender, body FROM video_signals WHERE application_id = ? AND receiver = ? AND id > ? ORDER BY id"
            ),
            (int(application_id), peer, int(after)),
        ).fetchall()
    return {
        "people": [
            {"peer": row["peer"], "name": row["full_name"], "company": row["account_type"] == "company"} for row in others
        ],
        "signals": [{"from": row["sender"], "body": json.loads(row["body"])} for row in rows],
        "last": int(rows[-1]["id"]) if rows else after,
    }
