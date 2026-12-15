"""Jeux partagés par le binôme → BigQuery, dans des tables DÉDIÉES.

    python -m nlp jeux-bigquery                 # simulation : contrôle et compte
    python -m nlp jeux-bigquery --appliquer     # écrit (MERGE : rejouable sans doublon)

- `jeux_entrainement` : vrais avis étiquetés (sentiment, humeur, thèmes), avec leur
  découpage train / val. C'est ce qui permet de réentraîner à l'identique.
- `demo_etablissements`, `demo_avis` : restaurants et avis SYNTHÉTIQUES de la démo.

Les avis synthétiques n'entrent jamais dans `avis_bruts` ni `avis_historique` : ils
fausseraient les vrais indicateurs et le job quotidien les enverrait à l'analyse.
Les tables sont créées par Terraform (terraform/bigquery.tf).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from watchmybusiness.nlp import etiquettes

from .donnees import lire_jsonl


def _etiquette(avis: dict) -> dict:
    e = avis["etiquette"]
    if e["sentiment"] not in etiquettes.SENTIMENTS:
        raise ValueError(f"{avis['review_id']} : sentiment inconnu {e['sentiment']}")
    if e.get("humeur") and e["humeur"] not in etiquettes.HUMEURS:
        raise ValueError(f"{avis['review_id']} : humeur inconnue {e['humeur']}")
    return {
        "sentiment": e["sentiment"], "humeur": e.get("humeur"),
        "themes": [{"theme": t, "polarite": p} for t, p in (e.get("themes") or {}).items()],
    }


def _avis(avis: dict) -> dict:
    return {
        **{k: avis.get(k) for k in ("review_id", "etablissement_id", "date_avis", "note",
                                    "texte", "langue")},
        **_etiquette(avis), "source_etiquette": avis.get("source_etiquette"),
    }


def preparer(donnees: str | Path) -> dict[str, list[dict]]:
    donnees = Path(donnees)
    charge_le = datetime.now(UTC).isoformat()

    entrainement: dict[str, dict] = {}
    for jeu in ("train", "val"):
        for a in lire_jsonl(donnees / "l'asdefalafel" / f"{jeu}_gemini.jsonl"):
            if not a.get("etiquette"):
                continue
            if a["review_id"] in entrainement:
                raise ValueError(f"{a['review_id']} présent deux fois (fuite train / val ?)")
            entrainement[a["review_id"]] = {
                **_avis(a), "jeu": jeu, "texte_traduit": a.get("texte_traduit"),
                "etiquette_modele": a.get("etiquette_modele"), "charge_le": charge_le,
            }

    etablissements, demo = [], []
    for f in sorted((donnees / "demo" / "etablissements").glob("*/fiche.json")):
        fiche = json.loads(f.read_text(encoding="utf-8"))
        if not fiche.get("synthetique"):
            raise ValueError(f"{f} : établissement non marqué synthétique")
        etablissements.append({
            **{k: fiche.get(k) for k in ("etablissement_id", "nom", "metier", "ville", "type",
                                         "type_libelle", "synthetique")},
            "profil": json.dumps(fiche.get("profil"), ensure_ascii=False), "charge_le": charge_le,
        })
        demo += [{**_avis(a), "charge_le": charge_le} for a in lire_jsonl(f.parent / "avis.jsonl")]
    return {"jeux_entrainement": list(entrainement.values()),
            "demo_etablissements": etablissements, "demo_avis": demo}


CLES = {"jeux_entrainement": ("review_id",), "demo_etablissements": ("etablissement_id",),
        "demo_avis": ("review_id",)}


def charger(donnees: str | Path, appliquer: bool = False) -> dict:
    tables = preparer(donnees)
    bilan: dict = {"simulation": not appliquer,
                   "lignes": {t: len(lignes) for t, lignes in tables.items()}}
    if appliquer:
        from watchmybusiness import config as configuration
        from watchmybusiness import entrepot

        cfg = configuration.charger()
        bilan["ecrites"] = {t: entrepot.fusionner(cfg, t, lignes, CLES[t])
                            for t, lignes in tables.items()}
    return bilan
