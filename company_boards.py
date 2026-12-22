"""Companies whose openings are read directly from their recruiting software.

Greenhouse, Lever and SmartRecruiters publish each company's offers at a public
address, without a key. Every entry below answered with recent offers when it
was added (December 2026). Companies change software: when an address stops
answering, the administrators get an alert, and
``python scripts/check_company_boards.py`` lists the ones to fix.
"""

from __future__ import annotations

# (identifier in the public address, company name). Names also present in
# ``priority_employers`` are spelled the same way there.
GREENHOUSE_BOARDS: tuple[tuple[str, str], ...] = (
    ("airbnb", "Airbnb"),
    ("algolia", "Algolia"),
    ("anthropic", "Anthropic"),
    ("artefact", "Artefact"),
    ("celonis", "Celonis"),
    ("contentful", "Contentful"),
    ("dashlane", "Dashlane"),
    ("databricks", "Databricks"),
    ("datadog", "Datadog"),
    ("dataiku", "Dataiku"),
    ("decathlongroup", "Decathlon"),
    ("deliveroo", "Deliveroo"),
    ("figma", "Figma"),
    ("gitlab", "GitLab"),
    ("hellofresh", "HelloFresh"),
    ("ivalua", "Ivalua"),
    ("mirakl", "Mirakl"),
    ("mongodb", "MongoDB"),
    ("platformsh", "Upsun"),
    ("shifttechnology", "Shift Technology"),
    ("stripe", "Stripe"),
)

LEVER_BOARDS: tuple[tuple[str, str], ...] = (
    ("agicap", "Agicap"),
    ("blablacar", "BlaBlaCar"),
    ("brevo", "Brevo"),
    ("contentsquare", "Contentsquare"),
    ("ekimetrics", "Ekimetrics"),
    ("equativ", "Equativ"),
    ("gojob", "Gojob"),
    ("heetch", "Heetch"),
    ("malt", "Malt"),
    ("scaleway", "Scaleway"),
    ("swile", "Swile"),
    ("theodo", "Theodo"),
    ("veepee", "Veepee"),
    ("veeva", "Veeva"),
    ("vestiairecollective", "Vestiaire Collective"),
    ("winamax", "Winamax"),
    ("younited", "Younited"),
)

SMARTRECRUITERS_BOARDS: tuple[tuple[str, str], ...] = (
    ("Accor", "Accor"),
    ("Akuo", "Akuo"),
    ("ALTEN", "Alten"),
    ("Artelia", "Artelia"),
    ("ASSYSTEM", "Assystem"),
    ("Believe", "Believe"),
    ("BoschGroup", "Bosch"),
    ("ColiseeFrance", "Colisée"),
    ("Continental", "Continental"),
    ("Devoteam", "Devoteam"),
    ("ecovadis", "EcoVadis"),
    ("EgisGroup", "Egis"),
    ("Eurofins", "Eurofins France"),
    ("HMGroup", "H&M"),
    ("KIABI", "Kiabi"),
    ("Nexity", "Nexity"),
    ("OCTOTechnology", "OCTO Technology"),
    ("Primark", "Primark"),
    ("SGS", "SGS"),
    ("SMCP", "SMCP"),
    ("Socotec", "Socotec"),
    ("somfygroup", "Somfy"),
    ("Talan", "Talan"),
    ("Ubisoft2", "Ubisoft"),
    ("Veolia", "Veolia"),
    ("Vetoquinol", "Vetoquinol"),
    ("Wabtec", "Wabtec"),
)


def direct_board_companies() -> frozenset[str]:
    """Names of the companies read directly, so Google is not asked about them."""
    return frozenset(
        name for boards in (GREENHOUSE_BOARDS, LEVER_BOARDS, SMARTRECRUITERS_BOARDS) for _id, name in boards
    )
