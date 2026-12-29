"""Help with the internship agreement and the apprenticeship contract, in France.

Elsewhere: an internship agreement without any figure nor article of French law, see ``agreement_abroad``.

A draft to read again and sign, the pay the law asks for at least, and what to do by which date. The site does not
keep what is typed here: the paper is made, then forgotten. The amounts are gathered below, with where they come from.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from latex_engine import compile_latex, flowing_document, tex_escape
from services.companies import CompanyError

# To look at again on 1 January, and each time the minimum wage changes.
CHECKED_ON = "2026-12-28"
# Since 1 December 2026, unchanged on 1 January 2027 (service-public.gouv.fr, F2918).
MINIMUM_WAGE_HOUR = 12.51
MINIMUM_WAGE_MONTH = 1897.35
# 15 % of the hourly ceiling of the social security, 2026 and 2027 (service-public.gouv.fr, F20559).
INTERNSHIP_HOUR = 4.50
# Under two months of 22 days of 7 hours, nothing is due.
INTERNSHIP_FREE_HOURS = 308
INTERNSHIP_MAX_HOURS = 924
# Percentage of the minimum wage by age and year of the contract.
_APPRENTICE = ((18, (27, 39, 55)), (21, (43, 51, 67)), (26, (53, 61, 78)), (200, (100, 100, 100)))
SOURCES = (
    "https://www.service-public.gouv.fr/particuliers/vosdroits/F2918",
    "https://entreprendre.service-public.gouv.fr/vosdroits/F20559",
)


def _day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CompanyError("contract.error.date") from exc


def _working_days(start: date, end: date) -> int:
    """Monday to Friday, both days included. Public holidays are not taken out: the school does it."""
    days = (end - start).days + 1
    return sum(1 for number in range(days) if (start + timedelta(days=number)).weekday() < 5)


def internship(starts_on: str, ends_on: str, weekly_hours: float, *, french: bool = True) -> dict[str, Any]:
    start, end = _day(starts_on), _day(ends_on)
    if not start <= end <= start + timedelta(days=370):
        raise CompanyError("contract.error.date")
    hours = math.floor(_working_days(start, end) * weekly_hours / 5)
    if not french:
        return {"hours": hours, "abroad": True}
    paid = hours > INTERNSHIP_FREE_HOURS
    return {
        "hours": hours,
        "paid": paid,
        "too_long": hours > INTERNSHIP_MAX_HOURS,
        "hourly": INTERNSHIP_HOUR,
        "total": round(hours * INTERNSHIP_HOUR, 2) if paid else 0,
        "monthly": round(weekly_hours * 52 / 12 * INTERNSHIP_HOUR, 2) if paid else 0,
        "checked_on": CHECKED_ON,
    }


def _age(born: date, day: date) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def apprentice(born_on: str, starts_on: str, ends_on: str, first_year: int = 1) -> dict[str, Any]:
    """One line for each period with its own pay: it changes with the year of the contract, and with the birthdays
    at 18, 21 and 26, from the month that follows. ``first_year``: 2 for someone who enters in the second year."""
    born, start, end = _day(born_on), _day(starts_on), _day(ends_on)
    if not (15 <= _age(born, start) <= 70 and start < end <= start + timedelta(days=4 * 366) and 1 <= first_year <= 3):
        raise CompanyError("contract.error.date")
    lines: list[dict[str, Any]] = []
    moment = start
    while moment <= end:
        year = min(3, first_year + _age(start, moment))
        # The month after the birthday.
        reached = _age(born, moment.replace(day=1) - timedelta(days=1)) if moment.day == 1 or lines else _age(born, moment)
        share = next(shares for limit, shares in _APPRENTICE if reached < limit)[year - 1]
        if not lines or lines[-1]["share"] != share or lines[-1]["year"] != year:
            lines.append({"from": moment.isoformat(), "year": year, "share": share,
                          "monthly": round(MINIMUM_WAGE_MONTH * share / 100, 2)})
        next_month = (moment.replace(day=1) + timedelta(days=32)).replace(day=1)
        birthday_of_contract = next(
            (day for number in range(1, 5) if (day := _anniversary(start, number)) > moment), end + timedelta(days=1)
        )
        moment = min(next_month, birthday_of_contract)
    return {"lines": lines, "minimum_wage": MINIMUM_WAGE_MONTH, "checked_on": CHECKED_ON, "minor": _age(born, start) < 18}


def _anniversary(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February
        return day.replace(year=day.year + years, day=28)


def _after_working_days(day: date, count: int) -> date:
    """« Jours ouvrables »: every day but Sunday."""
    while count:
        day += timedelta(days=1)
        count -= day.weekday() != 6
    return day


def steps(kind: str, starts_on: str) -> list[dict[str, str]]:
    """What to do by when. ``key``: text of the interface."""
    start = _day(starts_on)
    if kind == "internship":
        plan = [
            ("tutor", start - timedelta(days=21)), ("agreement", start - timedelta(days=14)),
            ("signed", start - timedelta(days=1)), ("register", start), ("visit", start + timedelta(days=30)),
        ]
    elif kind == "internship_abroad":
        plan = [
            ("tutor", start - timedelta(days=21)), ("agreement", start - timedelta(days=14)),
            ("local_rules", start - timedelta(days=7)), ("signed", start - timedelta(days=1)),
            ("visit", start + timedelta(days=30)),
        ]
    else:
        plan = [
            ("training", start - timedelta(days=30)), ("master", start - timedelta(days=21)),
            ("cerfa", start - timedelta(days=7)), ("declaration", start - timedelta(days=1)),
            ("opco", _after_working_days(start, 5)), ("medical", start + timedelta(days=61)),
        ]
    return [{"key": key, "on": day.isoformat()} for key, day in plan]


# --- The papers -----------------------------------------------------------


def _x(value: Any, empty: str = "........................................") -> str:
    text = str(value if value is not None else "").strip()
    return tex_escape(text) if text else empty


def _french_day(value: str) -> str:
    return f"{_day(value):%d/%m/%Y}" if value else ""


def _title(text: str, under: str) -> str:
    return (
        f"\\begin{{center}}{{\\Large\\bfseries {tex_escape(text)}\\par}}\\vspace{{2mm}}"
        f"{{\\small\\itshape {tex_escape(under)}\\par}}\\end{{center}}\n"
    )


def _section(text: str) -> str:
    return f"\\vspace{{3mm}}{{\\large\\bfseries {tex_escape(text)}\\par}}\\nopagebreak\\hrule\\vspace{{2mm}}\n"


def _facts(pairs: list[tuple[str, Any]]) -> str:
    return "".join(f"\\textbf{{{tex_escape(name)}}} {_x(value)}\\par\n" for name, value in pairs)


def _boxes(names: list[str]) -> str:
    cells = "".join(
        f"\\fbox{{\\begin{{minipage}}[t][24mm][t]{{0.45\\textwidth}}\\small {tex_escape(name)}\\end{{minipage}}}}"
        f"{'\\hfill' if number % 2 == 0 else '\\par\\vspace{2mm}'}\n"
        for number, name in enumerate(names)
    )
    return f"{cells}\\par\n"


def _money(amount: float) -> str:
    return f"{amount:.2f}".replace(".", ",")


def internship_agreement(data: dict[str, str], figures: dict[str, Any]) -> bytes:
    """The mentions of article D124-4 of the education code. What was not filled in stays as dots to write on."""
    pay = (
        f"Gratification de {_money(float(data['pay_hour'].replace(',', '.') or INTERNSHIP_HOUR))} euros par heure de "
        "présence effective, versée à la fin de chaque mois."
        if figures["paid"] or data["pay_hour"]
        else "La durée ne dépasse pas deux mois : aucune gratification n'est obligatoire."
    )
    parts = [
        _title("Convention de stage", "Projet préparé avec DowsonBost, à relire et à compléter avant toute signature."),
        _section("1. Les personnes qui signent"),
        _facts([
            ("Établissement d'enseignement :", data["school"]), ("Adresse :", data["school_address"]),
            ("Enseignant référent :", data["teacher"]), ("Contact :", data["teacher_contact"]),
        ]),
        _facts([
            ("Organisme d'accueil :", data["company"]), ("SIRET :", data["company_number"]),
            ("Adresse et lieu du stage :", data["company_address"]), ("Représenté par :", data["company_person"]),
            ("Tuteur de stage :", data["tutor"]), ("Contact :", data["tutor_contact"]),
        ]),
        _facts([
            ("Stagiaire :", data["student"]), ("Date de naissance :", _french_day(data["born_on"])),
            ("Adresse et contact :", data["student_contact"]),
        ]),
        _section("2. La formation et le stage"),
        _facts([
            ("Intitulé complet de la formation :", data["training"]),
            ("Volume horaire de l'année ou du semestre :", data["training_hours"]),
            ("Activités confiées au stagiaire :", data["missions"]),
            ("Compétences à acquérir ou à développer :", data["skills"]),
        ]),
        _section("3. Les dates et la présence"),
        _facts([
            ("Dates :", f"du {_french_day(data['starts_on'])} au {_french_day(data['ends_on'])}"),
            ("Durée totale de présence estimée :", f"{figures['hours']} heures, jours fériés non déduits"),
            ("Durée hebdomadaire maximale de présence :", f"{data['weekly_hours']} heures"),
            ("Présence la nuit, le dimanche ou un jour férié :", data["special_hours"] or "aucune"),
        ]),
        _section("4. L'encadrement et l'évaluation"),
        tex_escape(
            "L'enseignant référent s'assure du bon déroulement du stage, par des échanges réguliers avec le stagiaire et "
            "le tuteur. Le tuteur accueille le stagiaire, l'accompagne et veille au respect de la convention. Modalités :"
        ),
        f" {_x(data['follow_up'])}\\par\n",
        _section("5. La gratification et les avantages"),
        f"{tex_escape(pay)}\\par\n",
        _facts([("Avantages (restauration, transport, hébergement, frais) :", data["benefits"])]),
        tex_escape(
            "Le stagiaire a accès au restaurant d'entreprise ou aux titres-restaurant, et à la prise en charge des frais de "
            "transport, dans les mêmes conditions que les salariés."
        ) + "\\par\n",
        _section("6. La protection sociale et les accidents"),
        tex_escape(
            "Le stagiaire garde la protection sociale de son statut et bénéficie de la législation sur les accidents du "
            "travail (code de la sécurité sociale, article L412-8). En cas d'accident pendant le stage ou sur le trajet, "
            "l'organisme d'accueil prévient l'établissement sans attendre, pour que la déclaration soit faite dans les "
            "délais. Responsabilité civile du stagiaire (assureur et numéro) :"
        ),
        f" {_x(data['insurance'])}\\par\n",
        _section("7. Les absences, l'interruption et la fin"),
        tex_escape(
            "Le stagiaire peut s'absenter pour les raisons prévues par la loi, notamment grossesse, paternité ou adoption. "
            "Pour un stage de plus de deux mois, il a droit à des congés et autorisations d'absence, fixés ainsi :"
        ),
        f" {_x(data['leave'])}\\par\n",
        tex_escape(
            "Toute difficulté est signalée à l'enseignant référent. L'établissement, l'organisme d'accueil ou le stagiaire "
            "peut suspendre ou arrêter le stage en prévenant les autres par écrit, avec ses raisons. Si le stage est "
            "interrompu pour une raison prévue par la loi, ou parce que la convention n'est pas respectée, l'établissement "
            "valide la partie faite ou propose un autre moyen de validation."
        ) + "\\par\n",
        _section("8. Le règlement intérieur et la confidentialité"),
        tex_escape(
            "Le stagiaire respecte les règles de l'organisme d'accueil qui lui sont remises : horaires, sécurité, "
            "confidentialité. Un stage ne remplace pas un salarié absent et ne sert pas à un emploi permanent. À la fin, "
            "l'organisme d'accueil remet une attestation avec la durée effective et le montant versé."
        ) + "\\par\n",
        _section("9. Les signatures"),
        "\\begin{minipage}{\\textwidth}",
        _boxes(["Pour l'établissement", "L'enseignant référent", "Pour l'organisme d'accueil", "Le tuteur de stage",
                "Le stagiaire", "Son représentant légal, s'il est mineur"]),
        "\\end{minipage}",
    ]
    return compile_latex(flowing_document("\n".join(parts), footer=tex_escape("Projet de convention de stage, à relire avant signature")))


def agreement_abroad(data: dict[str, str], figures: dict[str, Any], country: str) -> bytes:
    """A plain agreement between the three parties. The law of the country completes it: nothing here pretends to."""
    pay = data["pay"] or data["pay_hour"]
    parts = [
        _title("Convention de stage", "Projet préparé avec DowsonBost, à relire et à compléter avant toute signature."),
        _section("1. Les personnes qui signent"),
        _facts([
            ("Établissement d'enseignement :", data["school"]), ("Adresse :", data["school_address"]),
            ("Enseignant référent :", data["teacher"]), ("Contact :", data["teacher_contact"]),
        ]),
        _facts([
            ("Entreprise d'accueil :", data["company"]), ("Numéro d'immatriculation :", data["company_number"]),
            ("Adresse et lieu du stage :", data["company_address"]), ("Représentée par :", data["company_person"]),
            ("Tuteur de stage :", data["tutor"]), ("Contact :", data["tutor_contact"]),
        ]),
        _facts([
            ("Stagiaire :", data["student"]), ("Date de naissance :", _french_day(data["born_on"])),
            ("Adresse et contact :", data["student_contact"]),
        ]),
        _section("2. La formation et le stage"),
        _facts([
            ("Formation suivie :", data["training"]), ("Volume horaire de la formation :", data["training_hours"]),
            ("Missions confiées au stagiaire :", data["missions"]), ("Compétences à acquérir :", data["skills"]),
        ]),
        _section("3. Les dates et la présence"),
        _facts([
            ("Dates :", f"du {_french_day(data['starts_on'])} au {_french_day(data['ends_on'])}"),
            ("Durée totale de présence estimée :", f"{figures['hours']} heures, jours fériés non déduits"),
            ("Présence par semaine :", f"{data['weekly_hours']} heures"),
            ("Présence la nuit, le dimanche ou un jour férié :", data["special_hours"] or "aucune"),
        ]),
        _section("4. Le suivi"),
        tex_escape("L'enseignant référent et le tuteur suivent le stage ensemble et se préviennent de toute difficulté. Modalités :"),
        f" {_x(data['follow_up'])}\\par\n",
        _section("5. L'indemnité et les avantages"),
        _facts([
            ("Indemnité de stage convenue :", pay), ("Avantages (repas, transport, logement, frais) :", data["benefits"]),
        ]),
        _section("6. L'assurance et les accidents"),
        tex_escape("Les signataires vérifient avant le début qui assure le stagiaire en cas d'accident ou de dommage. Assureur et numéro :"),
        f" {_x(data['insurance'])}\\par\n",
        _section("7. Les absences et la fin du stage"),
        _facts([("Congés et absences autorisés :", data["leave"])]),
        tex_escape(
            "L'établissement, l'entreprise ou le stagiaire peut arrêter le stage en prévenant les autres par écrit, avec ses "
            "raisons. À la fin, l'entreprise remet une attestation avec les dates et les missions."
        ) + "\\par\n",
        _section("8. Les règles à respecter"),
        tex_escape(
            f"Le stagiaire respecte les horaires, la sécurité et la confidentialité de l'entreprise. Pays du stage : {country}. "
            "Le droit de ce pays s'applique et passe avant ce texte. À vérifier avant de signer : durée maximale, indemnité "
            "minimale, déclaration ou visa auprès de l'administration du travail."
        ) + "\\par\n",
        _section("9. Les signatures"),
        "\\begin{minipage}{\\textwidth}",
        _boxes(["Pour l'établissement", "L'enseignant référent", "Pour l'entreprise", "Le tuteur de stage",
                "Le stagiaire", "Son représentant légal, s'il est mineur"]),
        "\\end{minipage}",
    ]
    return compile_latex(flowing_document("\n".join(parts), footer=tex_escape("Projet de convention de stage, à relire avant signature")))


def apprenticeship_sheet(data: dict[str, str], figures: dict[str, Any], plan: list[dict[str, str]]) -> bytes:
    """Everything the official form (cerfa 10103) asks for, gathered beforehand. It does not replace the form."""
    pay = [
        f"\\textbf{{{tex_escape(f'À partir du {_french_day(line['from'])}')}}} "
        + tex_escape(f"{line['share']} % du SMIC, soit {_money(line['monthly'])} euros bruts par mois (année {line['year']})")
        + "\\par\n"
        for line in figures["lines"]
    ]
    names = {
        "training": "Inscrire l'apprenti au CFA et signer la convention de formation",
        "master": "Choisir le maître d'apprentissage",
        "cerfa": "Remplir et faire signer le cerfa 10103",
        "declaration": "Faire la déclaration préalable à l'embauche (DPAE)",
        "opco": "Envoyer le contrat et la convention de formation à l'OPCO",
        "medical": "Visite d'information et de prévention (avant l'embauche pour un mineur)",
    }
    parts = [
        _title(
            "Contrat d'apprentissage : fiche de préparation",
            "Les informations à reporter sur le cerfa 10103. Cette fiche ne remplace pas le contrat.",
        ),
        _section("1. L'employeur"),
        _facts([
            ("Nom :", data["company"]), ("SIRET :", data["company_number"]), ("Adresse :", data["company_address"]),
            ("Nombre de salariés :", data["company_size"]), ("Convention collective (IDCC) :", data["company_agreement"]),
            ("Représenté par :", data["company_person"]),
            ("Maître d'apprentissage :", data["tutor"]), ("Contact :", data["tutor_contact"]),
        ]),
        _section("2. L'apprenti"),
        _facts([
            ("Nom et prénom :", data["student"]), ("Date de naissance :", _french_day(data["born_on"])),
            ("Adresse et contact :", data["student_contact"]),
            ("Dernier diplôme préparé et obtenu :", data["student_diploma"]),
            ("Représentant légal, s'il est mineur :", data["guardian"]),
        ]),
        _section("3. La formation"),
        _facts([
            ("CFA :", data["school"]), ("Adresse :", data["school_address"]), ("Diplôme ou titre préparé :", data["training"]),
            ("Volume horaire de la formation :", data["training_hours"]),
        ]),
        _section("4. Le contrat"),
        _facts([
            ("Dates :", f"du {_french_day(data['starts_on'])} au {_french_day(data['ends_on'])}"),
            ("Durée hebdomadaire du travail :", f"{data['weekly_hours']} heures"),
            ("Avantages en nature :", data["benefits"]),
        ]),
        _section("5. Le salaire minimum prévu par la loi"),
        *pay,
        tex_escape(
            f"Calculé avec un SMIC mensuel de {_money(MINIMUM_WAGE_MONTH)} euros pour 35 heures, vérifié le "
            f"{_french_day(CHECKED_ON)}. La convention collective peut prévoir plus. À partir de 21 ans, le salaire minimum "
            "conventionnel s'applique s'il est plus favorable."
        ) + "\\par\n",
        _section("6. Les étapes et leurs dates"),
        *(f"\\textbf{{{_french_day(step['on'])}}} {tex_escape(names[step['key']])}\\par\n" for step in plan),
    ]
    return compile_latex(flowing_document("\n".join(parts), footer=tex_escape("Fiche de préparation, à ne pas envoyer à la place du cerfa")))
