"""Watchy : données de questions, compréhension, réponses depuis les faits, secours Gemini
et vérificateur. Sans réseau : Gemini est simulé."""

from types import SimpleNamespace

import torch
from nlp import watchy, watchy_donnees
from nlp.watchy import Redacteur, Watchy, faits_pour_gemini, intention_effective, verifier

from watchmybusiness.nlp.intention import TETES, Comprehension, ModeleWatchy
from watchmybusiness.nlp.modele import ConfigModele
from watchmybusiness.nlp.tokenizer import TokenizerBPE


def _avis(rid, sentiment, themes, confiance=0.9, humeur="satisfaction", a_verifier=False):
    return {"review_id": rid, "date_avis": "2026-11-03", "note": 4, "sentiment": sentiment,
            "confiance": confiance, "a_verifier": a_verifier, "humeur": humeur,
            "texte": f"Texte de l'avis {rid}, assez long pour un extrait.",
            "themes": [{"theme": t, "libelle": t, "polarite": p} for t, p in themes]}


def _rapport(semaine, nb, pct_pos, note):
    return {"semaine_id": semaine, "periode_debut": "2026-11-02", "periode_fin": "2026-11-08",
            "nb_avis": nb, "note_moyenne": note, "pct_positif": pct_pos, "pct_negatif": 20.0,
            "pct_neutre": 10.0, "pct_mixte": 5.0, "tendance": "positive", "nb_a_verifier": 1,
            "top_negatifs": [{"theme": "attente", "libelle": "Attente", "occurrences": 2,
                              "part": 66.7, "exemples": [{"extrait": "45 minutes de queue"}]}],
            "top_positifs": [{"theme": "qualite_cuisine", "libelle": "Qualité de la cuisine",
                              "occurrences": 3, "part": 100.0, "exemples": []}],
            "humeurs": [{"humeur": "satisfaction", "nb": 6}, {"humeur": "colere", "nb": 2}]}


def faits(avec_precedente=True):
    avis = [_avis("a1", "NEGATIF", [("attente", "negatif")], humeur="colere"),
            _avis("a2", "POSITIF", [("qualite_cuisine", "positif")]),
            _avis("a3", "MIXTE", [("attente", "negatif"), ("prix", "positif")], 0.4,
                  a_verifier=True)]
    return {"etablissement": "Chez Test",
            "semaines": {"courante": _rapport("2026-W45", 10, 65.0, 4.2),
                         "precedente": _rapport("2026-W44", 8, 50.0, 3.9)
                         if avec_precedente else None},
            "avis": {"courante": avis, "precedente": []}}


def comprise(intention, theme="aucun", polarite="tous", periode="courante", confiance=0.95):
    return {"intention": intention, "theme": theme, "polarite": polarite, "periode": periode,
            "confiance": confiance, "sur": confiance >= 0.6 and intention != "autre"}


# ------------------------------------------------------------------ données
def test_questions_generees_etiquettes_valides_et_gabarits_de_test_jamais_vus():
    jeux = watchy_donnees.generer(n_par_gabarit=4)
    for jeu in jeux.values():
        for e in jeu:
            for tete, classes in TETES.items():
                assert e[tete] in classes
            assert "{" not in e["question"]
    assert {e["intention"] for e in jeux["train"]} == set(TETES["intention"])
    # 1 gabarit sur 5 réservé au test : les gabarits sont donc disjoints
    for intention, gabarits in watchy_donnees.G.items():
        test = [g for k, g in enumerate(gabarits) if k % 5 == 4]
        assert test and len(test) < len(gabarits), intention


def test_questions_reelles_bien_etiquetees():
    for e in watchy_donnees.QUESTIONS_REELLES:
        for tete, classes in TETES.items():
            assert e[tete] in classes, e


