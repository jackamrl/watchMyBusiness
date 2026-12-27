"""Service « web » : tableau de bord + API BigQuery (lecture + corrections).

Une seule application Cloud Run sert la page (même origine, donc pas de CORS)
et les routes /api/*.

    GET  /api/etablissements
    GET  /api/rapports?etablissement=&limite=
    GET  /api/rapports/{semaine_id}?etablissement=
    GET  /api/avis?etablissement=&debut=&fin=&sentiment=&a_verifier=
    POST /api/corrections          correction gérant (affichage immédiat + déclenche boucle)
    GET  /api/boucle               état de la boucle d'apprentissage
    POST /api/boucle/reentrainer   forcer le job de réentraînement
    GET, POST, DELETE /api/session accès gérant, exigé par tous les autres POST (acces.py)
    POST /api/watchy               question au chatbot (assistant.py) ; 503 s'il est inactif

SOURCE_DONNEES=local : les mêmes routes lisent un fichier JSON produit par
`python -m nlp tableau-demo` (avis classés par le modèle maison), sans BigQuery.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

try:
    # Importé ici (et pas seulement dans creer_application) pour que FastAPI résolve
    # l'annotation Request malgré « from __future__ import annotations ».
    from fastapi import Request
except ModuleNotFoundError:  # le module reste importable sans FastAPI (contexte NLP seul)
    Request = Any

from . import acces, assistant, entrepot, taxonomie
from . import config as configuration
from .entrepot import serialisable

# Front React, construit par le Dockerfile (en local : `npm run build:cloud`, puis FRONT=…/dist).
STATIQUE = Path(os.environ.get("FRONT") or Path(__file__).parent / "static")
DUREE_CACHE_S = 300
CACHE_MAX = int(os.environ.get("CACHE_MAX", "512"))  # borne du cache (endpoint public)
# Politique de sécurité du contenu. Le front n'a aucun script en ligne (tout est servi
# en même origine) ; les polices viennent du CDN Google Fonts, et React comme Recharts
# posent des styles en ligne, d'où « unsafe-inline » limité aux styles.
CSP = (
    "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
    "img-src 'self' data:; script-src 'self'; connect-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:"
)
journal = logging.getLogger(__name__)
SENTIMENTS = {"POSITIF", "NEGATIF", "NEUTRE", "MIXTE"}
SEUIL = float(os.environ.get("SEUIL_CONFIANCE", "0.92"))  # sous ce seuil : « à vérifier »
# Version d'analyses à privilégier dans le tableau de bord (ex. fallafel-v3+fallafel-v4).
VERSION_MAISON = os.environ.get("VERSION_MODELE", "fallafel-v3+fallafel-v4").strip()
VERSION_GEMINI = "v1"


def version_pour(moteur: str | None) -> str:
    """maison → NLP fait main ; gemini → analyses Gemini (version_prompt=v1)."""
    if (moteur or "maison").lower() == "gemini":
        return VERSION_GEMINI
    return VERSION_MAISON or VERSION_GEMINI


try:
    from pydantic import BaseModel as _BaseModel
except ImportError:  # tests sans FastAPI
    _BaseModel = object  # type: ignore[misc, assignment]


class CorrectionIn(_BaseModel):
    review_id: str
    etablissement_id: str
    texte: str | None = None
    sentiment: str | None = None
    humeur: str | None = None
    prediction: dict | None = None


class QuestionIn(_BaseModel):
    etablissement_id: str
    semaine_id: str | None = None
    question: str


class SessionIn(_BaseModel):
    code: str


class EtablissementIn(_BaseModel):
    nom: str
    url_maps: str
    metier: str = "restaurant"
    email_manager: str | None = None
    max_avis: int = 100
    langue: str = "fr"
    collecter: bool = True

_cache: dict[str, tuple[float, Any]] = {}
_verrou = threading.Lock()

# Limite de débit de la connexion gérant : le code est un secret partagé, on borne le
# nombre d'essais par adresse (fenêtre glissante) pour couper le brute force.
LIMITE_CONNEXION = int(os.environ.get("LIMITE_CONNEXION", "10"))
FENETRE_CONNEXION_S = int(os.environ.get("FENETRE_CONNEXION_S", "900"))
_essais_connexion: dict[str, list[float]] = {}


def _adresse(requete) -> str:
    transmis = requete.headers.get("x-forwarded-for", "")
    if transmis:  # Cloud Run place l'IP du client en tête de X-Forwarded-For.
        return transmis.split(",")[0].strip()
    return requete.client.host if requete.client else "?"


def _connexion_bloquee(adresse: str) -> bool:
    maintenant = time.monotonic()
    with _verrou:
        essais = [t for t in _essais_connexion.get(adresse, [])
                  if maintenant - t < FENETRE_CONNEXION_S]
        if essais:
            _essais_connexion[adresse] = essais
        else:
            _essais_connexion.pop(adresse, None)
        return len(essais) >= LIMITE_CONNEXION


def _noter_echec_connexion(adresse: str) -> None:
    with _verrou:
        _essais_connexion.setdefault(adresse, []).append(time.monotonic())


def _reinitialiser_connexion(adresse: str) -> None:
    with _verrou:
        _essais_connexion.pop(adresse, None)


def _memoriser(cle: str, calculer: Callable[[], Any]) -> Any:
    """BigQuery facture 10 Mo minimum par requête : un cache court évite de
    repayer chaque rechargement de page. Les données changent une fois par jour."""
    maintenant = time.monotonic()
    with _verrou:
        trouve = _cache.get(cle)
        if trouve and maintenant - trouve[0] < DUREE_CACHE_S:
            return trouve[1]
    valeur = calculer()
    if valeur:  # une réponse vide peut se remplir d'un instant à l'autre (nouvel établissement)
        with _verrou:
            # Endpoint public : on borne le cache pour qu'il ne gonfle pas sans fin.
            if len(_cache) >= CACHE_MAX and cle not in _cache:
                _cache.pop(min(_cache, key=lambda k: _cache[k][0]), None)
            _cache[cle] = (maintenant, valeur)
    return valeur


# --------------------------------------------------------------------------- #
# Requêtes
# --------------------------------------------------------------------------- #


def etablissements(cfg) -> list[dict]:
    return entrepot.requete(
        cfg,
        f"SELECT etablissement_id, nom, metier FROM {cfg.table('etablissements')} "
        "WHERE actif ORDER BY nom",
    )


def liste_rapports(cfg, etab: str, limite: int, moteur: str | None = None) -> list[dict]:
    version = version_pour(moteur)
    parametres: dict[str, Any] = {"etab": etab, "limite": limite, "version": version}
    lignes = entrepot.requete(
        cfg,
        f"""
        SELECT semaine_id, periode_debut, periode_fin, nb_avis, nb_analyses,
               note_moyenne, pct_positif, pct_negatif, pct_neutre, pct_mixte, tendance,
               modele, version_prompt, top_negatifs, top_positifs
        FROM {cfg.table('rapports_hebdo')}
        WHERE etablissement_id = @etab AND version_prompt = @version
          AND IFNULL(nb_avis, 0) > 0
        ORDER BY periode_debut DESC
        LIMIT @limite
        """,
        parametres,
    )
    return [serialisable(l) for l in lignes]


def detail_rapport(cfg, etab: str, semaine_id: str, moteur: str | None = None) -> dict | None:
    version = version_pour(moteur)
    lignes = entrepot.requete(
        cfg,
        f"SELECT * FROM {cfg.table('rapports_hebdo')} "
        "WHERE etablissement_id = @etab AND semaine_id = @semaine "
        "AND version_prompt = @version",
        {"etab": etab, "semaine": semaine_id, "version": version},
    )
    if not lignes:
        return None
    r = serialisable(lignes[0])
    debut, fin = date.fromisoformat(r["periode_debut"]), date.fromisoformat(r["periode_fin"])

    precedent = entrepot.requete(
        cfg,
        f"SELECT semaine_id, pct_positif, note_moyenne FROM {cfg.table('rapports_hebdo')} "
        "WHERE etablissement_id = @etab AND periode_debut = @debut AND version_prompt = @version",
        {"etab": etab, "debut": debut - timedelta(days=7), "version": version},
    )
    r["comparaison_semaine_precedente"] = (
        {
            "semaine_id": precedent[0]["semaine_id"],
            "delta_pct_positif": round(r["pct_positif"] - float(precedent[0]["pct_positif"]), 1),
        }
        if precedent
        else None
    )

    par_jour = {
        (l["date_avis"].isoformat() if hasattr(l["date_avis"], "isoformat")
         else str(l["date_avis"])): l["nb"]
        for l in entrepot.requete(
            cfg,
            f"SELECT date_avis, COUNT(*) AS nb FROM {cfg.table('avis_bruts')} "
            "WHERE etablissement_id = @etab AND date_avis BETWEEN @debut AND @fin GROUP BY 1",
            {"etab": etab, "debut": debut, "fin": fin},
        )
    }
    r["volume_par_jour"] = [
        {
            "date": (debut + timedelta(days=i)).isoformat(),
            "nb_avis": par_jour.get((debut + timedelta(days=i)).isoformat(), 0),
        }
        for i in range((fin - debut).days + 1)
    ]

    version = r.get("version_prompt") or version
    p = {"etab": etab, "version": version, "debut": debut, "fin": fin}
    table_a, table_h = cfg.table("avis_analyses"), cfg.table("avis_bruts")
    filtre = ("a.etablissement_id = @etab AND a.date_avis BETWEEN @debut AND @fin "
              "AND a.version_prompt = @version")

    citations: dict[tuple[str, str], list[dict]] = {}
    for l in entrepot.requete(
        cfg,
        f"""
        SELECT t.theme, t.polarite, LEFT(h.texte, 160) AS extrait, a.score
        FROM {table_a} a
        JOIN {table_h} h USING (review_id)
        , UNNEST(a.themes) t
        WHERE {filtre} AND h.texte IS NOT NULL AND t.polarite != 'absent'
        QUALIFY ROW_NUMBER() OVER (
          PARTITION BY t.theme, t.polarite ORDER BY ABS(IFNULL(a.score, 0)) DESC
        ) <= 2
        """,
        p,
    ):
        citations.setdefault((l["theme"], l["polarite"]), []).append({"extrait": l["extrait"]})

    r["humeurs"] = entrepot.requete(
        cfg, f"SELECT humeur, COUNT(*) AS nb FROM {table_a} a "
             f"WHERE {filtre} AND humeur IS NOT NULL GROUP BY 1 ORDER BY nb DESC", p)
    matrice: dict[str, dict] = {}
    for l in entrepot.requete(
        cfg, f"SELECT t.theme, t.polarite, COUNT(*) AS nb FROM {table_a} a, "
             f"UNNEST(a.themes) t WHERE {filtre} AND t.polarite != 'absent' GROUP BY 1, 2", p):
        ligne = matrice.setdefault(l["theme"], {"theme": l["theme"], "positif": 0, "negatif": 0,
                                                "neutre": 0,
                                                "libelle": taxonomie.libelle(l["theme"])})
        ligne[l["polarite"]] = l["nb"]
    r["themes_matrice"] = list(matrice.values())
    r["nb_a_verifier"] = entrepot.requete(
        cfg, f"SELECT COUNTIF(IFNULL(confiance, 1) < @seuil) AS nb FROM {table_a} a "
             f"WHERE {filtre}", {**p, "seuil": SEUIL})[0]["nb"]

    for cle, polarite in (("top_negatifs", "negatif"), ("top_positifs", "positif")):
        themes = json.loads(r.get(cle) or "[]")
        for theme in themes:
            theme["libelle"] = taxonomie.libelle(theme["theme"])
            theme["exemples"] = citations.get((theme["theme"], polarite), [])
        r[cle] = themes
    return r


def liste_avis(cfg, etab: str, debut: date, fin: date, sentiment: str | None,
               moteur: str | None = None) -> list[dict]:
    parametres: dict[str, Any] = {"etab": etab, "debut": debut, "fin": fin}
    version = version_pour(moteur)
    # La dernière correction du gérant écrase le label du modèle (affichage immédiat).
    jointure_corrections = f"""
        LEFT JOIN (
          SELECT * FROM {cfg.table('corrections')}
          QUALIFY ROW_NUMBER() OVER (PARTITION BY review_id ORDER BY corrige_le DESC) = 1
        ) c USING (review_id)
    """
    parametres["version"] = version
    lignes = entrepot.requete(
        cfg,
        f"""
        SELECT b.review_id, b.date_avis, b.note, b.texte, b.url_avis,
               COALESCE(c.sentiment, a.sentiment) AS sentiment,
               a.score, a.resume,
               COALESCE(c.humeur, a.humeur) AS humeur,
               IF(c.review_id IS NOT NULL, 1.0, a.confiance) AS confiance,
               a.sentiment AS prediction_sentiment,
               a.humeur AS prediction_humeur,
               c.review_id IS NOT NULL AS corrige,
               ARRAY(SELECT AS STRUCT t.theme, t.polarite FROM UNNEST(a.themes) t) AS themes
        FROM {cfg.table('avis_bruts')} b
        JOIN (
          SELECT * FROM {cfg.table('avis_analyses')}
          WHERE version_prompt = @version
          QUALIFY ROW_NUMBER() OVER (PARTITION BY review_id ORDER BY analyse_le DESC) = 1
        ) a USING (review_id)
        {jointure_corrections}
        WHERE b.etablissement_id = @etab AND b.date_avis BETWEEN @debut AND @fin
          AND b.texte IS NOT NULL
        ORDER BY b.date_avis DESC, b.publie_le DESC
        LIMIT 200
        """,
        parametres,
    )
    out = []
    for ligne in lignes:
        if sentiment and ligne.get("sentiment") != sentiment:
            continue
        ligne["themes"] = [{"theme": t["theme"], "libelle": taxonomie.libelle(t["theme"]),
                            "polarite": t["polarite"]} for t in ligne["themes"] or []]
        ligne["a_verifier"] = (not ligne.get("corrige")) and ligne.get("confiance") is not None \
            and ligne["confiance"] < SEUIL
        if ligne.get("corrige"):
            ligne["prediction_modele"] = {
                "sentiment": ligne.pop("prediction_sentiment", None),
                "humeur": ligne.pop("prediction_humeur", None),
            }
        else:
            ligne.pop("prediction_sentiment", None)
            ligne.pop("prediction_humeur", None)
        out.append(serialisable(ligne))
    return out


class SourceLocale:
    """Mêmes réponses que BigQuery, lues dans le JSON de `python -m nlp tableau-demo`."""

    def __init__(self, chemin: str | Path):
        self.donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))

    def etablissements(self) -> list[dict]:
        return self.donnees["etablissements"]

    def liste_rapports(self, etab: str, limite: int, moteur: str | None = None) -> list[dict]:
        del moteur
        rapports = [r for r in self.donnees["rapports"] if r["etablissement_id"] == etab]
        return sorted(rapports, key=lambda r: r["periode_debut"], reverse=True)[:limite]

    def detail_rapport(self, etab: str, semaine_id: str, moteur: str | None = None) -> dict | None:
        del moteur
        rapports = sorted((r for r in self.donnees["rapports"] if r["etablissement_id"] == etab),
                          key=lambda r: r["periode_debut"])
        for i, r in enumerate(rapports):
            if r["semaine_id"] != semaine_id:
                continue
            r = dict(r)
            precedent = rapports[i - 1] if i else None
            r["comparaison_semaine_precedente"] = (
                {"semaine_id": precedent["semaine_id"],
                 "delta_pct_positif": round(r["pct_positif"] - precedent["pct_positif"], 1)}
                if precedent else None)
            debut = date.fromisoformat(r["periode_debut"])
            fin = date.fromisoformat(r["periode_fin"])
            par_jour: dict[str, int] = {}
            for a in self.donnees["avis"]:
                if r["periode_debut"] <= a["date_avis"] <= r["periode_fin"]:
                    par_jour[a["date_avis"]] = par_jour.get(a["date_avis"], 0) + 1
            r["volume_par_jour"] = [
                {"date": (debut + timedelta(days=k)).isoformat(),
                 "nb_avis": par_jour.get((debut + timedelta(days=k)).isoformat(), 0)}
                for k in range((fin - debut).days + 1)]
            return r
        return None

    def liste_avis(self, etab: str, debut: date, fin: date, sentiment: str | None,
                   a_verifier: bool = False, moteur: str | None = None) -> list[dict]:
        del moteur  # même jeu local quel que soit le moteur
        avis = [a for a in self.donnees["avis"]
                if debut.isoformat() <= a["date_avis"] <= fin.isoformat()
                and (not sentiment or a["sentiment"] == sentiment)
                and (not a_verifier or a["a_verifier"])]
        return sorted(avis, key=lambda a: a["date_avis"], reverse=True)[:200]


# --------------------------------------------------------------------------- #
# Application
# --------------------------------------------------------------------------- #


def _invalider_cache_avis() -> None:
    with _verrou:
        for cle in [k for k in _cache if k.startswith("avis:")]:
            _cache.pop(cle, None)


def creer_application():
    from fastapi import Cookie, Depends, FastAPI, HTTPException, Query
    from fastapi.responses import JSONResponse, RedirectResponse
    from fastapi.staticfiles import StaticFiles

    app = FastAPI(title="WatchMyBusiness", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def entetes_securite(requete, suite):
        reponse = await suite(requete)
        reponse.headers.setdefault("X-Content-Type-Options", "nosniff")
        reponse.headers.setdefault("X-Frame-Options", "DENY")
        reponse.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        reponse.headers.setdefault("Strict-Transport-Security",
                                   "max-age=31536000; includeSubDomains")
        reponse.headers.setdefault("Content-Security-Policy", CSP)
        return reponse

    cfg = None
    if os.environ.get("SOURCE_DONNEES") == "local":
        locale = SourceLocale(os.environ.get("DONNEES_LOCALES", "data/demo/tableau.json"))
        source = SimpleNamespace(
            etablissements=locale.etablissements, liste_rapports=locale.liste_rapports,
            detail_rapport=locale.detail_rapport, liste_avis=locale.liste_avis)
    else:
        cfg = configuration.charger()
        source = SimpleNamespace(
            etablissements=lambda: etablissements(cfg),
            liste_rapports=lambda e, n, m=None: liste_rapports(cfg, e, n, m),
            detail_rapport=lambda e, s, m=None: detail_rapport(cfg, e, s, m),
            liste_avis=lambda e, d, f, s, v=False, m=None: [
                a for a in liste_avis(cfg, e, d, f, s, m) if not v or a["a_verifier"]])

    @app.get("/api/etablissements")
    def route_etablissements():
        return {"etablissements": source.etablissements()}  # sans cache : 2 instances possibles

    @app.get("/api/rapports")
    def route_rapports(etablissement: str, limite: int = Query(12, ge=1, le=52),
                       moteur: str = Query("maison")):
        return {
            "rapports": _memoriser(
                f"liste:{etablissement}:{limite}:{moteur}",
                lambda: source.liste_rapports(etablissement, limite, moteur),
            )
        }

    @app.get("/api/rapports/{semaine_id}")
    def route_rapport(semaine_id: str, etablissement: str, moteur: str = Query("maison")):
        r = _memoriser(
            f"detail:{etablissement}:{semaine_id}:{moteur}",
            lambda: source.detail_rapport(etablissement, semaine_id, moteur),
        )
        if r is None:
            raise HTTPException(404, f"rapport {semaine_id} introuvable")
        return r

    @app.get("/api/avis")
    def route_avis(etablissement: str, debut: date, fin: date, sentiment: str | None = None,
                   a_verifier: bool = False, moteur: str = Query("maison")):
        if sentiment and sentiment not in SENTIMENTS:
            raise HTTPException(400, f"sentiment inconnu : {sentiment}")
        if (fin - debut).days > 62:
            raise HTTPException(400, "période limitée à 62 jours")
        avis = _memoriser(
            f"avis:{etablissement}:{debut}:{fin}:{sentiment}:{a_verifier}:{moteur}",
            lambda: source.liste_avis(etablissement, debut, fin, sentiment, a_verifier, moteur),
        )
        return {"nb": len(avis), "avis": avis}

    def connecte(wmb_session: str | None = Cookie(None)) -> bool:
        return cfg is not None and acces.session_valide(wmb_session, acces.code(cfg))

    def exiger_gerant(ok: bool = Depends(connecte)) -> None:
        if not ok:
            raise HTTPException(401, "Connectez-vous avec le code d'accès du gérant.")

    gerant = [Depends(exiger_gerant)]

    @app.get("/api/session")
    def route_session(ok: bool = Depends(connecte)):
        return {"connecte": ok}

    @app.post("/api/session")
    def route_connexion(corps: SessionIn, requete: Request):
        adresse = _adresse(requete)
        if _connexion_bloquee(adresse):
            raise HTTPException(429, "Trop d'essais. Réessayez dans quelques minutes.")
        attendu = acces.code(cfg) if cfg is not None else None
        if not attendu:
            raise HTTPException(503, "Aucun code d'accès n'est configuré.")
        if not acces.code_correct(corps.code, attendu):
            _noter_echec_connexion(adresse)
            journal.warning("code d'accès refusé")
            raise HTTPException(401, "Code incorrect.")
        _reinitialiser_connexion(adresse)
        reponse = JSONResponse({"connecte": True})
        reponse.set_cookie(acces.COOKIE, acces.creer_session(attendu), max_age=acces.DUREE_S,
                           httponly=True, secure=True, samesite="strict")
        return reponse

    @app.delete("/api/session")
    def route_deconnexion():
        reponse = JSONResponse({"connecte": False})
        reponse.delete_cookie(acces.COOKIE, httponly=True, secure=True, samesite="strict")
        return reponse

    @app.post("/api/corrections", dependencies=gerant)
    def route_correction(corps: CorrectionIn):
        if cfg is None:
            raise HTTPException(501, "corrections indisponibles en mode local fichier")
        from . import boucle_cloud

        try:
            boucle_cloud.enregistrer_correction(
                cfg, corps.review_id, corps.etablissement_id, corps.texte,
                corps.sentiment, corps.humeur, corps.prediction)
        except ValueError as err:
            raise HTTPException(400, str(err)) from err
        _invalider_cache_avis()
        etat = boucle_cloud.etat_api(cfg)
        if etat["nb_en_attente"] >= cfg.boucle_seuil and not etat["en_cours"]:
            try:
                boucle_cloud.declencher_job(cfg)
                etat = boucle_cloud.etat_api(cfg)
            except Exception as err:  # le label corrigé est déjà enregistré
                etat["erreur"] = f"déclenchement job : {err}"
        return etat

    @app.get("/api/boucle")
    def route_boucle():
        if cfg is None:
            raise HTTPException(501, "boucle indisponible en mode local fichier")
        from . import boucle_cloud
        return boucle_cloud.etat_api(cfg)

    @app.post("/api/boucle/reentrainer", dependencies=gerant)
    def route_reentrainer():
        if cfg is None:
            raise HTTPException(501, "boucle indisponible en mode local fichier")
        from . import boucle_cloud
        if not boucle_cloud.corrections_dernieres(cfg):
            raise HTTPException(400, "aucune correction à apprendre")
        lance = boucle_cloud.declencher_job(cfg)
        return {"lance": lance, **boucle_cloud.etat_api(cfg)}

    @app.post("/api/etablissements", dependencies=gerant)
    def route_creer_etablissement(corps: EtablissementIn):
        """Onboarding cloud : fiche BigQuery + lancement immédiat d'Apify."""
        if cfg is None:
            raise HTTPException(501, "onboarding indisponible en mode local fichier")
        from . import onboarding

        try:
            resultat = onboarding.creer(
                cfg, corps.nom, corps.url_maps, corps.metier,
                corps.email_manager or "", corps.max_avis, corps.langue, corps.collecter)
        except ValueError as err:
            raise HTTPException(400, str(err)) from err
        except RuntimeError as err:
            raise HTTPException(502, str(err)) from err
        _invalider_cache_avis()
        return resultat

    # Watchy : lecture seule, comme le tableau de bord ; mêmes caches que les routes ci-dessus.
    lecture = SimpleNamespace(
        etablissements=source.etablissements,
        liste_rapports=lambda e, n: _memoriser(f"liste:{e}:{n}:maison",
                                               lambda: source.liste_rapports(e, n, "maison")),
        detail_rapport=lambda e, s: _memoriser(f"detail:{e}:{s}:maison",
                                               lambda: source.detail_rapport(e, s, "maison")),
        liste_avis=lambda e, d, f, s: _memoriser(
            f"avis:{e}:{d}:{f}:{s}:False:maison",
            lambda: source.liste_avis(e, d, f, s, False, "maison")),
    )

    @app.post("/api/watchy")
    def route_watchy(corps: QuestionIn):
        question = corps.question.strip()
        if not question or len(question) > 500:
            raise HTTPException(400, "question vide ou trop longue (500 caractères maximum)")
        watchy = assistant.assistant(cfg)
        if watchy is None:
            raise HTTPException(503, "Watchy n'est pas activé sur ce service")
        try:
            faits = assistant.faits(lecture, corps.etablissement_id, corps.semaine_id)
        except KeyError as err:
            raise HTTPException(404, f"introuvable : {err}") from err
        return watchy.repondre(question, faits)

    @app.get("/api/sante")
    def route_sante():
        return {"statut": "ok"}

    # Ancienne adresse du tableau de bord, présente dans des e-mails déjà envoyés.
    @app.get("/watchy")
    @app.get("/watchy/{reste:path}")
    def route_ancienne_adresse(reste: str = ""):
        del reste
        return RedirectResponse("/")

    if STATIQUE.is_dir():
        app.mount("/", StaticFiles(directory=STATIQUE, html=True), name="statique")
    else:
        journal.warning("front absent (%s) : seule l'API est servie", STATIQUE)
    return app


def servir() -> int:
    import uvicorn

    uvicorn.run(
        creer_application(),
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8080")),
        log_level="warning",
    )
    return 0
