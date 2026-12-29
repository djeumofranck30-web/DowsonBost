# DowsonBost

Plateforme de recherche d'emploi et matching CV par intelligence artificielle.

## Fonctionnalités

- Connexion / inscription avec profil de recherche, ou avec Google pour les candidats
- Double authentification pour les entreprises et l'administrateur
- Analyse de CV (PDF) et matching ATS avec les offres
- Tableau de bord candidatures et historique
- Pour les candidats : temps de trajet, offres accessibles, simulation d'entretien, métiers proches, import LinkedIn,
  suivi de la période d'essai, parrainage
- Extension de navigateur (`frontend/extension/`), donnée par la page `/extension` avec l'adresse du site ; le même
  code sert au bouton à glisser dans les favoris
- Recherche automatique planifiée (cron)
- API REST (`api/main.py`)
- Espace administrateur (`/dashboard`) : comptes, journal d'activité, alertes incidents (analyse, quota IA, blocage), tokens IA

## Lancer l'application

L'interface est en React (Vite + TypeScript) dans `frontend/` et parle à l'API
FastAPI. En local, sans `DATABASE_URL`, l'API utilise SQLite. Les scripts lisent
le fichier `.env` à la racine (voir `deploy/.env.example`).

Les CV et les lettres de motivation sont composés en LaTeX (`latex_engine.py`) : il faut
`pdflatex` avec la police Latin Modern, et `xelatex` avec les polices Noto pour les autres alphabets. Les images Docker les contiennent. En local :
`apt install texlive-latex-base lmodern texlive-xetex fonts-noto-core fonts-noto-cjk` (Linux), MacTeX (macOS) ou MiKTeX (Windows).

```bash
pip install -r requirements.txt
python scripts/run_api.py                   # API sur :8000
python scripts/run_analysis_worker.py       # analyses de CV (autre terminal)
cd frontend && npm install && npm run dev   # interface sur http://localhost:5173
npm test                                    # tests de l'interface
```

## API REST

```bash
pip install -r requirements.txt
python scripts/run_api.py
```

Documentation : http://localhost:8000/docs

Routes utiles pour l'UI :

- `POST /auth/login` — jeton JWT + profil (428 : il faut aussi le code du téléphone, champ `otp`)
- `POST /auth/google/start`, puis `/auth/google/return` — connexion avec Google
- `/me/two-factor` et `/api/admin/two-factor` — double authentification
- `GET /me/workspace` — profil, analyses, compteur candidatures (1 aller-retour)
- `GET /analyses/{id}/dashboard` — cartes d'offres
- `POST /results/{id}/analysis` — rapport détaillé d'une offre (écrit par l'IA à la première ouverture)
- `POST /applications` — suivi de candidature
- `POST /hunter/email` — e-mail recruteur
- `GET /company/team`, `POST /company/team/invitations`, `POST /auth/join-company` — recruteurs d'une entreprise (`services/company_team.py`)
- `GET /companies/{id}` — page publique d'une entreprise validée, sans connexion
- `GET /public-offers/{id}` — une offre en ligne, sans connexion
- `POST /reports` — signaler une offre, une page ou un message (`services/reports.py`), sans connexion sauf pour un message
- `POST /company-offers/{id}/view` — compte une vue de l'offre, sans connexion ni donnée personnelle

Hors de `/api` : `/emplois/{id}-{titre}` (page d'une offre, avec les données `JobPosting` de
Google), `/sitemap.xml` et `/robots.txt`. Voir `services/offer_pages.py`.

## Espace administrateur

URL : `https://VOTRE_DOMAINE/dashboard`

Ajoutez **l'e-mail et le mot de passe admin** dans le fichier `.env` du serveur. Seuls ces identifiants ouvrent le dashboard :

```bash
ADMIN_EMAIL=vous@votre-domaine.com
ADMIN_PASSWORD='$2b$12$...hash-bcrypt...'
```

Ne mettez pas le mot de passe en clair : générez son hash bcrypt avec
`python scripts/hash_admin_password.py` et collez le résultat dans
`ADMIN_PASSWORD`, **entre apostrophes** (sinon Docker Compose remplace les `$` du hash). Un mot de passe en clair fonctionne encore, mais un
avertissement est journalisé.

Définissez aussi `JWT_SECRET` (au moins
32 caractères aléatoires, par exemple
`python -c "import secrets; print(secrets.token_urlsafe(48))"`). Une valeur
trop courte ou d'exemple est refusée ; sans valeur, une clé aléatoire est
générée à chaque démarrage.

Plusieurs administrateurs :

```bash
ADMIN_EMAILS=["vous@domaine.com", "autre@domaine.com"]
ADMIN_PASSWORDS='["$2b$12$...hash-1...", "$2b$12$...hash-2..."]'
```

Ce mot de passe admin est indépendant des comptes candidats. Après modification de `.env`, relancez avec `docker compose up -d`.

