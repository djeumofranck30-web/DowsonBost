# Déployer DowsonBost sur son propre serveur

Tout tourne dans Docker sur une seule machine Linux : l'interface, l'API, le
worker d'analyse, la recherche planifiée, PostgreSQL, les sauvegardes et le
HTTPS. Plus besoin de Streamlit Cloud, de Fly.io ni de Supabase.

N'importe quel hébergeur convient (OVH, Hetzner, Scaleway, Infomaniak…) :
rien dans ces fichiers n'est propre à l'un d'eux. Pour rester dans l'UE,
choisissez simplement un datacenter en France ou dans l'UE.

## Ce qui tourne

| Conteneur   | Rôle                                                                 |
| ----------- | -------------------------------------------------------------------- |
| `caddy`     | HTTPS automatique (Let's Encrypt), seul conteneur ouvert sur internet |
| `web`       | Interface actuelle (Streamlit), sur `/` en attendant la nouvelle     |
| `frontend`  | Nouvelle interface React, sur `/app/` pendant la transition          |
| `api`       | API REST FastAPI (`/docs` pour la documentation)                     |
| `worker`    | Traite les analyses de CV en file d'attente                          |
| `scheduler` | Recherche automatique planifiée (remplace GitHub Actions)            |
| `db`        | PostgreSQL 17, jamais exposé sur internet                            |
| `backup`    | Sauvegarde quotidienne de la base dans `./backups`                   |

## Serveur conseillé

2 vCPU, 4 Go de RAM, 40 Go de disque, Ubuntu 24.04 ou Debian 12.

## 1. Préparer le serveur

```bash
# Docker + Compose
curl -fsSL https://get.docker.com | sh

# Pare-feu : SSH + web uniquement
ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw enable

git clone https://github.com/djeumofranck30-web/DowsonBost.git
cd DowsonBost
```

## 2. DNS

Créez deux enregistrements `A` vers l'IP du serveur, par exemple :

- `dowsonbost.votre-domaine.fr` → interface
- `api.dowsonbost.votre-domaine.fr` → API

## 3. Configuration

```bash
cp deploy/.env.example .env
nano .env
```

Remplissez au minimum `APP_DOMAIN`, `API_DOMAIN`, `APP_BASE_URL`,
`POSTGRES_PASSWORD`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` et vos clés
IA / moteurs d'emploi (les mêmes que dans les anciens secrets Streamlit).
Inutile de définir `DATABASE_URL` : docker-compose la construit tout seul.

## 4. Copier les données depuis Supabase (une seule fois)

```bash
docker compose up -d db
SOURCE_DATABASE_URL='postgresql://postgres.VOTRE_REF:MOT_DE_PASSE@aws-1-eu-west-3.pooler.supabase.com:5432/postgres' \
  sh deploy/migrate_from_supabase.sh
```

Prenez l'URL **Session pooler** (port 5432) dans Supabase → Connect. Le script
exporte les tables de l'appli, les importe dans le PostgreSQL du serveur et
affiche le nombre de comptes copiés. Il refuse de tourner si la base du serveur
contient déjà des tables, pour ne rien écraser. Une copie de l'export reste dans
`backups/`.

Pendant la bascule, mettez l'ancienne appli en pause pour qu'aucune donnée ne
soit écrite dans Supabase après l'export.

## 5. Démarrer

```bash
docker compose up -d --build
docker compose ps
```

Ouvrez `https://APP_DOMAIN` (interface actuelle) ou `https://APP_DOMAIN/app/`
(nouvelle interface). L'API répond sur `https://API_DOMAIN/health` et, pour la
nouvelle interface, sur `https://APP_DOMAIN/api/`.

## Au quotidien

```bash
docker compose logs -f web worker      # journaux
git pull && docker compose up -d --build   # mise à jour
```

### Sauvegardes et restauration

Une sauvegarde par jour dans `./backups` (14 jours gardés, `BACKUP_KEEP_DAYS`).
Copiez ce dossier hors du serveur de temps en temps (par exemple avec `rsync`
vers votre PC ou un stockage objet).

Restaurer dans une base vide :

```bash
docker compose stop web api worker scheduler
gunzip -c backups/dowsonbost-AAAA-MM-JJ_HHMM.sql.gz \
  | docker compose exec -T db psql -U dowsonbost dowsonbost
docker compose up -d
```

## Après la bascule

1. Vérifiez que tout marche sur le nouveau domaine pendant quelques jours.
2. Mettez à jour `CAREERJET_REFERER` et l'IP autorisée chez Careerjet.
3. Supprimez l'appli Streamlit Cloud, l'appli Fly.io et le projet Supabase.
4. Supprimez les secrets `DATABASE_URL` / `DATABASE_PASSWORD` du dépôt GitHub
   (Settings → Secrets) : ils ne servent plus.
