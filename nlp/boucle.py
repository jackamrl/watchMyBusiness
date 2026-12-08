"""Boucle de rétroaction : corrections du gérant → réentraînement → nouvelle version.

1. Dans le tableau de bord, le gérant corrige le sentiment ou l'humeur d'un avis.
   La correction s'affiche tout de suite (l'humain a le dernier mot) et elle est
   enregistrée dans `corrections.jsonl`.
2. Dès qu'il y a assez de nouvelles corrections (ou sur demande), on réentraîne le
   modèle principal à partir de la version en service : toutes les corrections
   (répétées pour peser), plus un échantillon des avis d'entraînement d'origine
   pour qu'il n'oublie pas ce qu'il savait (« replay »).
3. Garde-fou : la nouvelle version est mesurée sur la validation (avis jamais vus à
   l'entraînement). Elle n'est mise en service que si elle ne recule pas, à une
   tolérance près ; sinon on garde l'ancienne. Le jeu de test n'est jamais utilisé.
4. Une fois en service, tous les avis sont reclassés : le tableau de bord se
   rafraîchit avec la nouvelle version.

État (data/demo/boucle/) :
    corrections.jsonl   une ligne par correction (la dernière d'un avis fait foi)
    historique.json     un entraînement par entrée : scores, corrections apprises, décision
    actuel.json         paquet modèle en service
Paquets produits : modeles/demo/fb-NNN/ (tokenizer, modele.pt, modele_themes.pt).
"""

from __future__ import annotations

import json
import logging
import os
import random
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

from watchmybusiness.nlp import etiquettes

from .donnees import lire_jsonl

journal = logging.getLogger(__name__)

TOLERANCE = 0.02  # recul maximal accepté sur la moyenne F1 sentiment / humeur (validation)
REPETITIONS = 16  # poids d'une correction face à un avis du replay
NB_REPLAY = 600


def _moyenne(scores: dict | None) -> float | None:
    vals = [scores[k] for k in ("f1_sentiment", "f1_humeur") if scores and k in scores]
    return round(sum(vals) / len(vals), 4) if vals else None


