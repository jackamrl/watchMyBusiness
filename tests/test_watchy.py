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
    def __init__(self, texte=None, erreur=None, fin="STOP"):
        self.appels = 0
        self.texte, self.erreur, self.fin = texte, erreur, fin
        self.models = SimpleNamespace(generate_content=self._generer)

    def _generer(self, **_):
        self.appels += 1
        if self.erreur:
            raise self.erreur
        return SimpleNamespace(text=self.texte, candidates=[
            SimpleNamespace(finish_reason=SimpleNamespace(name=self.fin))])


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
    assert r["moteur"] == "repli" and "gemini" not in r["texte"].lower()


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
    assert dire("bonne soirée").startswith("Bonne soirée")
    assert dire("bye").startswith("Bonne journée")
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


def test_watchy_ne_parle_jamais_de_gemini():
    aide = Redacteur(faits(), comprise("aide")).repondre()["texte"]
    assert "gemini" not in aide.lower() and "Je suis Watchy" in aide
    ok, _, _ = verifier("Selon Gemini, 65 % de vos avis sont positifs.",
                        faits_pour_gemini(faits()))
    assert not ok
    g = FauxGemini("Je suis Gemini, un modèle de Google.")
    r = Watchy(FausseComprehension(comprise("autre", confiance=0.99)), g).repondre("?", faits())
    assert r["moteur"] == "repli" and "gemini" not in r["texte"].lower()


def test_reponse_gemini_coupee_est_rejetee():
    g = FauxGemini("Pour la semaine, les indicateurs montrent des points", fin="MAX_TOKENS")
    r = Watchy(FausseComprehension(comprise("autre", confiance=0.99)), g).repondre("?", faits())
    assert g.appels == 1 and r["moteur"] == "repli"
    coupe = "Bonne semaine [[a2]] et [[Ci9DQUlRQUNvZENo"
    ok, texte, _ = verifier(coupe, faits_pour_gemini(faits()))
    assert ok and texte == "Bonne semaine [[a2]] et"


def test_historique_de_toutes_les_semaines_jusqu_a_la_semaine_affichee():
    r44 = {**_rapport("2026-W44", 8, 50.0, 3.9), "periode_debut": "2026-10-26"}
    r45 = _rapport("2026-W45", 10, 65.0, 4.2)
    r46 = {**_rapport("2026-W46", 9, 70.0, 4.4), "periode_debut": "2026-11-09"}
    vide = {**_rapport("2026-W43", 0, 0.0, None), "periode_debut": "2026-10-19"}
    tableau = {"etablissements": [{"etablissement_id": "x", "nom": "X"}],
               "rapports": [{**r, "etablissement_id": "x"} for r in (r46, vide, r45, r44)],
               "avis": []}
    h = watchy.construire_faits(tableau, "x", "2026-W45")["historique"]
    assert [l["semaine_id"] for l in h] == ["2026-W44", "2026-W45"]  # ni W46, ni semaine vide
    assert h[0]["themes_negatifs"] == ["Attente (2)"] and h[0]["point_fort"].startswith("Qual")
    # BigQuery stocke les thèmes en JSON texte
    bq = {**r44, "top_negatifs": '[{"theme": "prix", "occurrences": 3}]', "top_positifs": None}
    assert watchy.historique([bq])[0]["themes_negatifs"] == ["prix (3)"]


def test_gemini_peut_citer_un_chiffre_de_l_historique():
    f = {**faits(), "historique": watchy.historique(
        [{**_rapport("2026-W30", 12, 41.7, 3.6), "periode_debut": "2026-07-20"}])}
    fj = faits_pour_gemini(f)
    assert fj["historique_semaines"][0]["semaine_id"] == "2026-W30"
    assert verifier("En semaine 2026-W30, 41,7 % d'avis positifs.", fj)[0]
    assert not verifier("En juillet, 47,3 % d'avis positifs.", fj)[0]


def test_longue_periode_part_chez_gemini_meme_si_le_modele_se_croit_sur():
    assert watchy.longue_periode("c'était quoi ma pire semaine ?")
    assert watchy.longue_periode("Est-ce que ça s'améliore depuis l'été ?")
    for q in ("comment a été la semaine ?", "depuis la semaine dernière ça va mieux ?",
              "quel est mon problème n°1 ?", "Résume ma semaine"):
        assert not watchy.longue_periode(q), q
    g = FauxGemini("La semaine 2026-W45 est la meilleure, avec 65 % d'avis positifs.")
    sur = comprise("probleme", confiance=0.99)
    r = Watchy(FausseComprehension(sur), g).repondre("c'était quoi ma pire semaine ?", faits())
    assert r["moteur"] == "gemini" and g.appels == 1
    assert r["comprehension"]["longue_periode"] is True


def test_longue_periode_sans_gemini_repond_avec_l_historique():
    f = {**faits(), "historique": watchy.historique([
        {**_rapport("2026-W30", 12, 41.7, 3.6), "periode_debut": "2026-07-20"},
        {**_rapport("2026-W44", 8, 50.0, 3.9), "periode_debut": "2026-10-26"},
        _rapport("2026-W45", 10, 65.0, 4.2)])}
    r = Watchy(FausseComprehension(comprise("probleme")), None).repondre(
        "c'était quoi ma pire semaine ?", f)
    assert r["moteur"] == "maison"
    assert "la plus difficile la semaine 2026-W30" in r["texte"]
    assert "la meilleure est la semaine 2026-W45" in r["texte"]


def test_citation_du_probleme_parle_vraiment_du_theme():
    f = faits()
    f["semaines"]["courante"]["top_negatifs"][0].update(theme="prix", libelle="Prix")
    hors_sujet = {**_avis("h1", "NEGATIF", [("prix", "negatif")], confiance=1.0),
                  "texte": "Shawarma not so much. The food made me a bit sick."}
    vrai = {**_avis("p1", "NEGATIF", [("prix", "negatif")], confiance=0.7),
            "texte": "16 balles le sandwich merguez, c'est du vol."}
    f["avis"]["courante"] = [hors_sujet, vrai]
    r = Redacteur(f, comprise("probleme")).repondre()
    assert r["citations"][0] == "p1" and "16 balles" in r["texte"]
    assert "Shawarma" not in r["texte"]
