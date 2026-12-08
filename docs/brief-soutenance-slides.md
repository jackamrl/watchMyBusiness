# Brief soutenance — WatchMyBusiness

Document source pour générer un PowerPoint (Claude / Gamma / etc.).
Ton : clair, professionnel, orienté valeur métier. Public : jury académique + regard commercial.

**Durée cible :** 12–15 min · **~14 diapos** · **Projet :** WatchMyBusiness  
**Équipe :** Jacques + Sarah · **Stack :** GCP · NLP maison (from scratch) · Gemini (relais / étiquetage) · Apify · BigQuery · Cloud Run

---

## Fil conducteur (à répéter)

> La valeur n’est pas dans l’analyse d’un avis isolé : elle est dans l’agrégation hebdomadaire, et dans un modèle qu’on peut corriger et faire réapprendre.

---

## Diapo 1 — Titre

**Titre :** WatchMyBusiness  
**Sous-titre :** Satisfaction client, agrégée chaque semaine — du Google Maps au tableau de bord  
**Ligne technique (petite) :** Pipeline GCP · NLP maison entraîné de zéro · Boucle de feedback  
**Pied :** Noms · Module / formation · Date

*Visuel :* logo / capture discrète du tableau de bord, pas de schéma.

---

## Diapo 2 — Le problème (vue dirigeant)

**Titre :** Trop d’avis pour tout lire, trop peu pour recruter un data scientist

**Bullets :**
- Une PME / un resto reçoit des dizaines d’avis par semaine (Google, TripAdvisor…)
- Ils dorment dans une boîte mail ou un tableur
- Un problème qui s’installe sur 3 semaines (attente, hygiène, livraison…) passe inaperçu jusqu’au chiffre d’affaires

**À dire :** « Ce n’est pas un manque de données. C’est un manque de synthèse actionnable, chaque lundi. »

---

## Diapo 3 — Problématique

**Titre :** Problématique

**Question centrale (grande) :**  
Comment suivre automatiquement la satisfaction client sur une période donnée, et distinguer ce qui a marché de ce qui a coincé ?

**Trois exigences à souligner :**
1. **Automatiquement** — sans lecture manuelle
2. **Sur une période** — la semaine, pas l’avis isolé
3. **Causes** — thèmes / motifs, pas seulement « positif / négatif »

---

## Diapo 4 — Ce que le projet n’est pas

**Titre :** Ce que WatchMyBusiness n’est pas

| Ce n’est pas | C’est |
|---|---|
| ~~Un simple classifieur de sentiment~~ | Un **pilote hebdomadaire** de satisfaction |
| ~~Un outil pour répondre aux avis~~ | Un outil pour **décider** (quoi corriger cette semaine) |
| ~~« On a juste appelé une API »~~ | Un **pipeline industriel** + un **modèle maison** qu’on maîtrise |

**À dire :** « Le sentiment est un moyen. Le livrable, c’est le rapport de la semaine. »

---

## Diapo 5 — Le résultat d’abord

**Titre :** Ce que le gérant reçoit le lundi

**Contenu (captures ou mock) :**
- Tableau de bord : météo business, % positifs / négatifs, thèmes
- Synthèse de la semaine
- Avis « à vérifier » (confiance basse)
- Assistant Watchy (réponses ancrées dans les chiffres de la semaine)

**À dire :** « Voilà le livrable. Ensuite on ouvre le capot. »

---

## Diapo 6 — Architecture (vue d’ensemble)

**Titre :** Architecture GCP

**Schéma en 4 blocs :**
1. **Collecte** — Apify (Google Maps) → Cloud Storage (brut) → BigQuery `avis_bruts`
2. **Analyse** — NLP maison (ou Gemini) → `avis_analyses` (+ humeur, confiance, thèmes)
3. **Rapport** — agrégation hebdo → `rapports_hebdo` (+ e-mail)
4. **Diffusion** — Cloud Run `wmb-web` (API + tableau de bord)

**Orchestration :** Cloud Scheduler → Workflows → Jobs Cloud Run (`collecte` / `analyse` / `rapport`)

**À dire :** « Brut d’abord, analyse ensuite : on peut tout rejouer sans rappeler Apify. »

---

## Diapo 7 — Collecte & données

**Titre :** Des avis réels, pas un dataset Kaggle

**Bullets :**
- Source : Google Maps via Apify (établissement = URL Maps)
- Dépôt brut immuable dans GCS, puis MERGE idempotent dans BigQuery
- Établissement pilote : **L’As du Fallafel** (~3 200–4 600 avis selon les tables)
- Multi-établissements prévu (référentiel `etablissements`)

**À dire :** « On industrialise une vraie source métier, avec reprise sur panne. »

---

## Diapo 8 — NLP maison (from scratch)

**Titre :** Notre modèle — pas une boîte noire externe

