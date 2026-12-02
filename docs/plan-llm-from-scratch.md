# WatchMyBusiness — plan « LLM from scratch »

| | |
|---|---|
| Objet | concevoir, entraîner et évaluer notre propre modèle de langage, puis le comparer à Gemini |
| Matériel d'entraînement | RTX 3070 Ti Laptop (8 Go), 16 Go de RAM |
| Production | pipeline GCP existant (Cloud Run, BigQuery, Cloud Storage) |
| Durée | 10 semaines, binôme |

---

## 1. Objectif et question de recherche

Aujourd'hui, l'analyse des avis repose entièrement sur Gemini, un modèle externe.
Nous construisons notre **propre modèle de langage, de zéro** : découpage du
texte, architecture transformer, pré-entraînement, spécialisation, évaluation,
mise en production.

> **Question** : un petit modèle de langage (10 à 50 M de paramètres) conçu et
> entraîné par nous, spécialisé sur les avis clients, peut-il approcher la
> qualité de Gemini sur l'analyse d'avis, pour un coût et une dépendance
> nettement inférieurs ?

### Périmètre

| Nous faisons | Nous ne faisons pas |
|---|---|
| tokenizer BPE codé à la main | réutiliser un tokenizer existant pour notre modèle |
| transformer décodeur (type GPT) codé en PyTorch, sans bibliothèque de modèles | utiliser Hugging Face `transformers` pour **notre** modèle (seulement pour la référence CamemBERT) |
| pré-entraînement sur du français puis sur des avis | rivaliser avec Gemini en rédaction libre |
| spécialisation : sentiment (4 classes) et thèmes (8, multi-étiquettes) | remplacer l'agent de rapport hebdomadaire (il reste sur Gemini, choix argumenté) |
| évaluation rigoureuse sur un jeu annoté à la main | |
| intégration dans le pipeline de production | |

---

## 2. Architecture cible

```mermaid
flowchart LR
    subgraph Donnees["Données"]
        AP["Apify<br/>15 restaurants · ~25 000 avis"]
        WK["Wikipédia FR<br/>extrait ~1 Go"]
        GEM["Gemini<br/>annotation automatique"]
        HUM["Annotation humaine<br/>300 avis de test"]
    end

    subgraph Entrainement["Entraînement (RTX 3070 Ti)"]
        TOK["Tokenizer BPE<br/>from scratch"]
        PRE["Pré-entraînement<br/>prédiction du mot suivant"]
        FT["Spécialisation<br/>sentiment + thèmes"]
        EVA["Évaluation<br/>vs NB, CamemBERT, Gemini"]
    end

    subgraph Production["Production (GCP)"]
        GCS[("Cloud Storage<br/>modèles versionnés")]
        JOB["Job analyse<br/>notre modèle d'abord"]
        FB["Gemini<br/>si confiance faible"]
        BQ[("BigQuery<br/>analyses + modèle utilisé")]
        WEB["Tableau de bord<br/>comparaison des modèles"]
    end

    WK --> TOK
    AP --> TOK --> PRE --> FT --> EVA
    AP --> GEM --> FT
    HUM --> EVA
    EVA -->|modèle retenu| GCS --> JOB
    JOB -->|confiance < seuil| FB
    JOB --> BQ --> WEB
    FB --> BQ
```

