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

Sur Streamlit Cloud, **ne mettez pas** `API_BASE_URL`. Streamlit parle
directement à Postgres (un clic = une connexion, pas un aller-retour HTTP).
C'est le mode le plus rapide.

```bash
pip install -r requirements.txt
streamlit run app.py
```

FastAPI reste disponible pour un vrai backend séparé (Docker / Fly), seulement
si vous définissez `API_BASE_URL`. Sans cette variable, l'API n'est pas démarrée.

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

URL Streamlit Cloud : `https://dowsonbost.streamlit.app/dashboard`

Ajoutez **l'e-mail et le mot de passe admin** dans les secrets Streamlit Cloud (Settings → Secrets). Seuls ces identifiants ouvrent le dashboard :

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

Ce mot de passe admin est indépendant des comptes candidats. Après modification des secrets, faites un **Reboot** de l'application.

Depuis ce tableau de bord vous pouvez consulter tous les comptes inscrits, suivre **chaque action candidate** (inscription, connexion, analyse, candidature, support), être **notifié dans le compte admin** dès qu'un candidat bloque (échec d'analyse, limite IA, SerpAPI, candidature) et supprimer un compte. Le panneau **Configuration & tests** est aussi réservé à cet espace.

Si vous lancez l'API (`python scripts/run_api.py`), le même espace est servi sur `http://localhost:8000/dashboard`.

## Tests

```bash
python -m pytest tests/
```

## Héberger à Paris (Union européenne)

Vous vivez à Paris : **l'appli et la base tournent à Paris**, pas à Londres (hors UE) ni aux États-Unis (Streamlit Cloud).

| Élément | Aujourd'hui | Cible Paris |
| --- | --- | --- |
| Application | Streamlit Cloud (souvent USA) | Fly.io **Paris CDG** (`cdg`) |
| Base Postgres | Supabase **Londres** (`eu-west-2`) | Nouveau projet Supabase **Paris** (`eu-west-3`) |

Les appels IA (Groq, Gemini, OpenAI) et Adzuna/Jooble restent chez ces fournisseurs — on ne peut pas les déplacer. Comptes, CV, analyses et pages sont servis depuis Paris.

### 1. Recréer la base à Paris

Supabase ne permet pas de changer la région d'un projet. Il faut un **nouveau** projet :

1. [supabase.com](https://supabase.com) → New project → région **West EU (Paris)** / `eu-west-3`
2. Connect → **Session pooler** (port **5432**)
3. Exportez l'ancien projet (SQL Editor ou `pg_dump`) et importez-le dans le nouveau
4. Mettez à jour `DATABASE_URL` / `DATABASE_PASSWORD`

### 2. Lancer l'appli à Paris — Fly.io `cdg`

Fly demande **une carte bancaire** (même pour un petit usage). Sans carte, le bouton reste bloqué.

**Écran GitHub (celui que tu as déjà ouvert) :**

1. Carte : https://fly.io/dashboard → ajoute un moyen de paiement
2. Dépôt `DowsonBost`, branche `main`, région **CDG – Paris**
3. **Mémoire : 2 Go** — pas 256 Mo (sinon l’app plante)
4. **Port interne : 8501**
5. **Postgres géré : décoché** (on garde Supabase Paris)
6. Variables d’environnement (les mêmes que Streamlit Cloud) :

```
DATABASE_URL=postgresql://postgres.VOTRE_REF_PROJET@aws-1-eu-west-3.pooler.supabase.com:6543/postgres
DATABASE_PASSWORD=ton_mot_de_passe_supabase_paris
DATABASE_POOL_MODE=session
GROQ_API_KEY=...
GEMINI_API_KEY=...
ADZUNA_APP_ID=...
ADZUNA_APP_KEY=...
ADMIN_EMAIL=...
ADMIN_PASSWORD=...
APP_BASE_URL=https://dowsonbost.fly.dev
```

`DATABASE_POOL_MODE=session` est déjà dans `fly.toml` : même si l’URL est en `:6543`, l’app passe sur le port **5432**.

7. Déploie, ouvre l’URL `*.fly.dev`, teste une connexion.

**En ligne de commande :**

1. Installez le CLI : https://fly.io/docs/flyctl/install/
2. `fly auth login`
3. Dans ce dépôt : `fly launch --copy-config --no-deploy`  
   Si le nom `dowsonbost` est pris, changez `app` dans `fly.toml`.
4. Recopiez les secrets :

```bash
fly secrets set \
  DATABASE_URL="postgresql://postgres.VOTRE_REF_PROJET@aws-1-eu-west-3.pooler.supabase.com:6543/postgres" \
  DATABASE_PASSWORD="..." \
  APP_BASE_URL="https://dowsonbost.fly.dev" \
  GROQ_API_KEY="..." \
  GEMINI_API_KEY="..." \
  ADZUNA_APP_ID="..." \
  ADZUNA_APP_KEY="..." \
  ADMIN_EMAIL="..." \
  ADMIN_PASSWORD="..."
```

5. `fly deploy`

La machine **ne s’arrête pas** (`auto_stop_machines = "off"`, `min_machines_running = 1`). Streamlit Cloud peut rester en secours jusqu’au basculement.

### 3. Alternative — VPS OVH en France (Docker)

Fly `cdg` est à Paris. Un VPS OVH (Gravelines / Roubaix / Strasbourg) reste en France si vous préférez un hébergeur français.

```bash
# Créez un fichier .env avec les mêmes KEY=value que les secrets Streamlit
docker compose up -d --build
```

L'analyse CV et les appels Adzuna / Jooble / IA restent limités par ces APIs : changer d'hébergeur accélère surtout **la navigation** (chargement des pages, clics, tableau de bord).


## Configuration

Copiez `.streamlit/secrets.toml.example` vers `.streamlit/secrets.toml` et renseignez vos clés (base de données, IA, moteurs d'emploi, e-mail).
