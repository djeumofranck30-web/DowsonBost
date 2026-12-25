"""Skill names: one search pattern for all the ways of writing the same skill."""

from __future__ import annotations

import re
from functools import lru_cache

from job_filters import normalize_text

# Same skill on each line. Plurals, hyphens and dots need no entry ("Node.js" is "nodejs").
_SAME = """
javascript, js, ecmascript
typescript, ts
react, react js
vue, vue js
angular, angular js
postgresql, postgres
mongodb, mongo
sql server, mssql
kubernetes, k8s
amazon web services, aws
google cloud, gcp, google cloud platform
microsoft azure, azure
c#, csharp, c sharp
.net, dotnet, dot net
golang, langage go
machine learning, apprentissage automatique
intelligence artificielle, ia, artificial intelligence
ci/cd, integration continue, continuous integration
microsoft office, pack office, ms office, office 365, suite office, microsoft 365, bureautique
word, microsoft word, ms word
excel, microsoft excel, ms excel
powerpoint, microsoft powerpoint, ms powerpoint
gestion de projet, project management, management de projet, conduite de projet
relation client, relation clientele, service client, customer service, accueil client
ressources humaines, rh, human resources
comptabilite, accounting
paie, payroll, gestion de la paie
management, encadrement, gestion d equipe, management d equipe, team management
travail en equipe, esprit d equipe, teamwork
encaissement, tenue de caisse, caisse
reseaux sociaux, social media, community management
referencement naturel, seo
referencement payant, google ads
permis b, permis de conduire b, permis de conduire
sst, sauveteur secouriste du travail
haccp, hygiene alimentaire
conception assistee par ordinateur, cao
dessin assiste par ordinateur, dao
prospection, prospection commerciale
methodes agiles, methode agile, agile, scrum
"""


def _tokens(term: str) -> tuple[str, ...]:
    return tuple(re.findall(r"(?:^\.)?[\w+#]+", normalize_text(term)))


def _singular(word: str) -> str:
    plural = len(word) > 3 and word.isalpha() and word[-1] in "sx" and not word.endswith("ss")
    return word[:-1] if plural else word


def _pattern(tokens: tuple[str, ...]) -> str:
    """"gestion de projet" also finds "gestion de projets", and "node js" finds "node.js"."""
    words = []
    for word in tokens:
        if len(word) > 3 and word.isalpha():
            words.append(re.escape(_singular(word)) + "[sx]?")
        else:
            words.append(re.escape(word))
    return r"[\s\-./'’]*".join(words)


def _groups() -> dict[tuple[str, ...], list[tuple[str, ...]]]:
    groups: dict[tuple[str, ...], list[tuple[str, ...]]] = {}
    for line in _SAME.strip().splitlines():
        names = [_tokens(name) for name in line.split(",")]
        for name in names:
            groups[name] = names
    return groups


_GROUPS = _groups()

# Name stored with an offer -> words looked for in the CV.
LANGUAGES: dict[str, tuple[str, ...]] = {
    "Français": ("francais", "french", "frances", "franzosisch", "francese"),
    "Anglais": ("anglais", "english", "ingles", "englisch", "inglese"),
    "Espagnol": ("espagnol", "spanish", "espanol", "spanisch", "spagnolo", "espanhol"),
    "Allemand": ("allemand", "german", "aleman", "deutsch", "tedesco", "alemao"),
    "Italien": ("italien", "italian", "italiano", "italienisch"),
    "Portugais": ("portugais", "portuguese", "portugues", "portugiesisch", "portoghese"),
    "Néerlandais": ("neerlandais", "dutch", "nederlands", "niederlandisch"),
    "Arabe": ("arabe", "arabic", "arabisch", "arabo"),
    "Chinois": ("chinois", "mandarin", "chinese", "chino", "chinesisch", "cinese"),
    "Russe": ("russe", "russian", "ruso", "russisch", "russo"),
}
_GROUPS.update({(word,): [(w,) for w in words] for words in LANGUAGES.values() for word in words})


@lru_cache(maxsize=4096)
def _search(term: str) -> tuple[tuple[str, ...], re.Pattern[str]] | None:
    """First word of each name, and the full pattern."""
    options = [_tokens(part) for part in re.split(r"\s+ou\s+|\|", term)]
    names = {name: None for option in options if option for name in [option, *_GROUPS.get(option, [])]}
    if not names:
        return None
    # Whole words: "java" is not in "javascript", "c" is not in "c++".
    pattern = re.compile(rf"(?<![a-z0-9])(?:{'|'.join(map(_pattern, names))})(?![a-z0-9+#])")
    return tuple({_singular(name[0]) for name in names}), pattern


def mentions(text: str, term: str) -> bool:
    """Whether normalized text holds the skill, under any of its names. "A ou B" accepts either."""
    search = _search(term)
    if not search:
        return False
    starts, pattern = search
    # Most names are absent: looking for a plain word is far quicker than the pattern.
    return any(start in text for start in starts) and bool(pattern.search(text))
