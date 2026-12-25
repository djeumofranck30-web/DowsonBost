"""Detailed profile of a candidate: experiences, studies, skills, languages… Everything is optional.

It is stored as JSON in ``users.background_json``. The older text fields (``skills_text``,
``diplomas_text``, ``experiences_text``, ``portfolio_url``) are written from it at each save:
the match, the letters and the adapted CVs keep reading them.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from job_filters import normalize_text
from services.skills import LANGUAGES, mentions

DIPLOMA_LEVELS = ("none", "cap", "bac", "bac2", "bac3", "bac5", "bac8")
SKILL_LEVELS = ("beginner", "intermediate", "advanced", "expert")
LANGUAGE_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2", "native")
DRIVING_LICENCES = ("AM", "A1", "A2", "A", "B", "BE", "C1", "C", "CE", "D1", "D", "DE")
# Parts that a candidate can keep for the companies they apply to.
HIDEABLE = ("summary", "experiences", "education", "certifications", "projects", "volunteering", "interests")

# List -> (most items, text fields with their longest text).
_LISTS: dict[str, tuple[int, dict[str, int]]] = {
    "experiences": (25, {"title": 160, "company": 160, "city": 100, "description": 2000}),
    "education": (15, {"degree": 200, "school": 160, "description": 600}),
    "skills": (60, {"name": 60}),
    "languages": (15, {"name": 60}),
    "certifications": (25, {"name": 160, "issuer": 120}),
    "projects": (15, {"name": 160, "description": 1000, "url": 300}),
    "volunteering": (10, {"role": 160, "organisation": 160, "description": 600}),
}
_LINKS = ("linkedin", "github", "portfolio")
_LONG = ("description",)


def _line(value: Any, limit: int) -> str:
    return " ".join(str(value or "").replace("\x00", "").split())[:limit]


def _paragraphs(value: Any, limit: int) -> str:
    return str(value or "").replace("\x00", "").strip()[:limit]


def _month(value: Any) -> str:
    """"2021" or "2021-03", "" for anything else."""
    text = str(value or "").strip()
    found = re.fullmatch(r"((?:19|20)\d\d)(?:-(0[1-9]|1[0-2]))?", text)
    return text if found else ""


def _choice(value: Any, choices: tuple[str, ...]) -> str:
    return next((choice for choice in choices if choice.lower() == str(value or "").strip().lower()), "")


def _web_address(value: Any) -> str:
    """Shown as a link to companies: nothing but a web address."""
    url = _line(value, 300)
    if url and "://" not in url:
        url = f"https://{url}"
    return url if re.fullmatch(r"https?://[^\s/]+\.[^\s]+", url, re.IGNORECASE) else ""


def _language_name(name: str) -> str:
    """"English" -> "Anglais", the name used by the filters of the companies."""
    text = normalize_text(name)
    return next((known for known, words in LANGUAGES.items() if any(mentions(text, w) for w in words)), name)


def _clean_item(kind: str, raw: dict[str, Any]) -> dict[str, Any]:
    item: dict[str, Any] = {
        name: _paragraphs(raw.get(name), limit) if name in _LONG else _line(raw.get(name), limit)
        for name, limit in _LISTS[kind][1].items()
    }
    if not any(item.values()):
        return {}
    if kind in ("experiences", "education"):
        item["start"], item["end"] = _month(raw.get("start")), _month(raw.get("end"))
        item["current"] = raw.get("current") is True
        if item["current"]:
            item["end"] = ""
    if kind == "education":
        item["level"] = _choice(raw.get("level"), DIPLOMA_LEVELS[1:])
    elif kind == "skills":
        item["level"] = _choice(raw.get("level"), SKILL_LEVELS)
    elif kind == "languages":
        item["name"] = _language_name(item["name"])
        item["level"] = _choice(raw.get("level"), LANGUAGE_LEVELS)
    elif kind == "certifications":
        item["year"] = _month(raw.get("year"))[:4]
    elif kind == "projects":
        item["url"] = _web_address(item["url"])
    return item


def _availability(value: Any) -> str:
    text = str(value or "").strip()
    if text == "now":
        return text
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def clean_background(data: Any) -> dict[str, Any]:
    """Known fields only, with bounded sizes. An empty or wrong value is dropped, never refused."""
    data = data if isinstance(data, dict) else {}
    clean: dict[str, Any] = {
        "headline": _line(data.get("headline"), 160),
        "summary": _paragraphs(data.get("summary"), 2000),
        "interests": _paragraphs(data.get("interests"), 600),
    }
    for kind, (most, _fields) in _LISTS.items():
        raw = data.get(kind)
        items = [_clean_item(kind, item) for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
        items = [item for item in items if item]
        if kind in ("skills", "languages"):
            unique: dict[str, dict[str, Any]] = {}
            for item in items:
                unique.setdefault(item["name"].lower(), item)
            items = list(unique.values())
        clean[kind] = items[:most]
    licences = data.get("driving_licences")
    clean["driving_licences"] = [name for name in DRIVING_LICENCES if isinstance(licences, list) and name in licences]
    links = data.get("links") if isinstance(data.get("links"), dict) else {}
    clean["links"] = {name: _web_address(links.get(name)) for name in _LINKS}
    clean["available_from"] = _availability(data.get("available_from"))
    clean["relocate"] = data.get("relocate") is True
    hidden = data.get("hidden")
    clean["hidden"] = [name for name in HIDEABLE if isinstance(hidden, (list, tuple)) and name in hidden]
    clean["show_employers"] = data.get("show_employers") is True
    return clean


def load_background(stored: str, user: dict[str, Any]) -> dict[str, Any]:
    """The saved profile, or what the older text fields hold when it was never saved."""
    try:
        data = json.loads(stored or "")
    except ValueError:
        data = None
    if isinstance(data, dict) and data:
        return clean_background(data)
    link = str(user.get("portfolio_url") or "")
    site = next((name for name in ("linkedin", "github") if f"{name}.com" in link.lower()), "portfolio")
    experiences = str(user.get("experiences_text") or "").strip()
    return clean_background(
        {
            "skills": [{"name": name} for name in re.split(r"[,;\n]", str(user.get("skills_text") or ""))],
            "education": [{"degree": line} for line in str(user.get("diplomas_text") or "").splitlines()],
            "experiences": [{"description": experiences}] if experiences else [],
            "links": {site: link},
            # Written before companies could see them: shown only once the candidate says so.
            "hidden": HIDEABLE if experiences or str(user.get("diplomas_text") or "").strip() else (),
        }
    )


def _written_month(value: str) -> str:
    year, _, month = value.partition("-")
    return f"{month}/{year}" if month else year


def period(item: dict[str, Any]) -> str:
    """"03/2020 - 06/2022", as ``services.experience`` reads it."""
    start = _written_month(item.get("start") or "")
    end = "aujourd'hui" if item.get("current") and start else _written_month(item.get("end") or "")
    return " - ".join(filter(None, (start, end)))


def _headed(names: list[str], when: str) -> str:
    title = ", ".join(filter(None, names))
    return " ".join(filter(None, (title, f"({when})" if when else "")))


def experience_headers(background: dict[str, Any]) -> list[str]:
    """Job, company and dates, without the description: a year quoted there is not a period of work."""
    return [_headed([e["title"], e["company"], e["city"]], period(e)) for e in background["experiences"]]


def _with_description(header: str, description: str) -> str:
    return f"{header} : {' '.join(description.split())}" if header and description else header or description


def certification_lines(background: dict[str, Any]) -> list[str]:
    lines = [_headed([c["name"], c["issuer"]], c["year"]) for c in background["certifications"]]
    return lines + [f"Permis {name}" for name in background["driving_licences"]]


def language_lines(background: dict[str, Any]) -> list[str]:
    return [
        " ".join(filter(None, (item["name"], "langue maternelle" if item["level"] == "native" else item["level"])))
        for item in background["languages"]
    ]


def project_lines(background: dict[str, Any]) -> list[str]:
    projects = [_with_description(p["name"], p["description"]) for p in background["projects"]]
    return projects + [
        _with_description(_headed([v["role"], v["organisation"]], ""), v["description"])
        for v in background["volunteering"]
    ]


def text_fields(background: dict[str, Any]) -> dict[str, str]:
    """The older text fields, one line per job or diploma."""
    links = background["links"]
    return {
        "skills_text": ", ".join(item["name"] for item in background["skills"]),
        "diplomas_text": "\n".join(
            _with_description(_headed([e["degree"], e["school"]], period(e)), e["description"])
            for e in background["education"]
        ),
        "experiences_text": "\n".join(
            _with_description(header, item["description"])
            for header, item in zip(experience_headers(background), background["experiences"], strict=True)
        ),
        "portfolio_url": links["portfolio"] or links["linkedin"] or links["github"],
    }


def matching_text(background: dict[str, Any]) -> str:
    """What the text fields do not hold, for the search of skills and certifications."""
    return "\n".join(
        [background["headline"], background["summary"], *certification_lines(background), *project_lines(background)]
    )


def best_diploma(background: dict[str, Any]) -> str:
    levels = [item["level"] for item in background["education"] if item["level"] and not item["current"]]
    return max(levels, key=DIPLOMA_LEVELS.index, default="")


_CONTACT = re.compile(
    r"[^\s@]+@[^\s@]+\.[^\s@]+|(?:https?://|www\.)\S+|(?<!\d)(?:\+|00)?\d(?:[ .\-]?\d){8,}", re.IGNORECASE
)


def _without_contact(value: Any) -> Any:
    if isinstance(value, str):
        return _CONTACT.sub("…", value)
    if isinstance(value, dict):
        return {key: _without_contact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_contact(item) for item in value]
    return value


def application_view(background: dict[str, Any]) -> dict[str, Any]:
    """The whole profile, for a company the candidate applied to."""
    return {key: value for key, value in background.items() if key not in ("hidden", "show_employers")}


def company_view(background: dict[str, Any]) -> dict[str, Any]:
    """What a company sees before any application: no contact detail, no link, nothing kept hidden."""
    hidden = background["hidden"]
    view = {
        key: (type(value)() if key in hidden else value)
        for key, value in background.items()
        if key not in ("links", "hidden", "show_employers")
    }
    if not background["show_employers"]:
        view["experiences"] = [{**item, "company": ""} for item in view["experiences"]]
    view["projects"] = [{**item, "url": ""} for item in view["projects"]]
    return {key: value if key == "available_from" else _without_contact(value) for key, value in view.items()}
