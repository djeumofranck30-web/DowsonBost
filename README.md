# DowsonBost

Plateforme de recherche d'emploi et matching CV par intelligence artificielle.

## Fonctionnalités

- Connexion / inscription avec profil de recherche
- Analyse de CV (PDF) et matching ATS avec les offres
- Tableau de bord candidatures et historique
- Recherche automatique planifiée (cron)
- API REST (`api/main.py`)
- Espace administrateur (`/dashboard`) : comptes, journal d'activité, alertes incidents (analyse, quota IA, blocage), tokens IA

## Lancer l'application

En local (développement), sans `DATABASE_URL` l'appli utilise SQLite. Ne
mettez pas `API_BASE_URL` : l'interface parle directement à la base.

```bash
pip install -r requirements.txt
streamlit run app.py
```

FastAPI reste disponible pour un vrai backend séparé, seulement
si vous définissez `API_BASE_URL`. Sans cette variable, l'API n'est pas démarrée.

## Nouvelle interface (React)

L'interface est en cours de réécriture en React (Vite + TypeScript) dans
`frontend/`, branchée sur l'API FastAPI. Pendant la transition elle est servie
sous `/app/`.

```bash
python scripts/run_api.py          # API sur :8000
cd frontend && npm install && npm run dev   # http://localhost:5173/app/
npm test                           # tests de l'interface
```

## API REST

```bash
pip install -r requirements.txt
python scripts/run_api.py
```

Documentation : http://localhost:8000/docs

Routes utiles pour l'UI :

- `POST /auth/login` — jeton JWT + profil
- `GET /me/workspace` — profil, analyses, compteur candidatures (1 aller-retour)
- `GET /analyses/{id}/dashboard` — cartes d'offres
- `POST /applications` — suivi de candidature
- `POST /hunter/email` — e-mail recruteur

## Espace administrateur

URL : `https://VOTRE_DOMAINE/dashboard`

Ajoutez **l'e-mail et le mot de passe admin** dans le fichier `.env` du serveur. Seuls ces identifiants ouvrent le dashboard :

```toml
ADMIN_EMAIL = "vous@votre-domaine.com"
ADMIN_PASSWORD = "$2b$12$...hash-bcrypt..."
```

Ne mettez pas le mot de passe en clair : générez son hash bcrypt avec
`python scripts/hash_admin_password.py` et collez le résultat dans
`ADMIN_PASSWORD`. Un mot de passe en clair fonctionne encore, mais un
avertissement est journalisé.

Si vous lancez l'API FastAPI, définissez aussi `JWT_SECRET` (au moins
32 caractères aléatoires, par exemple
`python -c "import secrets; print(secrets.token_urlsafe(48))"`). Une valeur
trop courte ou d'exemple est refusée ; sans valeur, une clé aléatoire est
générée à chaque démarrage.

Plusieurs administrateurs :

```toml
ADMIN_EMAILS = ["vous@domaine.com", "autre@domaine.com"]
ADMIN_PASSWORDS = ["$2b$12$...hash-1...", "$2b$12$...hash-2..."]
```

Ce mot de passe admin est indépendant des comptes candidats. Après modification de `.env`, relancez avec `docker compose up -d`.

Depuis ce tableau de bord vous pouvez consulter tous les comptes inscrits, suivre **chaque action candidate** (inscription, connexion, analyse, candidature, support), être **notifié dans le compte admin** dès qu'un candidat bloque (échec d'analyse, limite IA, SerpAPI, candidature) et supprimer un compte. Le panneau **Configuration & tests** est aussi réservé à cet espace.

Si vous lancez l'API (`python scripts/run_api.py`), le même espace est servi sur `http://localhost:8000/dashboard`.

## Tests

```bash
python -m pytest tests/
```

## Héberger DowsonBost

L'appli s'auto-héberge avec Docker sur n'importe quel serveur Linux (OVH,
Hetzner, Scaleway…) : interface, API, worker d'analyse, recherche planifiée,
PostgreSQL, sauvegardes et HTTPS automatique. Streamlit Cloud, Fly.io et
Supabase ne sont plus utilisés.

```bash
cp deploy/.env.example .env   # puis remplissez .env
docker compose up -d --build
```

Guide complet (DNS, copie des données depuis Supabase, sauvegardes) :
[deploy/README.md](deploy/README.md).

## Configuration

Copiez `.streamlit/secrets.toml.example` vers `.streamlit/secrets.toml` et renseignez vos clés (base de données, IA, moteurs d'emploi, e-mail).
