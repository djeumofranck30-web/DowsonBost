"""Keys of the outside services (offers, recruiters, e-mails, sign-in), saved and paused in the administration space.

``config.get_secret`` asks ``saved_value`` first, so the whole site follows without a restart. A paused service keeps
its key, but the site acts as if it had none: the other sources take over. The AI services have their own page
(``services.ai_services``). The secrets of the server itself never come here.
"""

from __future__ import annotations

import re
import smtplib
import time
from collections.abc import Callable
from typing import Any, NamedTuple

import requests

from config import get_app_base_url, get_secret, get_server_secret, jwt_secret_is_permanent
from observability import get_logger
from services.saved_keys import CACHE_SEC, KeyChangeError, SavedRow, lock_up, open_up, stamp

logger = get_logger(__name__)
_TIMEOUT = 15


class Field(NamedTuple):
    secret: str
    label: str
    # What a right value looks like.
    shape: str
    # Never sent back to the interface, only its last four characters.
    hidden: bool = True


class Outside(NamedTuple):
    name: str
    group: str
    fields: tuple[Field, ...]
    keys_page: str
    # What the site does with it.
    use: str
    # What changes without it.
    without: str
    # To confirm before saving the key.
    promise: str = ""


OFFERS, RECRUITERS, MAILS, SIGN_IN = "Recherche d’offres", "E-mail des recruteurs", "Envoi des e-mails", "Connexion au site"

SERVICES: dict[str, Outside] = {
    "france_travail": Outside(
        "France Travail", OFFERS,
        (
            Field("FRANCE_TRAVAIL_CLIENT_ID", "Identifiant client", r"\S{10,200}", hidden=False),
            Field("FRANCE_TRAVAIL_CLIENT_SECRET", "Clé secrète", r"\S{20,200}"),
        ),
        "https://francetravail.io",
        "Offres officielles en France. L’application créée chez France Travail doit être abonnée à « Offres d’emploi v2 ».",
        "Les offres de France Travail sont cherchées avec SerpApi s’il a une clé. La collecte de nuit s’arrête.",
    ),
    "serpapi": Outside(
        "SerpApi", OFFERS, (Field("SERPAPI_API_KEY", "Clé", r"[A-Za-z0-9]{32,128}"),),
        "https://serpapi.com/manage-api-key",
        "Lit Google Jobs, Indeed, LinkedIn et Glassdoor.",
        "Google Jobs, Indeed, LinkedIn et Glassdoor ne sont plus cherchés. Les autres sources continuent.",
    ),
    "careerjet": Outside(
        "Careerjet (Optioncarrière)", OFFERS, (Field("CAREERJET_API_KEY", "Clé", r"[A-Za-z0-9_-]{16,100}"),),
        "https://www.optioncarriere.com/partners/api",
        "Offres en France et dans d’autres pays. L’adresse de votre serveur doit être autorisée dans votre compte Careerjet.",
        "Optioncarrière n’est plus cherché. Les autres sources continuent.",
    ),
    "jooble": Outside(
        "Jooble", OFFERS, (Field("JOOBLE_API_KEY", "Clé", r"[0-9A-Fa-f-]{30,40}"),),
        "https://fr.jooble.org/api/about",
        "Offres de Jooble. La clé vaut pour un pays : demandez celle de la France. Un essai compte pour une demande.",
        "Jooble n’est plus cherché. Les autres sources continuent.",
    ),
    "adzuna": Outside(
        "Adzuna", OFFERS,
        (
            Field("ADZUNA_APP_ID", "Application ID", r"[A-Za-z0-9]{6,40}", hidden=False),
            Field("ADZUNA_APP_KEY", "Application key", r"[A-Za-z0-9]{20,100}"),
        ),
        "https://developer.adzuna.com/admin/access_details",
        "Offres d’une vingtaine de pays. Ses conditions demandent une licence pour les montrer derrière une connexion.",
        "Adzuna n’est plus cherché. Les autres sources continuent.",
        promise="J’ai l’accord écrit d’Adzuna pour montrer ses offres aux personnes connectées.",
    ),
    "apify": Outside(
        "Apify", OFFERS, (Field("APIFY_API_TOKEN", "Jeton", r"apify_api_\S{20,200}"),),
        "https://console.apify.com/settings/integrations",
        "Lit JobTeaser, HelloWork, Monster et Talent.com.",
        "JobTeaser n’est plus cherché. Les trois autres passent par SerpApi s’il a une clé.",
    ),
    "hunter": Outside(
        "Hunter", RECRUITERS, (Field("HUNTER_API_KEY", "Clé", r"[A-Za-z0-9]{30,100}"),),
        "https://hunter.io/api-keys",
        "Trouve l’e-mail du recruteur quand l’offre et le site de l’entreprise n’en donnent pas.",
        "L’adresse vient seulement de l’offre ou du site de l’entreprise.",
    ),
    "resend": Outside(
        "Resend", MAILS, (Field("RESEND_API_KEY", "Clé", r"re_\S{15,200}"),),
        "https://resend.com/api-keys", "Envoie les e-mails du site. Passe avant Brevo et la boîte e-mail.",
        "Les e-mails partent par le service suivant qui a une clé.",
    ),
    "brevo": Outside(
        "Brevo", MAILS, (Field("BREVO_API_KEY", "Clé API", r"xkeysib-\S{40,200}"),),
        "https://app.brevo.com/settings/keys/api", "Envoie les e-mails du site. Passe avant la boîte e-mail.",
        "Les e-mails partent par le service suivant qui a une clé.",
    ),
    "smtp": Outside(
        "Boîte e-mail (SMTP)", MAILS,
        (
            Field("SMTP_HOST", "Serveur", r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}", hidden=False),
            Field("SMTP_USER", "Adresse ou identifiant", r"\S{3,200}", hidden=False),
            Field("SMTP_PASSWORD", "Mot de passe d’application", r"[ -~]{4,200}"),
        ),
        "https://myaccount.google.com/apppasswords",
        "Envoie les e-mails du site depuis une boîte comme Gmail. L’adresse d’expédition reste celle du serveur.",
        "Aucun service n’est après elle : il faut une clé Resend ou Brevo.",
    ),
    "google": Outside(
        "Connexion avec Google", SIGN_IN,
        (
            Field("GOOGLE_CLIENT_ID", "ID client", r"\S+\.apps\.googleusercontent\.com", hidden=False),
            Field("GOOGLE_CLIENT_SECRET", "Code secret", r"\S{15,200}"),
        ),
        "https://console.cloud.google.com/apis/credentials",
        "Affiche le bouton « Continuer avec Google ».",
        "Le bouton disparaît. Les candidats qui l’utilisaient passent par « Mot de passe oublié ».",
    ),
}
_OWNER = {field.secret: name for name, one in SERVICES.items() for field in one.fields} | {"ADZUNA_ENABLED": "adzuna"}
# In the order of ``email_service``: the first one that has a key sends.
_MAILERS = ("resend", "brevo", "smtp")

