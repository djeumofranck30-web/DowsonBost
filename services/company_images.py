"""Logo of a company and pictures of its offers.

``companies.logo`` and ``company_offers.image`` hold the token of a picture. A picture is
redrawn on arrival: small, without the place and the device a phone writes in its photos.
"""

from __future__ import annotations

import secrets
from io import BytesIO
from typing import Any

from PIL import Image, ImageOps

from constants import COMPANY_IMAGE_MAX_PIXELS, COMPANY_IMAGE_MAX_UPLOAD_BYTES
from database import adapt_sql, connect, database_backend
from services.companies import CompanyError, now_iso

MIME_TYPE = "image/webp"
LOGO, OFFER = "logo", "offer"
_MAX_SIZE = {LOGO: (320, 320), OFFER: (1200, 1600)}
# Pictures sent while an offer is being written, and never saved with it.
_MAX_UNUSED = 5
_IN_USE = """
    EXISTS (SELECT 1 FROM companies c WHERE c.logo = company_images.token)
    OR EXISTS (SELECT 1 FROM company_offers o WHERE o.image = company_images.token)
"""


def ensure_company_image_table(conn: Any) -> None:
    postgres = database_backend() == "postgres"
    pk = "SERIAL PRIMARY KEY" if postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    # ``user_id``: the rows go away with the account (see persistence).
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS company_images (
            id {pk},
            token TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            file_data {"BYTEA" if postgres else "BLOB"} NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS company_images_user_idx ON company_images (user_id, id)")


def _redraw(data: bytes, kind: str) -> bytes:
    if len(data) > COMPANY_IMAGE_MAX_UPLOAD_BYTES:
        raise CompanyError("company_image.error.too_large")
    try:
        image = Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        # A large JPEG photo is read at a reduced size, which saves the memory of the server.
        image.draft("RGB", _MAX_SIZE[kind])
        if image.width * image.height > COMPANY_IMAGE_MAX_PIXELS:
            raise CompanyError("company_image.error.too_large")
        image = ImageOps.exif_transpose(image)
        image = image.convert("RGBA" if image.has_transparency_data else "RGB")
        if kind == LOGO and image.mode == "RGBA":
            image = image.crop(image.getchannel("A").getbbox())  # empty margins
        image.thumbnail(_MAX_SIZE[kind], Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="WEBP", quality=80, exif=b"", xmp=b"")
    except CompanyError:
        raise
    except Exception as exc:  # noqa: BLE001 - a damaged file can fail in many ways
        raise CompanyError("company_image.error.format") from exc
    return output.getvalue()


def _store(conn: Any, user_id: int, picture: bytes) -> str:
    token = secrets.token_urlsafe(18)
    conn.execute(
        adapt_sql("INSERT INTO company_images (token, user_id, file_data, created_at) VALUES (?, ?, ?, ?)"),
        (token, int(user_id), picture, now_iso()),
    )
    return token


def delete_if_unused(conn: Any, token: str) -> None:
    conn.execute(adapt_sql(f"DELETE FROM company_images WHERE token = ? AND NOT ({_IN_USE})"), (token,))


def upload_offer_image(user_id: int, data: bytes) -> str:
    """Picture for an offer being written: it is linked when the offer is saved."""
    picture = _redraw(data, OFFER)
    with connect() as conn:
        token = _store(conn, user_id, picture)
        unused = conn.execute(
            adapt_sql(f"SELECT token FROM company_images WHERE user_id = ? AND NOT ({_IN_USE}) ORDER BY id DESC"),
            (int(user_id),),
        ).fetchall()
        for row in unused[_MAX_UNUSED:]:
            delete_if_unused(conn, row["token"])
    return token


def check_owner(conn: Any, user_id: int, token: str) -> None:
    if not conn.execute(
        adapt_sql("SELECT 1 FROM company_images WHERE token = ? AND user_id = ?"), (token, int(user_id))
    ).fetchone():
        raise CompanyError("company_image.error.missing")


def set_logo(user_id: int, data: bytes | None) -> str:
    """Replace the logo, or remove it without ``data``."""
    picture = _redraw(data, LOGO) if data is not None else None
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT logo FROM companies WHERE user_id = ?"), (int(user_id),)).fetchone()
        if not row:
            raise CompanyError("company.error.not_found", status=404)
        token = _store(conn, user_id, picture) if picture is not None else ""
        conn.execute(adapt_sql("UPDATE companies SET logo = ? WHERE user_id = ?"), (token, int(user_id)))
        delete_if_unused(conn, row["logo"])
    return token


def read_image(token: str) -> bytes:
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT file_data FROM company_images WHERE token = ?"), (token,)).fetchone()
    if not row:
        raise CompanyError("company_image.error.missing", status=404)
    return bytes(row["file_data"])


def images_by_company() -> dict[int, list[dict[str, str]]]:
    """Administration: pictures in use. ``title`` is the offer, empty for a logo."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT user_id, logo AS token, '' AS title, 0 AS rank FROM companies WHERE logo <> ''
            UNION ALL
            SELECT user_id, image AS token, title, id AS rank FROM company_offers WHERE image <> ''
            ORDER BY rank
            """
        ).fetchall()
    images: dict[int, list[dict[str, str]]] = {}
    for row in rows:
        images.setdefault(int(row["user_id"]), []).append({"token": row["token"], "title": row["title"]})
    return images


def remove_by_admin(token: str) -> int:
    """Take a picture down everywhere. Returns its company."""
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT user_id FROM company_images WHERE token = ?"), (token,)).fetchone()
        if not row:
            raise CompanyError("company_image.error.missing", status=404)
        conn.execute(adapt_sql("UPDATE companies SET logo = '' WHERE logo = ?"), (token,))
        conn.execute(adapt_sql("UPDATE company_offers SET image = '' WHERE image = ?"), (token,))
        conn.execute(adapt_sql("DELETE FROM company_images WHERE token = ?"), (token,))
    return int(row["user_id"])