Principe : **Gemini sert de professeur** (il annote les avis d'entraînement),
**notre modèle est l'élève** (distillation), et **l'humain est l'arbitre** (jeu
de test annoté à la main, jamais vu à l'entraînement).

---

## 3. Lots de travail

### L1 — Corpus (semaines 1 à 2)

| Tâche | Détail |
|---|---|
| Collecte d'avis | 15 restaurants parisiens variés (prix, cuisine, note moyenne), ~1 500 avis chacun, via le job de collecte existant |
| Corpus généraliste | extrait de Wikipédia FR (~1 Go de texte, ~250 M de tokens) pour apprendre le français |
| Nettoyage | normalisation Unicode, suppression des doublons et des avis vides, détection de langue |
| Découpage | entraînement / validation / test **par restaurant** (les restaurants du test ne sont jamais vus à l'entraînement : pas de fuite) |

**Livrable** : tables BigQuery `corpus_avis` et fichiers d'entraînement versionnés dans Cloud Storage, statistiques du corpus.

### L2 — Annotation (semaines 2 à 3)

| Tâche | Détail |
|---|---|
| Guide d'annotation | définitions et exemples limites pour chaque sentiment et chaque thème |
| Jeu de test « or » | 300 avis annotés **par vous deux indépendamment**, puis désaccords arbitrés |
| Accord inter-annotateurs | kappa de Cohen : mesure la difficulté réelle de la tâche (plafond humain) |
| Annotations « argent » | Gemini annote les ~25 000 avis d'entraînement (pipeline existant) |
| Outil | petite page d'annotation servie par le service web, résultats dans BigQuery |

**Livrable** : guide d'annotation, jeu de test, kappa, annotations Gemini.

### L3 — Modèle simple fait main (semaine 3)

Classifieur bayésien naïf et régression logistique sur TF-IDF, **codés en numpy**
(sans scikit-learn). Gestion de la négation. Sert de plancher : tout modèle plus
complexe doit faire mieux.

**Livrable** : `modele/reference/`, scores sur le jeu de test.

### L4 — Tokenizer BPE from scratch (semaine 4)

| Élément | Choix |
|---|---|
| Algorithme | Byte-Pair Encoding au niveau octet (gère tous les caractères, emojis compris) |
| Vocabulaire | 8 000 et 16 000 jetons, comparés |
| Entraînement | sur un mélange Wikipédia + avis |
| Tests | encodage puis décodage = texte d'origine ; nombre moyen de jetons par mot |

**Livrable** : `modele/tokenizer.py`, vocabulaire entraîné, tests unitaires.

### L5 — Transformer from scratch (semaines 4 à 5)

Décodeur de type GPT, entièrement écrit en PyTorch :

| Composant | Choix |
|---|---|
| Plongements | jetons + positions rotatives (RoPE) |
| Bloc | attention multi-têtes causale, normalisation RMSNorm, couche dense SwiGLU, connexions résiduelles |
| Contexte | 256 jetons (un avis tient presque toujours dedans) |
| Tailles | **S** ~6 M (4 couches, d=256) · **M** ~20 M (6 couches, d=384) · **L** ~45 M (8 couches, d=512) |
| Tests | dimensions, masque causal, sur-apprentissage d'un seul lot (le modèle doit pouvoir mémoriser) |

**Livrable** : `modele/transformer.py`, tests, nombre de paramètres par taille.

### L6 — Pré-entraînement (semaines 5 à 6)

| Étape | Données | Objectif |
|---|---|---|
| 1. Français général | Wikipédia FR | apprendre la langue |
| 2. Adaptation au domaine | ~25 000 avis | apprendre le vocabulaire des avis (attente, service, falafel…) |

Réglages pour 8 Go : précision bf16, accumulation de gradients, points de
reprise réguliers. Estimation : **~1 à 3 h par taille de modèle** pour 250 M de
jetons (machine branchée sur secteur, bien ventilée).

Suivi : perte et **perplexité** sur la validation, courbes par taille de modèle.

**Livrable** : 3 modèles pré-entraînés, courbes d'apprentissage, exemples de textes générés.

### L7 — Spécialisation (semaine 7)

Deux têtes ajoutées sur le modèle pré-entraîné :

- **sentiment** : 4 classes (POSITIF, NEGATIF, NEUTRE, MIXTE) ;
- **thèmes** : 8 sorties indépendantes (un avis peut en avoir plusieurs).

Entraînement sur les annotations Gemini (distillation), sélection sur la
validation. Variante bonus : sortie générative au format JSON, comme Gemini.

**Livrable** : modèles spécialisés, seuils de décision par thème.

### L8 — Évaluation (semaine 8)

Tous les modèles sur **le même jeu de test humain** :

| Modèle | Rôle |
|---|---|
| Bayésien naïf / régression logistique (numpy) | plancher |
| Notre transformer S, M, L sans pré-entraînement | effet du pré-entraînement |
| Notre transformer S, M, L pré-entraîné | **notre modèle** |
| CamemBERT ajusté | référence « petit modèle » de l'état de l'art |
| Gemini 3.5 Flash | référence « grand modèle » |
| Accord entre annotateurs humains | plafond |

Mesures : F1 macro et par classe, matrice de confusion, F1 par thème,
calibration de la confiance, **coût et latence pour 1 000 avis**, analyse
qualitative des erreurs (négation, ironie, avis multilingues, avis mixtes).

**Livrable** : rapport d'évaluation avec tableaux et graphiques.

### L9 — Mise en production (semaine 9)

| Élément | Réalisation |
|---|---|
| Export | poids + tokenizer dans Cloud Storage, versionnés |
| Inférence | sur CPU dans le job d'analyse (un modèle de 20 M de paramètres n'a pas besoin de GPU) |
| Routage | notre modèle d'abord ; **Gemini seulement si la confiance est sous un seuil** |
| Traçabilité | la colonne `modele` de `avis_analyses` indique qui a classé chaque avis |
| Surveillance | taux d'accord hebdomadaire entre notre modèle et Gemini sur un échantillon (dérive) |
| Tableau de bord | page « modèles » : part des avis traités par chacun, accord, coût évité |

**Livrable** : pipeline en production avec notre modèle, mesures de coût réel.

### L10 — Restitution (semaine 10)

Rapport final, support de soutenance, démonstration en direct (un avis saisi,
classé par notre modèle et par Gemini côte à côte).

---

## 4. Planning

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    axisFormat  %d/%m
    section Données
    L1 Corpus                 :l1, 2026-10-26, 14d
    L2 Annotation             :l2, 2026-11-02, 14d
    section Modèles
    L3 Modèle simple numpy    :l3, 2026-11-09, 7d
    L4 Tokenizer BPE          :l4, 2026-11-16, 7d
    L5 Transformer            :l5, 2026-11-16, 14d
    L6 Pré-entraînement       :l6, 2026-11-30, 14d
    L7 Spécialisation         :l7, 2026-12-14, 7d
    section Résultats
    L8 Évaluation             :l8, 2026-12-21, 7d
    L9 Production             :l9, 2026-12-28, 7d
    L10 Restitution           :l10, 2027-01-04, 7d
```

## 5. Répartition dans le binôme

| Membre A — modèle | Membre B — données et production |
|---|---|
| tokenizer BPE, transformer, pré-entraînement, spécialisation | collecte, nettoyage, guide et outil d'annotation, modèle simple numpy |
| courbes d'apprentissage, choix des tailles | intégration GCP, routage par confiance, tableau de bord |
| **en commun** : annotation du jeu de test, évaluation, rapport, soutenance | |

## 6. Critères de réussite

| Critère | Cible |
|---|---|
| Tokenizer | encodage réversible à 100 %, < 1,5 jeton par mot en français |
| Pré-entraînement | perplexité en baisse régulière, textes générés grammaticalement plausibles |
| Sentiment | notre meilleur modèle **> modèle simple** et **≥ 85 % du F1 macro de Gemini** |
| Thèmes | F1 micro ≥ 0,70 |
| Production | ≥ 70 % des avis traités sans Gemini, coût d'analyse divisé d'autant |
| Rigueur | jeu de test jamais vu à l'entraînement, kappa publié, erreurs analysées |

Les cibles sont des hypothèses : un résultat en dessous, s'il est mesuré et
expliqué, reste un résultat.

## 7. Risques

| Risque | Parade |
|---|---|
| Mémoire GPU insuffisante | bf16, accumulation de gradients, réduction du contexte ou de la taille |
| Portable qui chauffe ou se met en veille | entraînements courts avec points de reprise, alimentation secteur |
| Annotations Gemini bruitées | évaluation sur le jeu humain uniquement ; mesure de l'accord Gemini / humains |
| Classes déséquilibrées (peu de MIXTE / NEUTRE) | pondération des classes, F1 macro plutôt qu'exactitude |
| Thèmes trop rares | seuils par thème, regroupement si nécessaire |
| Retard | L3 et L8 suffisent déjà à répondre à la question ; L9 peut être réduit |

## 8. Budget

| Poste | Estimation |
|---|---|
| Apify (~25 000 avis) | quelques dizaines de dollars au plus, à confirmer sur la page tarifaire de l'acteur |
| Gemini (annotation de ~25 000 avis) | quelques euros |
| Entraînement | gratuit (GPU personnel) |
| GCP en production | inchangé, dans le budget actuel |

## 9. Organisation du code

```
modele/
  donnees.py          préparation des corpus, découpages
  tokenizer.py        BPE from scratch
  transformer.py      architecture
  pretrain.py         pré-entraînement
  specialiser.py      têtes sentiment et thèmes
  evaluer.py          métriques et comparaisons
  reference/          bayésien naïf et régression logistique en numpy
  tests/
app/watchmybusiness/
  modele_maison.py    inférence en production, routage par confiance
```