**Bullets :**
- Tokenizer BPE + Transformer entraînés **de zéro** (pas de fine-tune BERT Hugging Face)
- Têtes : **sentiment**, **humeur**, **thèmes** (taxonomie restaurant partagée avec Gemini)
- Confiance calibrée → avis incertains « à vérifier » (relais Gemini optionnel)
- Paquet versionné sur GCS (`tokenizer.json` + `modele.pt`)

**Chiffres (à ajuster selon la slide live) :**
- Modèle de démo / feedback : XS, ~0,9 M paramètres
- Analyses maison déjà en base : ~3 180 avis

**À dire :** « On assume le modèle : on peut l’évaluer, le versionner, le réentraîner. »

---

## Diapo 9 — Boucle de feedback (différenciant)

**Titre :** Le gérant corrige → le modèle réapprend

**Étapes (4 cases) :**
1. Correction sentiment / humeur dans le tableau de bord  
2. Enregistrement (BigQuery `corrections`) — **affichage immédiat**  
3. Job `wmb-boucle` : réentraînement léger + garde-fou validation  
4. Nouvelle version sur GCS + **reclassement** des avis  

**Preuve cloud (live) :**
- Correction → version `demo-xs-fb1` acceptée  
- F1 validation en hausse  
- ~3 200 avis reclassés  

**À dire :** « L’humain a le dernier mot tout de suite ; le modèle apprend derrière, seulement s’il ne recule pas. »

---

## Diapo 10 — Tableau de bord & multi-restos

**Titre :** De la démo multi-restos au cloud

**Deux modes :**
- **Démo locale (Sarah)** : ajouter un resto → avis synthétiques réalistes → classés en direct (soutenance / commercial)
- **Cloud** : ajouter un établissement avec **URL Google Maps** → collecte Apify → analyse → tableau de bord

**Fonctions UI :** choix d’établissement, semaines, thèmes, corrections, panneau d’apprentissage

---

## Diapo 11 — Stack & coûts (crédibilité)

**Titre :** Choix techniques assumés

| Couche | Choix |
|---|---|
| Cloud | GCP (Cloud Run, BigQuery, GCS, Workflows) |
| Collecte | Apify |
| Analyse | NLP maison (+ Gemini pour étiquetage / relais) |
| Front | Watchy (React) |
| Infra as code | Terraform + `deployer.ps1` |

**Coûts :** budget maîtrisé (jobs à la demande, BigQuery en lecture agrégée, modèle CPU sur Cloud Run pour la boucle)

---

## Diapo 12 — Démo live (plan)

**Titre :** Démo (2–3 min)

1. Tableau de bord — une semaine, thèmes, avis  
2. **Corriger** un avis mal classé → voir le label changer  
3. (Si le temps) panneau boucle / nouvelle version  
4. (Option) ajouter un établissement / resto de démo  

**URL prod :** `https://wmb-web-….run.app`  
**Démo locale :** `http://localhost:3000` + API `:8010`

---

## Diapo 13 — Limites & suite

**Titre :** Limites franches, suite claire

**Limites :**
- Qualité du modèle liée au volume et à la diversité des labels
- Collecte Apify = coût / latence (minutes, pas secondes)
- Front Watchy cloud encore en consolidation vs démo locale

**Suite :**
- Onboarding cloud d’un resto (Maps → Apify immédiat)
- Remplacer le modèle démo XS par le paquet « Sarah » de production
- Corrections → jeu d’entraînement durable + monitoring de dérive

---

## Diapo 14 — Conclusion

**Titre :** En une phrase

> WatchMyBusiness transforme un flux d’avis Google en **pilotage hebdomadaire**, avec un **NLP maison** qu’on peut **corriger et faire réapprendre**.

**Remerciements / questions**

---

## Annexes (slides de secours, si questions)

### A1 — Pourquoi pas « juste Gemini » ?
Maîtrise, coût à l’échelle, reproductibilité, boucle de feedback sur nos poids.

### A2 — Séparation brut / analyse
Rejouer l’agrégation ou l’analyse ≠ rappeler Apify. Historique réinterprétable.

### A3 — Garde-fou de la boucle
Nouvelle version mise en service seulement si la moyenne F1 (sentiment / humeur) ne recule pas au-delà d’une tolérance.

### A4 — Schéma données (BigQuery)
`etablissements` · `avis_bruts` · `avis_analyses` · `rapports_hebdo` · `corrections` · `boucle_etat` / `boucle_historique`

---

## Consignes pour générer le PowerPoint

1. **Une idée par diapo** ; titres courts ; max 4–5 bullets.  
2. Style : fond clair, accent sombre/émeraude, **pas** de thème violet générique.  
3. Diapos 5, 9, 12 = places pour **captures d’écran** (laisser un cadre « capture »).  
4. Diapo 6 = schéma simple (flèches), pas un organigramme illisible.  
5. Prévoir une **version commerciale** (retirer A1–A4 et alléger la diapo 8) et une **version jury** (garder annexes).  
6. Ne pas inventer de chiffres hors de ce brief ; si un chiffre manque, écrire « [à confirmer] ».
