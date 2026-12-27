"""What a company tells about itself on its public page, and the candidates who follow it.

The page can show a video, the culture and the commitments (columns of ``companies``), and
three kinds of posts (rows of ``company_posts``): news, testimonials and job sheets.
An empty part is left out of the page.

A school that shows its page (``services.school_pages``) can write news too, in the same table.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from constants import COMPANY_MAX_POSTS
from database import adapt_sql, connect, database_backend, existing_columns
from services.companies import STATUS_APPROVED, CompanyError, now_iso
from services.company_images import check_owner, delete_if_unused

NEWS, TESTIMONIAL, JOB_SHEET = "news", "testimonial", "job_sheet"
POST_KINDS = (NEWS, TESTIMONIAL, JOB_SHEET)
COMPANY, SCHOOL = "company", "school"
# Who has a page online, and so whose posts can be read.
PUBLISHERS = f"""(
    SELECT user_id, name, logo, '{COMPANY}' AS publisher FROM companies WHERE status = '{STATUS_APPROVED}'
    UNION ALL
    SELECT user_id, name, '' AS logo, '{SCHOOL}' AS publisher FROM schools
    WHERE status = '{STATUS_APPROVED}' AND page_online = 1 AND description <> ''
)"""
# Told to the company only. ``clicks``: from the home page of a candidate to the page of the company.
POST_FIGURES = ("views", "clicks")

# Column of ``companies`` -> longest text accepted.
PAGE_TEXTS = {
    "culture": 3000,
    "commitment_social": 800,
    "commitment_environment": 800,
    "commitment_diversity": 800,
    "commitment_wellbeing": 800,
}
MAX_TITLE = 160
# Function of the employee, or prospects of the job.
MAX_DETAIL = 1000
MAX_BODY = 4000
# Home page of the candidates.
_NEWS_SHOWN = 4
_NEWS_BY_COMPANY = 2
_NEWS_DAYS = 60

_HOST = r"https?://(?:www\.|m\.)?"
# Provider, addresses that hold a video, address of its player.
_VIDEOS = (
    (
        "YouTube",
        rf"{_HOST}(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#\s]*&)?v=|embed/|shorts/|live/)|youtu\.be/)"
        r"(?P<id>[\w-]{11})(?![\w-])",
        "https://www.youtube-nocookie.com/embed/{id}?autoplay=1&rel=0",
    ),
    (
        "Vimeo",
        r"https?://(?:www\.)?(?:player\.)?vimeo\.com/(?:video/|channels/[\w-]+/)?(?P<id>\d{5,12})"
        r"(?:(?:/|\?h=)(?P<key>[0-9a-f]{6,20}))?(?=$|[/?#&])",
        "https://player.vimeo.com/video/{id}?autoplay=1&dnt=1",
    ),
    (
        "Dailymotion",
        rf"{_HOST}(?:dailymotion\.com/(?:embed/)?video/|dai\.ly/)(?P<id>[A-Za-z0-9]{{5,12}})(?![A-Za-z0-9])",
        "https://www.dailymotion.com/embed/video/{id}?autoplay=1",
    ),
)


def ensure_showcase_tables(conn: Any) -> None:
    postgres = database_backend() == "postgres"
    pk = "SERIAL PRIMARY KEY" if postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    # ``user_id``: the company, whose rows go away with the account (see persistence).
    # ``removed``: taken down by the administrator. The company sees it, and cannot put it back.
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS company_posts (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL,
            image TEXT NOT NULL DEFAULT '',
            removed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS company_posts_user_idx ON company_posts (user_id, id)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS company_follows (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, company_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS company_follows_company_idx ON company_follows (company_id)")
    guard = "IF NOT EXISTS " if postgres else ""
    known = existing_columns(conn, "companies")
    texts = {name: "TEXT NOT NULL DEFAULT ''" for name in ("video_url", *PAGE_TEXTS)}
    for column, typedef in {**texts, "page_views": "INTEGER NOT NULL DEFAULT 0"}.items():
        if column not in known:
            conn.execute(f"ALTER TABLE companies ADD COLUMN {guard}{column} {typedef}")
    known = existing_columns(conn, "company_posts")
    for column in POST_FIGURES:
        if column not in known:
            conn.execute(f"ALTER TABLE company_posts ADD COLUMN {guard}{column} INTEGER NOT NULL DEFAULT 0")


# --- Video and texts ------------------------------------------------------


def read_video(url: str) -> dict[str, str] | None:
    """Provider and player of a video address, None for any other address."""
    for provider, pattern, player in _VIDEOS:
        found = re.match(pattern, url, re.IGNORECASE)
        if found:
            key = found.groupdict().get("key")  # of an unlisted Vimeo video
            return {"provider": provider, "player": player.format(id=found["id"]) + (f"&h={key}" if key else "")}
    return None


def _lines(value: Any, limit: int) -> str:
    return str(value or "").replace("\x00", "").strip()[:limit]


def _line(value: Any, limit: int) -> str:
    return " ".join(_lines(value, limit * 2).split())[:limit]


def save_page(company_id: int, data: dict[str, Any]) -> None:
    video = str(data.get("video_url") or "").replace("\x00", "").strip()
    if video and "://" not in video:
        video = f"https://{video}"
    if video and (len(video) > 300 or not read_video(video)):
        raise CompanyError("company.error.video")
    values = {"video_url": video, **{name: _lines(data.get(name), limit) for name, limit in PAGE_TEXTS.items()}}
    assignments = ", ".join(f"{name} = ?" for name in values)
    with connect() as conn:
        conn.execute(
            adapt_sql(f"UPDATE companies SET {assignments}, updated_at = ? WHERE user_id = ?"),
            (*values.values(), now_iso(), int(company_id)),
        )


def page_content(company: dict[str, Any]) -> dict[str, Any]:
    """What everyone can read, next to the company card."""
    return {
        **{name: company[name] for name in PAGE_TEXTS},
        "video": read_video(company["video_url"]),
        "posts": list_posts(int(company["user_id"])),
    }


def add_page_view(company_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql(f"UPDATE companies SET page_views = page_views + 1 WHERE user_id = ? AND status = '{STATUS_APPROVED}'"),
            (int(company_id),),
        )


# --- Posts ----------------------------------------------------------------


def _post_from_row(row: Any) -> dict[str, Any]:
    return {key: row[key] for key in ("id", "kind", "title", "detail", "body", "image", "created_at")}


def list_posts(company_id: int, *, removed: bool = False) -> list[dict[str, Any]]:
    """Newest first. With ``removed``, for the company: also its figures and what the administrator took down."""
    clause = "" if removed else " AND removed = 0"
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"SELECT * FROM company_posts WHERE user_id = ?{clause} ORDER BY id DESC"), (int(company_id),)
        ).fetchall()
    return [
        {
            **_post_from_row(row),
            **({"removed": bool(row["removed"]), **{key: int(row[key]) for key in POST_FIGURES}} if removed else {}),
        }
        for row in rows
    ]


def _own_post(conn: Any, company_id: int, post_id: int) -> Any:
    row = conn.execute(
        adapt_sql("SELECT * FROM company_posts WHERE id = ? AND user_id = ?"), (int(post_id), int(company_id))
    ).fetchone()
    if not row:
        raise CompanyError("company.error.post_not_found", status=404)
    return row


def save_post(company_id: int, data: dict[str, Any], post_id: int | None = None) -> None:
    """Add or change a post. ``image``: token of a picture, or empty."""
    kind = data.get("kind")
    if kind not in POST_KINDS:
        raise CompanyError("company.error.status")
    title, body = _line(data.get("title"), MAX_TITLE), _lines(data.get("body"), MAX_BODY)
    detail = _lines(data.get("detail"), MAX_DETAIL)
    image = str(data.get("image") or "")
    if len(title) < 2 or len(body) < 2:
        raise CompanyError("company.error.post_empty")
    if kind == TESTIMONIAL and not data.get("consent"):
        raise CompanyError("company.error.consent")
    now = now_iso()
    with connect() as conn:
        before = _own_post(conn, company_id, post_id) if post_id is not None else None
        if before is not None and before["kind"] != kind:
            raise CompanyError("company.error.status")
        if image and (before is None or image != before["image"]):
            check_owner(conn, company_id, image)
        if before is None:
            count = conn.execute(
                adapt_sql("SELECT COUNT(*) AS n FROM company_posts WHERE user_id = ? AND kind = ?"),
                (int(company_id), kind),
            ).fetchone()
            if int(count["n"]) >= COMPANY_MAX_POSTS:
                raise CompanyError("company.error.too_many_posts", count=COMPANY_MAX_POSTS)
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO company_posts (user_id, kind, title, detail, body, image, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """
                ),
                (int(company_id), kind, title, detail, body, image, now, now),
            )
            return
        conn.execute(
            adapt_sql(
                "UPDATE company_posts SET title = ?, detail = ?, body = ?, image = ?, updated_at = ? WHERE id = ?"
            ),
            (title, detail, body, image, now, int(post_id)),
        )
        if before["image"] != image:
            delete_if_unused(conn, before["image"])