class Boucle:
    def __init__(self, dossier_etat: str | Path, paquet_base: str | Path,
                 replay: list[str | Path], val: list[str | Path],
                 dossier_modeles: str | Path = "modeles/demo"):
        self.etat = Path(dossier_etat)
        self.etat.mkdir(parents=True, exist_ok=True)
        self.paquet_base = Path(paquet_base)
        self.replay = [Path(p) for p in replay]
        self.val = [Path(p) for p in val]
        self.dossier_modeles = Path(dossier_modeles)

    # ------------------------------------------------------------------ état
    @property
    def _f_corrections(self) -> Path:
        return self.etat / "corrections.jsonl"

    @property
    def _f_historique(self) -> Path:
        return self.etat / "historique.json"

    @property
    def _f_actuel(self) -> Path:
        return self.etat / "actuel.json"

    def paquet_actuel(self) -> Path:
        if self._f_actuel.exists():
            p = Path(json.loads(self._f_actuel.read_text())["paquet"])
            if (p / "modele.pt").exists():
                return p
        return self.paquet_base

    def historique(self) -> list[dict]:
        if self._f_historique.exists():
            return json.loads(self._f_historique.read_text(encoding="utf-8"))
        return []

    def corrections(self) -> dict[str, dict]:
        """review_id → dernière correction."""
        if not self._f_corrections.exists():
            return {}
        return {c["review_id"]: c for c in lire_jsonl(self._f_corrections)}

    def nb_en_attente(self) -> int:
        """Corrections arrivées depuis le dernier entraînement (accepté ou non)."""
        h = self.historique()
        deja = h[-1]["nb_corrections"] if h else 0
        return max(0, len(self.corrections()) - deja)

    def ajouter_correction(self, review_id: str, texte: str, etablissement_id: str | None,
                           sentiment: str | None, humeur: str | None,
                           prediction: dict | None = None, auteur: str = "gerant") -> dict:
        if sentiment not in etiquettes.SENTIMENTS and humeur not in etiquettes.HUMEURS:
            raise ValueError("correction vide : sentiment ou humeur attendu")
        if sentiment is not None and sentiment not in etiquettes.SENTIMENTS:
            raise ValueError(f"sentiment inconnu : {sentiment}")
        if humeur is not None and humeur not in etiquettes.HUMEURS:
            raise ValueError(f"humeur inconnue : {humeur}")
        c = {"review_id": review_id, "etablissement_id": etablissement_id, "texte": texte,
             "sentiment": sentiment, "humeur": humeur, "prediction": prediction or {},
             "auteur": auteur, "date": datetime.now().isoformat(timespec="seconds")}
        with open(self._f_corrections, "a", encoding="utf-8") as f:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
        return c

    def oublier(self, etablissement_id: str) -> int:
        """Efface les corrections d'un établissement (avis régénérés : anciens ids caducs)."""
        if not self._f_corrections.exists():
            return 0
        lignes = list(lire_jsonl(self._f_corrections))
        gardees = [c for c in lignes if c.get("etablissement_id") != etablissement_id]
        with open(self._f_corrections, "w", encoding="utf-8") as f:
            for c in gardees:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        return len(lignes) - len(gardees)

    # ---------------------------------------------------------- entraînement
    def _jeu_entrainement(self, corrections: list[dict], graine: int) -> Path:
        rng = random.Random(graine)
        replay = [l for f in self.replay if f.exists() for l in lire_jsonl(f) if l.get("etiquette")]
        replay = rng.sample(replay, min(NB_REPLAY, len(replay)))
        lignes = list(replay)
        for c in corrections:
            etiq = {k: c[k] for k in ("sentiment", "humeur") if c.get(k)}
            lignes += [{"texte": c["texte"], "etiquette": etiq}] * REPETITIONS
        rng.shuffle(lignes)
        fd, nom = tempfile.mkstemp(prefix="boucle-", suffix=".jsonl")
        os.close(fd)  # sous Windows, un descripteur resté ouvert empêche la suppression
        f = Path(nom)
        with open(f, "w", encoding="utf-8") as sortie:
            for l in lignes:
                sortie.write(json.dumps(l, ensure_ascii=False) + "\n")
        return f

    @staticmethod
    def _apprises(paquet: Path, corrections: list[dict]) -> int:
        """Nombre de corrections que le modèle reproduit (sentiment ET humeur corrigés)."""
        from watchmybusiness.nlp.service import ModeleMaison

        if not corrections:
            return 0
        pred = ModeleMaison(paquet).predire_lot([c["texte"] for c in corrections])
        return sum(
            (not c.get("sentiment") or p["sentiment"] == c["sentiment"])
            and (not c.get("humeur") or p["humeur"] == c["humeur"])
            for c, p in zip(corrections, pred, strict=True))

    def reentrainer(self, epoques: int = 2, lr: float = 1e-4, blocs_entraines: int = 1) -> dict:
        from watchmybusiness.nlp.modele import ModeleAvis

        from .entrainement import finetune

        debut = time.time()
        actuel = self.paquet_actuel()
        corrections = list(self.corrections().values())
        if not corrections:
            raise ValueError("aucune correction à apprendre")
        historique = self.historique()
        n = len(historique) + 1
        sortie = self.dossier_modeles / f"fb-{n:03d}"
        _, meta_avant = ModeleAvis.charger(actuel / "modele.pt", "cpu")
        version_base = str(meta_avant.get("version", "nlp")).split("-fb")[0]
        train = self._jeu_entrainement(corrections, graine=n)
        try:
            r = finetune(train, self.val, actuel / "tokenizer.json", sortie,
                         init=actuel / "modele.pt", epoques=epoques, lr=lr,
                         version=f"{version_base}-fb{n}", graine=n,
                         blocs_entraines=blocs_entraines)
        finally:
            train.unlink(missing_ok=True)
        if (actuel / "modele_themes.pt").exists():
            shutil.copyfile(actuel / "modele_themes.pt", sortie / "modele_themes.pt")

        avant, apres = meta_avant.get("validation"), r["meta"].get("validation")
        m_avant, m_apres = _moyenne(avant), _moyenne(apres)
        accepte = m_avant is None or (m_apres is not None and m_apres >= m_avant - TOLERANCE)
        entree = {
            "numero": n, "date": datetime.now().isoformat(timespec="seconds"),
            "version": r["meta"]["version"], "paquet": str(sortie), "base": str(actuel),
            "nb_corrections": len(corrections),
            "apprises_avant": self._apprises(actuel, corrections),
            "apprises_apres": self._apprises(sortie, corrections),
            "validation_avant": avant, "validation_apres": apres,
            "moyenne_avant": m_avant, "moyenne_apres": m_apres,
            "accepte": accepte, "duree_s": round(time.time() - debut, 1),
        }
        if accepte:
            self._f_actuel.write_text(json.dumps({"paquet": str(sortie),
                                                  "version": entree["version"]}))
        else:
            shutil.rmtree(sortie, ignore_errors=True)
            entree["raison"] = (f"la validation recule ({m_apres} contre {m_avant}) : "
                                "on garde la version en service")
        historique.append(entree)
        self._f_historique.write_text(json.dumps(historique, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
        journal.info("réentraînement n°%d : %s, %d/%d corrections apprises, %.0f s", n,
                     "accepté" if accepte else "refusé", entree["apprises_apres"],
                     len(corrections), entree["duree_s"])
        return entree

    def reinitialiser(self) -> None:
        """Repartir du modèle de base (démo) : efface corrections, historique et paquets."""
        for f in (self._f_corrections, self._f_historique, self._f_actuel):
            f.unlink(missing_ok=True)
        shutil.rmtree(self.dossier_modeles, ignore_errors=True)
