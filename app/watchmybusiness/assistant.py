"""Watchy en production : notre modèle comprend la question, Gemini en secours.

Activé par la configuration du service web, sans rien changer d'autre :
    WATCHY_PAQUET   dossier du modèle Watchy (local ou gs://bucket/watchy-v2/)
    WATCHY_GEMINI   1 : secours Gemini (Vertex AI par IAM, ou clé SECRET_GEMINI)
    WATCHY_QUOTA    appels Gemini maximum par heure et par instance (défaut 200)

Sans modèle ni Gemini, la route répond 503 : le navigateur utilise alors ses règles
locales, l'utilisateur reçoit toujours une réponse.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
from datetime import date
from pathlib import Path

journal = logging.getLogger(__name__)
_verrou = threading.Lock()
_assistant = None
_charge = False


def telecharger_dossier(uri: str) -> Path:
    """`gs://bucket/watchy-v2/` → dossier local avec tous ses fichiers ; chemin local tel quel."""
    if not uri.startswith("gs://"):
        return Path(uri)
    from google.cloud import storage

    bucket_nom, _, prefixe = uri[5:].partition("/")
    prefixe = prefixe.rstrip("/") + "/"
    dossier = Path(tempfile.mkdtemp(prefix="watchy-"))
    for blob in storage.Client().list_blobs(bucket_nom, prefix=prefixe):
        nom = blob.name[len(prefixe):]
        if nom and "/" not in nom:
            blob.download_to_filename(dossier / nom)
    return dossier


def _client_gemini(cfg):
    if os.environ.get("WATCHY_GEMINI", "0") not in ("1", "true", "oui"):
        return None
    if cfg is None:  # local : clé AI Studio dans l'environnement
        cle = os.environ.get("GEMINI_API_KEY")
        if not cle:
            return None
        from google import genai

        return genai.Client(api_key=cle)
    from . import gemini, secrets

    cle = secrets.lire(cfg, cfg.secret_gemini, obligatoire=False) if cfg.secret_gemini else None
    return gemini.client(cfg.projet, cfg.region_gemini, cle)


def assistant(cfg=None):
    """Watchy chargé une seule fois par instance ; None s'il n'a ni modèle ni Gemini."""
    global _assistant, _charge
    with _verrou:
        if _charge:
            return _assistant
        _charge = True
        from nlp.watchy import Comprehension, Watchy

        comp = None
        uri = os.environ.get("WATCHY_PAQUET", "").strip()
        if uri:
            try:
                comp = Comprehension(telecharger_dossier(uri))
            except Exception as e:  # noqa: BLE001 — modèle absent : Gemini seul
                journal.warning("modèle Watchy indisponible (%s) : %s", uri, e)
        client = None
        try:
            client = _client_gemini(cfg)
        except Exception as e:  # noqa: BLE001
            journal.warning("secours Gemini indisponible : %s", e)
        modele = (cfg.modele_gemini if cfg is not None
                  else os.environ.get("WATCHY_GEMINI_MODELE", "gemini-3.5-flash"))
        if comp is not None or client is not None:
            _assistant = Watchy(comp, client, modele_gemini=modele,
                                quota_gemini=int(os.environ.get("WATCHY_QUOTA", "200")))
        return _assistant


def reinitialiser() -> None:
    """Pour les tests."""
    global _assistant, _charge
    with _verrou:
        _assistant, _charge = None, False


def _avis(source, etab: str, r: dict | None) -> list[dict]:
    if not r:
        return []
    avis = source.liste_avis(etab, date.fromisoformat(r["periode_debut"]),
                             date.fromisoformat(r["periode_fin"]), None)
    # BigQuery peut renvoyer une confiance vide (analyse Gemini) : traitée comme sûre
    return [{**a, "confiance": 1.0 if a.get("confiance") is None else a["confiance"],
             "a_verifier": bool(a.get("a_verifier")), "themes": a.get("themes") or []}
            for a in avis]


def faits(source, etab: str, semaine_id: str | None) -> dict:
    """Mêmes faits que la démo locale (`nlp.watchy.construire_faits`), lus via la source
    du tableau de bord (BigQuery ou fichier local)."""
    fiche = next((e for e in source.etablissements() if e["etablissement_id"] == etab), None)
    if fiche is None:
        raise KeyError(etab)
    rapports = source.liste_rapports(etab, 52)  # du plus récent au plus ancien
    if not rapports:
        raise KeyError(f"aucun rapport pour {etab}")
    i = next((k for k, r in enumerate(rapports) if r["semaine_id"] == semaine_id), 0)
    courante = source.detail_rapport(etab, rapports[i]["semaine_id"])
    if courante is None:
        raise KeyError(semaine_id)
    precedente = (source.detail_rapport(etab, rapports[i + 1]["semaine_id"])
                  if i + 1 < len(rapports) else None)
    for r in (courante, precedente):
        if r:
            for cle in ("top_negatifs", "top_positifs", "humeurs"):
                r[cle] = r.get(cle) or []
    from nlp.watchy import historique

    return {
        "etablissement": fiche["nom"],
        # rapports[i:] : la semaine affichée et toutes celles d'avant (liste du plus récent)
        "historique": historique(rapports[i:]),
        "semaines": {"courante": courante, "precedente": precedente},
        "avis": {"courante": _avis(source, etab, courante),
                 "precedente": _avis(source, etab, precedente)},
    }
