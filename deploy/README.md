# Déployer DowsonBost sur son propre serveur

Tout tourne dans Docker sur une seule machine Linux : l'interface, l'API, le
worker d'analyse, la recherche planifiée, PostgreSQL, les sauvegardes et le
HTTPS. Plus besoin de Streamlit Cloud, de Fly.io ni de Supabase.

N'importe quel hébergeur convient (OVH, Hetzner, Scaleway, Infomaniak…) :
rien dans ces fichiers n'est propre à l'un d'eux. Pour rester dans l'UE,
choisissez simplement un datacenter en France ou dans l'UE.

Deux montages possibles :

- **Base sur le serveur** (`docker-compose.yml`) : PostgreSQL tourne dans un
  conteneur à côté de l'appli. Suivez les étapes 1 à 5 ci-dessous.
- **Base chez Neon** (`docker-compose.neon.yml`) : le serveur fait tourner
  l'interface et l'API, la base est hébergée par Neon. Suivez les étapes 1 et 2,
  puis la section [Base Neon](#base-neon).
- **Démarrage gratuit, sans serveur** (`render.yaml`) : tout sur un service
  gratuit Render, la base chez Neon. Voir
  [Démarrage gratuit : Render + Neon](#démarrage-gratuit--render--neon).

## Ce qui tourne

| Conteneur   | Rôle                                                                 |
| ----------- | -------------------------------------------------------------------- |
| `caddy`     | HTTPS automatique (Let's Encrypt), seul conteneur ouvert sur internet |
| `frontend`  | Interface React (fichiers statiques), sur `/`                        |
| `api`       | API REST FastAPI (`/docs`, en local seulement)                       |
| `worker`    | Traite les analyses de CV en file d'attente                          |
| `scheduler` | Recherche automatique planifiée, résumés, alertes et relances par e-mail |
| `db`        | PostgreSQL 17, jamais exposé sur internet                            |
| `backup`    | Sauvegarde quotidienne de la base dans `./backups`, relue aussitôt   |
| `offsite`   | Facultatif : copie chiffrée des sauvegardes chez un autre hébergeur  |

## Serveur conseillé

4 vCPU, 8 Go de RAM, 40 Go de disque, Ubuntu 24.04 ou Debian 12. 2 vCPU et 4 Go suffisent pour
les premiers essais. Pour grandir ensuite : [Ajouter une machine](#ajouter-une-machine).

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
IA / moteurs d'emploi (reprenez les valeurs de vos anciens secrets Streamlit).
Inutile de définir `DATABASE_URL` : docker-compose la construit tout seul.

Renseignez aussi les réglages e-mail : chaque nouveau candidat reçoit un code pour
confirmer son adresse. Si l'envoi échoue, personne ne peut s'inscrire. Sans aucun
réglage e-mail, les comptes s'ouvrent sans confirmation.

Remplissez enfin `PRIVACY_OPERATOR_NAME` et `PRIVACY_CONTACT_EMAIL` : ils sont affichés
aux candidats sur la page `/confidentialite`. `LEGAL_ADDRESS`, `LEGAL_PHONE`, `LEGAL_HOST`
et `LEGAL_PUBLISHER` (prénom et nom du directeur de la publication) complètent la page `/mentions-legales`, obligatoire : une ligne vide n'y apparaît pas.

### Double authentification

Dès la mise en ligne, ouvrez `/dashboard` et cliquez sur **Activer la double
authentification** : un code affiché par votre téléphone s'ajoute au mot de passe. Les
entreprises l'activent depuis **Mon entreprise**. Gardez les codes de secours hors du
téléphone.

- Une entreprise a perdu son téléphone et ses codes : `/dashboard`, onglet
  **Entreprises**, bouton **Téléphone perdu**.
- Vous avez perdu les vôtres, sur le serveur :
  `docker compose exec api python scripts/reset_two_factor.py VOTRE_ADMIN_EMAIL`

`JWT_SECRET` doit être défini et ne plus changer : sinon les codes des téléphones ne
marchent plus. Les codes de secours et la commande ci-dessus marchent encore.

Les notifications sur téléphone utilisent aussi `JWT_SECRET` : aucune autre clé à créer.
S'il change, chaque candidat doit les réactiver dans la page Alertes.

### Continuer avec Google

Facultatif et gratuit. Tant que les deux réglages sont vides, le bouton n'apparaît pas.
Google exige une adresse définitive en `https://` avec un nom de domaine.

1. Ouvrez [Google Auth Platform](https://console.cloud.google.com/auth/overview), créez un
   projet « DowsonBost », puis renseignez le nom de l'appli et vos e-mails de contact.
2. **Audience** : choisissez **Externe**, puis publiez l'appli (**En production**). En mode
   test, seules les adresses que vous ajoutez à la main peuvent se connecter.
3. **Clients** → **Créer un client** → **Application Web**. Dans **URI de redirection
   autorisés**, mettez exactement votre `APP_BASE_URL` suivie de `/connexion/google`, par
   exemple `https://dowsonbost.votre-domaine.fr/connexion/google`.
4. Copiez l'identifiant et le code secret (affiché une seule fois) dans `GOOGLE_CLIENT_ID`
   et `GOOGLE_CLIENT_SECRET`, puis `docker compose up -d`. Google peut mettre de 5 minutes
   à quelques heures à prendre l'adresse en compte.

Le nom « DowsonBost » ne s'affiche chez Google qu'après la vérification de la marque, à demander
dans **Branding** avec l'adresse du site et celle de `/confidentialite`. Le bouton marche déjà avant.

Google transmet seulement le nom, l'e-mail et un numéro de compte. Les entreprises gardent
l'e-mail et le mot de passe.

### Entretiens vidéo dans le site

Facultatif et gratuit. Tant que `TURN_URL` est vide, l'entreprise donne son propre lien de visio
(Meet, Teams…) et l'option « Dans DowsonBost » n'apparaît pas.

L'image et le son vont directement d'un appareil à l'autre. Certains réseaux d'entreprise ou
d'école l'empêchent : un petit relais, installé sur votre serveur, prend alors la suite.

1. Dans `.env`, décommentez `COMPOSE_PROFILES`, `TURN_URL` et `TURN_SECRET`, avec votre domaine.
2. Ouvrez les ports du relais, ici et dans le pare-feu de votre hébergeur s'il en a un :
   `ufw allow 3478 && ufw allow 49160:49260/udp`
3. `docker compose up -d`, puis faites un essai entre un ordinateur et un téléphone en 4G.

Un entretien qui passe par le relais utilise environ 1 Go par heure de trafic. Render gratuit ne peut
pas faire tourner ce relais : il faut un serveur.

### Équipe d'administration

Le compte de `ADMIN_EMAIL` est le propriétaire. Il invite les autres dans `/dashboard`, onglet **Équipe**,
avec un rôle : gestion, modération, support ou lecture des chiffres. L'invitation arrive par e-mail.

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

Ouvrez `https://APP_DOMAIN`. L'API répond sur `https://API_DOMAIN/health` et,
pour l'interface, sur `https://APP_DOMAIN/api/`. L'espace administrateur est sur
`https://APP_DOMAIN/dashboard`.

## Au quotidien

```bash
docker compose logs -f api worker      # journaux
git pull && docker compose up -d --build   # mise à jour
```

### Plusieurs analyses en même temps

Le worker mène jusqu'à **100 analyses à la fois** : une analyse attend surtout les réponses
de l'IA et des sites d'emploi. Les appels à l'IA sont partagés à tour de rôle, donc
l'analyse d'un candidat n'attend jamais la fin de celle d'un autre. Rien à régler.
Comptez environ 500 Mo de mémoire pour 100 analyses. Au-delà de 100, les suivantes
attendent leur tour ; `ANALYSIS_WORKER_CONCURRENCY` dans `.env` change ce nombre
(200 au plus).

**La clé d'IA est la vraie limite.** Une analyse fait une quinzaine d'appels, et chaque clé
en accepte un certain nombre par minute. Quand la limite est atteinte, toutes les analyses
ralentissent ensemble, puis repartent seules à la minute suivante :

- une clé gratuite accepte environ 10 appels par minute : moins d'une analyse par minute
  pour tout le site ([limites de Groq](https://console.groq.com/docs/rate-limits)) ;
- une clé payante en accepte bien plus : l'offre « Developer » de Groq se règle à l'usage ;
- une deuxième clé d'un même compte Groq n'ajoute rien, la limite est celle du compte.

### Choisir le service d'IA

Le plus simple : l'espace administrateur, onglet **Service d'IA**. Le propriétaire du site y colle une clé, l'essaie, et
choisit le service. Il faut `JWT_SECRET` dans `.env`, et la double authentification sur le compte administrateur. Une clé
enregistrée là est chiffrée dans la base et passe avant celle de `.env`. Si `JWT_SECRET` change, il faut la remettre.

Les clés peuvent aussi être dans `.env`. Sans choix dans l'administration, **tous** les services qui ont une clé
reçoivent des CV. La page « Vos données » du site nomme les services utilisés, sans rien à changer.

| Service | Ligne de `.env` | Où vont les textes | CV scannés | Prix (lecture / écriture, pour un million de tokens) |
| --- | --- | --- | --- | --- |
| Groq, gpt-oss-20b | `GROQ_API_KEY` | États-Unis | non | voir [ses tarifs](https://groq.com/pricing) |
| Claude Haiku 5.5 | `ANTHROPIC_API_KEY` | États-Unis | oui | 0,10 $ / 0,50 $ |
| Mistral Small | `MISTRAL_API_KEY` | Union européenne | oui | 0,15 $ / 0,60 $ |
| Gemini | `GEMINI_API_KEY` | États-Unis | oui | voir [ses tarifs](https://ai.google.dev/gemini-api/docs/pricing) |

Avant l'ouverture, selon le service choisi :

- **Groq** : activez « Zero Data Retention » dans les [réglages des données](https://console.groq.com/settings/data-controls).
  Sans cela, il peut garder le texte des CV jusqu'à 30 jours en cas de panne ou d'abus. Le
  [contrat de protection des données](https://console.groq.com/docs/legal/customer-data-processing-addendum) est accepté
  avec ses conditions.
- **Claude** : les textes sont [effacés sous 30 jours](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
  et le [contrat de protection des données](https://privacy.claude.com/en/articles/7996862-how-do-i-view-and-sign-your-data-processing-addendum-dpa)
  est accepté avec ses conditions commerciales. Si des mineurs utilisent le site, Anthropic
  [demande](https://support.claude.com/en/articles/9307344-responsible-use-of-anthropic-s-models-guidelines-for-organizations-serving-minors)
  des protections adaptées, de le dire sur le site, et de prévenir que c'est une IA qui répond.
- **Mistral** : coupez « Anonymous improvement data » dans [Admin, puis Privacy](https://help.mistral.ai/en/articles/455207-can-i-opt-out-of-my-input-or-output-data-being-used-for-training),
  pour que les CV ne servent pas à améliorer ses modèles. Ses [conditions](https://legal.mistral.ai/terms/commercial-terms-of-service)
  demandent l'accord d'un parent pour un mineur. Cochez ensuite la case « Candidats mineurs » de l'onglet **Service d'IA** :
  les parents lisent alors que les textes ne servent pas à entraîner ses modèles. Vous pouvez aussi demander à Mistral de
  [ne rien garder](https://docs.mistral.ai/admin/monitor-comply/zero-data-retention.md).
- **Gemini** : les conditions de Google l'interdisent dans un site ouvert aux moins de 18 ans, et DowsonBost accueille des
  lycéens dès 16 ans. Sa clé est ignorée tant que le propriétaire n'a pas confirmé, dans l'administration ou avec
  `GEMINI_ALLOWED=1`, que son site est réservé aux adultes.

Un service d'IA peut aussi être **mis en pause** : sa clé reste enregistrée, mais il ne reçoit plus rien. Le service
choisi ne peut pas l'être : choisissez-en un autre d'abord. Mistral en pause, l'IA ne répond plus aux mineurs.

### Les clés des autres services

L'espace administrateur, onglet **Clés des services**, règle France Travail, SerpApi, Careerjet, Jooble, Adzuna, Apify,
Hunter, Resend, Brevo, la boîte e-mail (SMTP) et la connexion avec Google. Le propriétaire du site y ajoute, remplace,
essaie, met en pause ou retire une clé, avec un code de sa double authentification. Pas besoin de redémarrer.

- Une clé enregistrée là est chiffrée dans la base et passe avant celle de `.env`. Retirée, celle de `.env` revient.
- En pause, ni l'une ni l'autre n'est utilisée. Une nouvelle clé ne termine pas la pause.
- Si `JWT_SECRET` change, il faut remettre les clés enregistrées là.
- Les secrets du serveur lui-même (base de données, `JWT_SECRET`, administrateurs, sauvegardes, relais vidéo) restent dans `.env`.

Une analyse fait noter jusqu'à 4 groupes d'offres en même temps (`LLM_CALLS_PER_KEY`). Le
prix d'une analyse ne change pas, mais la dépense part plus vite quand il y a du monde.

Si le worker s'arrête, ses analyses reprennent au bout de 5 minutes et les offres déjà notées
ne sont pas payées une deuxième fois.

Les recherches planifiées par les candidats passent après les analyses que quelqu'un attend
devant son écran, et n'occupent jamais plus de la moitié des places.

### Candidats mineurs

Le site demande la date de naissance et refuse les moins de 16 ans. Avant 18 ans, l'IA reste fermée jusqu'à l'accord d'un
parent, demandé par e-mail : il faut donc un service d'e-mail. Ensuite, **seul Mistral** est utilisé pour ce compte, quel
que soit le service choisi pour les adultes : il faut donc une clé Mistral, sinon l'IA ne répond pas aux mineurs. Un compte
sans date de naissance n'a pas d'IA tant qu'il ne l'a pas donnée. À 18 ans, le compte passe seul au service des adultes.
Une date fausse se corrige dans l'tableau de bord de l'administration, dans la liste des candidats. Faites relire par un juriste le texte lu par
les parents (`frontend/src/pages/ParentalConsentPage.tsx`) avant l'ouverture.

### Beaucoup de visiteurs en même temps

L'API tourne en **un processus par processeur** (4 au plus) et les premiers classements
aussi. Rien à régler : un serveur avec plus de processeurs les utilise au redémarrage.
`API_WORKERS` et `FIRST_RANKING_PROCESSES` dans `.env` changent ces nombres. Comptez
environ 200 Mo de mémoire par processus.

Un candidat qui attend son tour voit déjà un **premier classement sans IA**, fait en
quelques secondes avec les offres préparées à l'avance. Les scores de l'IA
arrivent ensuite, par petits groupes, sur la même page.

### Ajouter une machine

Le site grandit par étapes. Passez à la suivante seulement quand la précédente ne suffit plus.

| Étape | Quand | Quoi faire |
| ----- | ----- | ---------- |
| 1. Une machine | Au démarrage | 4 vCPU et 8 Go : tout sur le même VPS |
| 2. Une machine plus grosse | Les processeurs dépassent souvent 70 % | Changer de VPS chez OVH, puis redémarrer : rien d'autre à régler |
| 3. Des machines en plus | Le plus gros VPS ne suffit plus, ou une panne ne doit plus arrêter l'API | La marche à suivre ci-dessous |
| 4. Une base à part | La base occupe plus de la moitié de la première machine | Une base PostgreSQL gérée, avec une copie de secours |

Une machine ajoutée sert l'API et mène des analyses. Elle ne garde rien : les comptes, les CV et
les photos restent dans la base de la première machine. Si une machine ajoutée tombe, les autres
continuent, et ses analyses reprennent ailleurs au bout de 5 minutes. La **première machine reste
indispensable** jusqu'à l'étape 4 : elle porte la base et l'entrée du site.

1. Chez OVH, mettez les machines dans le même **réseau privé** (vRack ou réseau privé Public Cloud ;
   vérifiez que votre offre le propose). La liaison avec la base n'est pas chiffrée : ne passez
   jamais par les adresses publiques.
2. Sur la première machine, dans `.env` (avec ses adresses privées) :

   ```bash
   COMPOSE_FILE=docker-compose.yml:docker-compose.network.yml
   PRIVATE_IP=10.0.0.1
   API_SERVERS=api:8000 10.0.0.2:8000
   POSTGRES_MAX_CONNECTIONS=300
   ```

3. Sur la nouvelle machine : clonez le dépôt, copiez ce même `.env`, enlevez la ligne
   `COMPOSE_FILE`, mettez son adresse dans `PRIVATE_IP` et ajoutez `MAIN_PRIVATE_IP=10.0.0.1`.
   `JWT_SECRET` doit être **le même** sur toutes les machines.
4. Sur la première machine `docker compose up -d --build`, puis sur la nouvelle
   `docker compose -f docker-compose.machine2.yml up -d --build`.

Caddy envoie chaque demande à l'API la moins occupée et n'appelle plus une machine en panne.
Le `scheduler`, les sauvegardes et la base ne tournent **que sur la première machine** : deux
`scheduler` enverraient des e-mails en double. Mettez à jour toutes les machines ensemble.

Comptez jusqu'à 20 connexions à la base par processus de l'API : `POSTGRES_MAX_CONNECTIONS` doit
dépasser leur total. `DATABASE_POOL_MAX` dans `.env` baisse ce nombre.

### Candidatures refusées par la messagerie du recruteur

Quand l'adresse d'un recruteur n'existe plus, le candidat reçoit un e-mail et la candidature
redevient « à envoyer ». Le serveur le demande à Brevo ou à Resend toutes les 15 minutes, sans
réglage. Avec Resend, la clé doit avoir l'accès complet (« Full access ») : une clé limitée à
l'envoi ne permet pas de lire ce que les messages sont devenus. Avec un simple serveur SMTP
(Gmail), ce n'est pas possible : le refus arrive dans la boîte de l'expéditeur.

### Offres préparées à l'avance

Le conteneur `scheduler` relit toutes les 4 heures :

- les sites carrière de `company_boards.py` (65 entreprises, environ 30 000 offres,
  1 à 2 minutes, 50 Mo dans la base) ;
- France Travail, **si ses clés sont renseignées** (`FRANCE_TRAVAIL_CLIENT_ID` et
  `FRANCE_TRAVAIL_CLIENT_SECRET`, accès gratuit) : les postes visés par les candidats
  et les recherches déjà faites.

Deux services publics de l'emploi sont interrogés en direct, sans clé ni réglage : Le Forem
(Belgique, données ouvertes CC BY-SA 4.0) et Arbetsförmedlingen (Suède). Le serveur doit
pouvoir joindre `leforem-digitalwallonia.opendatasoft.com` et `jobsearch.api.jobtechdev.se`,
ainsi que `ec.europa.eu` pour vérifier les numéros de TVA des entreprises européennes.

Une offre retirée par le site disparaît à la lecture suivante. Les autres moteurs
restent interrogés en direct, parce que leurs conditions interdisent de garder leurs
offres ou ne l'autorisent pas clairement : ne les ajoutez pas sans leur accord.
Réglages : `OFFER_STORE_ENABLED=0` désactive tout, `OFFER_STORE_MAX_OFFERS` fixe le
nombre d'offres gardées (80 000 par défaut). Ces offres ne sont pas dans les sauvegardes.

L'onglet **Collecte** de `/dashboard` montre les offres par pays, la dernière lecture de
chaque site et les pannes. Si France Travail ne répond plus depuis une heure, `ADMIN_EMAIL`
reçoit un e-mail, au plus un par jour.

La même offre trouvée sur plusieurs sites est montrée une seule fois, avec le lien de
l'employeur (`same_offer.py`). Quand un candidat veut postuler, le serveur vérifie que
l'offre est encore en ligne (`services/offer_status.py`).

Une offre d'entreprise sans date limite est fermée après 60 jours en ligne. L'entreprise
est prévenue par e-mail 7 jours avant ; sans e-mail envoyé, l'offre n'est pas fermée.

### Pannes et suppression des vieilles données

- Quand une analyse échoue ou que la limite de l'IA est atteinte, l'adresse
  `ADMIN_EMAIL` reçoit un e-mail récapitulatif, au plus toutes les 6 heures.
- Quand un e-mail ne part pas, l'incident s'affiche dans `/dashboard`. Le serveur
  essaie ensuite d'écrire à `ADMIN_EMAIL`. Si cet e-mail échoue aussi, il prévient votre
  téléphone, au plus toutes les 6 heures, à condition d'avoir fait ceci une fois :
  1. Installez l'application gratuite ntfy (Android ou iPhone).
  2. Abonnez-vous à un sujet au nom impossible à deviner, par exemple celui que donne
     `python3 -c "import secrets; print('dowsonbost-' + secrets.token_urlsafe(16))"`.
     Toute personne qui connaît ce nom peut lire les alertes. Elles ne citent personne.
  3. Mettez `ALERT_PUSH_URL=https://ntfy.sh/VOTRE_SUJET` dans `.env`, puis
     `docker compose up -d`.
- Une recherche automatique qui échoue est retentée le lendemain, pas à chaque passage.
- Les analyses de plus de 3 mois sont supprimées automatiquement, sauf celles qui
  contiennent une candidature suivie ou une note.

### Sauvegardes et restauration

Une sauvegarde par jour dans `./backups` (14 jours gardés, `BACKUP_KEEP_DAYS`). Chaque copie est
aussitôt restaurée dans une base jetable, pour savoir qu'elle marche avant d'en avoir besoin.
Si la copie ou sa relecture échoue, un nouvel essai a lieu toutes les heures et `ADMIN_EMAIL` reçoit un
e-mail (réglages e-mail nécessaires), comme quand la dernière copie a plus de 36 heures.

**Restaurer.** La base actuelle est d'abord copiée (`avant-restauration-…`), et une copie abîmée est refusée :

```bash
ls backups
docker compose stop api worker scheduler
docker compose exec backup sh /backup.sh restaurer dowsonbost-AAAA-MM-JJ_HHMMSS.sql.gz
docker compose up -d
```

`docker compose exec backup sh /backup.sh maintenant` fait une sauvegarde tout de suite, par exemple
avant une mise à jour. Avec la base chez Neon, ajoutez `-f docker-compose.neon.yml` après `docker compose`.

#### Copie hors du serveur

Si le serveur tombe en panne ou se fait pirater, les sauvegardes qu'il contient partent avec lui. Le
conteneur `offsite` les envoie chaque heure dans un stockage compatible S3, chiffrées avant l'envoi
(60 jours gardés, `BACKUP_OFFSITE_KEEP_DAYS`).

1. Créez un espace de stockage (« bucket ») **privé**, dans l'UE, chez un autre hébergeur que le serveur,
   puis une clé d'accès limitée à cet espace.
2. Dans `.env`, remplissez les lignes `BACKUP_S3_…` et `BACKUP_PASSPHRASE`
   (`python3 -c "import secrets; print(secrets.token_urlsafe(32))"`), et mettez `COMPOSE_PROFILES=offsite`.
3. **Notez `BACKUP_PASSPHRASE` et une copie de `.env` hors du serveur** (gestionnaire de mots de passe).
   Sans cette phrase, les copies sont illisibles, même pour vous.
4. `docker compose up -d`, puis vérifiez : `docker compose exec offsite sh /offsite.sh liste`.

Sur un serveur neuf, après l'étape 5 de l'installation avec le même `.env` :

```bash
docker compose exec offsite sh /offsite.sh liste
docker compose exec offsite sh /offsite.sh recuperer dowsonbost-AAAA-MM-JJ_HHMMSS.sql.gz
```

Restaurez ensuite ce fichier comme ci-dessus. Si vous arrêtez un jour cette copie, supprimez
`backups/ECHEC_COPIE` s'il existe, sinon l'alerte continue.

### Être prévenu si le site tombe

Le serveur ne peut pas écrire quand il est éteint : GitHub le regarde de l'extérieur, gratuitement, environ
toutes les 15 minutes (`.github/workflows/watch-site.yml`).

1. Sur GitHub : **Settings → Secrets and variables → Actions → Variables**, créez `SITE_URL` avec l'adresse du
   site, par exemple `https://dowsonbost.votre-domaine.fr`.
2. Dans **Actions → Watch the site**, cliquez sur **Run workflow** pour un premier essai.

Quand le site ne répond plus, un ticket « Le site ne répond plus » s'ouvre dans le dépôt et GitHub vous
écrit. Il se ferme seul quand tout remarche. Le contrôle lit la page d'accueil, puis `/api/health/full`, qui
regarde aussi la base, la file des analyses, les tâches planifiées et les sauvegardes. Il prévient également
quand le certificat HTTPS expire dans moins de 10 jours. Le dépôt étant public, ces tickets le sont aussi.

GitHub arrête les tâches planifiées d'un dépôt sans activité depuis 60 jours, et vous écrit avant.
Avec Neon, ce contrôle réveille la base : gardez-le éteint si vous comptez sur sa mise en veille.

## Base Neon

Neon héberge la base PostgreSQL ; le serveur n'a plus de conteneur `db`. Un
petit VPS suffit alors (1 à 2 vCPU, 2 Go de RAM).

### N1. Créer la base

Sur [neon.com](https://neon.com), créez un projet dans une région européenne
(par exemple Francfort). Dans **Connect**, décochez **Connection pooling** et
copiez l'adresse directe (sans `-pooler` dans le nom d'hôte).

### N2. Configuration

```bash
cp deploy/.env.neon.example .env
nano .env
```

Collez l'adresse Neon dans `DATABASE_URL`, puis remplissez `APP_DOMAIN`,
`API_DOMAIN`, `APP_BASE_URL`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` et
vos clés IA / moteurs d'emploi.

Renseignez aussi les réglages e-mail : chaque nouveau candidat reçoit un code pour
confirmer son adresse. Si l'envoi échoue, personne ne peut s'inscrire. Sans aucun
réglage e-mail, les comptes s'ouvrent sans confirmation.

### N3. Copier les anciennes données (une seule fois)

Avant le premier démarrage, la base Neon doit être vide :

```bash
SOURCE_DATABASE_URL='postgresql://postgres.VOTRE_REF:MOT_DE_PASSE@aws-1-eu-west-3.pooler.supabase.com:5432/postgres' \
  sh deploy/migrate_to_neon.sh
```

Pour Supabase, prenez l'URL **Session pooler** (port 5432) dans Supabase →
Connect. Le script exporte les tables de l'appli, les importe dans Neon et
compare le nombre de comptes des deux côtés. Il refuse de tourner si la base
Neon contient déjà des tables. Une copie de l'export reste dans `backups/`.
Mettez l'ancienne appli en pause pendant la copie.

Si vos données sont dans le PostgreSQL du `docker-compose.yml`, utilisez
`SOURCE_SSLMODE=disable` et l'adresse de ce conteneur.

### N4. Démarrer

```bash
docker compose -f docker-compose.neon.yml up -d --build
docker compose -f docker-compose.neon.yml ps
```

Pour ne pas retaper `-f`, ajoutez `COMPOSE_FILE=docker-compose.neon.yml` dans
`.env` : les commandes `docker compose …` de ce guide utiliseront alors ce fichier.

### Garder Neon en veille quand personne n'utilise l'appli

Neon met la base en veille après 5 minutes sans requête et ne compte que le
temps actif. L'offre gratuite donne un nombre limité d'heures de calcul par
mois : une base interrogée en permanence les dépasse et Neon la coupe jusqu'au
mois suivant. Le fichier `docker-compose.neon.yml` est donc réglé pour
laisser la base dormir :

- l'API **réveille le worker** dès qu'une analyse est demandée, au lieu que le
  worker interroge la base toutes les 2 secondes (vérification de secours
  toutes les 15 minutes) ;
- les connexions sont réutilisées puis **fermées après 1 minute sans activité**
  (`DATABASE_POOL_MODE=pool`) ;
- la recherche planifiée passe **toutes les heures**
  (`SCHEDULED_SEARCH_INTERVAL_MINUTES`) ;
- la sauvegarde locale a lieu une fois par jour.

Évitez d'ajouter un outil de surveillance qui interroge la base toutes les
minutes. Vérifiez la consommation dans Neon → Usage pendant les premiers jours.

### Sauvegardes

Neon garde son propre historique (restauration à un instant donné, durée selon
l'offre). Le conteneur `backup` ajoute une copie quotidienne dans `./backups`.
Pour restaurer, voir [Sauvegardes et restauration](#sauvegardes-et-restauration).

## Démarrage gratuit : Render + Neon

Pour commencer sans payer et sans carte bancaire : un seul service gratuit sur
[Render](https://render.com/docs/free) fait tourner l'interface, l'API, les analyses
et les alertes (`Dockerfile.render`, `scripts/run_single_service.py`), et la base est
sur Neon (gratuit). La configuration est dans `render.yaml`.

Limites du gratuit, à connaître :

- 512 Mo de mémoire (DowsonBost en utilise environ 170 Mo au plus fort) et une
  petite part de processeur : la connexion prend 2 à 5 secondes, une analyse est
  plus lente que sur un VPS.
- Le service s'endort après 15 minutes sans visite et met environ une minute à se
  réveiller. Le workflow `.github/workflows/keep-awake.yml` le visite toutes les
  10 minutes dès que la variable GitHub `KEEP_AWAKE_URL` est remplie (750 heures
  gratuites par mois, assez pour un service allumé en permanence).
- Les ports SMTP sont bloqués : les e-mails passent par l'API HTTPS de Brevo
  (`BREVO_API_KEY`, gratuit sans carte).
- Pas de disque permanent : tout est dans Neon (photos comprises), rien ne se perd.

Étapes :

1. Créer la base Neon (section « Base Neon », N1). Pour y copier les anciennes
   données sans rien installer : secrets GitHub `OLD_DATABASE_URL` et
   `NEON_DATABASE_URL`, puis **Actions → Copy the old data to Neon (once) → Run
   workflow** (`.github/workflows/migrate-to-neon.yml`, qui lance N3).
2. Sur Render : **New → Blueprint**, choisir ce dépôt. Render lit `render.yaml`
   et demande les valeurs marquées `sync: false`. Collez-les **sans**
   apostrophes : contrairement au fichier `.env`, Render garde les `$` tels quels
   et prendrait les apostrophes pour une partie du mot de passe.
3. Une fois en ligne, mettre l'adresse `https://….onrender.com` dans
   `APP_BASE_URL` (Render) et dans la variable GitHub `KEEP_AWAKE_URL`.

Passer ensuite sur un VPS (OVH) : suivre « Base Neon », N2 et N4, avec la même
`DATABASE_URL`. Les données restent dans Neon, rien à copier. Puis vider
`KEEP_AWAKE_URL` et supprimer le service Render.

## Après la bascule

1. Vérifiez que tout marche sur le nouveau domaine pendant quelques jours.
2. Mettez à jour `CAREERJET_REFERER` et l'IP autorisée chez Careerjet.
3. Supprimez l'appli Streamlit Cloud, l'appli Fly.io et le projet Supabase.
4. Supprimez les secrets `DATABASE_URL` / `DATABASE_PASSWORD` du dépôt GitHub
   (Settings → Secrets) : ils ne servent plus.

## Faire apparaître les offres dans Google

Chaque offre en ligne a sa page, `/emplois/…`, avec les données que Google Jobs demande.
Une offre fermée ou expirée disparaît d'elle-même. `APP_BASE_URL` doit être la vraie adresse
du site : elle est écrite dans ces pages et dans le plan du site.

1. Ouvrez [Google Search Console](https://search.google.com/search-console) et ajoutez votre domaine.
2. Dans **Sitemaps**, envoyez `https://VOTRE_DOMAINE/sitemap.xml`.
3. Vérifiez une offre avec le [test des résultats enrichis](https://search.google.com/test/rich-results).

Google décide seul d'afficher une offre, et peut mettre plusieurs jours.
