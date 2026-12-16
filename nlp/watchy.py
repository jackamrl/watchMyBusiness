"""Watchy : comprendre la question avec NOTRE modèle, répondre avec les vrais chiffres,
et passer la main à Gemini seulement quand c'est nécessaire.

    question ─► Comprehension (Transformer maison, 4 têtes)
                 ├─ sûr d'elle et dans le cadre ─► réponse construite depuis les faits
                 └─ pas sûre, ou intention « autre » ─► Gemini (secours)
                                                       └─ vérificateur : tout chiffre et
                                                          toute citation doivent venir des
                                                          faits, sinon réponse de repli

Les faits sont ceux du tableau de bord (rapport de la semaine, semaine précédente, avis
classés) : ni notre modèle ni Gemini ne calculent un chiffre.

    python -m nlp watchy-entrainer                 # modeles/watchy/watchy-v2
    python -m nlp watchy-evaluer modeles/watchy/watchy-v2
"""

from __future__ import annotations

import json
import logging
import os
import random
import re
import time
import unicodedata
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

from watchmybusiness.nlp.intention import TETES, Comprehension

journal = logging.getLogger(__name__)

MODELE_GEMINI = os.environ.get("WATCHY_GEMINI_MODELE", "gemini-3.5-flash")

ACTIONS = {
    "attente": "Renforcer l'équipe aux heures de pointe et afficher le temps d'attente estimé.",
    "service_accueil": "Faire un point d'équipe sur l'accueil : sourire, explication de la file, "
                       "remerciement au départ.",
    "prix": "Rendre les prix visibles avant la commande et mettre en avant les portions.",
    "qualite_cuisine": "Vérifier la régularité des recettes et la fraîcheur des ingrédients sur "
                       "les créneaux chargés.",
    "cadre_ambiance": "Améliorer le confort de la salle (bruit, places assises) aux heures de "
                      "pointe.",
    "hygiene": "Augmenter la fréquence de nettoyage des tables et des toilettes pendant le "
               "service.",
    "regularite": "Standardiser portions et préparation entre les équipes (fiche recette).",
    "emporter": "Vérifier l'emballage et la rapidité du comptoir à emporter.",
}
LIBELLES_HUMEUR = {"joie": "joie", "satisfaction": "satisfaction", "deception": "déception",
                   "frustration": "frustration", "colere": "colère", "neutre": "neutre"}


def fr(x) -> str:
    if x is None:
        return "—"
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return str(x).replace(".", ",")


def _normaliser(texte: str) -> str:
    """minuscules, sans accents ni espaces superflus."""
    t = unicodedata.normalize("NFD", texte.lower())
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").split())


# Questions sur plus de deux semaines : notre modèle ne connaît que « cette semaine » et
# « la semaine dernière ». Repérées par leurs mots, elles partent toujours chez Gemini
# (qui reçoit l'historique), même quand le modèle se croit sûr de lui.
LONGUE_PERIODE = re.compile(
    r"depuis (?!la semaine|une semaine|lundi|hier|ce matin)|\bmois\b|\btrimestre|\bannee\b"
    r"|\b\d+ ans\b|\b(l'|cet |en |d'|tout l')ete\b|\bprintemps|\bautomne|\bhiver"
    r"|\bhistorique|\b(pire|meilleure?|plus mauvaise) semaine|\btoutes les semaines"
    r"|\b\d+ (dernieres )?semaines|\bdernieres semaines|\bsince\b|\bmonths?\b"
    r"|\byear\b|\bsummer\b|\bworst week|\bbest week")


def longue_periode(question: str) -> bool:
    return bool(LONGUE_PERIODE.search(_normaliser(question)))


# Mots qui montrent qu'un avis parle vraiment d'un thème (texte normalisé, sans accents).
MOTS_THEMES = {theme: re.compile(motif) for theme, motif in {
    "prix": r"\bcher|\bprix|€|\beuros?\b|\bballes\b|\bvol\b|\barnaque|\btarif|price|expensive"
            r"|overpriced|\bcost",
    "attente": r"attend|attente|\bqueue|\bfile\b|\bminutes?\b|\bwait|\bline\b|\blong",
    "service_accueil": r"serveu|accueil|personnel|\bstaff|\bservice|impoli|aimable|souri|rude"
                       r"|friendly|\bequipe",
    "qualite_cuisine": r"\bgout|\bbon\b|delicieu|falafel|\bfood\b|\btaste|\bsec\b|\bfroid"
                       r"|cuisine|\bplat|sandwich|tasty|bland",
    "regularite": r"\bavant\b|d'habitude|plus comme|change|irreguli|\bsometimes|used to",
    "hygiene": r"hygien|\bsale\b|propre|\bdirty|\bclean|malade|\bsick|cheveu|cafard",
    "cadre_ambiance": r"ambiance|\bbruit|\bdecor|\bcadre\b|\bmusique|\bplace\b|\bsalle"
                      r"|atmosphere|\bcrowded",
    "emporter": r"emporter|a emporter|take ?away|takeout|\blivraison|\bdelivery",
}.items()}


