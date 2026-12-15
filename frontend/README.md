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
- Le build ne va plus dans `app/watchmybusiness/static/` : il effaçait la page de production.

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
- **Secours** : si le modèle n'est pas sûr (confiance < 0,6) ou que la question sort du
  cadre, Gemini répond à partir des mêmes faits ; un vérificateur rejette tout chiffre ou
  avis absent des faits. Le badge sous chaque réponse dit qui a répondu.
- Activer le secours : lancer l'API avec la variable `GEMINI_API_KEY` (clé AI Studio).
  Sans clé, Watchy le signale et propose ce qu'il sait faire.
- Entraîner / évaluer : `python -m nlp watchy-entrainer` (≈ 80 s sur Mac, 3 modèles),
  `python -m nlp watchy-evaluer`, `python -m nlp watchy-comprendre "ta question"`.

## Mettre à jour les données

Les données sont produites par le module NLP du dépôt (modèle `nlp-S-duo`), depuis la
racine de `watchMyBusiness` :

```bash
.venv/bin/python -m nlp tableau-demo
cp data/demo/tableau.json frontend/src/data/donnees-modele.json
```
