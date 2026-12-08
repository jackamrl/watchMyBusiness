"""Ajout d'un établissement depuis le tableau de bord → BigQuery → collecte Apify."""

from __future__ import annotations

import logging
import os
import re
import unicodedata
import urllib.error
import urllib.request

from . import apify, entrepot, jobs_run
from .config import Config

journal = logging.getLogger(__name__)

METIERS = ("restaurant", "commerce", "hotel", "autre")


def slugify(nom: str) -> str:
    n = unicodedata.normalize("NFKD", nom.lower())
    n = "".join(c for c in n if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-") or "etablissement"


def resoudre_url_maps(url: str, delai_s: int = 15) -> str:
    """Suit les redirections (maps.app.goo.gl → URL longue avec !1s0x…)."""
    url = (url or "").strip()
    if not url:
        raise ValueError("URL Google Maps manquante")
    if apify.url_valide(url):
        return url
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "WatchMyBusiness/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=delai_s) as resp:
            finale = resp.geturl()
    except urllib.error.HTTPError as e:
        # Certains courts-liens renvoient 302 déjà consommés ; tenter l'en-tête.
        finale = e.headers.get("Location") or url
    except urllib.error.URLError as e:
        raise ValueError(f"impossible de résoudre l'URL Maps : {e}") from e
    if not apify.url_valide(finale):
        raise ValueError(
            "URL Maps invalide : ouvrez le lieu dans Google Maps, copiez l'URL longue "
            "(elle doit contenir !1s0x…:0x…), pas seulement le lien partage goo.gl."
        )
    return finale


def creer(
    config: Config,
    nom: str,
    url_maps: str,
    metier: str = "restaurant",
    email_manager: str = "",
    max_avis: int = 100,
    langue: str = "fr",
    collecter: bool = True,
) -> dict:
    nom = (nom or "").strip()
    if len(nom) < 2:
        raise ValueError("nom trop court")
    if metier not in METIERS:
        raise ValueError(f"métier inconnu : {metier}")
    max_avis = max(10, min(int(max_avis or 100), 500))
    url = resoudre_url_maps(url_maps)
    etab_id = slugify(nom)

    existants = entrepot.requete(
        config,
        f"SELECT etablissement_id, nom FROM {config.table('etablissements')} "
        "WHERE etablissement_id = @id OR nom = @nom LIMIT 1",
        {"id": etab_id, "nom": nom},
    )
    if existants:
        raise ValueError(f"établissement déjà connu : {existants[0]['nom']}")

    ligne = {
        "etablissement_id": etab_id,
        "nom": nom,
        "url_maps": url,
        "metier": metier,
        "email_manager": email_manager or None,
        "max_avis": max_avis,
        "langue": langue or "fr",
        "actif": True,
    }
    entrepot.fusionner(config, "etablissements", [ligne], ("etablissement_id",))

    jobs = []
    if collecter:
        job_c = os.environ.get("JOB_COLLECTE", "wmb-collecte")
        job_a = os.environ.get("JOB_ANALYSE", "wmb-analyse")
        jobs_run.lancer(config, job_c, {"ETABLISSEMENT_ID": etab_id})
        jobs.append(job_c)
        # L'analyse prendra les nouveaux avis dès qu'ils seront dans avis_bruts.
        # On la lance juste après : si la collecte n'a pas fini, le job no-op puis
        # le workflow quotidien rattrapera. Pour un enchaînement strict, préférer
        # un Workflow ; ici on reste simple.
        try:
            jobs_run.lancer(config, job_a, {"ETABLISSEMENT_ID": etab_id})
            jobs.append(job_a)
        except Exception as e:  # la fiche est créée ; la collecte seule suffit
            journal.warning("analyse non lancée : %s", e)

    return {
        "etablissement_id": etab_id,
        "nom": nom,
        "url_maps": url,
        "metier": metier,
        "max_avis": max_avis,
        "collecte_lancee": collecter,
        "jobs": jobs,
        "message": (
            "Établissement créé. Collecte Apify lancée : les avis apparaîtront "
            "dans quelques minutes, puis l'analyse suivra."
            if collecter else "Établissement créé (sans collecte)."
        ),
    }