def add_to_post(post_id: int, figure: str) -> None:
    if figure not in POST_FIGURES:
        raise ValueError(figure)
    with connect() as conn:
        conn.execute(
            adapt_sql(
                f"""
                UPDATE company_posts SET {figure} = {figure} + 1 WHERE id = ? AND removed = 0
                    AND user_id IN (SELECT user_id FROM {PUBLISHERS} online)
                """
            ),
            (int(post_id),),
        )


def delete_post(company_id: int, post_id: int) -> None:
    with connect() as conn:
        post = _own_post(conn, company_id, post_id)
        conn.execute(adapt_sql("DELETE FROM company_posts WHERE id = ?"), (int(post_id),))
        delete_if_unused(conn, post["image"])


def set_post_removed(post_id: int, removed: bool) -> int | None:
    """By the administrator: take a post down, or put it back. Returns its company when this changes something."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT user_id, removed FROM company_posts WHERE id = ?"), (int(post_id),)
        ).fetchone()
        if not row:
            raise CompanyError("company.error.post_not_found", status=404)
        conn.execute(adapt_sql("UPDATE company_posts SET removed = ? WHERE id = ?"), (int(removed), int(post_id)))
    return int(row["user_id"]) if bool(row["removed"]) != removed else None


# --- Followers ------------------------------------------------------------


def follow(user_id: int, company_id: int) -> None:
    """``company_id``: a company, or a school that shows its page."""
    with connect() as conn:
        if not conn.execute(
            adapt_sql(f"SELECT 1 FROM {PUBLISHERS} online WHERE user_id = ?"), (int(company_id),)
        ).fetchone():
            raise CompanyError("company.error.page_not_found", status=404)
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_follows (user_id, company_id, created_at) VALUES (?, ?, ?)
                ON CONFLICT (user_id, company_id) DO NOTHING
                """
            ),
            (int(user_id), int(company_id), now_iso()),
        )