def _extrait(texte: str, n: int = 140) -> str:
    texte = " ".join(texte.split())
    return texte if len(texte) <= n else texte[:n].rsplit(" ", 1)[0] + "…"


# --------------------------------------------------------------------------- faits
def _themes(valeur) -> list[dict]:
    """top_negatifs / top_positifs : liste (fichier) ou JSON texte (BigQuery)."""
    if isinstance(valeur, str):
        valeur = json.loads(valeur or "[]")
    return valeur or []


def historique(rapports: list[dict]) -> list[dict]:
    """Une ligne compacte par semaine, de la plus ancienne à la plus récente : de quoi
    répondre à « est-ce que ça s'améliore depuis l'été ? » sans envoyer tous les avis."""
    lignes = []
    for r in sorted(rapports, key=lambda r: r["periode_debut"]):
        if not r.get("nb_avis"):
            continue
        ligne = {k: r.get(k) for k in ("semaine_id", "periode_debut", "nb_avis",
                                        "note_moyenne", "pct_positif", "pct_negatif")}
        neg, pos = _themes(r.get("top_negatifs")), _themes(r.get("top_positifs"))
        if neg:
            ligne["themes_negatifs"] = [f"{t.get('libelle') or t['theme']} "
                                        f"({t['occurrences']})" for t in neg[:2]]
        if pos:
            ligne["point_fort"] = f"{pos[0].get('libelle') or pos[0]['theme']} " \
                                  f"({pos[0]['occurrences']})"
        lignes.append(ligne)
    return lignes


def construire_faits(tableau: dict, etablissement_id: str, semaine_id: str | None) -> dict:
    """Rapport de la semaine demandée, celui d'avant, les avis classés de ces semaines et
    l'historique compact de toutes les semaines jusqu'à celle demandée."""
    fiche = next((e for e in tableau["etablissements"]
                  if e["etablissement_id"] == etablissement_id), None)
    if fiche is None:
        raise KeyError(etablissement_id)
    rapports = sorted((r for r in tableau["rapports"]
                       if r.get("etablissement_id") == etablissement_id),
                      key=lambda r: r["periode_debut"])
    if not rapports:
        raise KeyError(f"aucun rapport pour {etablissement_id}")
    i = next((k for k, r in enumerate(rapports) if r["semaine_id"] == semaine_id),
             len(rapports) - 1)

    def avis_de(r):
        return [a for a in tableau["avis"] if a.get("etablissement_id") == etablissement_id
                and r["periode_debut"] <= a["date_avis"] <= r["periode_fin"]]

    semaines = {"courante": rapports[i], "precedente": rapports[i - 1] if i else None}
    return {
        "etablissement": fiche["nom"],
        "semaines": semaines,
        "avis": {k: (avis_de(r) if r else []) for k, r in semaines.items()},
        "historique": historique(rapports[: i + 1]),
    }


# ------------------------------------------------------- réponses de notre modèle
def intention_effective(c: dict) -> str:
    """« De quoi se plaignent les clients sur l'attente ? » : la tête « thème » a repéré un
    thème précis → la réponse porte sur ce thème, quelle que soit la nuance d'intention."""
    if c.get("theme", "aucun") != "aucun" and c["intention"] in (
            "probleme", "points_forts", "resume", "humeur"):
        return "theme"
    return c["intention"]


