"""Look of the DowsonBost e-mails: one layout, rendered as HTML and as plain text.

Tables and inline styles only: Outlook and Gmail ignore most of the rest.
Every text is escaped here, so callers pass plain text.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from config import get_app_base_url
from i18n import normalize_locale, t

BRAND = "DowsonBost"
# The logo goes here: path of a PNG served by the site, such as "/logo-email.png"
# (white or light, shown 32 px high on the blue band). Empty: the name is written instead.
LOGO_PATH = ""

# Same colours as frontend/src/styles.css.
BACKGROUND, SURFACE, BORDER = "#f6f6f8", "#ffffff", "#e3e4ec"
TEXT, MUTED = "#11163a", "#5a607c"
PRIMARY, PRIMARY_SOFT, BAND = "#2b3ff2", "#e9ecff", "#2231c9"
SUN, SUN_SOFT = "#ffcf4a", "#fff3cf"
FONT = "'Schibsted Grotesk','Segoe UI',Roboto,Helvetica,Arial,sans-serif"


@dataclass(frozen=True)
class Link:
    label: str
    url: str

    @property
    def safe(self) -> bool:
        """Offers come from job boards: only web addresses become links."""
        return self.url.lower().startswith(("https://", "http://"))


@dataclass(frozen=True)
class Item:
    """A line of a list: an offer, an application, an incident."""

    title: str
    detail: str = ""
    badge: str = ""
    link: Link | None = None


def _escape(text: str) -> str:
    """Escaped, and French punctuation never left alone at the start of a line."""
    text = re.sub(r" (?=[:;!?»])|(?<=«) ", "\N{NO-BREAK SPACE}", text)
    return html.escape(text).replace("\n", "<br>")


def _paragraph(text: str, style: str = "") -> str:
    content = _escape(text)
    return f'<p style="margin:0 0 16px;font-size:16px;line-height:1.55;color:{TEXT};{style}">{content}</p>'


def _anchor(link: Link, style: str) -> str:
    return f'<a href="{html.escape(link.url)}" style="{style}">{html.escape(link.label)}</a>'


def _item_html(item: Item) -> str:
    badge = (
        f'<td width="1" valign="top" style="padding:16px 16px 16px 0"><span style="display:inline-block;'
        f"padding:4px 10px;border-radius:999px;background:{SUN_SOFT};color:{TEXT};font-size:14px;"
        f'font-weight:700;white-space:nowrap">{html.escape(item.badge)}</span></td>'
        if item.badge
        else ""
    )
    detail = (
        f'<div style="margin-top:2px;font-size:15px;line-height:1.45;color:{MUTED}">{html.escape(item.detail)}</div>'
        if item.detail
        else ""
    )
    link = (
        f'<div style="margin-top:8px;font-size:15px">'
        f'{_anchor(item.link, f"color:{PRIMARY};font-weight:600;text-decoration:underline")}</div>'
        if item.link and item.link.safe
        else ""
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:0 0 10px;border:1px solid {BORDER};border-radius:12px;border-collapse:separate"><tr>'
        '<td valign="top" style="padding:16px;overflow-wrap:anywhere;word-break:break-word">'
        f'<div style="font-size:16px;line-height:1.4;font-weight:700;color:{TEXT}">{html.escape(item.title)}</div>'
        f"{detail}{link}</td>{badge}</tr></table>"
    )


def _code_html(code: str) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 24px">'
        f'<tr><td align="center" bgcolor="{SUN_SOFT}" style="padding:22px 12px;border-radius:12px;'
        f"background:{SUN_SOFT};font-family:Menlo,Consolas,'Courier New',monospace;font-size:28px;line-height:1.2;"
        f'font-weight:700;letter-spacing:5px;color:{TEXT}">{html.escape(code)}</td></tr></table>'
    )


def _button_html(button: Link, last: bool) -> str:
    style = (
        "display:inline-block;padding:14px 26px;font-size:16px;line-height:1.2;font-weight:700;"
        "color:#ffffff;text-decoration:none;border-radius:12px"
    )
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:24px 0 '
        f'{0 if last else 20}px"><tr><td bgcolor="{PRIMARY}" style="border-radius:12px;background:{PRIMARY};mso-padding-alt:14px 26px">'
        f"{_anchor(button, style)}</td></tr></table>"
    )


def _brand_html() -> str:
    if LOGO_PATH:
        source = html.escape(f"{get_app_base_url()}{LOGO_PATH}")
        return f'<img src="{source}" alt="{BRAND}" height="32" style="display:block;height:32px;width:auto;border:0">'
    return BRAND


def render_email(
    *,
    locale: str,
    heading: str,
    intro: list[str],
    name: str | None = None,
    items: list[Item] | None = None,
    code: str = "",
    after: list[str] | None = None,
    button: Link | None = None,
    note: str = "",
    stop: Link | None = None,
    reason: str = "",
) -> tuple[str, str]:
    """(HTML, plain text) of one e-mail. ``name`` adds the greeting, ``stop`` the unsubscribe link.

    ``reason``: why this person is written to, when it is not because they have an account.
    """
    items, after = items or [], after or []
    if name is not None:
        intro = [t("email.greeting", locale=locale, name=name).replace(" ,", ","), *intro]
    if button and not button.safe:
        button = None
    reason = reason or t("email.reason", locale=locale)

    body = "".join(
        [
            *(_paragraph(text) for text in intro),
            *(_item_html(item) for item in items),
            _code_html(code) if code else "",
            *(_paragraph(text, "margin-top:16px;") for text in after),
            _button_html(button, last=not note) if button else "",
            _paragraph(note, f"font-size:14px;color:{MUTED};margin-bottom:0;") if note else "",
        ]
    )
    stop_html = f"<br>{_anchor(stop, f'color:{MUTED};text-decoration:underline')}" if stop else ""
    page = f"""<!DOCTYPE html>