ROW = SavedRow("service_keys", {"keys": {}, "paused": {}})
_away_until = 0.0


def forget() -> None:
    global _away_until
    ROW.forget()
    _away_until = 0.0


# --- What the site asks ---


def saved_value(secret: str) -> str | None:
    """The value to use instead of the one of the server. Empty while the service is paused; None: use the server's."""
    global _away_until
    if time.monotonic() < _away_until:
        return None
    try:
        known = ROW.read()
    except Exception as exc:  # noqa: BLE001 - the site must send its e-mails even when the database is away
        logger.warning("Saved keys not read: %s", type(exc).__name__)
        _away_until = time.monotonic() + CACHE_SEC
        return None
    service = _OWNER[secret]
    if service in known["paused"]:
        return ""
    values = _opened(service, known)
    if values and secret == "ADZUNA_ENABLED":
        return "1"  # confirmed with the key
    return values.get(secret)


def _opened(service: str, known: dict[str, Any]) -> dict[str, str]:
    """What was saved here. Empty when there is nothing, or when it cannot be read any more."""
    one = known["keys"].get(service)
    values = {secret: open_up(secret, locked) for secret, locked in one["locked"].items()} if one else {}
    return values if all(values.values()) else {}


def _server_values(service: str) -> dict[str, str]:
    values = {field.secret: get_server_secret(field.secret) for field in SERVICES[service].fields}
    return values if all(values.values()) else {}


# --- The page of the administrator ---


