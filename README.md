# WatchMyBusiness — satisfaction client, semaine après semaine

Les avis Google Maps d'un établissement sont collectés chaque jour, classés un par un par
**notre propre modèle NLP** (un Transformer entraîné de zéro : sentiment, humeur, thèmes,
confiance), puis résumés en un rapport hebdomadaire lisible par le gérant. Tout tourne sur
Google Cloud, sans serveur à administrer.

Gemini a étiqueté les avis d'entraînement ; il reste disponible comme référence de
comparaison et rédige le rapport du lundi.

Établissement pilote : **L'As du Fallafel** (Paris, ~14 800 avis Google).
Architecture détaillée : [`docs/architecture.md`](docs/architecture.md).

```
Chaque jour 06:00   Workflows wmb-quotidien
                      ├─1─▶ wmb-collecte   Apify (nouveaux avis seulement) ─▶ Cloud Storage ─▶ avis_bruts
                      └─2─▶ wmb-analyse    modèle maison ─▶ avis_analyses ─▶ rapports_hebdo
Lundi 08:00         wmb-rapport            KPI SQL + rédaction Gemini ─▶ rapports_hebdo + e-mail
Depuis le site      nouvel établissement ─▶ wmb-collecte ciblé : collecte, analyse, rapports, e-mail
                    correction d'un avis ─▶ wmb-boucle : réentraînement, puis garde-fou
```

Le service public `wmb-web` sert le tableau de bord sur `/` et l'API sur `/api/`.

## Structure du dépôt

```
app/watchmybusiness/     image Docker unique (jobs + service web)
  collecte.py, apify.py  collecte, puis enchaînement pour un nouvel établissement
  analyse.py, nlp/       classement par le modèle maison (ou Gemini : gemini.py)
  rapport.py, courriel.py  rapport du lundi et e-mails
  onboarding.py          création d'un établissement depuis le site
  boucle_cloud.py        corrections du gérant et réentraînement
  web.py                 API et service du tableau de bord
nlp/                     entraînement, évaluation, démo locale, Watchy (python -m nlp …)
frontend/                tableau de bord React (démo locale et cloud)
terraform/               toute l'infrastructure GCP
tests/                   tests unitaires (sans accès réseau)
outils/diagnostic.py     essais locaux contre le vrai projet
deployer.ps1             déploiement de bout en bout
```

## Données et modèles

`data/` et `modeles/` ne sont **jamais** versionnés. Les modèles sont sur Cloud Storage :

```powershell
$B = "gs://watch-my-business-512316-modeles"
New-Item -ItemType Directory -Force modeles\fallafel\nlp-S-duo, modeles\watchy\watchy-v2 | Out-Null
gcloud storage cp "$B/fallafel-v3+fallafel-v4/*" modeles\fallafel\nlp-S-duo\   # classement des avis
gcloud storage cp "$B/watchy-v2/*" modeles\watchy\watchy-v2\                  # questions à Watchy
```

Dans BigQuery, `jeux_entrainement` contient les vrais avis étiquetés ; `demo_avis` et
`demo_etablissements` ne contiennent que des données **synthétiques**.

Démo locale (plusieurs restaurants, boucle, Watchy) : voir
[`frontend/README.md`](frontend/README.md) et [`nlp/README.md`](nlp/README.md).

## Déployer

Prérequis : `gcloud` connecté, Terraform ≥ 1.6, un projet GCP avec facturation.

```powershell
Copy-Item terraform\terraform.tfvars.example terraform\terraform.tfvars   # à compléter
$env:APIFY_TOKEN = "apify_api_..."
.\deployer.ps1
```

Le script crée le bucket d'état Terraform, construit l'image par Cloud Build,
applique l'infrastructure et range le jeton Apify dans Secret Manager (une seule
fois ; `-RemplacerJetonApify` pour le changer et désactiver l'ancien).

## Intégration et déploiement continus

