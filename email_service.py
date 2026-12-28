"""Transactional e-mails: alerts, welcome, password reset, applications."""

from __future__ import annotations

import base64
import html
import smtplib
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, parseaddr
from typing import Any

import requests

from config import get_app_base_url, get_secret
from email_layout import Item, Link, render_email
from i18n import get_locale, t

BREVO_SMTP_URL = "https://api.brevo.com/v3/smtp/email"


def _get_secret(name: str) -> str:
    return get_secret(name, "")


def _parse_mailbox(value: str) -> tuple[str, str]:
    name, email = parseaddr((value or "").strip())
    return name.strip(), email.strip()


def _from_header() -> str:
    raw = (
        _get_secret("EMAIL_FROM")
        or _get_secret("SMTP_FROM")
        or _get_secret("SMTP_USER")
        or "DowsonBost"
    )
    name, email = _parse_mailbox(raw)
    if not email or "@" not in email:
        fallback = _get_secret("SMTP_USER")
        name, email = _parse_mailbox(fallback)
    if not email or "@" not in email:
        return raw
    return formataddr((name or "DowsonBost", email))


def _from_email() -> str:
    _, email = _parse_mailbox(_from_header())
    return email


def _identity_header(from_email: str | None, from_name: str | None) -> str | None:
    """Build a From header for the logged-in candidate, if an address is present."""
    email = str(from_email or "").strip()
    if not email or "@" not in email:
        return None
    name = str(from_name or "").strip() or email.split("@", 1)[0]
    return formataddr((name, email))


# Identifiers given by the e-mail service to the messages of the current ``sent_message_ids`` block.
_message_ids: ContextVar[list[str] | None] = ContextVar("sent_message_ids", default=None)


@contextmanager
def sent_message_ids() -> Iterator[list[str]]:
    """The list fills up with the messages sent meanwhile: « brevo:… » or « resend:… »."""
    ids: list[str] = []
    token = _message_ids.set(ids)
    try:
        yield ids
    finally:
        _message_ids.reset(token)


def _keep_message_id(provider: str, response: requests.Response, field: str) -> None:
    ids = _message_ids.get()
    if ids is None:
        return
    try:
        number = str(response.json().get(field) or "").strip()
    except (ValueError, AttributeError):
        return
    if number:
        ids.append(f"{provider}:{number}")


def email_configured() -> bool:
    if _get_secret("RESEND_API_KEY") or _get_secret("BREVO_API_KEY"):
        return True
    return bool(
        _get_secret("SMTP_HOST")
        and _get_secret("SMTP_USER")
        and _get_secret("SMTP_PASSWORD")
    )


def _attachment_bytes(content: str | bytes) -> bytes:
    if isinstance(content, bytes):
        return content
    return content.encode("utf-8")


def _send_via_resend(
    *,
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
    attachments: list[tuple[str, str | bytes, str]],
    reply_to: str | None,
    locale: str,
    from_email: str | None = None,
    from_name: str | None = None,
) -> tuple[bool, str]:
    key = _get_secret("RESEND_API_KEY")
    platform_name, platform_email = _parse_mailbox(_from_header())
    display_name = str(from_name or "").strip() or platform_name or "DowsonBost"
    payload: dict[str, Any] = {
        "from": formataddr((display_name, platform_email)) if platform_email else _from_header(),
        "to": [to_email],
        "subject": subject,
        "html": html_body or None,
        "text": text_body or t("email.text_fallback", locale=locale),
    }
    if not html_body:
        payload.pop("html", None)
    reply = (reply_to or from_email or "").strip()
    if reply:
        payload["reply_to"] = reply
    if attachments:
        payload["attachments"] = [
            {
                "filename": filename,
                "content": base64.b64encode(_attachment_bytes(content)).decode("ascii"),
            }
            for filename, content, _mime in attachments
        ]
    try:
        response = requests.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json={k: v for k, v in payload.items() if v is not None},
            timeout=30,
        )
    except requests.RequestException as exc:
        return False, str(exc)
    if response.status_code >= 400:
        return False, f"Resend {response.status_code}: {response.text[:200]}"
    _keep_message_id("resend", response, "id")
    return True, t("email.sent_resend", locale=locale)


