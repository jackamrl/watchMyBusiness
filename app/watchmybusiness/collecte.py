"""Job « collecte » : Apify → Cloud Storage (brut) → BigQuery `avis_bruts`.

L'ordre est imposé : dépôt brut d'abord, transformation ensuite. Un échec
après le dépôt se répare avec `rejouer`, sans nouvelle collecte.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, date, datetime, timedelta

from . import apify, depot_brut, entrepot, secrets
from .config import Config

journal = logging.getLogger(__name__)


def charger(
    config: Config, items: list, etablissement_id: str, collecte_le: datetime
) -> tuple[int, int]:
    """Normalise puis MERGE dans avis_bruts. Renvoie (avis lus, lignes modifiées)."""
    lignes = apify.normaliser(items, etablissement_id, collecte_le)
    return len(lignes), entrepot.fusionner(config, "avis_bruts", lignes, ("review_id",))


def derniers_avis(config: Config) -> dict[str, date]:
    """Date du dernier avis Google connu, par établissement."""
    lignes = entrepot.requete(
        config,
        f"SELECT etablissement_id, MAX(date_avis) AS dernier FROM {config.table('avis_bruts')} "
        "WHERE NOT STARTS_WITH(review_id, 'tripadvisor-') GROUP BY 1",
    )
    return {l["etablissement_id"]: l["dernier"] for l in lignes}


def executer(config: Config) -> int:
    # ETABLISSEMENT_ID : onboarding depuis le tableau de bord (un seul resto).
    cible = (os.environ.get("ETABLISSEMENT_ID") or "").strip()
    sql = (
        f"SELECT etablissement_id, nom, url_maps, max_avis, langue "
        f"FROM {config.table('etablissements')} WHERE actif"
    )
    params = {}
    if cible:
        sql += " AND etablissement_id = @id"
        params["id"] = cible
    etablissements = entrepot.requete(config, sql, params or None)
    if not etablissements:
        journal.warning(
            "Aucun établissement actif%s.",
            f" (filtre {cible})" if cible else "",
        )
        return 0

    jeton = secrets.lire(config, config.secret_apify)
    connus = derniers_avis(config)
    # MAX_AVIS : plafond d'un rattrapage ponctuel (sinon celui de la fiche).
    plafond = int(os.environ.get("MAX_AVIS") or 0)
    echecs = 0
    for etab in etablissements:
        nom = etab["nom"]
        if not apify.url_valide(etab["url_maps"]):
            journal.error("%s : URL Maps sans identifiant de lieu (!1s0x…:0x…)", nom)
            echecs += 1
            continue
        dernier = connus.get(etab["etablissement_id"])
        depuis = dernier - timedelta(days=1) if dernier else None
        try:
            run_id, items = apify.collecter(
                jeton, etab["url_maps"], plafond or etab["max_avis"] or 50,
                etab["langue"] or "fr", depuis=depuis,
            )
        except apify.ErreurApify as erreur:
            journal.error("%s : %s", nom, erreur)
            echecs += 1
            continue
        if not items:
            journal.info("%s : aucun nouvel avis depuis le %s", nom, depuis)
            continue

        collecte_le = datetime.now(UTC)
        uri = depot_brut.deposer(config, etab["etablissement_id"], collecte_le, run_id, items)
        journal.info("%s : %d items bruts déposés dans %s", nom, len(items), uri)

        lus, modifiees = charger(config, items, etab["etablissement_id"], collecte_le)
        journal.info(
            "%s : %d avis normalisés, %d lignes insérées ou mises à jour", nom, lus, modifiees
        )

    if echecs:
        raise SystemExit(f"{echecs} établissement(s) en échec")
    if cible and config.moteur_analyse == "maison":
        _analyser_aussitot(config)
        if cible not in connus:  # première collecte seulement, pas à chaque rattrapage
            _envoyer_premier_rapport(config, cible)
    return 0


def _analyser_aussitot(config: Config) -> None:
    """Collecte ciblée (nouvel établissement) : analyse et rapports dans la foulée.

    Un échec ici ne fait pas échouer le job : Cloud Run le relancerait, et Apify
    serait payé deux fois. Le passage quotidien de l'analyse rattrapera.
    """
    from . import analyse

    try:
        analyse.executer(config)
    except (Exception, SystemExit) as erreur:
        journal.error("avis collectés, mais analyse en échec : %s", erreur)


def _envoyer_premier_rapport(config: Config, etablissement_id: str) -> None:
    """E-mail de bienvenue : le rapport de la dernière semaine complète.

    Comme l'analyse, un échec est seulement journalisé (pas de seconde collecte payée).
    """
    from . import courriel

    try:
        lignes = entrepot.requete(
            config,
            f"""
            SELECT r.*, e.nom, e.email_manager
            FROM {config.table('rapports_hebdo')} r
            JOIN {config.table('etablissements')} e USING (etablissement_id)
            WHERE etablissement_id = @etab AND r.version_prompt = @version AND r.nb_avis > 0
              AND IFNULL(e.email_manager, '') != ''
            ORDER BY r.periode_fin < CURRENT_DATE(@fuseau) DESC, r.periode_debut DESC
            LIMIT 1
            """,
            {"etab": etablissement_id, "version": config.version_modele,
             "fuseau": config.fuseau},
        )
        if not lignes:
            journal.info("%s : pas d'e-mail (adresse ou rapport absent)", etablissement_id)
            return
        rapport = lignes[0]
        statut = courriel.envoyer_rapport(config, rapport, rapport)
        journal.info("%s : premier rapport %s, e-mail %s",
                     etablissement_id, rapport["semaine_id"], statut)
        entrepot.requete(
            config,
            f"UPDATE {config.table('rapports_hebdo')} SET statut_email = @statut "
            "WHERE etablissement_id = @etab AND semaine_id = @semaine "
            "AND version_prompt = @version",
            {"statut": statut, "etab": etablissement_id, "semaine": rapport["semaine_id"],
             "version": config.version_modele},
        )
    except Exception as erreur:
        journal.error("premier rapport non envoyé : %s", erreur)


def rejouer(config: Config, prefixe: str) -> int:
    """Recharge BigQuery depuis le dépôt brut, sans appeler Apify.

    `prefixe` : « as-du-fallafel/2026-10-22/ », « as-du-fallafel/ » ou « » (tout).
    Idempotent grâce au MERGE : rejouer deux fois ne crée aucun doublon.
    """
    fichiers = depot_brut.lister(config, prefixe)
    if not fichiers:
        raise SystemExit(f"Aucun dépôt brut sous gs://{config.bucket_brut}/{prefixe}")

    for nom in fichiers:
        items, meta = depot_brut.lire(config, nom)
        etablissement_id = meta.get("etablissement_id") or nom.split("/", 1)[0]
        collecte_le = (
            datetime.fromisoformat(meta["collecte_le"])
            if meta.get("collecte_le")
            else datetime.now(UTC)
        )
        lus, modifiees = charger(config, items, etablissement_id, collecte_le)
        journal.info("rejeu %s : %d avis, %d lignes modifiées", nom, lus, modifiees)
    return 0