class Redacteur:
    """Réponse construite à partir des faits, selon ce que notre modèle a compris."""

    def __init__(self, faits: dict, comprise: dict):
        self.f = faits
        self.c = {**comprise, "intention": intention_effective(comprise)}
        comprise = self.c
        periode = comprise.get("periode", "courante")
        if comprise["intention"] == "comparaison":
            periode = "courante"
        self.r = faits["semaines"].get(periode) or faits["semaines"]["courante"]
        self.avis = faits["avis"]["precedente" if self.r is faits["semaines"]["precedente"]
                                  else "courante"]
        self.citations: list[str] = []
        self.manque_precedente = periode == "precedente" and not faits["semaines"]["precedente"]

    @property
    def semaine(self) -> str:
        return f"semaine {self.r['semaine_id']}"

    def citer(self, avis: list[dict], n: int = 1) -> str:
        ids = [a["review_id"] for a in avis if a["review_id"] not in self.citations][:n]
        self.citations += ids
        return "".join(f" [[{i}]]" for i in ids)

    def avis_theme(self, theme: str, polarite: str) -> list[dict]:
        """Avis classés sur ce thème ; ceux dont le texte en parle vraiment passent devant
        (le classement des avis se trompe parfois de thème), puis par confiance."""
        mots = MOTS_THEMES.get(theme)

        def parle_du_theme(a):
            return bool(mots and mots.search(_normaliser(a.get("texte") or "")))

        return sorted((a for a in self.avis if any(t["theme"] == theme and t["polarite"] ==
                                                   polarite for t in a["themes"])),
                      key=lambda a: (not parle_du_theme(a), -a["confiance"]))

    def repondre(self) -> dict:
        if self.r["nb_avis"] == 0 and self.c["intention"] not in ("salutation", "aide"):
            return self._sortie(f"Aucun avis n'a été collecté sur la {self.semaine}.")
        texte, actions = getattr(self, f"_{self.c['intention']}")()
        if self.manque_precedente:
            texte = ("Je n'ai pas de semaine précédente dans les données ; voici la "
                     f"{self.semaine}.\n\n") + texte
        return self._sortie(texte, actions)

    def _sortie(self, texte: str, actions: list[str] | None = None) -> dict:
        return {"texte": texte, "citations": self.citations, "actions": actions or []}

    # une méthode par intention ------------------------------------------------
    def _resume(self):
        r = self.r
        t = (f"Sur la {self.semaine}, **{self.f['etablissement']}** reçoit **{r['nb_avis']} avis** "
             f"(note moyenne {fr(r['note_moyenne'])} / 5) : **{fr(r['pct_positif'])} % positifs**"
             f", {fr(r['pct_negatif'])} % négatifs. Tendance **{r['tendance']}**.")
        actions = []
        if r["top_positifs"]:
            p = r["top_positifs"][0]
            t += (f"\n\nPoint fort : **« {p['libelle']} »** ({p['occurrences']} avis positifs"
                  f"{self.citer(self.avis_theme(p['theme'], 'positif'))}).")
        if r["top_negatifs"]:
            n = r["top_negatifs"][0]
            t += (f"\n\nPoint d'effort : **« {n['libelle']} »** ({n['occurrences']} avis négatifs"
                  f"{self.citer(self.avis_theme(n['theme'], 'negatif'))}).")
            actions = [ACTIONS[n["theme"]]] if n["theme"] in ACTIONS else []
        return t, actions

    def _probleme(self):
        neg = self.r["top_negatifs"]
        if not neg:
            return (f"Aucun thème négatif récurrent sur la {self.semaine} : "
                    f"{fr(self.r['pct_negatif'])} % d'avis négatifs seulement.", [])
        n = neg[0]
        cites = self.avis_theme(n["theme"], "negatif")
        t = (f"Le problème n°1 de la {self.semaine} est **« {n['libelle']} »** : "
             f"{n['occurrences']} avis négatifs, soit {fr(n['part'])} % des critiques classées "
             f"par thème{self.citer(cites)}.")
        # l'extrait vient de l'avis cité, choisi parce qu'il parle du thème
        if cites and cites[0].get("texte"):
            t += f"\n\nUn client écrit : « {_extrait(cites[0]['texte'], 160)} »"
        elif n.get("exemples"):
            t += f"\n\nUn client écrit : « {n['exemples'][0]['extrait']} »"
        if len(neg) > 1:
            t += f"\n\nEnsuite : « {neg[1]['libelle']} » ({neg[1]['occurrences']} avis)."
        return t, [ACTIONS[x["theme"]] for x in neg[:2] if x["theme"] in ACTIONS]

    def _points_forts(self):
        pos = self.r["top_positifs"]
        if not pos:
            return f"Aucun thème positif ne ressort sur la {self.semaine}.", []
        p = pos[0]
        cite = self.citer(self.avis_theme(p["theme"], "positif"))
        t = (f"Ce qui plaît le plus sur la {self.semaine} : **« {p['libelle']} »**, cité dans "
             f"{p['occurrences']} avis positifs{cite}.")
        if len(pos) > 1:
            autres = ", ".join(f"« {x['libelle']} » ({x['occurrences']})" for x in pos[1:3])
            t += f"\n\nAutres points forts : {autres}."
        return t, []

    def _theme(self):
        th = self.c.get("theme", "aucun")
        if th == "aucun":
            return self._resume()
        neg, pos = self.avis_theme(th, "negatif"), self.avis_theme(th, "positif")
        from watchmybusiness.taxonomie import libelle

        lib = libelle(th)
        if not neg and not pos:
            return f"Aucun avis ne parle de **« {lib} »** sur la {self.semaine}.", []
        t = (f"Sur la {self.semaine}, **« {lib} »** apparaît dans **{len(neg)} avis négatifs**"
             f"{self.citer(neg)} et **{len(pos)} avis positifs**{self.citer(pos)}.")
        if len(neg) > len(pos):
            t += "\n\nC'est un point d'effort cette semaine."
            return t, [ACTIONS[th]] if th in ACTIONS else []
        return t + "\n\nC'est plutôt un point fort cette semaine.", []

    def _comparaison(self):
        r, p = self.r, self.f["semaines"]["precedente"]
        if not p or not p["nb_avis"]:
            return (f"Pas de semaine précédente pour comparer. Sur la {self.semaine} : "
                    f"{fr(r['pct_positif'])} % d'avis positifs.", [])
        ecart = round(r["pct_positif"] - p["pct_positif"], 1)
        sens = "en hausse" if ecart > 0 else ("en baisse" if ecart < 0 else "stable")
        t = (f"**{fr(r['pct_positif'])} %** d'avis positifs sur la {self.semaine}, contre "
             f"{fr(p['pct_positif'])} % la semaine {p['semaine_id']} : **{sens}** "
             f"({'+' if ecart > 0 else ''}{fr(ecart)} points).\n\n"
             f"Volume : {r['nb_avis']} avis contre {p['nb_avis']} ; note moyenne "
             f"{fr(r['note_moyenne'])} contre {fr(p['note_moyenne'])}.")
        return t, []

    def _a_verifier(self):
        doutes = sorted((a for a in self.avis if a["a_verifier"]), key=lambda a: a["confiance"])
        if not doutes:
            return f"Aucun avis à vérifier sur la {self.semaine} : le modèle est sûr de lui.", []
        return (f"Notre modèle hésite sur **{len(doutes)} avis** sur la {self.semaine}"
                f"{self.citer(doutes, 3)} : à relire avant d'agir. Une correction de votre "
                "part l'aide à progresser.", [])

    def _actions(self):
        th = self.c.get("theme", "aucun")
        cibles = [th] if th != "aucun" else [x["theme"] for x in self.r["top_negatifs"][:3]]
        actions = [ACTIONS[t] for t in cibles if t in ACTIONS]
        if not actions:
            return "Pas d'action urgente : aucun thème négatif ne ressort cette semaine.", []
        return (f"Voici mes recommandations, d'après les critiques de la {self.semaine} :",
                actions)

    def _humeur(self):
        hum = self.r["humeurs"]
        n = sum(h["nb"] for h in hum) or 1
        parts = ", ".join(f"{LIBELLES_HUMEUR.get(h['humeur'], h['humeur'])} "
                          f"{fr(round(100 * h['nb'] / n))} %" for h in hum[:4])
        colere = [a for a in self.avis if a.get("humeur") in ("colere", "frustration")]
        t = f"Humeur des clients sur la {self.semaine} : {parts}."
        if colere:
            t += (f"\n\n{len(colere)} avis expriment de la colère ou de la frustration"
                  f"{self.citer(colere)}.")
        return t, []

    def _chiffres(self):
        r = self.r
        return (f"**{self.semaine.capitalize()}** : {r['nb_avis']} avis, note moyenne "
                f"**{fr(r['note_moyenne'])} / 5**.\n\n{fr(r['pct_positif'])} % positifs · "
                f"{fr(r['pct_negatif'])} % négatifs · {fr(r['pct_neutre'])} % neutres · "
                f"{fr(r['pct_mixte'])} % mitigés.", [])

    def _exemples(self):
        pol, th = self.c.get("polarite", "tous"), self.c.get("theme", "aucun")
        sent = {"negatif": "NEGATIF", "positif": "POSITIF"}.get(pol)
        choix = [a for a in self.avis if (not sent or a["sentiment"] == sent)
                 and (th == "aucun" or any(t["theme"] == th for t in a["themes"]))]
        choix.sort(key=lambda a: -a["confiance"])
        if not choix:
            return f"Je ne trouve pas d'avis correspondant sur la {self.semaine}.", []
        lignes = []
        for a in choix[:3]:
            self.citations.append(a["review_id"])
            lignes.append(f"• [[{a['review_id']}]] « {_extrait(a['texte'])} »")
        return f"Quelques avis de la {self.semaine} :\n\n" + "\n".join(lignes), []

    def _historique(self):
        """Sans Gemini : meilleure et pire semaine du suivi, et la semaine affichée."""
        h = [l for l in self.f.get("historique", []) if l.get("pct_positif") is not None]
        if len(h) < 2:
            return (f"Je n'ai que la {self.semaine} et la précédente : posez-moi une question "
                    "sur ces deux semaines.", [])
        def decrire(l):
            return (f"semaine {l['semaine_id']} ({fr(l['pct_positif'])} % d'avis positifs, "
                    f"note {fr(l['note_moyenne'])} / 5)")
        meilleure = max(h, key=lambda l: l["pct_positif"])
        pire = min(h, key=lambda l: l["pct_positif"])
        t = (f"Sur les {len(h)} semaines suivies, la meilleure est la {decrire(meilleure)} et "
             f"la plus difficile la {decrire(pire)}.")
        if pire.get("themes_negatifs"):
            sujets = ", ".join(pire["themes_negatifs"])
            t += f" Cette semaine-là, les critiques portaient sur {sujets}."
        t += f"\n\nLa {self.semaine} : {fr(self.r['pct_positif'])} % d'avis positifs."
        return t, []

    def _salutation(self):
        q = _normaliser(self.c.get("question", ""))
        offre = (f"le résumé de la {self.semaine}, le problème n°1, l'avis des clients sur un "
                 "thème (attente, prix, service…) ou la comparaison avec la semaine précédente")
        if any(m in q for m in ("merci", "thank", "thx", "mci")):
            return f"Avec plaisir ! Je reste là si vous voulez {offre}.", []
        if any(m in q for m in ("bye", "revoir", "bientot", "a plus", "a+", "demain", "ciao",
                                "bonne journee", "bonne soiree", "bonne nuit", "see you",
                                "prochaine", "bon service")):
            fin = ("Bonne soirée" if "soiree" in q else "Bonne nuit" if "nuit" in q
                   else "Bonne journée")
            return f"{fin} ! Revenez quand vous voulez faire le point sur vos avis.", []
        if q.strip(" !.:)") in ("ok", "okay", "ok ok", "d'accord", "parfait", "super", "top",
                                "genial", "nickel", "cool", "ca marche", "bien recu", "compris",
                                "entendu", "great", "perfect", "tres bien", "excellent",
                                "impec", "note"):
            return f"Parfait ! Une autre question ? Je peux vous donner {offre}.", []
        ca_va = any(m in q for m in ("ca va", "vas bien", "how are you"))
        debut = "Bonjour ! Très bien, merci." if ca_va else "Bonjour !"
        return (f"{debut} Je suis Watchy, l'assistant de **{self.f['etablissement']}**. "
                f"Je peux vous donner {offre}. Que voulez-vous savoir ?", [])

    def _aide(self):
        return (f"Je suis Watchy, l'assistant de **{self.f['etablissement']}**. Je lis les avis "
                "classés par notre modèle et je réponds avec les chiffres de la semaine :"
                "\n\n• résumé, problème n°1, points forts\n• un thème précis (attente, "
                "prix, service…)\n• comparaison avec la semaine précédente\n• humeur des "
                "clients, chiffres clés\n• avis à vérifier, exemples d'avis, actions "
                "recommandées\n\nPosez votre question avec vos mots : je réponds toujours "
                "à partir de vos chiffres.", [])

    def _autre(self):  # n'arrive que si Gemini est indisponible
        return self._aide()


