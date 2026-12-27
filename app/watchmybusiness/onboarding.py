"""Ajout d'un établissement depuis le tableau de bord → BigQuery → collecte Apify."""

from __future__ import annotations

import logging
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import apify, entrepot, jobs_run
from .config import Config

journal = logging.getLogger(__name__)

METIERS = ("restaurant", "commerce", "hotel", "autre")
# Le site est public et chaque création déclenche une collecte Apify payante.
MAX_ETABLISSEMENTS = int(os.environ.get("MAX_ETABLISSEMENTS", "8"))


def slugify(nom: str) -> str:
    n = unicodedata.normalize("NFKD", nom.lower())
    n = "".join(c for c in n if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-") or "etablissement"


# La résolution suit un lien court Google côté serveur. On restreint l'hôte du lien
# fourni, et de chaque redirection, aux domaines Google : une URL saisie par le gérant
# ne doit pas pouvoir viser un service interne ou une IP privée (SSRF).
_HOTES_MAPS = ("goo.gl", "google.com", "google.ca", "g.co")


def _hote_autorise(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() != "https":
        return False
    hote = (parts.hostname or "").lower()
    return any(hote == h or hote.endswith("." + h) for h in _HOTES_MAPS)


class _RedirectionsGoogle(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _hote_autorise(newurl):
            raise urllib.error.HTTPError(newurl, code, "redirection hors Google refusée",
                                         headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_ouvreur_maps = urllib.request.build_opener(_RedirectionsGoogle())


def resoudre_url_maps(url: str, delai_s: int = 15) -> str:
    """Suit les redirections (maps.app.goo.gl → URL longue avec !1s0x…)."""
    url = (url or "").strip()
    if not url:
        raise ValueError("URL Google Maps manquante")
    if apify.url_valide(url):
        return url
    if not _hote_autorise(url):
        raise ValueError(
            "URL Maps invalide : utilisez un lien Google Maps (https://maps.app.goo.gl/… "
            "ou l'URL longue du lieu)."
        )
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "WatchMyBusiness/1.0"})
    try:
        with _ouvreur_maps.open(req, timeout=delai_s) as resp:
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

    actifs = entrepot.requete(
        config, f"SELECT COUNT(*) AS nb FROM {config.table('etablissements')} WHERE actif")
    if actifs[0]["nb"] >= MAX_ETABLISSEMENTS:
        raise ValueError(f"limite de {MAX_ETABLISSEMENTS} établissements atteinte")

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
        jobs_run.lancer(config, job_c, {"ETABLISSEMENT_ID": etab_id})
        jobs.append(job_c)  # le job enchaîne collecte, analyse et rapports

    return {
        "etablissement_id": etab_id,
        "nom": nom,
        "url_maps": url,
        "metier": metier,
        "max_avis": max_avis,
        "collecte_lancee": collecter,
        "jobs": jobs,
        "message": (
            "Établissement créé. Collecte et analyse en cours : le tableau se remplira "
            "tout seul dans quelques minutes."
            if collecter else "Établissement créé (sans collecte)."
        ),
    }