def unfollow(user_id: int, company_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM company_follows WHERE user_id = ? AND company_id = ?"),
            (int(user_id), int(company_id)),
        )


def followed_companies(user_id: int) -> list[dict[str, Any]]:
    """Companies and schools. ``online``: false while the account is suspended, or the page of the school hidden."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT f.company_id AS id, COALESCE(c.name, s.name) AS name, COALESCE(c.logo, '') AS logo,
                    CASE WHEN s.user_id IS NULL THEN '{COMPANY}' ELSE '{SCHOOL}' END AS kind,
                    CASE WHEN p.user_id IS NULL THEN 0 ELSE 1 END AS online, f.created_at
                FROM company_follows f
                LEFT JOIN companies c ON c.user_id = f.company_id
                LEFT JOIN schools s ON s.user_id = f.company_id
                LEFT JOIN {PUBLISHERS} p ON p.user_id = f.company_id
                WHERE f.user_id = ? ORDER BY COALESCE(c.name, s.name), f.company_id
                """
            ),
            (int(user_id),),
        ).fetchall()
    return [
        {
            **{key: row[key] for key in ("id", "name", "logo", "kind", "created_at")},
            "online": bool(row["online"]),
        }
        for row in rows
    ]


def count_followers(company_id: int) -> int:
    """The company or the school is told how many, never who."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM company_follows WHERE company_id = ?"), (int(company_id),)
        ).fetchone()
    return int(row["n"])


def latest_news(user_id: int) -> list[dict[str, Any]]:
    """For the home page of a candidate: recent news of the companies and schools online, those they follow first."""
    since = (datetime.now(timezone.utc) - timedelta(days=_NEWS_DAYS)).replace(microsecond=0).isoformat()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT * FROM (
                    SELECT p.*, c.name, c.logo, c.publisher, CASE WHEN f.user_id IS NULL THEN 0 ELSE 1 END AS followed,
                        ROW_NUMBER() OVER (PARTITION BY p.user_id ORDER BY p.id DESC) AS place
                    FROM company_posts p JOIN {PUBLISHERS} c ON c.user_id = p.user_id
                    LEFT JOIN company_follows f ON f.company_id = p.user_id AND f.user_id = ?
                    WHERE p.kind = '{NEWS}' AND p.removed = 0 AND p.created_at >= ?
                ) news
                WHERE place <= {_NEWS_BY_COMPANY} ORDER BY followed DESC, id DESC LIMIT {_NEWS_SHOWN}
                """
            ),
            (int(user_id), since),
        ).fetchall()
    return [
        {
            **_post_from_row(row),
            "company": {"id": int(row["user_id"]), "name": row["name"], "logo": row["logo"], "kind": row["publisher"]},
            "followed": bool(row["followed"]),
        }
        for row in rows
    ]
