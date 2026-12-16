"""API locale du tableau de bord de démo : plusieurs restaurants, temps réel, boucle de
rétroaction. Tout tourne sur la machine, avec NOTRE modèle (aucun service payant).

    python -m nlp serveur-demo            # http://localhost:8010

Routes (préfixe /api/demo) :
    GET  /tableau                tous les établissements, rapports et avis classés
    GET  /etat                   version du modèle, corrections, réentraînement en cours
    GET  /types                  types de restaurants disponibles pour la génération
    POST /etablissements         nouveau restaurant : avis générés puis classés
    POST /avis                   nouvel avis classé à la volée (formulaire, QR code…)
    POST /corrections            correction du gérant (sentiment, humeur)
    POST /simuler-corrections    le gérant corrige N erreurs (avis générés : vérité connue)
    POST /reentrainer            lancer le réentraînement maintenant
    POST /reinitialiser          revenir au modèle de base (efface corrections et versions)
    POST /watchy                 question au chatbot : notre modèle comprend, les faits
                                 répondent ; Gemini en secours (GEMINI_API_KEY)
    GET  /watchy/etat            version du modèle Watchy, secours Gemini actif ou non

Boucle automatique : toutes les 5 s, si au moins BOUCLE_SEUIL nouvelles corrections
attendent (5 par défaut), le réentraînement part en tâche de fond. Pendant ce temps
l'ancienne version continue de servir ; la nouvelle ne la remplace que si elle passe
le garde-fou de validation (voir boucle.py).
"""

# Pas de « from __future__ import annotations » ici : FastAPI doit pouvoir lire les
# types des modèles Pydantic déclarés dans `application()`.
import json
import logging
import os
import shutil
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .boucle import Boucle
from .donnees import lire_jsonl
from .generateur import TYPES, detecter_type, ecrire, generer, ident
from .tableau_demo import calculer_rapports, ligne_avis, predire_tout

journal = logging.getLogger(__name__)

D = Path("data")
DOSSIER_ETAB = D / "demo" / "etablissements"
FALLAFEL = {
    "fiche": {"etablissement_id": "as-du-fallafel", "nom": "L'As du Fallafel",
              "metier": "restaurant", "type": "falafel", "type_libelle": "Street-food",
              "ville": "Paris 4e (Le Marais)", "synthetique": False},
    "fichiers": [D / "l'asdefalafel" / "avis.jsonl",
                 D / "l'asdefalafel" / "tripadvisor" / "avis.jsonl"],
}
NB_SEMAINES = 26