# ------------------------------------------------------------- secours : Gemini
CONSIGNE = """Tu es Watchy, l'assistant d'un gérant de restaurant. Tu réponds en français, \
en 120 mots maximum, de façon concrète et bienveillante.

Règles strictes :
- Tes seules sources sont les FAITS JSON fournis (semaine courante, semaine précédente, avis \
classés par notre modèle, et historique_semaines : une ligne par semaine depuis le début du \
suivi, pour les questions sur l'évolution ou une période plus longue). N'utilise aucun \
chiffre absent des faits et ne fais aucun calcul.
- Pour citer un avis, écris son identifiant entre doubles crochets, par exemple [[{exemple}]].
- Si les faits ne permettent pas de répondre (autre sujet, autre période, concurrents…), dis-le \
simplement, puis propose ce que tu peux dire à partir des faits.
- Tu peux donner des conseils de gestion généraux, sans chiffre.
- Pour une période : commence par la réponse (ça s'améliore, ça se dégrade, c'est irrégulier), \
puis appuie-la sur 2 à 4 semaines marquantes (semaine_id, % d'avis positifs, note moyenne) \
avec les valeurs telles qu'elles figurent dans les faits, sans faire de moyenne. Ne liste pas \
toutes les semaines.
- Écris en français courant : jamais de nom de champ technique (pct_positif, nb_avis…). \
Ne commence pas par une salutation.
- Tu es Watchy : ne mentionne jamais Gemini, Google, ni le modèle ou l'outil qui te fait \
fonctionner."""


