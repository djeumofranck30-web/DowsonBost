"""What the AI costs, in euros: the tokens counted at each call, at the price of their model.

It is an estimate at the paid rate. A key used within its free quota costs nothing, and only the invoice of the
provider is exact. Prices change: the administrator corrects them here, without a new version of the site.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect
from services.companies import CompanyError

# Dollars for a million tokens read, then written. Seen on 28 and 29 December 2026.
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-3-flash-preview": (0.50, 3.00),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "openai/gpt-oss-20b": (0.17, 0.36),
    "openai/gpt-oss-120b": (0.33, 0.71),
    "gpt-4o-mini": (0.15, 0.60),
    "claude-haiku-5-5": (0.10, 0.50),
    "mistral-small-latest": (0.15, 0.60),
}
DEFAULT_DOLLARS = 1.07  # for one euro
_KEY = "ai_costs"
MONTHS = 12


def ensure_admin_settings_table(conn: Any) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS admin_settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)")


def _saved() -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT value FROM admin_settings WHERE name = ?"), (_KEY,)).fetchone()
    return json.loads(row["value"]) if row else {}


def settings() -> dict[str, Any]:
    saved = _saved()
    prices = {name: list(price) for name, price in DEFAULT_PRICES.items()} | saved.get("prices", {})
    return {
        "prices": prices,
        "dollars": float(saved.get("dollars") or DEFAULT_DOLLARS),
        # Euros a month above which the administrators are told. 0: never.
        "budget": float(saved.get("budget") or 0),
        "told": saved.get("told", ""),
    }


def _save(values: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "INSERT INTO admin_settings (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value"
            ),
            (_KEY, json.dumps(values)),
        )


def save_settings(prices: dict[str, tuple[float, float]], dollars: float, budget: float) -> None:
    clean = {
        name.strip()[:120]: [round(float(read), 4), round(float(written), 4)]
        for name, (read, written) in list(prices.items())[:60]
        if name.strip()
    }
    numbers = [number for price in clean.values() for number in price]
    if not 0.2 <= dollars <= 5 or not 0 <= budget <= 1_000_000 or any(not 0 <= number <= 1000 for number in numbers):
        raise CompanyError("admin.error.price")
    _save({"prices": clean, "dollars": dollars, "budget": round(budget, 2), "told": _saved().get("told", "")})


def _euros(row: Any, known: dict[str, Any]) -> float | None:
    price = known["prices"].get(str(row["model"]))
    if not price:
        return None
    return (int(row["prompt"]) * price[0] + int(row["written"]) * price[1]) / 1_000_000 / known["dollars"]


def _by(period: int, since: str) -> list[Any]:
    """``period``: characters of the date kept, 7 for a month and 10 for a day."""
    with connect() as conn:
        return conn.execute(
            adapt_sql(
                f"""
                SELECT substr(created_at, 1, {int(period)}) AS period, model, provider, COUNT(*) AS calls,
                    COALESCE(SUM(prompt_tokens), 0) AS prompt, COALESCE(SUM(completion_tokens), 0) AS written
                FROM llm_usage WHERE created_at >= ? GROUP BY 1, 2, 3
                """
            ),
            (since,),
        ).fetchall()


def _sum(rows: list[Any], known: dict[str, Any], key: str) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        one = found.setdefault(str(row[key]), {"euros": 0.0, "calls": 0, "tokens": 0, "unpriced": 0})
        euros = _euros(row, known)
        one["euros"] += euros or 0
        one["calls"] += int(row["calls"])
        one["tokens"] += int(row["prompt"]) + int(row["written"])
        one["unpriced"] += 0 if euros is not None else int(row["calls"])
    return found


def month_cost(now: datetime | None = None) -> float:
    month = f"{now or datetime.now(timezone.utc):%Y-%m}"
    return sum(one["euros"] for one in _sum(_by(7, month), settings(), "period").values())


def costs(now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    known = settings()
    first = now.replace(day=1)
    months = []
    for _ in range(MONTHS):
        months.append(f"{first:%Y-%m}")
        first = (first - timedelta(days=1)).replace(day=1)
    by_month = _sum(_by(7, months[-1]), known, "period")
    days = [f"{now - timedelta(days=number):%Y-%m-%d}" for number in range(29, -1, -1)]
    recent = _by(10, days[0])
    by_day, by_model = _sum(recent, known, "period"), _sum(recent, known, "model")
    empty = {"euros": 0.0, "calls": 0, "tokens": 0, "unpriced": 0}
    this_month = by_month.get(months[0], empty)
    with connect() as conn:
        analyses = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM analyses WHERE created_at >= ?"), (days[0],)
        ).fetchone()
        people = conn.execute(
            adapt_sql("SELECT COUNT(DISTINCT user_id) AS n FROM llm_usage WHERE created_at >= ?"), (days[0],)
        ).fetchone()
    spent = sum(one["euros"] for one in by_day.values())
    counted, active = int(analyses["n"]), int(people["n"])
    return {
        **{key: known[key] for key in ("prices", "dollars", "budget")},
        "month": this_month,
        # Same rhythm until the end of the month.
        "expected": this_month["euros"] / now.day * (((now.replace(day=28) + timedelta(days=4)).replace(day=1)
                                                      - timedelta(days=1)).day),
        "months": [{"month": month, **by_month.get(month, empty)} for month in reversed(months)],
        "days": [{"day": day, **by_day.get(day, empty)} for day in days],
        "models": sorted(({"model": name or "?", **one} for name, one in by_model.items()), key=lambda one: -one["euros"]),
        "spent_30_days": spent,
        "per_analysis": spent / counted if counted else None,
        "per_person": spent / active if active else None,
    }


def run_budget_alert(now: datetime | None = None) -> str:
    """Once a month, when the budget is passed. Never raises."""
    from services import companies
    from services.admin_team import MANAGER, emails_for

    now = now or datetime.now(timezone.utc)
    try:
        known, month = settings(), f"{now:%Y-%m}"
        spent = month_cost(now) if known["budget"] else 0
        if not known["budget"] or spent < known["budget"] or known["told"] == month:
            return "ok"
        _save({**_saved(), "told": month})
        for email in emails_for(MANAGER):
            companies.send_mail(
                email, "", "fr", "ai_budget", "/dashboard",
                {"company": "DowsonBost", "spent": f"{spent:.2f}".replace(".", ","), "budget": f"{known['budget']:g}"},
            )
        return "told"
    except Exception:  # noqa: BLE001
        companies.logger.exception("Budget of the AI not checked")
        return "failed"