def _known(service: str) -> Outside:
    if service not in SERVICES:
        raise KeyChangeError("Service inconnu.", status=404)
    return SERVICES[service]


def _in_use(service: str) -> bool:
    if service == "adzuna" and get_secret("ADZUNA_ENABLED", "0").lower() not in ("1", "true", "yes"):
        return False
    return all(get_secret(field.secret) for field in SERVICES[service].fields)


def _hint(service: str, values: dict[str, str]) -> str:
    """What tells one key from another: an address for a mailbox, four characters otherwise."""
    if service == "smtp":
        return values["SMTP_USER"]
    return values[SERVICES[service].fields[-1].secret][-4:]


def for_admin() -> dict[str, Any]:
    known = ROW.read()
    mailer = next((service for service in _MAILERS if _in_use(service)), "")
    services = []
    for service, one in SERVICES.items():
        mine = known["keys"].get(service)
        opened = _opened(service, known)
        values = opened or _server_values(service)
        ready = _in_use(service)
        services.append(
            {
                "id": service, "name": one.name, "group": one.group, "keys_page": one.keys_page,
                "use": one.use, "without": one.without, "promise": one.promise,
                "fields": [
                    {"name": field.secret, "label": field.label, "hidden": field.hidden,
                     "value": "" if field.hidden else values.get(field.secret, "")}
                    for field in one.fields
                ],
                # admin: saved here; server: from the .env file; lost: saved here, unreadable.
                "key": "admin" if opened else "lost" if mine else "server" if values else "",
                "hint": _hint(service, values) if values else "",
                "since": mine["since"] if mine else "", "by": mine["by"] if mine else "",
                # Comes back when the key saved here is removed.
                "server_behind": bool(_server_values(service)),
                "paused": known["paused"].get(service),
                "used": ready and (service not in _MAILERS or service == mailer),
                # Ready, behind another one that sends first.
                "waiting": ready and service in _MAILERS and service != mailer,
                # Without it, no e-mail leaves the site.
                "last_mailer": service == mailer and sum(map(_in_use, _MAILERS)) == 1,
            }
        )
    return {"services": services, "can_save": jwt_secret_is_permanent()}


def clean_values(service: str, given: dict[str, str], agreed: bool = False) -> dict[str, str]:
    """The values without what a copy adds around them. Refused when they are not those of this service."""
    one = _known(service)
    if not jwt_secret_is_permanent():
        raise KeyChangeError("Remplissez d’abord JWT_SECRET sur le serveur : il sert à chiffrer les clés.", status=503)
    if one.promise and not agreed:
        raise KeyChangeError("Cochez d’abord la confirmation demandée.", status=409)
    values = {}
    for field in one.fields:
        value = str(given.get(field.secret) or "").strip().strip("\"'").strip()
        if service == "brevo" and value.startswith("xsmtpsib-"):
            raise KeyChangeError("C’est une clé SMTP de Brevo. Prenez une clé de l’onglet « Clés API », elle commence par xkeysib-.")
        if not value.isascii() or not re.fullmatch(field.shape, value):
            raise KeyChangeError(f"« {field.label} » n’est pas une valeur {one.name} complète. Recopiez-la en entier depuis {one.keys_page}.")
        values[field.secret] = value
    return values


def save_key(service: str, values: dict[str, str], by: str) -> str:
    """``values`` come from ``clean_values``. A pause stays. Returns the line of the journal."""
    line = {"locked": {secret: lock_up(secret, value) for secret, value in values.items()}, **stamp(by)}
    ROW.change(lambda known: known["keys"].update({service: line}))
    end = _hint(service, values)
    return f"{_known(service).name}, {end if service == 'smtp' else f'clé finissant par {end}'}"


def check_removal(service: str) -> str:
    """Name of the service, when its key can go."""
    name = _known(service).name
    if service not in ROW.read()["keys"]:
        raise KeyChangeError("Aucune clé enregistrée ici pour ce service.", status=404)
    return name


def remove_key(service: str) -> str:
    name = check_removal(service)
    alone = not _server_values(service)

    def edit(known: dict[str, Any]) -> None:
        known["keys"].pop(service, None)
        if alone:  # nothing left to hold back
            known["paused"].pop(service, None)

    ROW.change(edit)
    return name


