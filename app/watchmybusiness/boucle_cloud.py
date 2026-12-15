"""Job Cloud Run « boucle » : corrections BigQuery → réentraînement → reclassement.

Même logique que `nlp.boucle` en local, adaptée au cloud :
  1. lit les corrections non encore apprises ;
  2. télécharge le paquet en service (boucle_etat ou MODELE_MAISON) ;
  3. réentraîne légèrement (dernier bloc + têtes) avec replay depuis BigQuery ;
  4. garde-fou validation : n'accepte que si le F1 ne recule pas ;
  5. publie la nouvelle version sur GCS, met à jour boucle_etat ;
  6. reclasse tous les avis sous le nouveau version_prompt.
"""

from __future__ import annotations

import json
import logging
import os
import random
import shutil
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from . import entrepot
from .config import Config
from .nlp import etiquettes
from .nlp.service import FACULTATIFS, FICHIERS, telecharger

journal = logging.getLogger(__name__)

TOLERANCE = 0.02
REPETITIONS = 16
NB_REPLAY = 600
NB_VAL = 300


def _moyenne(scores: dict | None) -> float | None:
    vals = [scores[k] for k in ("f1_sentiment", "f1_humeur") if scores and k in scores]
    return round(sum(vals) / len(vals), 4) if vals else None


def _bucket_modeles(config: Config) -> str:
    return os.environ.get("BUCKET_MODELES") or f"{config.projet}-modeles"


def _uri(bucket: str, version: str) -> str:
    return f"gs://{bucket}/{version.strip('/')}/"


def lire_etat(config: Config) -> dict | None:
    lignes = entrepot.requete(
        config,
        f"SELECT * FROM {config.table('boucle_etat')} WHERE id = 'actuel' LIMIT 1",
    )
    return lignes[0] if lignes else None


def ecrire_etat(config: Config, **champs) -> None:
    actuel = lire_etat(config) or {}
    ligne = {
        "id": "actuel",
        "version": champs.get("version", actuel.get("version") or config.version_modele),
        "paquet": champs.get("paquet", actuel.get("paquet") or config.modele_maison),
        "nb_corrections": int(champs.get("nb_corrections", actuel.get("nb_corrections") or 0)),
        "mis_a_jour": datetime.now(UTC).isoformat(),
        "en_cours": bool(champs.get("en_cours", False)),
        "erreur": champs.get("erreur"),
    }
    entrepot.fusionner(config, "boucle_etat", [ligne], ("id",))


def corrections_dernieres(config: Config) -> list[dict]:
    """Dernière correction par review_id."""
    return entrepot.requete(
        config,
        f"""
        SELECT * FROM {config.table('corrections')}
        QUALIFY ROW_NUMBER() OVER (PARTITION BY review_id ORDER BY corrige_le DESC) = 1
        ORDER BY corrige_le
        """,
    )


def nb_en_attente(config: Config) -> int:
    etat = lire_etat(config)
    deja = int(etat["nb_corrections"]) if etat and etat.get("nb_corrections") is not None else 0
    return max(0, len(corrections_dernieres(config)) - deja)


def etat_api(config: Config) -> dict:
    etat = lire_etat(config)
    hist = entrepot.requete(
        config,
        f"""
        SELECT * FROM {config.table('boucle_historique')}
        ORDER BY numero DESC LIMIT 10
        """,
    )
    hist = [entrepot.serialisable(h) for h in hist]
    seuil = int(os.environ.get("BOUCLE_SEUIL", "1"))
    return {
        "version": (etat or {}).get("version") or config.version_modele,
        "paquet": (etat or {}).get("paquet") or config.modele_maison,
        "nb_corrections": len(corrections_dernieres(config)),
        "nb_en_attente": nb_en_attente(config),
        "seuil_auto": seuil,
        "auto": True,
        "en_cours": ({"debut": (etat or {}).get("mis_a_jour")}
                     if (etat or {}).get("en_cours") else None),
        "erreur": (etat or {}).get("erreur"),
        "dernier": hist[0] if hist else None,
        "historique": list(reversed(hist)),
    }