<html lang="{normalize_locale(locale)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{html.escape(heading)}</title>
<style>@media (max-width:480px) {{ .outer {{ padding:12px 8px !important }} .inner {{ padding:24px 20px !important }} .band {{ padding:16px 20px !important }} }}</style>
</head>
<body style="margin:0;padding:0;background:{BACKGROUND};font-family:{FONT}">
<div style="display:none;max-height:0;overflow:hidden;mso-hide:all">{html.escape(intro[-1])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{BACKGROUND}">
<tr><td class="outer" align="center" style="padding:32px 16px;font-family:{FONT}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;text-align:left">
<tr><td class="band" bgcolor="{BAND}" style="padding:20px 32px;background:{BAND};border-bottom:4px solid {SUN};border-radius:16px 16px 0 0;font-size:22px;line-height:32px;font-weight:800;letter-spacing:-.3px;color:#ffffff">{_brand_html()}</td></tr>
<tr><td class="inner" bgcolor="{SURFACE}" style="padding:32px;background:{SURFACE};border:1px solid {BORDER};border-top:0;border-radius:0 0 16px 16px">
<h1 style="margin:0 0 20px;font-size:24px;line-height:1.25;font-weight:800;letter-spacing:-.3px;color:{TEXT};overflow-wrap:anywhere">{_escape(heading)}</h1>
{body}
</td></tr>
<tr><td align="center" style="padding:20px 24px;font-size:13px;line-height:1.6;color:{MUTED}">{html.escape(reason)}{stop_html}</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""

    lines = [heading, *intro]
    for item in items:
        line = "- " + " · ".join(part for part in (item.title, item.detail, item.badge) if part)
        lines.append(f"{line}\n  {item.link.url}" if item.link and item.link.safe else line)
    lines += [code] if code else []
    lines += after
    lines += [f"{button.label} :\n{button.url}"] if button else []
    lines += [note] if note else []
    lines.append("--\n" + "\n".join([f"{BRAND}. {reason}", *([f"{stop.label} : {stop.url}"] if stop else [])]))
    return page, "\n\n".join(lines) + "\n"