def faits_pour_gemini(faits: dict, max_avis: int = 30) -> dict:
    def rapport(r):
        if not r:
            return None
        cles = ("semaine_id", "periode_debut", "periode_fin", "nb_avis", "note_moyenne",
                "pct_positif", "pct_negatif", "pct_neutre", "pct_mixte", "tendance",
                "nb_a_verifier")
        return {**{k: r.get(k) for k in cles},
                "themes_negatifs": [{"theme": t["libelle"], "avis": t["occurrences"]}
                                    for t in r["top_negatifs"]],
                "themes_positifs": [{"theme": t["libelle"], "avis": t["occurrences"]}
                                    for t in r["top_positifs"]],
                "humeurs": r["humeurs"]}

    avis = sorted(faits["avis"]["courante"], key=lambda a: -a["confiance"])[:max_avis]
    return {
        "etablissement": faits["etablissement"],
        "semaine_courante": rapport(faits["semaines"]["courante"]),
        "semaine_precedente": rapport(faits["semaines"]["precedente"]),
        "avis_semaine_courante": [{"id": a["review_id"], "date": a["date_avis"],
                                   "note": a["note"], "sentiment": a["sentiment"],
                                   "humeur": a.get("humeur"),
                                   "themes": [f"{t['libelle']} ({t['polarite']})"
                                              for t in a["themes"]],
                                   "texte": _extrait(a["texte"], 220)} for a in avis],
        # toutes les semaines jusqu'à la semaine affichée, une ligne chacune
        "historique_semaines": faits.get("historique", []),
    }


NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")


def _nombres(objet) -> set[str]:
    texte = json.dumps(objet, ensure_ascii=False)
    sortie = set()
    for n in NOMBRE.findall(texte):
        v = float(n.replace(",", "."))
        sortie |= {f"{v:g}", f"{round(v):d}"}  # 81.3 → « 81,3 » ou « 81 » acceptés
    return sortie