def _send_via_brevo(
    *,
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
    attachments: list[tuple[str, str | bytes, str]],
    reply_to: str | None,
    locale: str,
    from_email: str | None = None,
    from_name: str | None = None,
) -> tuple[bool, str]:
    key = _get_secret("BREVO_API_KEY")
    platform_name, platform_email = _parse_mailbox(_from_header())
    if not platform_email:
        return False, t("email.not_configured", locale=locale)
    display_name = str(from_name or "").strip() or platform_name or "DowsonBost"
    payload: dict[str, Any] = {
        "sender": {"name": display_name, "email": platform_email},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": text_body or t("email.text_fallback", locale=locale),
    }
    if html_body:
        payload["htmlContent"] = html_body
    reply = (reply_to or from_email or "").strip()
    if reply:
        payload["replyTo"] = {"email": reply, "name": display_name}
    if attachments:
        payload["attachment"] = [
            {
                "name": filename,
                "content": base64.b64encode(_attachment_bytes(content)).decode("ascii"),
            }
            for filename, content, _mime in attachments
        ]
    try:
        response = requests.post(
            BREVO_SMTP_URL,
            headers={
                "accept": "application/json",
                "content-type": "application/json",
                "api-key": key,
            },
            json=payload,
            timeout=30,
        )
    except requests.RequestException as exc:
        return False, str(exc)
    if response.status_code >= 400:
        return False, f"Brevo {response.status_code}: {response.text[:200]}"
    _keep_message_id("brevo", response, "messageId")
    return True, t("email.sent_brevo", locale=locale)


def _send_via_smtp(
    *,
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
    attachments: list[tuple[str, str | bytes, str]],
    reply_to: str | None,
    locale: str,
    from_email: str | None = None,
    from_name: str | None = None,
) -> tuple[bool, str]:
    smtp_host = _get_secret("SMTP_HOST")
    smtp_port = int(_get_secret("SMTP_PORT") or "587")
    smtp_user = _get_secret("SMTP_USER")
    smtp_password = _get_secret("SMTP_PASSWORD")
    platform_header = _from_header()
    envelope = _from_email() or smtp_user
    if not smtp_host or not smtp_user:
        return False, t("email.not_configured", locale=locale)

    candidate_header = _identity_header(from_email, from_name)
    reply = (reply_to or from_email or "").strip() or None
    candidate_mailbox = (_parse_mailbox(candidate_header or "")[1] or "").lower()
    platform_mailbox = (_parse_mailbox(platform_header)[1] or "").lower()
    # Gmail/SMTP will not send as another person's mailbox. Trying it first
    # often hangs until timeout, so the click looks like it did nothing.
    can_send_as_candidate = bool(
        candidate_mailbox and platform_mailbox and candidate_mailbox == platform_mailbox
    )
    if can_send_as_candidate and candidate_header:
        display_from = candidate_header
    elif from_name and (_from_email() or smtp_user):
        display_from = formataddr(
            (str(from_name).strip(), _from_email() or smtp_user)
        )
    else:
        display_from = platform_header

    def _build(display_from: str) -> MIMEMultipart:
        if attachments:
            message: MIMEMultipart = MIMEMultipart("mixed")
            body_part = MIMEMultipart("alternative")
            body_part.attach(
                MIMEText(text_body or t("email.text_fallback", locale=locale), "plain", "utf-8")
            )
            if html_body:
                body_part.attach(MIMEText(html_body, "html", "utf-8"))
            message.attach(body_part)
            for filename, content, mime in attachments:
                raw = _attachment_bytes(content)
                if (mime or "").startswith("application/pdf") or str(filename).lower().endswith(".pdf"):
                    part = MIMEApplication(raw, _subtype="pdf")
                    part.add_header("Content-Disposition", "attachment", filename=filename)
                else:
                    part = MIMEText(raw.decode("utf-8"), "plain", "utf-8")
                    part.add_header("Content-Disposition", f'attachment; filename="{filename}"')
                message.attach(part)
        else:
            message = MIMEMultipart("alternative")
            message.attach(
                MIMEText(text_body or t("email.text_fallback", locale=locale), "plain", "utf-8")
            )
            if html_body:
                message.attach(MIMEText(html_body, "html", "utf-8"))
        message["Subject"] = subject
        message["From"] = display_from
        message["To"] = to_email
        if reply:
            message["Reply-To"] = reply
        return message

    def _transmit(display_from: str) -> None:
        message = _build(display_from)
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.starttls()
            if smtp_password:
                server.login(smtp_user, smtp_password)
            server.sendmail(envelope, [to_email], message.as_string())

    try:
        _transmit(display_from)
        return True, t("email.sent_smtp", locale=locale)
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        if display_from != platform_header:
            try:
                _transmit(platform_header)
                return True, t("email.sent_smtp", locale=locale)
            except (smtplib.SMTPException, OSError, TimeoutError) as retry_exc:
                return False, str(retry_exc)
        return False, str(exc)