def check_pause(service: str) -> str:
    """Name of the service, when there is a key to hold back or to use again."""
    name = _known(service).name
    if not _opened(service, ROW.read()) and not _server_values(service):
        raise KeyChangeError(f"{name} n’a pas de clé.", status=409)
    return name


def pause(service: str, paused: bool, by: str) -> str:
    """The key stays saved. Returns the line of the journal."""
    name = check_pause(service)
    ROW.change(lambda known: known["paused"].update({service: stamp(by)}) if paused else known["paused"].pop(service, None))
    return f"{name} : {'en pause' if paused else 'de nouveau utilisé'}"


# --- Trial of a key ---


class Trial(NamedTuple):
    # Answers now.
    works: bool
    # Worth saving: the service knows the key, even if there is no credit left.
    usable: bool
    text: str


class _Refused(Exception):
    """The service does not want this key. The text, if any, says what else to check."""


class _Empty(Exception):
    """The key is right, but nothing can be asked before more credit or a new month."""


def try_key(service: str, values: dict[str, str] | None = None) -> Trial:
    """Ask the service something free, or nearly. Never raises, and never repeats what it says of the key."""
    name = _known(service).name
    values = values or _opened(service, ROW.read()) or _server_values(service)
    if not values:
        raise KeyChangeError("Ajoutez d’abord une clé.", status=409)
    try:
        more = _TRIALS[service](values)
    except _Refused as exc:
        return Trial(False, False, f"{name} refuse cette clé. {exc or 'Vérifiez qu’elle est entière et toujours active.'}")
    except _Empty:
        return Trial(False, True, f"La clé est bonne, mais le compte {name} a atteint sa limite.")
    except Exception as exc:  # noqa: BLE001 - its text can hold the address asked, so the key
        logger.warning("Trial of the key of %s failed: %s", service, type(exc).__name__)
        return Trial(False, False, f"{name} ne répond pas pour le moment. Réessayez dans quelques minutes.")
    return Trial(True, True, f"{name} répond, la clé fonctionne. {more}".strip())


def _json(answer: requests.Response, refused: str = "") -> dict[str, Any]:
    if answer.status_code in (400, 401, 403):
        raise _Refused(refused)
    if answer.status_code in (402, 429):
        raise _Empty
    answer.raise_for_status()
    found = answer.json()
    return found if isinstance(found, dict) else {}


def _left(number: Any, what: str) -> str:
    if not isinstance(number, int | float):
        return ""
    if number <= 0:
        raise _Empty
    return f"Il reste {int(number)} {what}."


def _try_france_travail(values: dict[str, str]) -> str:
    from france_travail import SCOPE, TOKEN_URL

    data = {
        "grant_type": "client_credentials", "scope": SCOPE,
        "client_id": values["FRANCE_TRAVAIL_CLIENT_ID"], "client_secret": values["FRANCE_TRAVAIL_CLIENT_SECRET"],
    }
    _json(
        requests.post(TOKEN_URL, data=data, timeout=_TIMEOUT),
        "Vérifiez les deux valeurs, et que votre application est abonnée à « Offres d’emploi v2 ».",
    )
    return ""


def _try_serpapi(values: dict[str, str]) -> str:
    # Free, and not counted in the searches of the month.
    found = _json(requests.get("https://serpapi.com/account.json", params={"api_key": values["SERPAPI_API_KEY"]}, timeout=_TIMEOUT))
    return _left(found.get("total_searches_left"), "recherches")


def _try_careerjet(values: dict[str, str]) -> str:
    from job_providers import DEFAULT_USER_AGENT, resolve_careerjet_user_ip
    from services.job_search import resolve_careerjet_referer

    ip = resolve_careerjet_user_ip(get_secret("CAREERJET_USER_IP", "127.0.0.1"))
    found = _json(
        requests.get(
            "https://search.api.careerjet.net/v4/query", auth=(values["CAREERJET_API_KEY"], ""), timeout=_TIMEOUT,
            params={"locale_code": "fr_FR", "keywords": "assistant", "page_size": 1, "user_ip": ip, "user_agent": DEFAULT_USER_AGENT},
            headers={"Referer": resolve_careerjet_referer(get_secret("CAREERJET_REFERER", "https://localhost/"))},
        ),
        f"Vérifiez aussi que l’adresse de votre serveur ({ip}) est autorisée dans votre compte Careerjet.",
    )
    if str(found.get("type", "")).upper() == "ERROR":
        raise _Refused
    return ""


