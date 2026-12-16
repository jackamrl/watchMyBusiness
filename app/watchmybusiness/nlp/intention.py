"""Compréhension des questions posées à Watchy, par NOTRE Transformer.

On réutilise l'encodeur du modèle d'avis (déjà entraîné sur le français, l'anglais et les
avis de restaurant) et on lui ajoute quatre petites têtes :

    question → tokenizer BPE → Transformer maison → dernier jeton
               ├─ intention : que veut le gérant ? (résumé, problème n°1, thème…)
               ├─ thème     : de quel thème parle-t-il ? (attente, prix… ou aucun)
               ├─ polarité  : avis positifs, négatifs ou tous ?
               └─ période   : cette semaine ou la semaine précédente ?

Le modèle ne RÉDIGE pas : il comprend. La réponse est ensuite construite à partir des
chiffres de la semaine (voir nlp/watchy.py). Quand il n'est pas sûr de lui, ou que la
question sort de son cadre (intention « autre »), la main passe à Gemini.

Un paquet Watchy est un dossier : tokenizer.json + watchy-*.pt (ensemble de modèles).
"""

from __future__ import annotations

import os
from pathlib import Path

import torch
from torch import nn

from . import etiquettes
from .modele import ConfigModele, ModeleAvis
from .tokenizer import TokenizerBPE

INTENTIONS = (
    "resume",        # résumé de la semaine
    "probleme",      # problème n°1, ce qui ne va pas
    "points_forts",  # ce qui plaît
    "theme",         # que disent les clients sur <thème> ?
    "comparaison",   # évolution par rapport à la semaine d'avant
    "a_verifier",    # avis sur lesquels le modèle hésite
    "actions",       # que faire ? recommandations
    "humeur",        # émotions des clients
    "chiffres",      # note moyenne, volume, pourcentages
    "exemples",      # montrer des avis
    "salutation",    # bonjour, merci
    "aide",          # que sais-tu faire ?
    "autre",         # hors cadre : question ouverte, conseil, autre sujet → Gemini
)
THEMES = ("aucun", *etiquettes.themes("restaurant"))
POLARITES = ("tous", "negatif", "positif")
PERIODES = ("courante", "precedente")
TETES = {"intention": INTENTIONS, "theme": THEMES, "polarite": POLARITES, "periode": PERIODES}

# En dessous : le modèle n'est pas assez sûr → Gemini. 0,9 : sur nos questions écrites à la
# main, 97 % de réponses justes quand il répond seul (90 % à 0,6). WATCHY_SEUIL pour changer.
SEUIL_INTENTION = 0.9


class ModeleWatchy(nn.Module):
    """Encodeur du modèle d'avis + têtes de compréhension des questions."""

    def __init__(self, cfg: ConfigModele):
        super().__init__()
        self.base = ModeleAvis(cfg)
        d = cfg.dimension
        # Entrée des têtes : dernier jeton (il a vu toute la question) + moyenne de tous les
        # jetons (plus robuste sur des questions courtes et des formulations nouvelles).
        self.tetes = nn.ModuleDict({nom: nn.Sequential(nn.Dropout(0.1), nn.Linear(2 * d, len(cl)))
                                    for nom, cl in TETES.items()})

    def forward(self, ids: torch.Tensor, masque: torch.Tensor) -> dict[str, torch.Tensor]:
        h = self.base.encoder(ids, masque)
        dernier = masque.long().sum(dim=1).clamp(min=1) - 1
        fin = h[torch.arange(h.shape[0], device=h.device), dernier]
        m = masque.unsqueeze(-1).to(h.dtype)
        moyenne = (h * m).sum(dim=1) / m.sum(dim=1).clamp(min=1)
        resume = torch.cat([fin, moyenne], dim=-1)
        return {nom: tete(resume) for nom, tete in self.tetes.items()}

    @classmethod
    def depuis_modele_avis(cls, chemin: str | Path) -> ModeleWatchy:
        """Part des poids du modèle d'avis : il connaît déjà la langue et le métier."""
        base, _ = ModeleAvis.charger(chemin)
        m = cls(base.cfg)
        m.base.load_state_dict(base.state_dict())
        return m

    def sauver(self, chemin: str | Path, meta: dict) -> None:
        from dataclasses import asdict

        torch.save({"config": asdict(self.base.cfg), "poids": self.state_dict(),
                    "meta": {**meta, "tetes": {k: list(v) for k, v in TETES.items()}}}, chemin)


class Comprehension:
    """Charge un paquet Watchy (un ou plusieurs modèles watchy*.pt : leurs probabilités
    sont moyennées) et comprend une question."""

    def __init__(self, dossier: str | Path, appareil: str = "cpu"):
        dossier = Path(dossier)
        self.tokenizer = TokenizerBPE.charger(dossier / "tokenizer.json")
        fichiers = sorted(dossier.glob("watchy*.pt"))
        if not fichiers:
            raise FileNotFoundError(f"aucun watchy*.pt dans {dossier}")
        self.modeles = []
        for f in fichiers:
            donnees = torch.load(f, map_location=appareil, weights_only=False)
            m = ModeleWatchy(ConfigModele(**donnees["config"]))
            m.load_state_dict(donnees["poids"])
            self.modeles.append(m.to(appareil).eval())
            self.meta = donnees.get("meta", {})
        self.version = self.meta.get("version", "watchy-dev")
        self.seuil = float(os.environ.get("WATCHY_SEUIL") or SEUIL_INTENTION)
        self.appareil = appareil

    def _lot(self, questions: list[str]):
        contexte = self.modeles[0].base.cfg.contexte
        seqs = [self.tokenizer.encoder(q.strip(), bos=True)[:contexte] for q in questions]
        n = max(len(s) for s in seqs)
        ids = torch.zeros((len(seqs), n), dtype=torch.long)
        masque = torch.zeros((len(seqs), n), dtype=torch.bool)
        for i, s in enumerate(seqs):
            ids[i, : len(s)] = torch.tensor(s)
            masque[i, : len(s)] = True
        return ids.to(self.appareil), masque.to(self.appareil)

    @torch.no_grad()
    def comprendre_lot(self, questions: list[str]) -> list[dict]:
        if not questions:
            return []
        lot = self._lot(questions)
        probas = {k: 0 for k in TETES}
        for m in self.modeles:
            for k, v in m(*lot).items():
                probas[k] = probas[k] + torch.softmax(v.float(), dim=-1).cpu() / len(self.modeles)
        resultats = []
        for i in range(len(questions)):
            r = {}
            for nom, classes in TETES.items():
                p, j = probas[nom][i].max(dim=-1)
                r[nom] = classes[int(j)]
                r[f"confiance_{nom}"] = round(float(p), 3)
            r["confiance"] = r["confiance_intention"]
            r["sur"] = r["confiance"] >= self.seuil and r["intention"] != "autre"
            resultats.append(r)
        return resultats

    def comprendre(self, question: str) -> dict:
        return self.comprendre_lot([question])[0]