def _deliver_email(to_email: str, subject: str, **options: Any) -> tuple[bool, str]:
    sent, detail = _send(to_email, subject, **options)
    if not sent and email_configured():
        from services.incident_alerts import record_email_failure

        record_email_failure(detail)
    return sent, detail


def _send(
    to_email: str,
    subject: str,
    *,
    html_body: str = "",
    text_body: str = "",
    attachments: list[tuple[str, str | bytes, str]] | None = None,
    reply_to: str | None = None,
    from_email: str | None = None,
    from_name: str | None = None,
    locale: str = "fr",
) -> tuple[bool, str]:
    files = attachments or []
    kwargs = {
        "to_email": to_email,
        "subject": subject,
        "html_body": html_body,
        "text_body": text_body,
        "attachments": files,
        "reply_to": reply_to,
        "from_email": from_email,
        "from_name": from_name,
        "locale": locale,
    }
    if _get_secret("RESEND_API_KEY"):
        return _send_via_resend(**kwargs)
    if _get_secret("BREVO_API_KEY"):
        return _send_via_brevo(**kwargs)
    if _get_secret("SMTP_HOST") and _get_secret("SMTP_USER"):
        return _send_via_smtp(**kwargs)
    return False, t("email.not_configured", locale=locale)


def _heading(subject: str) -> str:
    """The subject as a title: the brand is already on the band above it."""
    return subject.removeprefix("[DowsonBost]").strip()


def stop_link(locale: str) -> Link:
    """Link to the alert settings, at the foot of every e-mail the candidate can turn off."""
    return Link(t("email.company_offers_stop", locale=locale), f"{get_app_base_url()}/alertes")


def build_followup_email(
    user_name: str,
    applications: list[dict[str, Any]],
    *,
    locale: str,
    app_url: str,
) -> tuple[str, str]:
    """(HTML, text) reminder listing ``{"job", "days"}`` applications, ten at most."""
    return render_email(
        locale=locale,
        heading=t("email.followup_heading", locale=locale),
        name=user_name,
        intro=[t("email.followup_intro", locale=locale, count=len(applications))],
        items=[
            Item(
                str(entry["job"].get("title") or t("email.default_job", locale=locale)),
                " · ".join(
                    part
                    for part in (
                        str(entry["job"].get("company") or ""),
                        t("email.followup_since", locale=locale, days=entry["days"]),
                    )
                    if part
                ),
            )
            for entry in applications[:10]
        ],
        button=Link(t("email.followup_link", locale=locale), app_url),
        stop=stop_link(locale),
    )