def verifier(texte: str, faits_json: dict) -> tuple[bool, str, list[str]]:
    """Tout chiffre du texte doit venir des faits (les petits entiers ≤ 10, comme « 3
    actions », sont tolérés) ; les citations inconnues sont retirées ; une réponse qui
    nomme Gemini est rejetée.
    → (valide, texte nettoyé, citations)"""
    ids = {a["id"] for a in faits_json["avis_semaine_courante"]}
    citations = []

    def garder(m):
        if m.group(1) in ids:
            citations.append(m.group(1))
            return m.group(0)
        return ""

    texte = re.sub(r"\[\[([^\]]+)\]\]", garder, texte)
    texte = re.sub(r"\[\[[^\]]*$", "", texte)  # citation coupée en fin de texte
    if re.search(r"\bgemini\b", texte, re.I):  # Watchy ne parle pas de ses rouages
        return False, texte, citations
    autorises = _nombres(faits_json)
    sans_citations = re.sub(r"\[\[[^\]]+\]\]", "", texte)
    for n in NOMBRE.findall(sans_citations):
        v = float(n.replace(",", "."))
        if v <= 10 and v.is_integer():
            continue
        if f"{v:g}" not in autorises:
            return False, texte, citations
    return True, texte.strip(), citations


# --------------------------------------------------------------------- l'agent
class Watchy:
    def __init__(self, comprehension: Comprehension | None, client_gemini=None,
                 modele_gemini: str = MODELE_GEMINI, journal_questions: Path | None = None,
                 quota_gemini: int | None = None):
        self.comprehension = comprehension
        self.client_gemini = client_gemini
        self.modele_gemini = modele_gemini
        self.journal_questions = journal_questions
        # site public : plafond d'appels Gemini par heure (None = illimité)
        self.quota_gemini = quota_gemini
        self._appels_gemini: deque[float] = deque()

    def _quota_ok(self) -> bool:
        if self.quota_gemini is None:
            return True
        maintenant = time.monotonic()
        while self._appels_gemini and maintenant - self._appels_gemini[0] > 3600:
            self._appels_gemini.popleft()
        if len(self._appels_gemini) >= self.quota_gemini:
            return False
        self._appels_gemini.append(maintenant)
        return True

    @classmethod
    def depuis_environnement(cls, paquet: Path, journal_questions: Path | None = None) -> Watchy:
        comp = Comprehension(paquet) if any(paquet.glob("watchy*.pt")) else None
        client = None
        cle = os.environ.get("GEMINI_API_KEY")
        if cle:
            from google import genai

            client = genai.Client(api_key=cle)
        return cls(comp, client, journal_questions=journal_questions)

    @property
    def etat(self) -> dict:
        return {"modele": self.comprehension.version if self.comprehension else None,
                "seuil": self.comprehension.seuil if self.comprehension else None,
                "gemini": self.client_gemini is not None, "modele_gemini": self.modele_gemini}

    def _gemini(self, question: str, faits: dict) -> tuple[str, list[str]] | None:
        from google.genai import types

        fj = faits_pour_gemini(faits)
        exemple = fj["avis_semaine_courante"][0]["id"] if fj["avis_semaine_courante"] else "id"
        reponse = self.client_gemini.models.generate_content(
            model=self.modele_gemini,
            contents=f"FAITS :\n{json.dumps(fj, ensure_ascii=False)}\n\nQUESTION : {question}",
            # la réflexion du modèle compte dans max_output_tokens : on la borne et on laisse
            # de la marge, sinon la réponse est coupée en pleine phrase
            config=types.GenerateContentConfig(
                system_instruction=CONSIGNE.format(exemple=exemple), temperature=0.2,
                max_output_tokens=2048,
                thinking_config=types.ThinkingConfig(thinking_budget=512)),
        )
        fin = reponse.candidates[0].finish_reason if reponse.candidates else None
        if fin is not None and getattr(fin, "name", str(fin)) != "STOP":
            journal.warning("réponse Gemini incomplète (%s) : rejetée", fin)
            return None
        valide, texte, citations = verifier(reponse.text or "", fj)
        return (texte, citations) if valide and texte else None

    def repondre(self, question: str, faits: dict) -> dict:
        debut = time.time()
        comprise = (self.comprehension.comprendre(question) if self.comprehension
                    else {"intention": "autre", "confiance": 0.0, "sur": False})
        contexte = {**comprise, "question": question}  # le rédacteur adapte la politesse
        longue = longue_periode(question)
        if longue:
            comprise = {**comprise, "sur": False, "longue_periode": True}
        sortie, raison = None, ""
        if comprise["sur"]:
            sortie = {**Redacteur(faits, contexte).repondre(), "moteur": "maison"}
        elif self.client_gemini is not None and not self._quota_ok():
            raison = "quota horaire de Gemini atteint"
        elif self.client_gemini is not None:
            try:
                g = self._gemini(question, faits)
                if g:
                    sortie = {"texte": g[0], "citations": g[1], "actions": [],
                              "moteur": "gemini"}
                else:
                    raison = "réponse de Gemini rejetée par le vérificateur (chiffre non sourcé)"
            except Exception as e:  # noqa: BLE001 — réseau, quota… : on se replie
                journal.warning("Gemini indisponible : %s", e)
                raison = "Gemini indisponible"
        else:
            raison = "secours Gemini non activé"
        if sortie is None:
            if longue:
                texte, _ = Redacteur(faits, {**contexte, "intention": "aide"})._historique()
                sortie = {"texte": texte, "citations": [], "actions": [], "moteur": "maison"}
            elif comprise["intention"] != "autre" and comprise["confiance"] >= 0.35:
                # le modèle a une idée, même peu sûre : mieux vaut une réponse chiffrée
                sortie = {**Redacteur(faits, contexte).repondre(), "moteur": "maison"}
                sortie["texte"] = ("Je ne suis pas certain d'avoir bien compris ; voici ce "
                                   "que je peux vous dire.\n\n") + sortie["texte"]
            else:
                # la raison (Gemini absent, en panne, rejeté…) reste dans les journaux :
                # l'utilisateur ne voit que Watchy
                journal.info("Watchy sans réponse ouverte : %s", raison)
                aide = Redacteur(faits, {"intention": "aide"})._aide()[0]
                sortie = {"texte": "Je ne peux pas répondre à cette question à partir de vos "
                                   f"avis.\n\n{aide}",
                          "citations": [], "actions": [], "moteur": "repli"}
        sortie["comprehension"] = comprise
        sortie["duree_ms"] = round(1000 * (time.time() - debut))
        self._journaliser(question, sortie)
        return sortie

    def _journaliser(self, question: str, sortie: dict) -> None:
        """Questions posées : de quoi enrichir l'entraînement (boucle de Watchy)."""
        if not self.journal_questions:
            return
        self.journal_questions.parent.mkdir(parents=True, exist_ok=True)
        with open(self.journal_questions, "a", encoding="utf-8") as f:
            f.write(json.dumps({"date": datetime.now().isoformat(timespec="seconds"),
                                "question": question, "moteur": sortie["moteur"],
                                "comprehension": sortie["comprehension"]},
                               ensure_ascii=False) + "\n")


