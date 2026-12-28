"""Companies whose openings are read directly from their recruiting software.

Greenhouse, Lever and SmartRecruiters publish each company's offers at a public
address, without a key. Every entry below answered with recent offers when it
was added (December 2026). Companies change software: when an address stops
answering, the administrators get an alert, and
``python scripts/check_company_boards.py`` lists the ones to fix. The administrators
add others from their space, see ``services/career_sites.py``.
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
    ("helsing", "Helsing"),
    ("ivalua", "Ivalua"),
    ("mirakl", "Mirakl"),
    ("mongodb", "MongoDB"),
    ("ogilvy", "Ogilvy"),
    ("platformsh", "Upsun"),
    ("shifttechnology", "Shift Technology"),
    ("squarepointcapital", "Squarepoint Capital"),
    ("stripe", "Stripe"),
    ("sumup", "SumUp"),
)

LEVER_BOARDS: tuple[tuple[str, str], ...] = (
    ("360learning", "360Learning"),
    ("agicap", "Agicap"),
    ("alice-bob", "Alice & Bob"),
    ("blablacar", "BlaBlaCar"),
    ("brevo", "Brevo"),
    ("cheerz", "Cheerz"),
    ("contentsquare", "Contentsquare"),
    ("doctrine", "Doctrine"),
    ("ekimetrics", "Ekimetrics"),
    ("equativ", "Equativ"),
    ("gojob", "Gojob"),
    ("heetch", "Heetch"),
    ("ippon", "Ippon Technologies"),
    ("malt", "Malt"),
    ("pigment", "Pigment"),
    ("scaleway", "Scaleway"),
    ("swile", "Swile"),
    ("theodo", "Theodo"),
    ("veepee", "Veepee"),
    ("veeva", "Veeva"),
    ("verkor", "Verkor"),
    ("vestiairecollective", "Vestiaire Collective"),
    ("winamax", "Winamax"),
    ("younited", "Younited"),
)

SMARTRECRUITERS_BOARDS: tuple[tuple[str, str], ...] = (
    ("AbbVie", "AbbVie"),
    ("Accor", "Accor"),
    ("AccorHotel", "Accor Hôtels"),
    ("Akuo", "Akuo"),
    ("ALTAREA", "Altarea"),
    ("ALTEN", "Alten"),
    ("Artelia", "Artelia"),
    ("ASSYSTEM", "Assystem"),
    ("AveryDennison", "Avery Dennison"),
    ("Barriere", "Barrière"),
    ("Believe", "Believe"),
    ("BoschGroup", "Bosch"),
    ("Boulanger", "Boulanger"),
    ("BUT2", "But"),
    ("ColiseeFrance", "Colisée"),
    ("Conforama", "Conforama"),
    ("Continental", "Continental"),
    ("Devoteam", "Devoteam"),
    ("ecovadis", "EcoVadis"),
    ("EgisGroup", "Egis"),
    ("Eurofins", "Eurofins France"),
    ("HMGroup", "H&M"),
    ("Inetum2", "Inetum"),
    ("KaufmanBroad", "Kaufman & Broad"),
    ("KIABI", "Kiabi"),
    ("Lesaffre", "Lesaffre"),
    ("LouvreHotelsGroup", "Louvre Hotels Group"),
    ("MAZARS", "Forvis Mazars"),
    ("Nexity", "Nexity"),
    ("NielsenIQ", "NielsenIQ"),
    ("OCTOTechnology", "OCTO Technology"),
    ("Primark", "Primark"),
    ("REXEL1", "Rexel"),
    ("Rituals1", "Rituals"),
    ("Scalian", "Scalian"),
    ("SGS", "SGS"),
    ("Sia", "Sia"),
    ("SIXT", "Sixt"),
    ("SMCP", "SMCP"),
    ("Socotec", "Socotec"),
    ("Sogetrel", "Sogetrel"),
    ("somfygroup", "Somfy"),
    ("SopraSteria1", "Sopra Steria"),
    ("Talan", "Talan"),
    ("Ubisoft2", "Ubisoft"),
    ("Veolia", "Veolia"),
    ("Vetoquinol", "Vetoquinol"),
    ("Wabtec", "Wabtec"),
    ("Wavestone1", "Wavestone"),
)


def direct_board_companies() -> frozenset[str]:
    """Names of the companies read directly, so Google is not asked about them."""
    return frozenset(
        name for boards in (GREENHOUSE_BOARDS, LEVER_BOARDS, SMARTRECRUITERS_BOARDS) for _id, name in boards
    )