def build_alert_email(
    user_name: str,
    target_title: str,
    offers: list[dict[str, Any]],
    *,
    locale: str | None = None,
    app_url: str = "",
) -> tuple[str, str]:
    """(HTML, text) of the new offers. ``app_url``: page opened by the button, the site by default."""
    lang = locale or get_locale()
    items = []
    for entry in offers:
        job = entry.get("job") or {}
        items.append(
            Item(
                str(job.get("title") or t("email.default_job", locale=lang)),
                str(job.get("company") or ""),
                f"{entry.get('score', 0)}/100",
                Link(t("email.view_offer", locale=lang), str(job.get("url") or "").strip()),
            )
        )
    return render_email(
        locale=lang,
        heading=t("email.alert_heading", locale=lang),
        name=user_name,
        intro=[t("email.intro", locale=lang, title=target_title)],
        items=items or [Item(t("email.no_offers", locale=lang))],
        button=Link(t("email.alert_button", locale=lang), app_url or get_app_base_url()),
        stop=stop_link(lang),
    )


def send_alert_email(
    to_email: str,
    subject: str,
    html_body: str,
    *,
    text_body: str = "",
    locale: str | None = None,
) -> tuple[bool, str]:
    """Send alert email via Gmail SMTP, Brevo or Resend."""
    lang = locale or get_locale()
    return _deliver_email(
        to_email,
        subject,
        html_body=html_body,
        text_body=text_body,
        locale=lang,
    )


def maybe_send_analysis_alert(
    user_email: str,
    user_name: str,
    target_title: str,
    offers: list[dict[str, Any]],
    settings: dict[str, Any],
    *,
    locale: str | None = None,
) -> tuple[bool, str]:
    """Send alert if enabled and offers meet minimum score (``offers``: best first)."""
    lang = locale or get_locale()
    if not settings.get("email_alerts_enabled"):
        return False, t("email.alerts_disabled", locale=lang)
    if not email_configured():
        return False, t("email.service_not_configured", locale=lang)
    min_score = int(settings.get("alert_min_score", 70))
    filtered = [o for o in offers if int(o.get("score", 0)) >= min_score]
    try:
        daily_limit = max(1, min(50, int(settings.get("auto_search_daily_limit") or 10)))
    except (TypeError, ValueError):
        daily_limit = 10
    filtered = filtered[:daily_limit]
    if not filtered:
        return False, t("email.below_threshold", locale=lang)
    subject = t(
        "email.subject",
        locale=lang,
        count=len(filtered),
        title=target_title,
    )
    html_body, text_body = build_alert_email(user_name, target_title, filtered, locale=lang)
    return send_alert_email(user_email, subject, html_body, text_body=text_body, locale=lang)


def _plain_to_simple_html(text: str) -> str:
    """Turn a short plain-text mail into readable HTML paragraphs.

    Applications are personal letters to a recruiter: they stay plain on purpose,
    without the DowsonBost layout, which would read as advertising (and as spam).
    """
    blocks = [
        html.escape(part.strip())
        for part in (text or "").replace("\r\n", "\n").split("\n\n")
        if part.strip()
    ]
    if not blocks:
        return ""
    inner = "".join(
        f"<p style='margin:0 0 14px 0;line-height:1.55;font-size:15px;'>"
        f"{block.replace(chr(10), '<br>')}</p>"
        for block in blocks
    )
    return (
        "<html><body style=\"font-family:Georgia,'Times New Roman',serif;"
        f'color:#111827;background:#ffffff;padding:4px 2px;">{inner}</body></html>'
    )


def send_application_email(
    to_email: str,
    subject: str,
    body_text: str,
    *,
    attachments: list[tuple[str, str | bytes, str]] | None = None,
    reply_to: str | None = None,
    from_email: str | None = None,
    from_name: str | None = None,
    locale: str | None = None,
) -> tuple[bool, str]:
    """Send a job application e-mail from the candidate's address when possible."""
    lang = locale or get_locale()
    sender = str(from_email or "").strip() or None
    ok, detail = _deliver_email(
        to_email,
        subject,
        html_body=_plain_to_simple_html(body_text),
        text_body=body_text,
        attachments=attachments,
        reply_to=reply_to or sender,
        from_email=sender,
        from_name=from_name,
        locale=lang,
    )
    if ok:
        return True, t("email.application_sent", locale=lang)
    return False, detail