class Etat:
    """Avis bruts de tous les établissements + prédictions de la version en service."""

    def __init__(self, boucle: Boucle):
        self.boucle = boucle
        self.verrou = threading.RLock()
        self.fiches: dict[str, dict] = {}
        self.avis: dict[str, list[dict]] = {}
        self.modele = None
        self.predictions: dict[str, dict] = {}
        self.en_cours: dict | None = None
        self.erreur: str | None = None
        self.erreur_nb = -1  # nb de corrections au moment de l'échec : pas de relance en boucle
        self._tableau: dict | None = None
        self.charger_etablissements()
        self.charger_modele()

    # ---------------------------------------------------------- données
    @staticmethod
    def _recents(avis: list[dict]) -> list[dict]:
        if not avis:
            return []
        fin = date.fromisoformat(max(a["date_avis"][:10] for a in avis))
        limite = (fin - timedelta(weeks=NB_SEMAINES + 1)).isoformat()
        return [a for a in avis if a["date_avis"][:10] >= limite]

    def charger_etablissements(self) -> None:
        avis: dict[str, dict] = {}
        for f in FALLAFEL["fichiers"]:
            if f.exists():
                for l in lire_jsonl(f):
                    if l.get("texte") and l.get("date_avis"):
                        avis[l["review_id"]] = {**l, "etablissement_id": "as-du-fallafel"}
        live = DOSSIER_ETAB / "as-du-fallafel" / "avis_live.jsonl"
        if live.exists():
            avis.update({l["review_id"]: l for l in lire_jsonl(live)})
        if avis:
            self.fiches["as-du-fallafel"] = dict(FALLAFEL["fiche"])
            self.avis["as-du-fallafel"] = self._recents(sorted(avis.values(),
                                                               key=lambda a: a["date_avis"]))
        if DOSSIER_ETAB.exists():
            for d in sorted(DOSSIER_ETAB.iterdir()):
                if (d / "fiche.json").exists():
                    fiche = json.loads((d / "fiche.json").read_text(encoding="utf-8"))
                    lignes = list(lire_jsonl(d / "avis.jsonl"))
                    if (d / "avis_live.jsonl").exists():
                        lignes += list(lire_jsonl(d / "avis_live.jsonl"))
                    self.fiches[fiche["etablissement_id"]] = fiche
                    self.avis[fiche["etablissement_id"]] = sorted(lignes,
                                                                  key=lambda a: a["date_avis"])

    def charger_modele(self) -> None:
        from watchmybusiness.nlp.service import ModeleMaison

        paquet = self.boucle.paquet_actuel()
        debut = time.time()
        modele = ModeleMaison(paquet)
        predictions = {}
        for avis in self.avis.values():
            for a, p in zip(avis, predire_tout(modele, avis), strict=True):
                predictions[a["review_id"]] = p
        with self.verrou:
            self.modele, self.predictions, self._tableau = modele, predictions, None
        journal.info("modèle %s : %d avis classés en %.1f s", modele.version, len(predictions),
                     time.time() - debut)

    # --------------------------------------------------------- tableau
    def _lignes(self, etab: str, corrections: dict[str, dict]) -> list[dict]:
        lignes = []
        for a in self.avis[etab]:
            p = self.predictions.get(a["review_id"])
            if p is None:
                continue
            l = ligne_avis(a, p, self.modele.seuil)
            l["etablissement_id"] = etab
            c = corrections.get(a["review_id"])
            if c:  # l'humain a le dernier mot
                l["prediction_modele"] = {"sentiment": l["sentiment"], "humeur": l["humeur"]}
                l["sentiment"] = c.get("sentiment") or l["sentiment"]
                l["humeur"] = c.get("humeur") or l["humeur"]
                l["corrige"] = True
                l["a_verifier"] = False
            lignes.append(l)
        return lignes

    def _exactitude(self, etab: str, corrections: dict[str, dict]) -> dict | None:
        """Avis générés : vérité connue → exactitude du modèle (avis corrigés exclus)."""
        avis = [a for a in self.avis[etab]
                if a.get("etiquette") and a["review_id"] not in corrections
                and a["review_id"] in self.predictions]
        if not avis:
            return None
        sent = sum(self.predictions[a["review_id"]]["sentiment"] == a["etiquette"]["sentiment"]
                   for a in avis)
        hum = sum(self.predictions[a["review_id"]]["humeur"] == a["etiquette"]["humeur"]
                  for a in avis)
        return {"nb": len(avis), "sentiment": round(sent / len(avis), 3),
                "humeur": round(hum / len(avis), 3)}

    def tableau(self) -> dict:
        with self.verrou:
            if self._tableau is not None:
                return self._tableau
            corrections = self.boucle.corrections()
            etablissements, rapports, avis = [], [], []
            for etab, fiche in self.fiches.items():
                lignes = self._lignes(etab, corrections)
                rap = calculer_rapports(lignes, etab, self.modele.version, NB_SEMAINES)
                debut = rap[0]["periode_debut"] if rap else ""
                notes = [l["note"] for l in lignes if l["note"]]
                etablissements.append({
                    **{k: v for k, v in fiche.items() if k != "profil"},
                    "nb_avis_total": len(lignes),
                    "note_moyenne": round(sum(notes) / len(notes), 1) if notes else None,
                    "exactitude_modele": self._exactitude(etab, corrections),
                })
                rapports += rap
                avis += [l for l in lignes if l["date_avis"] >= debut]
            self._tableau = {
                "etablissements": etablissements,
                "modele": {"version": self.modele.version, "seuil_confiance": self.modele.seuil},
                "rapports": rapports, "avis": avis, "genere_le": datetime.now().isoformat(),
            }
            return self._tableau

    def invalider(self) -> None:
        with self.verrou:
            self._tableau = None

    # --------------------------------------------------------- actions
    def ajouter_etablissement(self, nom: str, type_resto: str, ville: str | None,
                              semaines: int) -> dict:
        """Avis générés (type déduit du nom si `auto`) puis classés. Un restaurant de
        démo du même nom est remplacé ; un vrai restaurant ne l'est jamais."""
        etab = ident(nom)
        if etab in self.fiches and not self.fiches[etab].get("synthetique"):
            raise ValueError(f"« {nom} » existe déjà")
        fiche, avis = generer(type_resto, nom, nb_semaines=semaines, etablissement_id=etab,
                              ville=ville or "Paris")
        if etab in self.fiches:
            shutil.rmtree(DOSSIER_ETAB / etab, ignore_errors=True)
            self.boucle.oublier(etab)
        ecrire(fiche, avis, DOSSIER_ETAB)
        predictions = predire_tout(self.modele, avis)
        with self.verrou:
            for a in self.avis.get(etab, []):
                self.predictions.pop(a["review_id"], None)
            self.fiches[etab] = fiche
            self.avis[etab] = avis
            self.predictions.update({a["review_id"]: p
                                     for a, p in zip(avis, predictions, strict=True)})
            self._tableau = None
        return {"etablissement_id": etab, "nb_avis": len(avis), "type": fiche["type"],
                "type_libelle": fiche["type_libelle"]}

    def ajouter_avis(self, etab: str, texte: str, note: int | None) -> dict:
        if etab not in self.fiches:
            raise KeyError(etab)
        a = {"review_id": f"live-{etab}-{int(time.time() * 1000)}", "etablissement_id": etab,
             "metier": "restaurant", "texte": texte.strip(), "note": note, "langue": "fr",
             "date_avis": date.today().isoformat(), "source": "Direct"}
        d = DOSSIER_ETAB / etab
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "avis_live.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")
        p = self.modele.predire(a["texte"])
        with self.verrou:
            self.avis[etab].append(a)
            self.predictions[a["review_id"]] = p
            self._tableau = None
        return ligne_avis(a, p, self.modele.seuil)

    def avis_par_id(self, review_id: str) -> dict | None:
        for liste in self.avis.values():
            for a in liste:
                if a["review_id"] == review_id:
                    return a
        return None

    def corriger(self, review_id: str, sentiment: str | None, humeur: str | None,
                 auteur: str = "gerant") -> dict:
        a = self.avis_par_id(review_id)
        if a is None:
            raise KeyError(review_id)
        p = self.predictions.get(review_id, {})
        c = self.boucle.ajouter_correction(
            review_id, a["texte"], a.get("etablissement_id"), sentiment, humeur,
            {"sentiment": p.get("sentiment"), "humeur": p.get("humeur")}, auteur)
        self.invalider()
        return c

    def simuler_corrections(self, etab: str, nb: int) -> list[str]:
        """Avis générés seulement : on corrige les premières erreurs du modèle, comme le
        ferait le gérant en relisant les avis « à vérifier »."""
        corrections = self.boucle.corrections()
        faits = []
        for a in reversed(self.avis.get(etab, [])):
            if len(faits) >= nb:
                break
            e, p = a.get("etiquette"), self.predictions.get(a["review_id"])
            if not e or not p or a["review_id"] in corrections:
                continue
            if p["sentiment"] != e["sentiment"] or p["humeur"] != e["humeur"]:
                self.corriger(a["review_id"], e["sentiment"], e["humeur"], auteur="simulation")
                faits.append(a["review_id"])
        return faits

    def lancer_reentrainement(self) -> bool:
        with self.verrou:
            if self.en_cours:
                return False
            self.en_cours = {"debut": datetime.now().isoformat(timespec="seconds"),
                             "nb_corrections": len(self.boucle.corrections())}
            self.erreur = None
        threading.Thread(target=self._reentrainer, daemon=True).start()
        return True

    def _reentrainer(self) -> None:
        try:
            entree = self.boucle.reentrainer()
            if entree["accepte"]:
                self.charger_modele()
        except Exception as e:  # noqa: BLE001 — l'erreur est montrée dans l'interface
            journal.exception("réentraînement en échec")
            self.erreur = str(e)
            self.erreur_nb = len(self.boucle.corrections())
        finally:
            with self.verrou:
                self.en_cours = None

    def etat(self, seuil_auto: int, auto: bool) -> dict:
        h = self.boucle.historique()
        return {
            "version": self.modele.version, "paquet": str(self.boucle.paquet_actuel()),
            "nb_corrections": len(self.boucle.corrections()),
            "nb_en_attente": self.boucle.nb_en_attente(),
            "seuil_auto": seuil_auto, "auto": auto,
            "en_cours": self.en_cours, "erreur": self.erreur,
            "dernier": h[-1] if h else None, "historique": h[-10:],
            "genere_le": (self._tableau or {}).get("genere_le"),
        }