# --------------------------------------------------------------- modèle
def test_modele_watchy_ensemble_sauve_et_recharge(tmp_path):
    tok = TokenizerBPE.entrainer(["résume ma semaine", "problème attente prix"] * 20,
                                 taille_vocab=60)
    tok.sauver(tmp_path / "tokenizer.json")
    cfg = ConfigModele(taille_vocab=len(tok), contexte=32, couches=1, dimension=16, tetes=2)
    for g in (0, 1):
        torch.manual_seed(g)
        ModeleWatchy(cfg).sauver(tmp_path / f"watchy-{g}.pt", {"version": "t", "seuil": 0.6})
    comp = Comprehension(tmp_path)
    assert len(comp.modeles) == 2
    r = comp.comprendre("résume ma semaine")
    assert r["intention"] in TETES["intention"] and 0 <= r["confiance"] <= 1
    assert r["sur"] == (r["confiance"] >= 0.6 and r["intention"] != "autre")


# ------------------------------------------------------------- réponses
def test_reponse_probleme_cite_un_avis_et_propose_une_action():
    r = Redacteur(faits(), comprise("probleme")).repondre()
    assert "Attente" in r["texte"] and "[[a1]]" in r["texte"]
    assert r["citations"][0] == "a1" and r["actions"]


def test_theme_repere_oriente_la_reponse_sur_ce_theme():
    c = comprise("probleme", theme="attente")
    assert intention_effective(c) == "theme"
    r = Redacteur(faits(), c).repondre()
    assert "2 avis négatifs" in r["texte"]  # a1 et a3


def test_comparaison_et_periode_precedente_absente():
    r = Redacteur(faits(), comprise("comparaison")).repondre()
    assert "65 %" in r["texte"] and "50 %" in r["texte"] and "+15 points" in r["texte"]
    r = Redacteur(faits(avec_precedente=False), comprise("resume", periode="precedente")).repondre()
    assert r["texte"].startswith("Je n'ai pas de semaine précédente")


def test_avis_a_verifier_et_exemples_negatifs():
    assert "[[a3]]" in Redacteur(faits(), comprise("a_verifier")).repondre()["texte"]
    r = Redacteur(faits(), comprise("exemples", polarite="negatif")).repondre()
    assert r["citations"] == ["a1"]


# ------------------------------------------------------------ vérificateur
def test_verificateur_rejette_un_chiffre_invente_et_retire_les_citations_inconnues():
    fj = faits_pour_gemini(faits())
    ok, texte, cit = verifier("65 % d'avis positifs, note 4,2 [[a1]] [[zz]]. 3 conseils.", fj)
    assert ok and cit == ["a1"] and "[[zz]]" not in texte
    ok, _, _ = verifier("Vous perdez 37 clients par mois.", fj)
    assert not ok


# ------------------------------------------------------------- aiguillage
class FausseComprehension:
    def __init__(self, c):
        self.c = c
        self.version, self.seuil = "test", 0.6

    def comprendre(self, question):
        return self.c


class FauxGemini:
    def __init__(self, texte=None, erreur=None):
        self.appels = 0
        self.texte, self.erreur = texte, erreur
        self.models = SimpleNamespace(generate_content=self._generer)

    def _generer(self, **_):
        self.appels += 1
        if self.erreur:
            raise self.erreur
        return SimpleNamespace(text=self.texte)


def test_modele_sur_de_lui_repond_seul_sans_appeler_gemini(tmp_path):
    g = FauxGemini("ne doit pas servir")
    w = Watchy(FausseComprehension(comprise("probleme")), g,
               journal_questions=tmp_path / "q.jsonl")
    r = w.repondre("quel est mon problème ?", faits())
    assert r["moteur"] == "maison" and g.appels == 0
    assert (tmp_path / "q.jsonl").read_text().count("\n") == 1


