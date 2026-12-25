"""CV of a candidate as the file they gave, and the copy linked to their applications.

``cv_documents`` holds the text used for matching. Here is the document a recruiter opens.
A file is stored once per candidate: applications point to it, and it is deleted as soon
as it is neither the current CV nor part of an application.
"""

from __future__ import annotations

import hashlib
from typing import Any

from constants import ANALYSIS_JOB_MAX_PDF_BYTES
from database import adapt_sql, connect, database_backend
from persistence import init_persistence_tables, utc_now_iso
from services.companies import CompanyError
from services.cv_import import detect_document_kind

MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def ensure_cv_file_table(conn: Any) -> None:
    postgres = database_backend() == "postgres"
    pk = "SERIAL PRIMARY KEY" if postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    # ``user_id``: the rows go away with the account (see persistence).
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS cv_files (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            sha256 TEXT NOT NULL,
            kind TEXT NOT NULL,
            file_data {"BYTEA" if postgres else "BLOB"} NOT NULL,
            uploaded_at TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            UNIQUE (user_id, sha256)
        )
        """
    )


def delete_unused_cv_files(conn: Any) -> None:
    """Files replaced by a newer CV that no application holds any more."""
    conn.execute(
        """
        DELETE FROM cv_files WHERE is_active = 0 AND NOT EXISTS (
            SELECT 1 FROM company_applications a WHERE a.cv_file_id = cv_files.id
        )
        """
    )


def store_cv_file(user_id: int, data: bytes) -> bool:
    """Make it the current CV file. False when it is not a PDF nor a Word document."""
    kind = detect_document_kind(data)
    if kind not in MIME_TYPES:
        remove_cv_file(user_id)
        return False
    init_persistence_tables()
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE cv_files SET is_active = 0 WHERE user_id = ?"), (int(user_id),))
        conn.execute(
            adapt_sql(
                """
                INSERT INTO cv_files (user_id, sha256, kind, file_data, uploaded_at, is_active)
                VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT (user_id, sha256) DO UPDATE SET is_active = 1, uploaded_at = EXCLUDED.uploaded_at
                """
            ),
            (int(user_id), hashlib.sha256(data).hexdigest(), kind, data, utc_now_iso()),
        )
        delete_unused_cv_files(conn)
    return True


def upload_cv_file(user_id: int, data: bytes) -> dict[str, Any] | None:
    """File chosen by the candidate, without a new analysis."""
    if len(data) > ANALYSIS_JOB_MAX_PDF_BYTES:
        raise CompanyError("cv_file.error.too_large")
    if detect_document_kind(data) not in MIME_TYPES:
        raise CompanyError("cv_file.error.format")
    store_cv_file(user_id, data)
    return current_cv_file(user_id)


def remove_cv_file(user_id: int) -> None:
    """The applications already sent keep their copy until they are withdrawn."""
    init_persistence_tables()
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE cv_files SET is_active = 0 WHERE user_id = ?"), (int(user_id),))
        delete_unused_cv_files(conn)


def current_cv_file(user_id: int) -> dict[str, Any] | None:
    """What the candidate is told about the file, without its content."""
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT id, kind, uploaded_at FROM cv_files WHERE user_id = ? AND is_active = 1"),
            (int(user_id),),
        ).fetchone()
    return dict(row) if row else None


def _content(sql: str, values: tuple[int, ...]) -> tuple[bytes, str]:
    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(adapt_sql(sql), values).fetchone()
    if not row:
        raise CompanyError("cv_file.error.missing", status=404)
    return bytes(row["file_data"]), str(row["kind"])


def read_cv_file(user_id: int) -> tuple[bytes, str]:
    return _content("SELECT file_data, kind FROM cv_files WHERE user_id = ? AND is_active = 1", (int(user_id),))


def read_application_cv(company_id: int, application_id: int) -> tuple[bytes, str]:
    """The file sent with one application to this company."""
    return _content(
        """
        SELECT f.file_data, f.kind FROM company_applications a
        JOIN cv_files f ON f.id = a.cv_file_id AND f.user_id = a.user_id
        WHERE a.id = ? AND a.company_id = ?
        """,
        (int(application_id), int(company_id)),
    )