def _try_jooble(values: dict[str, str]) -> str:
    from job_providers import JOOBLE_API_HOSTS

    _json(
        requests.post(
            f"https://{JOOBLE_API_HOSTS['fr']}/api/{values['JOOBLE_API_KEY']}", timeout=_TIMEOUT,
            json={"keywords": "assistant", "location": "Paris", "page": "1", "ResultOnPage": 1},
        )
    )
    return ""


def _try_adzuna(values: dict[str, str]) -> str:
    params = {"app_id": values["ADZUNA_APP_ID"], "app_key": values["ADZUNA_APP_KEY"], "results_per_page": 1}
    _json(requests.get("https://api.adzuna.com/v1/api/jobs/fr/search/1", params=params, timeout=_TIMEOUT))
    return ""


def _try_apify(values: dict[str, str]) -> str:
    headers = {"Authorization": f"Bearer {values['APIFY_API_TOKEN']}"}
    _json(requests.get("https://api.apify.com/v2/users/me", headers=headers, timeout=_TIMEOUT))
    return ""


def _try_hunter(values: dict[str, str]) -> str:
    found = _json(requests.get("https://api.hunter.io/v2/account", headers={"X-API-KEY": values["HUNTER_API_KEY"]}, timeout=_TIMEOUT))
    asked = (found.get("data") or {}).get("requests") or {}
    count = asked.get("credits") or asked.get("searches") or {}
    if "available" not in count:
        return ""
    return _left(count["available"] - (count.get("used") or 0), "crédits ce mois-ci")


def _try_resend(values: dict[str, str]) -> str:
    headers = {"Authorization": f"Bearer {values['RESEND_API_KEY']}"}
    answer = requests.get("https://api.resend.com/domains", headers=headers, timeout=_TIMEOUT)
    # A key that may only send is refused here, but known: it is all the site needs.
    if answer.status_code != 401 or answer.json().get("name") != "restricted_api_key":
        _json(answer)
    return ""


def _try_brevo(values: dict[str, str]) -> str:
    headers = {"api-key": values["BREVO_API_KEY"], "accept": "application/json"}
    _json(
        requests.get("https://api.brevo.com/v3/account", headers=headers, timeout=_TIMEOUT),
        "Vérifiez qu’elle est entière, et que Brevo n’a pas bloqué l’adresse de votre serveur (Sécurité, IP autorisées).",
    )
    return ""


def _try_smtp(values: dict[str, str]) -> str:
    try:
        with smtplib.SMTP(values["SMTP_HOST"], int(get_secret("SMTP_PORT") or "587"), timeout=_TIMEOUT) as server:
            server.starttls()
            server.login(values["SMTP_USER"], values["SMTP_PASSWORD"])
    except smtplib.SMTPAuthenticationError as exc:
        raise _Refused("Avec Gmail, il faut un mot de passe d’application, pas celui du compte.") from exc
    return ""


def _try_google(values: dict[str, str]) -> str:
    """A code that never existed: Google checks who asks before it looks at the code."""
    from services.google_sign_in import CALLBACK_PATH, TOKEN_URL

    back = f"{get_app_base_url()}{CALLBACK_PATH}"
    data = {
        "grant_type": "authorization_code", "code": "essai", "redirect_uri": back,
        "client_id": values["GOOGLE_CLIENT_ID"], "client_secret": values["GOOGLE_CLIENT_SECRET"],
    }
    answer = requests.post(TOKEN_URL, data=data, timeout=_TIMEOUT)
    error = answer.json().get("error")
    if error == "redirect_uri_mismatch":
        raise _Refused(f"Ajoutez {back} aux adresses de retour autorisées, dans la console de Google.")
    if error != "invalid_grant":
        _json(answer)
    return ""


_TRIALS: dict[str, Callable[[dict[str, str]], str]] = {
    "france_travail": _try_france_travail, "serpapi": _try_serpapi, "careerjet": _try_careerjet, "jooble": _try_jooble,
    "adzuna": _try_adzuna, "apify": _try_apify, "hunter": _try_hunter, "resend": _try_resend, "brevo": _try_brevo,
    "smtp": _try_smtp, "google": _try_google,
}