def application(etat: Etat | None = None):
    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel, Field

    seuil_auto = int(os.environ.get("BOUCLE_SEUIL", "5"))
    auto = os.environ.get("BOUCLE_AUTO", "1") in ("1", "true", "oui")
    if etat is None:
        racine = Path(os.environ.get("MODELES", "modeles"))
        etat = Etat(Boucle(
            D / "demo" / "boucle", racine / "fallafel" / "nlp-S-duo",
            replay=[D / "l'asdefalafel" / "train_gemini.jsonl"],
            val=[D / "l'asdefalafel" / "val_gemini.jsonl"],
            dossier_modeles=racine / "demo"))
    if not hasattr(etat, "watchy"):
        from .watchy import Watchy
        etat.watchy = Watchy.depuis_environnement(
            Path(os.environ.get("WATCHY_PAQUET")
                 or Path(os.environ.get("MODELES", "modeles")) / "watchy" / "watchy-v2"),
            journal_questions=D / "demo" / "watchy" / "questions.jsonl")

    app = FastAPI(title="WatchMyBusiness — démo locale")
    app.add_middleware(CORSMiddleware, allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
                       allow_methods=["*"], allow_headers=["*"])
    app.state.etat = etat

    class NouvelEtablissement(BaseModel):
        nom: str = Field(min_length=2, max_length=60)
        type: str = "auto"  # d'après le nom
        ville: str | None = None
        semaines: int = Field(default=NB_SEMAINES, ge=4, le=52)

    class NouvelAvis(BaseModel):
        etablissement_id: str
        texte: str = Field(min_length=3, max_length=2000)
        note: int | None = Field(default=None, ge=1, le=5)

    class Correction(BaseModel):
        review_id: str
        sentiment: str | None = None
        humeur: str | None = None

    class Simulation(BaseModel):
        etablissement_id: str
        nb: int = Field(default=10, ge=1, le=50)

    class Question(BaseModel):
        etablissement_id: str
        semaine_id: str | None = None
        question: str = Field(min_length=1, max_length=500)

    @app.get("/api/demo/tableau")
    def route_tableau():
        return etat.tableau()

    @app.get("/api/demo/etat")
    def route_etat():
        return etat.etat(seuil_auto, auto)

    @app.get("/api/demo/types")
    def route_types():
        return [{"type": k, "libelle": v["libelle"], "nom": v["nom"]} for k, v in TYPES.items()]

    @app.get("/api/demo/detecter-type")
    def route_detecter(nom: str):
        t = detecter_type(nom)
        return {"type": t, "libelle": TYPES[t]["libelle"]}

    @app.post("/api/demo/etablissements")
    def route_etablissement(e: NouvelEtablissement):
        if e.type != "auto" and e.type not in TYPES:
            raise HTTPException(400, f"type inconnu : {e.type}")
        try:
            return etat.ajouter_etablissement(e.nom.strip(), e.type, e.ville, e.semaines)
        except ValueError as err:
            raise HTTPException(409, str(err)) from err

    @app.post("/api/demo/avis")
    def route_avis(a: NouvelAvis):
        try:
            return etat.ajouter_avis(a.etablissement_id, a.texte, a.note)
        except KeyError as err:
            raise HTTPException(404, "établissement inconnu") from err

    @app.post("/api/demo/corrections")
    def route_correction(c: Correction):
        try:
            etat.corriger(c.review_id, c.sentiment, c.humeur)
        except KeyError as err:
            raise HTTPException(404, "avis inconnu") from err
        except ValueError as err:
            raise HTTPException(400, str(err)) from err
        return etat.etat(seuil_auto, auto)

    @app.post("/api/demo/simuler-corrections")
    def route_simulation(s: Simulation):
        faits = etat.simuler_corrections(s.etablissement_id, s.nb)
        return {"corriges": len(faits), **etat.etat(seuil_auto, auto)}

    @app.post("/api/demo/reentrainer")
    def route_reentrainer():
        if not etat.boucle.corrections():
            raise HTTPException(400, "aucune correction à apprendre")
        return {"lance": etat.lancer_reentrainement(), **etat.etat(seuil_auto, auto)}

    @app.get("/api/demo/watchy/etat")
    def route_watchy_etat():
        return etat.watchy.etat

    @app.post("/api/demo/watchy")
    def route_watchy(q: Question):
        from .watchy import construire_faits
        try:
            faits = construire_faits(etat.tableau(), q.etablissement_id, q.semaine_id)
        except KeyError as err:
            raise HTTPException(404, "établissement ou semaine inconnus") from err
        return etat.watchy.repondre(q.question.strip(), faits)

    @app.post("/api/demo/reinitialiser")
    def route_reinitialiser():
        if etat.en_cours:
            raise HTTPException(409, "réentraînement en cours")
        etat.boucle.reinitialiser()
        etat.charger_modele()
        return etat.etat(seuil_auto, auto)

    if auto:
        def surveiller():
            while True:
                time.sleep(5)
                try:
                    bloque = etat.erreur and etat.erreur_nb == len(etat.boucle.corrections())
                    pret = etat.boucle.nb_en_attente() >= seuil_auto
                    if not etat.en_cours and not bloque and pret:
                        journal.info("boucle : %d corrections en attente → réentraînement",
                                     etat.boucle.nb_en_attente())
                        etat.lancer_reentrainement()
                except Exception:  # noqa: BLE001
                    journal.exception("surveillance de la boucle")
        threading.Thread(target=surveiller, daemon=True).start()
    return app


def charger_env(chemin: Path = Path(".env")) -> list[str]:
    """Variables locales (ex. GEMINI_API_KEY) lues dans `.env`, ignoré par git.
    Une variable déjà définie dans le terminal garde sa valeur. Renvoie les noms chargés,
    jamais les valeurs."""
    if not chemin.is_file():
        return []
    noms = []
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        nom, _, valeur = ligne.removeprefix("export ").partition("=")
        nom, valeur = nom.strip(), valeur.strip().strip("\"'")
        if nom and valeur and nom not in os.environ:
            os.environ[nom] = valeur
            noms.append(nom)
    return noms


def lancer(hote: str = "127.0.0.1", port: int = 8010) -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    if noms := charger_env():
        journal.info("variables lues dans .env : %s", ", ".join(noms))
    uvicorn.run(application(), host=hote, port=port, log_level="warning")

