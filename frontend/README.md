# WatchMyBusiness — tableau de bord

Tableau de bord de satisfaction client de **L'As du Fallafel** : les vrais avis Google Maps et
TripAdvisor, chacun classé par **notre propre modèle NLP** (Transformer entraîné de zéro) :
sentiment, humeur, thèmes et confiance. Aucune donnée inventée, aucun modèle externe.

- **Rapport du lundi** : synthèse factuelle de la semaine (mêmes règles que le rapport e-mail).
- **Humeur des clients** et **avis à vérifier** (confiance du modèle sous son seuil).
- **Thèmes** positifs / négatifs, évolution sur 12 semaines, flux d'avis filtrable.
- **Watchy** : assistant à règles qui répond uniquement à partir des chiffres de la semaine
  et cite les avis concernés (`AV-0042`).

## Lancer

Deux terminaux, depuis la racine du dépôt `watchMyBusiness` :

```bash
# 1. API locale : notre modèle, plusieurs restaurants, boucle d'apprentissage (port 8010)
.venv/bin/python -m nlp serveur-demo

# 2. Le tableau de bord (http://localhost:3000)
cd frontend && npm install && npm run dev
```

Sans l'API, le tableau de bord affiche L'As du Fallafel depuis `src/data/donnees-modele.json`
(mode « données embarquées », sans correction ni réentraînement).

## Mode cloud : les vrais avis de BigQuery

```bash
cd frontend && npm run dev:cloud    # http://localhost:3000, /api relayé vers Cloud Run
npm run build:cloud                 # écrit dans frontend/dist/
```

- Bascule **« Notre modèle / Gemini »** dans la barre du haut ; la correction d'avis et le
  réentraînement ne sont proposés que sur « Notre modèle ».
- **Attention** : `dev:cloud` parle à la **vraie** API. Corriger un avis écrit dans BigQuery et
  peut lancer le job `wmb-boucle`. Autre cible : variable `VITE_API_BASE`.
- En production, le Dockerfile construit ce front et `wmb-web` le sert à la racine.

## Démo : plusieurs restaurants et boucle d'apprentissage

- **Choisir un restaurant** dans le sélecteur ; **« Ajouter un restaurant »** génère ~700 avis
  réalistes sur 26 semaines (pizzeria, sushi, burger, crêperie, brasserie) puis les fait
  classer par notre modèle, en moins d'une seconde. Ces avis sont **synthétiques** : ils sont
  signalés « Démo ». Pré-générer en ligne de commande :
  `python -m nlp generer-avis --type pizzeria --nom "Pizzeria Bella Napoli"`.
- **Corriger** un avis (sentiment, humeur) : la correction s'affiche tout de suite.
- **Boucle** : à partir de 5 nouvelles corrections, le modèle est réentraîné en tâche de fond
  (≈ 10 s : dernier bloc du Transformer et têtes, corrections + rappel des avis d'origine).
  La nouvelle version n'est mise en service que si elle ne recule pas sur la validation ;
  tous les avis sont alors reclassés et le tableau se rafraîchit tout seul.
- **Justesse du modèle** : sur un restaurant de démo, la réponse de chaque avis généré est
  connue ; le panneau affiche la part de sentiments et d'humeurs justes (avis non corrigés).
- « Revenir au modèle de base » efface corrections et versions réentraînées.

## Watchy : notre modèle comprend, Gemini en secours

- **Comprendre** : notre Transformer (encodeur du modèle d'avis + 4 têtes) lit la question :
  intention (résumé, problème n°1, thème, comparaison…), thème, polarité, période.
- **Répondre** : la réponse est construite avec les chiffres de la semaine et cite les avis.
- **Secours** : si le modèle n'est pas sûr (confiance < 0,9), si la question porte sur
  plus de deux semaines (« depuis l'été », « ma pire semaine ») ou sort du cadre, Gemini répond à partir des mêmes faits ; un vérificateur rejette tout chiffre ou
  avis absent des faits. Le badge sous chaque réponse dit qui a répondu.
- Activer le secours en local : copier `.env.example` en `.env` (ignoré par git) et y coller
  la clé AI Studio après `GEMINI_API_KEY=` ; l'API la lit au démarrage. Sans clé, Watchy
  propose ce qu'il sait faire.
- Entraîner / évaluer : `python -m nlp watchy-entrainer` (≈ 1 min 30 sur Mac, 3 modèles),
  `python -m nlp watchy-evaluer`, `python -m nlp watchy-comprendre "ta question"`.
- Politesse : « hello », « merci », « qui es-tu ? » reçoivent une vraie réponse ; « bonjour,
  quel est mon problème ? » est traité comme une question sur le problème.
- Toujours une réponse : modèle sûr → notre réponse ; sinon Gemini ; Gemini absent, en
  panne, au-delà de son quota ou rejeté → réponse prudente de notre modèle ; API arrêtée →
  règles du navigateur (badge « Règles locales »).

| Watchy v2 (décembre) | v1 | v2 |
|---|---|---|
| Politesse, 24 questions écrites à la main | 83 % | 96 % |
| Longue période, 12 questions écrites à la main : intention juste | 42 % | 83 % |
| Longue période : envoyées à Gemini (qui a l'historique) | 13 % | 75 % |
| 63 vraies questions : intention juste | 78 % | 81 % |
| 63 vraies questions : traitées sans Gemini | 82 % | 80 % |
| Gabarits jamais vus : intention juste | 49 % | 54 % |
| Gabarits jamais vus : hors sujet envoyé à Gemini | 58 % | 89 % |

Faits envoyés à Gemini : semaine affichée et précédente (avec leurs avis), plus une ligne
par semaine depuis le début du suivi (avis, note, % positifs / négatifs, thèmes) pour
les questions d'évolution (« ça s'améliore depuis l'été ? »).

Les tests de politesse et les gabarits sont écrits par nous : chiffres à prendre comme
indicatifs.

### Activer Watchy sur le site (désactivé par défaut)

Sans activation, le site garde les règles du navigateur (aucun coût). Pour l'activer :

1. Déposer le modèle : `gcloud storage cp modeles/watchy/watchy-v2/* gs://<projet>-modeles/watchy-v2/`
2. Dans `terraform.tfvars` : `watchy_actif = true`, puis `terraform apply`. Le service web
   passe à 1 Gio, lit le bucket des modèles et peut appeler Gemini (Vertex AI, ou la clé
   `gemini-api-key` si `gemini_par_cle = true`).
3. Coût : chaque question non comprise appelle Gemini ; plafond de 200 appels par heure
   et par instance (`WATCHY_QUOTA`).

## Mettre à jour les données

Les données sont produites par le module NLP du dépôt (modèle `nlp-S-duo`), depuis la
racine de `watchMyBusiness` :

```bash
.venv/bin/python -m nlp tableau-demo
cp data/demo/tableau.json frontend/src/data/donnees-modele.json
```