| | Quand | Quoi |
|---|---|---|
| **CI** (`.github/workflows/ci.yml`) | à chaque PR | lint et tests Python, types, tests et build du front, validation Terraform, construction de l'image |
| **Déploiement** (`.github/workflows/deploiement.yml`) | à la main (Actions > Déploiement > *Run workflow*, branche `main`) | rejoue la CI, publie l'image, contrôle une version candidate **sans trafic**, puis bascule |

Pour déployer à chaque fusion dans `main`, créer la variable de dépôt `DEPLOIEMENT_AUTO` = `true`
(*Settings > Secrets and variables > Actions > Variables*).

GitHub s'authentifie sans clé (`terraform/cicd.tf`) : seule la branche `main` de ce dépôt est
acceptée, et son compte ne peut que changer l'image. L'infrastructure s'applique à la main :
`terraform -chdir=terraform plan`, puis `apply`.

**Revenir en arrière** : `gcloud run revisions list --service wmb-web --region europe-west1`, puis
`gcloud run services update-traffic wmb-web --region europe-west1 --to-revisions REVISION=100`.

## Exploiter

```powershell
gcloud workflows run wmb-quotidien --location europe-west1        # collecte + analyse
gcloud run jobs execute wmb-rapport --region europe-west1 --wait  # rapport de la semaine écoulée
gcloud run jobs execute wmb-rapport --region europe-west1 --wait --args="rapport,--date-fin,2026-10-18"
gcloud run jobs execute wmb-collecte --region europe-west1 --wait --args="rejouer,--prefixe,as-du-fallafel/"
terraform -chdir=terraform output tableau_de_bord                 # URL du tableau de bord
```

**Ajouter un établissement** : depuis le site, « Ajouter un restaurant », avec le lien Google
Maps. Le tableau se remplit en 2 à 3 minutes et le gérant reçoit son premier rapport si son
e-mail est renseigné. Limite : 8 établissements actifs (`MAX_ETABLISSEMENTS`), car le site est
public et chaque création déclenche une collecte payante.

**Accès gérant** : créer un établissement, corriger un avis ou réentraîner demande un code, rangé
dans le secret `code-gerant` ; la consultation reste publique. Lire le code :
`gcloud secrets versions access latest --secret code-gerant`. Ajouter une version le change et
déconnecte tout le monde en une minute.

**Rattraper un trou de collecte** (plafonné à 400 avis) :
`gcloud run jobs execute wmb-collecte --region europe-west1 --wait --update-env-vars ETABLISSEMENT_ID=as-du-fallafel,MAX_AVIS=400`

**E-mail** (facultatif) : renseigner `smtp` dans `terraform.tfvars` et déposer le mot de passe
d'application dans le secret `smtp-mot-de-passe`.

**Faire évoluer l'analyse Gemini** : modifier le prompt ou la taxonomie, incrémenter
`VERSION_PROMPT` dans `gemini.py`, redéployer. Le job d'analyse retraite tout
l'historique sous la nouvelle version, sans écraser l'ancienne : on peut comparer.

## Looker Studio

1. [lookerstudio.google.com](https://lookerstudio.google.com) → *Créer* → *Source de données* → **BigQuery**.
2. Projet `watch-my-business-512316` → dataset `watchmybusiness` → `v_kpi_semaine`, puis `v_themes` et `rapports_hebdo`.
3. Graphiques conseillés : `semaine` × `pct_positif` / `pct_negatif` ; `theme` × enregistrements filtré sur `polarite = negatif` ; tableau `semaine_id`, `tendance`, `synthese`.

## Développer

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest                       # tests unitaires
.venv\Scripts\ruff check app tests outils            # lint
.venv\Scripts\python outils\diagnostic.py --help     # modeles | analyse | agent | web
```

Les outils de diagnostic utilisent les identifiants `gcloud auth application-default login`.

## Coût

Environ 0,06 $ d'Apify pour 100 avis ; seuls les avis plus récents que le dernier connu sont
demandés. Le classement par notre modèle ne coûte aucun jeton. Un budget de 5 € alerte par
e-mail à 50 % et 100 %.