def test_question_hors_cadre_part_chez_gemini_avec_les_faits():
    g = FauxGemini("Je ne connais pas vos concurrents, mais 65 % de vos avis sont positifs "
                   "[[a2]].")
    r = Watchy(FausseComprehension(comprise("autre", confiance=0.99)), g).repondre(
        "compare-moi à mes concurrents", faits())
    assert r["moteur"] == "gemini" and g.appels == 1 and r["citations"] == ["a2"]


def test_gemini_qui_invente_un_chiffre_est_rejete():
    g = FauxGemini("Vous avez perdu 37 clients cette semaine.")
    r = Watchy(FausseComprehension(comprise("autre", confiance=0.99)), g).repondre("?", faits())
    assert r["moteur"] == "repli" and "37" not in r["texte"]


def test_gemini_en_panne_ou_absent_on_se_replie():
    peu_sur = comprise("theme", theme="attente", confiance=0.45)
    r = Watchy(FausseComprehension(peu_sur), FauxGemini(erreur=TimeoutError())).repondre(
        "la queue ?", faits())
    assert r["moteur"] == "maison" and r["texte"].startswith("Je ne suis pas certain")
    r = Watchy(FausseComprehension(comprise("autre")), None).repondre("une blague", faits())
    assert r["moteur"] == "repli" and "Gemini non activé" in r["texte"]


def test_construire_faits_semaine_et_precedente():
    tableau = {"etablissements": [{"etablissement_id": "x", "nom": "X"}],
               "rapports": [{**_rapport("2026-W44", 8, 50.0, 3.9), "etablissement_id": "x",
                             "periode_debut": "2026-10-26", "periode_fin": "2026-11-01"},
                            {**_rapport("2026-W45", 10, 65.0, 4.2), "etablissement_id": "x"}],
               "avis": [{**_avis("a1", "POSITIF", []), "etablissement_id": "x"}]}
    f = watchy.construire_faits(tableau, "x", None)
    assert f["semaines"]["courante"]["semaine_id"] == "2026-W45"
    assert f["semaines"]["precedente"]["semaine_id"] == "2026-W44"
    assert [a["review_id"] for a in f["avis"]["courante"]] == ["a1"]
    assert watchy.construire_faits(tableau, "x", "2026-W44")["semaines"]["precedente"] is None


# ------------------------------------------------------------- politesse
def test_salutation_adapte_la_reponse_a_la_question():
    def dire(question, f=None):
        w = Watchy(FausseComprehension(comprise("salutation")), None)
        return w.repondre(question, f or faits())["texte"]

    assert dire("hello").startswith("Bonjour !") and "Chez Test" in dire("hello")
    assert "Très bien" in dire("salut, ça va ?")
    assert dire("merci beaucoup").startswith("Avec plaisir")
    assert dire("bonne soirée").startswith("Bonne journée")
    assert dire("ok").startswith("Parfait")
    # semaine sans avis : on salue quand même au lieu de parler des avis
    vide = faits()
    vide["semaines"]["courante"]["nb_avis"] = 0
    assert dire("coucou", vide).startswith("Bonjour !")


def test_politesse_suivie_d_une_question_garde_l_intention_de_la_question():
    jeux = watchy_donnees.generer(n_par_gabarit=8)
    avec_salut = [e for e in jeux["train"] if e["intention"] not in ("salutation", "autre")
                  and e["question"].lower().split(",")[0].split(" ")[0]
                  in {s.split(" ")[0] for s in watchy_donnees.SALUTS}]
    assert avec_salut, "l'augmentation doit produire « bonjour, <question> »"
    for e in watchy_donnees.QUESTIONS_POLITESSE:
        for tete, classes in TETES.items():
            assert e[tete] in classes


def test_quota_gemini_par_heure():
    g = FauxGemini("Bonne question, voyez l'avis [[a2]].")
    w = Watchy(FausseComprehension(comprise("autre", confiance=0.99)), g, quota_gemini=2)
    moteurs = [w.repondre("?", faits())["moteur"] for _ in range(3)]
    assert moteurs == ["gemini", "gemini", "repli"] and g.appels == 2
