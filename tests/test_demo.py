"""Démo locale : générateur d'avis, rapports multi-établissements et boucle de rétroaction
(sans entraînement réel : rapide, sans réseau)."""

import json
from datetime import date

import pytest
from nlp import boucle, generateur, tableau_demo

from watchmybusiness.nlp import etiquettes


def test_generateur_etiquettes_coherentes_et_reproductibles():
    fiche, avis = generateur.generer("sushi", nb_semaines=8, fin=date(2026, 12, 2), graine=1)
    _, encore = generateur.generer("sushi", nb_semaines=8, fin=date(2026, 12, 2), graine=1)
    assert [a["texte"] for a in avis] == [a["texte"] for a in encore]
    assert fiche["synthetique"] and fiche["etablissement_id"] == "sakura-sushi"
    assert len(avis) > 100
    for a in avis:
        e = a["etiquette"]
        assert e["sentiment"] in etiquettes.SENTIMENTS and e["humeur"] in etiquettes.HUMEURS
        assert a["date_avis"] <= "2026-12-02" and a["source"] == "Démo"
        polarites = set(e["themes"].values())
        if e["sentiment"] == "MIXTE":
            assert {"positif", "negatif"} <= polarites
        if e["sentiment"] == "POSITIF":
            assert a["note"] >= 4 and "negatif" not in polarites
        if e["sentiment"] == "NEGATIF":
            assert a["note"] <= 2 and "positif" not in polarites


def test_generateur_type_inconnu_et_identifiant():
    with pytest.raises(ValueError):
        generateur.generer("kebab-volant")
    assert generateur.ident("Crêperie Ty Breizh !") == "creperie-ty-breizh"


def test_type_deduit_du_nom_et_avis_qui_citent_le_restaurant():
    assert generateur.detecter_type("O'Tacos") == "tacos"
    assert generateur.detecter_type("Chez Luigi Pizza") == "pizzeria"
    assert generateur.detecter_type("Le Bombay") == "indien"
    assert generateur.detecter_type("Chez Paul") == "restaurant"
    fiche, avis = generateur.generer("auto", "O'Tacos", nb_semaines=12, ville="Lyon",
                                     fin=date(2026, 12, 2), graine=7)
    assert fiche["type"] == "tacos" and fiche["ville"] == "Lyon"
    textes = " ".join(a["texte"] for a in avis).lower()
    assert "tacos" in textes and "galette" not in textes
    assert "o'tacos" in textes or "lyon" in textes
    assert {a["langue"] for a in avis} <= {"fr", "en"}


def _ligne(i, jour, sentiment="POSITIF", corrige=False):
    return {"review_id": f"r{i}", "date_avis": jour, "note": 4, "texte": "x",
            "sentiment": sentiment, "humeur": "joie", "confiance": 0.95, "a_verifier": False,
            "themes": [{"theme": "attente", "polarite": "negatif"}], "actionnable": True,
            "corrige": corrige}


def test_rapports_par_semaine_iso_avec_corrections():
    lignes = [_ligne(1, "2026-11-30"), _ligne(2, "2026-12-01", "NEGATIF", corrige=True),
              _ligne(3, "2026-11-25")]
    rapports = tableau_demo.calculer_rapports(lignes, "resto", "v1")
    assert [r["semaine_id"] for r in rapports] == ["2026-W48", "2026-W49"]
    r = rapports[-1]
    assert r["etablissement_id"] == "resto" and r["nb_avis"] == 2 and r["nb_corriges"] == 1
    assert r["pct_negatif"] == 50.0 and r["top_negatifs"][0]["theme"] == "attente"


def test_boucle_corrections_et_attente(tmp_path):
    b = boucle.Boucle(tmp_path / "etat", tmp_path / "base", [], [])
    assert b.paquet_actuel() == tmp_path / "base" and b.nb_en_attente() == 0
    b.ajouter_correction("r1", "texte", "resto", "NEGATIF", "colere")
    b.ajouter_correction("r1", "texte", "resto", "MIXTE", "deception")  # la dernière fait foi
    b.ajouter_correction("r2", "autre", "resto", None, "joie")
    assert b.corrections()["r1"]["sentiment"] == "MIXTE"
    assert b.nb_en_attente() == 2
    # Après un entraînement (historique), seules les nouvelles corrections attendent.
    (tmp_path / "etat" / "historique.json").write_text(json.dumps([{"nb_corrections": 2}]))
    assert b.nb_en_attente() == 0
    with pytest.raises(ValueError):
        b.ajouter_correction("r3", "t", "resto", "TRES_CONTENT", None)
    with pytest.raises(ValueError):
        b.ajouter_correction("r3", "t", "resto", None, None)


def test_boucle_jeu_d_entrainement_repete_les_corrections(tmp_path):
    replay = tmp_path / "replay.jsonl"
    replay.write_text("\n".join(json.dumps({"texte": f"avis {i}", "etiquette": {
        "sentiment": "POSITIF"}}) for i in range(5)) + "\n", encoding="utf-8")
    b = boucle.Boucle(tmp_path / "etat", tmp_path / "base", [replay], [])
    f = b._jeu_entrainement([{"texte": "corrigé", "sentiment": "NEGATIF", "humeur": None}], 1)
    lignes = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()]
    f.unlink()
    corriges = [l for l in lignes if l["texte"] == "corrigé"]
    assert len(corriges) == boucle.REPETITIONS and len(lignes) == 5 + boucle.REPETITIONS
    assert corriges[0]["etiquette"] == {"sentiment": "NEGATIF"}  # humeur absente → ignorée


def test_garde_fou_moyenne():
    assert boucle._moyenne({"f1_sentiment": 0.6, "f1_humeur": 0.4, "f1_themes": 0.9}) == 0.5
    assert boucle._moyenne(None) is None


def test_charger_env_sans_ecraser_le_terminal(tmp_path, monkeypatch):
    from nlp.serveur_demo import charger_env

    f = tmp_path / ".env"
    f.write_text("# commentaire\nWMB_TEST_A=valeur-a\nexport WMB_TEST_B='b'\nWMB_TEST_VIDE=\n",
                 encoding="utf-8")
    monkeypatch.delenv("WMB_TEST_A", raising=False)
    monkeypatch.setenv("WMB_TEST_B", "terminal")
    assert charger_env(f) == ["WMB_TEST_A"]
    import os

    assert os.environ["WMB_TEST_A"] == "valeur-a" and os.environ["WMB_TEST_B"] == "terminal"
    assert "WMB_TEST_VIDE" not in os.environ
    monkeypatch.delenv("WMB_TEST_A")
    assert charger_env(tmp_path / "absent") == []