Depuis ce tableau de bord vous pouvez consulter tous les comptes inscrits, suivre **chaque action candidate** (inscription, connexion, analyse, candidature, support), être **notifié dans le compte admin** dès qu'un candidat bloque (échec d'analyse, limite IA, SerpAPI, candidature), bloquer un compte ou le supprimer. Quand une page plante pour un compte (erreur du serveur, ou page arrêtée dans son navigateur), une carte **Panne** donne le compte, la page, l'heure et le nombre de fois, avec de quoi écrire à la personne, couper la fonction et copier le détail technique (`services/account_failures.py`). Le panneau **Configuration & tests** est aussi réservé à cet espace.

**Bloquer un candidat** ne supprime rien : il ne peut plus se connecter (ses sessions ouvertes se ferment), ses alertes s'arrêtent et les entreprises ne le trouvent plus. Les candidatures déjà envoyées restent visibles par les entreprises. Vos raisons lui sont envoyées par e-mail, avec l'adresse `PRIVACY_CONTACT_EMAIL` pour contester (règlement européen 2022/2065, article 17). « Débloquer » rend le compte tel qu'il était.

L'onglet **Collecte** montre les offres lues à l'avance : par pays, dernière lecture et pannes. « Ajouter un site carrière » cherche une entreprise par son nom, ou par l'adresse de ses offres, chez Greenhouse, Lever et SmartRecruiters. Les entreprises lues d'office sont dans `company_boards.py`.

L'onglet **Support** suit les demandes d'aide : état, sujet, personne qui s'en occupe, notes internes et délai de réponse. Une demande répondue passe en « Réglée » après 10 jours sans nouvelles. Les réponses toutes prêtes montrées aux utilisateurs sont dans `frontend/src/lib/help.ts`.

L'onglet **Fonctions** coupe ou rallume une partie du site, pour une durée ou jusqu'à nouvel ordre : elle sort des menus et ses adresses répondent 503, sans rien effacer. Chaque type d'analyse (rapide, normale, étendue) s'y coupe aussi : un type au moins reste ouvert, et une recherche automatique prend le type ouvert le plus proche, moins cher s'il y en a un. Le nombre d'offres comparées au CV (15, 30 et 60 au départ, 150 au plus) se règle sur la même page, avec le coût estimé. Pour rendre une nouvelle partie coupable, ajoutez sa ligne dans `services/features.py`.

Le **journal des actions**, dans l'onglet Équipe, garde 12 mois tout ce que les administrateurs changent, leurs connexions et les refus. Seul le propriétaire le lit. Une nouvelle route de `/api/admin` y entre d'elle-même ; son nom se choisit dans `services/admin_journal.py`.

L'onglet **Signalements** réunit les contenus signalés. Chaque décision part par e-mail à la personne qui a signalé et, si le contenu est retiré, à son auteur avec vos raisons (règlement européen 2022/2065, articles 16 et 17). Renseignez `PRIVACY_CONTACT_EMAIL` : c'est l'adresse donnée pour contester.

En local, le même espace est servi par l'API sur `http://localhost:8000/dashboard`.

## Tests

```bash
python -m pytest tests/
```

Dans `frontend/`, `npm run build && npm run e2e` joue des parcours complets dans un navigateur (inscription,
validation, offre, candidature, recrutement, classe d'une école) et contrôle l'accessibilité de chaque page
(WCAG 2.2, niveau AA). Le vrai serveur tourne sur une base vide, sans réseau, avec une fausse IA et une fausse
messagerie : `frontend/e2e/server.py`. La première fois : `npx playwright install chromium`.

## Héberger DowsonBost

L'appli s'auto-héberge avec Docker sur n'importe quel serveur Linux (OVH,
Hetzner, Scaleway…) : interface, API, worker d'analyse, recherche planifiée,
PostgreSQL, sauvegardes et HTTPS automatique. Streamlit Cloud, Fly.io et
Supabase ne sont plus utilisés.

```bash
cp deploy/.env.example .env   # puis remplissez .env
docker compose up -d --build
```

Avec la base hébergée chez Neon plutôt que sur le serveur :

```bash
cp deploy/.env.neon.example .env   # puis remplissez .env (DATABASE_URL de Neon)
docker compose -f docker-compose.neon.yml up -d --build
```

Guide complet (DNS, copie des données depuis Supabase, Neon, sauvegardes) :
[deploy/README.md](deploy/README.md).

## Configuration

Copiez `deploy/.env.example` vers `.env` à la racine et renseignez vos clés (IA, moteurs d'emploi, e-mail). Le fichier `.env` sert à Docker Compose comme aux scripts lancés à la main.

## Données ouvertes

Les coordonnées des communes (`data/city_coordinates/`, refaites par `scripts/build_city_coordinates.py`) viennent de
[GeoNames](https://www.geonames.org/) (licence CC BY 4.0) et des codes postaux publiés par La Poste et l'INSEE.