# ------------------------------------------------------------- entraînement
def _encoder(tokenizer, questions: list[str], contexte: int):
    import torch

    seqs = [tokenizer.encoder(q, bos=True)[:contexte] for q in questions]
    n = max(len(s) for s in seqs)
    ids = torch.zeros((len(seqs), n), dtype=torch.long)
    masque = torch.zeros((len(seqs), n), dtype=torch.bool)
    for i, s in enumerate(seqs):
        ids[i, : len(s)] = torch.tensor(s)
        masque[i, : len(s)] = True
    return ids, masque


def _cibles(exemples: list[dict]):
    import torch

    return {nom: torch.tensor([classes.index(e[nom]) for e in exemples])
            for nom, classes in TETES.items()}


def _entrainer_un(base: Path, tokenizer, graine: int, epoques: int, lr: float,
                  blocs_entraines: int, n_par_gabarit: int, appareil: str):
    """Un membre de l'ensemble : encodeur du modèle d'avis + têtes, données tirées avec
    sa propre graine (formulations différentes d'un membre à l'autre)."""
    import torch
    from torch.nn import functional as F

    from watchmybusiness.nlp.intention import ModeleWatchy

    from .watchy_donnees import generer

    torch.manual_seed(graine)
    modele = ModeleWatchy.depuis_modele_avis(base / "modele.pt")
    # Langue et métier déjà appris : on gèle les embeddings et les premiers blocs.
    b = modele.base
    for p in [*b.jetons.parameters(), *b.positions.parameters()]:
        p.requires_grad = False
    for bloc in b.blocs[: len(b.blocs) - blocs_entraines]:
        for p in bloc.parameters():
            p.requires_grad = False
    modele.to(appareil)

    rng = random.Random(graine)
    train = generer(n_par_gabarit, graine)["train"]
    rng.shuffle(train)
    n_val = len(train) // 10
    val, train = train[:n_val], train[n_val:]
    poids = {"intention": 1.0, "theme": 0.7, "polarite": 0.4, "periode": 0.4}
    params = [p for p in modele.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=lr, total_steps=epoques * ((len(train) + 63) // 64), pct_start=0.1)
    meilleur, etat_meilleur, historique = -1.0, None, []
    for ep in range(epoques):
        modele.train()
        rng.shuffle(train)
        perte_tot = 0.0
        for i in range(0, len(train), 64):
            lot = train[i:i + 64]
            ids, masque = _encoder(tokenizer, [e["question"] for e in lot], b.cfg.contexte)
            cibles = _cibles(lot)
            sorties = modele(ids.to(appareil), masque.to(appareil))
            perte = sum(poids[k] * F.cross_entropy(sorties[k], cibles[k].to(appareil))
                        for k in TETES)
            opt.zero_grad()
            perte.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            sched.step()
            perte_tot += perte.item() * len(lot)
        score = _exactitudes(modele, tokenizer, val, appareil)
        historique.append({"epoque": ep + 1, "perte": round(perte_tot / len(train), 4), **score})
        journal.info("graine %d, époque %d : perte %.3f, val intention %.3f", graine, ep + 1,
                     perte_tot / len(train), score["intention"])
        if score["intention"] > meilleur:
            meilleur = score["intention"]
            etat_meilleur = {k: v.detach().cpu().clone() for k, v in modele.state_dict().items()}
    modele.load_state_dict(etat_meilleur)
    return modele.to("cpu").eval(), historique, len(train), len(val)


def entrainer(base: Path, sortie: Path, epoques: int = 12, lr: float = 3e-4,
              blocs_entraines: int = 4, n_par_gabarit: int = 30,
              graines: tuple[int, ...] = (0, 1, 2), seuil: float = 0.9,
              appareil: str | None = None) -> dict:
    """Spécialise l'encodeur du modèle d'avis à la compréhension des questions : un
    ensemble de modèles (un par graine) dont les probabilités sont moyennées. L'ensemble
    est plus juste, et surtout sa confiance est mieux calibrée, ce qui décide quand passer
    la main à Gemini."""
    import shutil

    import torch

    from watchmybusiness.nlp.tokenizer import TokenizerBPE

    from .watchy_donnees import generer

    appareil = appareil or ("mps" if torch.backends.mps.is_available() else "cpu")
    tokenizer = TokenizerBPE.charger(base / "tokenizer.json")
    sortie.mkdir(parents=True, exist_ok=True)
    for ancien in sortie.glob("watchy*.pt"):
        ancien.unlink()
    shutil.copy(base / "tokenizer.json", sortie / "tokenizer.json")
    version = sortie.name
    debut = time.time()
    membres = []
    for g in graines:
        modele, historique, nb_train, nb_val = _entrainer_un(
            base, tokenizer, g, epoques, lr, blocs_entraines, n_par_gabarit, appareil)
        modele.sauver(sortie / f"watchy-{g}.pt", {"version": version, "seuil": seuil,
                                                  "graine": g})
        membres.append({"graine": g, "historique": historique})
    test = generer(n_par_gabarit, 0)["test"]
    rapport = {
        "version": version, "base": str(base), "appareil": appareil,
        "duree_s": round(time.time() - debut, 1), "nb_modeles": len(graines),
        "nb_train": nb_train, "nb_val": nb_val, "nb_test": len(test),
        "blocs_entraines": blocs_entraines, "epoques": epoques, "lr": lr, "seuil": seuil,
        "membres": membres,
    }
    rapport["evaluation"] = evaluer(sortie, test)
    (sortie / "rapport.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    return rapport


def _exactitudes(modele, tokenizer, exemples: list[dict], appareil: str) -> dict:
    import torch

    modele.eval()
    bons = Counter()
    with torch.no_grad():
        for i in range(0, len(exemples), 128):
            lot = exemples[i:i + 128]
            ids, masque = _encoder(tokenizer, [e["question"] for e in lot],
                                   modele.base.cfg.contexte)
            sorties = modele(ids.to(appareil), masque.to(appareil))
            cibles = _cibles(lot)
            for k in TETES:
                bons[k] += int((sorties[k].argmax(-1).cpu() == cibles[k]).sum())
    return {k: round(bons[k] / len(exemples), 4) for k in TETES}


def evaluer(paquet: Path, test: list[dict] | None = None) -> dict:
    """Exactitude par tête et qualité de l'aiguillage maison / Gemini, sur les gabarits
    jamais vus et sur les questions écrites à la main."""
    from .watchy_donnees import QUESTIONS_PERIODE, QUESTIONS_POLITESSE, QUESTIONS_REELLES, generer

    comp = Comprehension(paquet)
    test = test if test is not None else generer()["test"]
    resultats = {}
    jeux = (("gabarits_inedits", test), ("questions_reelles", QUESTIONS_REELLES),
            ("politesse", QUESTIONS_POLITESSE), ("longue_periode", QUESTIONS_PERIODE))
    for nom, jeu in jeux:
        preds = comp.comprendre_lot([e["question"] for e in jeu])
        exact = {k: round(sum(p[k] == e[k] for p, e in zip(preds, jeu, strict=True))
                          / len(jeu), 3) for k in TETES}
        dans_cadre = [(p, e) for p, e in zip(preds, jeu, strict=True) if e["intention"] != "autre"]
        hors = [(p, e) for p, e in zip(preds, jeu, strict=True) if e["intention"] == "autre"]
        sur = [(p, e) for p, e in dans_cadre if p["sur"]]
        eff = [intention_effective(p) == intention_effective(e)
               for p, e in zip(preds, jeu, strict=True)]
        resultats[nom] = {
            "nb": len(jeu),
            "exactitude": exact,
            # part des questions du cadre traitées par notre modèle seul
            "traitees_maison": round(len(sur) / max(len(dans_cadre), 1), 3),
            # quand il répond seul, a-t-il compris la bonne intention ?
            "justesse_quand_sur": round(sum(p["intention"] == e["intention"] for p, e in sur)
                                        / max(len(sur), 1), 3),
            # intention qui pilote vraiment la réponse (thème repéré → réponse sur le thème)
            "intention_effective": round(sum(eff) / len(jeu), 3),
            "reponse_juste_quand_sur": round(
                sum(intention_effective(p) == intention_effective(e) for p, e in sur)
                / max(len(sur), 1), 3),
            # questions hors cadre bien envoyées à Gemini
            "hors_cadre_vers_gemini": round(sum(not p["sur"] for p, _ in hors)
                                            / max(len(hors), 1), 3),
            "erreurs": [{"question": e["question"], "attendu": e["intention"],
                         "compris": p["intention"], "confiance": p["confiance"]}
                        for p, e in zip(preds, jeu, strict=True)
                        if p["intention"] != e["intention"]][:15],
        }
    return resultats