def declencher_job(config: Config) -> bool:
    """Lance wmb-boucle via l'API Cloud Run v2. Retourne False si déjà en cours."""
    etat = lire_etat(config)
    if etat and etat.get("en_cours"):
        return False
    from . import jobs_run

    jobs_run.lancer(config, os.environ.get("JOB_BOUCLE", "wmb-boucle"))
    ecrire_etat(config, en_cours=True, erreur=None)
    return True


def _exporter_jeu(config: Config, limite: int, graine: int) -> tuple[Path, Path]:
    """Replay + validation à partir des analyses maison / Gemini déjà en base."""
    lignes = entrepot.requete(
        config,
        f"""
        SELECT b.texte, a.sentiment, a.humeur, a.themes
        FROM {config.table('avis_bruts')} b
        JOIN (
          SELECT * FROM {config.table('avis_analyses')}
          WHERE sentiment IS NOT NULL
          QUALIFY ROW_NUMBER() OVER (PARTITION BY review_id ORDER BY analyse_le DESC) = 1
        ) a USING (review_id)
        WHERE b.texte IS NOT NULL
        ORDER BY b.date_avis
        """,
    )
    if len(lignes) < 20:
        raise SystemExit("Pas assez d'avis étiquetés en BigQuery pour le replay/validation.")
    rng = random.Random(graine)
    melange = list(lignes)
    rng.shuffle(melange)
    n_val = min(NB_VAL, max(20, len(melange) // 10))
    val_raw, rest = melange[:n_val], melange[n_val:]
    replay_raw = rng.sample(rest, min(NB_REPLAY, len(rest)))

    def _vers_jsonl(raw: list[dict], chemin: Path) -> None:
        with open(chemin, "w", encoding="utf-8") as f:
            for l in raw:
                themes = {}
                for t in l.get("themes") or []:
                    if isinstance(t, dict) and t.get("theme") and t.get("polarite"):
                        themes[t["theme"]] = t["polarite"]
                etiq = {"sentiment": l.get("sentiment"), "humeur": l.get("humeur"),
                        "themes": themes or None}
                f.write(json.dumps({"texte": l["texte"], "etiquette": etiq},
                                   ensure_ascii=False) + "\n")

    tmp = Path(tempfile.mkdtemp(prefix="boucle-jeux-"))
    replay, val = tmp / "replay.jsonl", tmp / "val.jsonl"
    _vers_jsonl(replay_raw, replay)
    _vers_jsonl(val_raw, val)
    return replay, val


def _jeu_corrections(corrections: list[dict], replay: Path, graine: int) -> Path:
    from nlp.donnees import lire_jsonl

    rng = random.Random(graine)
    lignes = [l for l in lire_jsonl(replay) if l.get("etiquette")]
    lignes = rng.sample(lignes, min(NB_REPLAY, len(lignes))) if lignes else []
    for c in corrections:
        etiq = {k: c[k] for k in ("sentiment", "humeur") if c.get(k)}
        if not etiq or not c.get("texte"):
            continue
        lignes += [{"texte": c["texte"], "etiquette": etiq}] * REPETITIONS
    rng.shuffle(lignes)
    f = Path(tempfile.mkstemp(prefix="boucle-train-", suffix=".jsonl")[1])
    with open(f, "w", encoding="utf-8") as sortie:
        for l in lignes:
            sortie.write(json.dumps(l, ensure_ascii=False) + "\n")
    return f


def _publier_paquet(local: Path, bucket: str, version: str) -> str:
    from google.cloud import storage

    client = storage.Client()
    b = client.bucket(bucket)
    prefixe = version.strip("/")
    for nom in (*FICHIERS, *FACULTATIFS):
        src = local / nom
        if src.exists():
            b.blob(f"{prefixe}/{nom}").upload_from_filename(str(src))
    return _uri(bucket, version)


def _reclasser(config: Config, uri_paquet: str, version: str) -> int:
    """Classe tous les avis bruts sous `version` (MERGE idempotent)."""
    from .nlp.service import ModeleMaison

    modele = ModeleMaison.depuis_uri(uri_paquet)
    avis = entrepot.requete(
        config,
        f"""
        SELECT b.review_id, b.etablissement_id, b.date_avis, b.note, b.texte
        FROM {config.table('avis_bruts')} b
        LEFT JOIN {config.table('avis_analyses')} a
          ON a.review_id = b.review_id AND a.version_prompt = @version
        WHERE a.review_id IS NULL AND b.texte IS NOT NULL
        ORDER BY b.date_avis DESC
        """,
        {"version": version},
    )
    if not avis:
        journal.info("Aucun avis à reclasser pour %s", version)
        return 0
    maintenant = datetime.now(UTC).isoformat()
    total = 0
    for i in range(0, len(avis), 64):
        lot = avis[i : i + 64]
        sorties = modele.predire_lot([a["texte"] for a in lot])
        lignes = [
            {
                "review_id": a["review_id"],
                "etablissement_id": a["etablissement_id"],
                "date_avis": a["date_avis"].isoformat() if hasattr(a["date_avis"], "isoformat")
                else str(a["date_avis"])[:10],
                "note": a["note"],
                **sortie,
                "modele": f"maison-{version}",
                "version_prompt": version,
                "analyse_le": maintenant,
            }
            for a, sortie in zip(lot, sorties, strict=True)
        ]
        # Appliquer les corrections humaines (dernier mot) sur les avis concernés.
        corr = {c["review_id"]: c for c in corrections_dernieres(config)}
        for ligne in lignes:
            c = corr.get(ligne["review_id"])
            if not c:
                continue
            if c.get("sentiment"):
                ligne["sentiment"] = c["sentiment"]
            if c.get("humeur"):
                ligne["humeur"] = c["humeur"]
            ligne["confiance"] = 1.0
        total += entrepot.fusionner(
            config, "avis_analyses", lignes, ("review_id", "version_prompt"))
    journal.info("%d avis reclassés → version %s", total, version)
    return total


def executer(config: Config) -> int:
    debut = time.time()
    corrections = corrections_dernieres(config)
    if not corrections:
        journal.info("Aucune correction : rien à faire.")
        ecrire_etat(config, en_cours=False)
        return 0

    bucket = _bucket_modeles(config)
    etat = lire_etat(config)
    uri_base = (etat or {}).get("paquet") or config.modele_maison
    if not uri_base or not uri_base.startswith("gs://"):
        uri_base = _uri(bucket, config.version_modele)

    ecrire_etat(config, en_cours=True, erreur=None, paquet=uri_base)
    try:
        paquet_local = telecharger(uri_base)
    except Exception as e:
        msg = f"paquet introuvable ({uri_base}) : {e}"
        journal.exception(msg)
        ecrire_etat(config, en_cours=False, erreur=msg)
        raise SystemExit(msg) from e

    hist = entrepot.requete(
        config, f"SELECT COALESCE(MAX(numero), 0) AS n FROM {config.table('boucle_historique')}")
    n = int(hist[0]["n"]) + 1
    # Préfixe court : « fallafel-v3+fallafel-v4 » → « fallafel-v3 », « demo-xs » → « demo-xs ».
    base_ver = config.version_modele.split("+", 1)[0]
    version = f"{base_ver}-fb{n}"

    try:
        from nlp.entrainement import finetune

        from watchmybusiness.nlp.modele import ModeleAvis
    except ImportError as e:
        msg = f"module d'entraînement absent de l'image : {e}"
        ecrire_etat(config, en_cours=False, erreur=msg)
        raise SystemExit(msg) from e

    replay, val = _exporter_jeu(config, NB_REPLAY, graine=n)
    train = _jeu_corrections(corrections, replay, graine=n)
    sortie = Path(tempfile.mkdtemp(prefix=f"fb-{n:03d}-"))
    try:
        _, meta_avant = ModeleAvis.charger(paquet_local / "modele.pt", "cpu")
        r = finetune(
            train, val, paquet_local / "tokenizer.json", sortie,
            init=paquet_local / "modele.pt", epoques=2, lr=1e-4,
            version=version, graine=n, blocs_entraines=1, lot=16,
        )
        if (paquet_local / "modele_themes.pt").exists():
            shutil.copyfile(paquet_local / "modele_themes.pt", sortie / "modele_themes.pt")

        avant = meta_avant.get("validation")
        apres = r["meta"].get("validation")
        m_avant, m_apres = _moyenne(avant), _moyenne(apres)
        accepte = m_avant is None or (m_apres is not None and m_apres >= m_avant - TOLERANCE)
        duree = round(time.time() - debut, 1)
        entree = {
            "numero": n,
            "date": datetime.now(UTC).isoformat(),
            "version": version,
            "paquet": _uri(bucket, version) if accepte else None,
            "base": uri_base,
            "nb_corrections": len(corrections),
            "moyenne_avant": m_avant,
            "moyenne_apres": m_apres,
            "accepte": accepte,
            "duree_s": duree,
            "raison": None if accepte else (
                f"validation recule ({m_apres} contre {m_avant}) : on garde la version en service"),
            "validation_avant": json.dumps(avant) if avant else None,
            "validation_apres": json.dumps(apres) if apres else None,
        }
        entrepot.fusionner(config, "boucle_historique", [entree], ("numero",))

        if not accepte:
            journal.warning("réentraînement n°%d refusé : %s", n, entree["raison"])
            ecrire_etat(config, en_cours=False, erreur=entree["raison"])
            return 0

        uri = _publier_paquet(sortie, bucket, version)
        ecrire_etat(config, version=version, paquet=uri, nb_corrections=len(corrections),
                    en_cours=False, erreur=None)
        # Marquer les corrections comme apprises (dernière par avis).
        for c in corrections:
            entrepot.fusionner(
                config, "corrections",
                [{
                    "correction_id": c["correction_id"],
                    "review_id": c["review_id"],
                    "etablissement_id": c["etablissement_id"],
                    "texte": c.get("texte"),
                    "sentiment": c.get("sentiment"),
                    "humeur": c.get("humeur"),
                    "prediction_sentiment": c.get("prediction_sentiment"),
                    "prediction_humeur": c.get("prediction_humeur"),
                    "auteur": c.get("auteur"),
                    "corrige_le": c["corrige_le"].isoformat()
                    if hasattr(c["corrige_le"], "isoformat") else c["corrige_le"],
                    "apprise": True,
                }],
                ("correction_id",),
            )
        _reclasser(config, uri, version)
        journal.info("réentraînement n°%d accepté → %s (%.0f s)", n, uri, duree)
        return 0
    except Exception as e:
        journal.exception("réentraînement en échec")
        ecrire_etat(config, en_cours=False, erreur=str(e))
        raise
    finally:
        train.unlink(missing_ok=True)
        shutil.rmtree(replay.parent, ignore_errors=True)
        shutil.rmtree(sortie, ignore_errors=True)
        shutil.rmtree(paquet_local, ignore_errors=True)


def enregistrer_correction(
    config: Config,
    review_id: str,
    etablissement_id: str,
    texte: str | None,
    sentiment: str | None,
    humeur: str | None,
    prediction: dict | None = None,
    auteur: str = "gerant",
) -> dict:
    if sentiment not in etiquettes.SENTIMENTS and humeur not in etiquettes.HUMEURS:
        raise ValueError("correction vide : sentiment ou humeur attendu")
    if sentiment is not None and sentiment not in etiquettes.SENTIMENTS:
        raise ValueError(f"sentiment inconnu : {sentiment}")
    if humeur is not None and humeur not in etiquettes.HUMEURS:
        raise ValueError(f"humeur inconnue : {humeur}")
    pred = prediction or {}
    ligne = {
        "correction_id": str(uuid.uuid4()),
        "review_id": review_id,
        "etablissement_id": etablissement_id,
        "texte": texte,
        "sentiment": sentiment,
        "humeur": humeur,
        "prediction_sentiment": pred.get("sentiment"),
        "prediction_humeur": pred.get("humeur"),
        "auteur": auteur,
        "corrige_le": datetime.now(UTC).isoformat(),
        "apprise": False,
    }
    entrepot.fusionner(config, "corrections", [ligne], ("correction_id",))
    return ligne