def send_password_reset_code_email(
    user_email: str, code: str, *, locale: str | None = None
) -> tuple[bool, str]:
    """Send a short-lived 8-character password reset code."""
    return _send_code_email("reset_code", user_email, code, locale)


def send_email_confirmation_code(
    user_email: str, code: str, *, locale: str | None = None
) -> tuple[bool, str]:
    """Send the code that proves a new account owns its address."""
    return _send_code_email("confirm_code", user_email, code, locale)


def send_email_change_code(user_email: str, code: str, *, locale: str | None = None) -> tuple[bool, str]:
    """Send a code needed to change the address of an account."""
    return _send_code_email("change_code", user_email, code, locale)


def send_school_code(user_email: str, code: str, *, locale: str | None = None) -> tuple[bool, str]:
    """Send the code that proves that a student has an address of the school."""
    return _send_code_email("school_code", user_email, code, locale)


def _send_code_email(kind: str, user_email: str, code: str, locale: str | None) -> tuple[bool, str]:
    """``kind`` selects the ``email.<kind>_*`` texts."""
    lang = locale or get_locale()
    if not email_configured():
        return False, t("email.service_not_configured", locale=lang)
    subject = t(f"email.{kind}_subject", locale=lang)
    html_body, text_body = render_email(
        locale=lang,
        heading=_heading(subject),
        intro=[t(f"email.{kind}_intro", locale=lang)],
        code=str(code or "").strip().upper(),
        after=[t(f"email.{kind}_ttl", locale=lang)],
        note=t(f"email.{kind}_footer", locale=lang),
    )
    return send_alert_email(
        user_email, subject, html_body, text_body=text_body, locale=lang
    )


def send_password_reset_email(user_email: str, reset_url: str, *, locale: str | None = None) -> tuple[bool, str]:
    """Send password reset link."""
    lang = locale or get_locale()
    if not email_configured():
        return False, t("email.service_not_configured", locale=lang)
    subject = t("email.reset_subject", locale=lang)
    html_body, text_body = render_email(
        locale=lang,
        heading=_heading(subject),
        intro=[t("email.reset_intro", locale=lang)],
        button=Link(t("email.reset_button", locale=lang), reset_url),
        note=t("email.reset_footer", locale=lang),
    )
    return send_alert_email(user_email, subject, html_body, text_body=text_body, locale=lang)


def send_application_confirmation_email(
    user_email: str,
    user_name: str,
    job: dict[str, Any],
    *,
    method: str = "manual",
    recruiter_email: str | None = None,
    locale: str | None = None,
) -> tuple[bool, str]:
    """Send the candidate a confirmation that their application was recorded."""
    lang = locale or get_locale()
    if not user_email:
        return False, t("email.service_not_configured", locale=lang)
    if not email_configured():
        return False, t("email.service_not_configured", locale=lang)

    title = str(job.get("title") or t("email.default_job", locale=lang)).strip()
    company = str(job.get("company") or "").strip()
    job_url = str(job.get("url") or job.get("apply_url") or "").strip()
    if method == "email" and recruiter_email:
        method_text = t("email.apply_confirm_method_email", locale=lang, email=recruiter_email)
    elif method in {"external_prepared", "auto_prepared"}:
        method_text = t("email.apply_confirm_method_prepared", locale=lang)
    else:
        method_text = t("email.apply_confirm_method_manual", locale=lang)

    subject = t("email.apply_confirm_subject", locale=lang, title=title)
    html_body, text_body = render_email(
        locale=lang,
        heading=_heading(subject),
        name=user_name or user_email,
        intro=[t("email.apply_confirm_intro", locale=lang)],
        items=[
            Item(
                t("email.apply_confirm_job", locale=lang, title=title),
                t("email.apply_confirm_company", locale=lang, company=company) if company else "",
                link=Link(t("email.apply_confirm_view", locale=lang), job_url),
            )
        ],
        after=[method_text],
        button=Link(t("email.followup_link", locale=lang), f"{get_app_base_url()}/candidatures"),
    )
    return send_alert_email(user_email, subject, html_body, text_body=text_body, locale=lang)
