import json

import pytest
from nlp import jeux_bigquery


def _ecrire(chemin, lignes):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text("\n".join(json.dumps(l) for l in lignes), encoding="utf-8")


def _avis(rid, **champs):
    return {"review_id": rid, "etablissement_id": "e", "texte": "t", "date_avis": "2026-06-01",
            "etiquette": {"sentiment": "POSITIF", "humeur": "joie",
                          "themes": {"prix": "positif"}}, **champs}


@pytest.fixture
def dossier(tmp_path):
    reel = tmp_path / "l'asdefalafel"
    _ecrire(reel / "train_gemini.jsonl", [_avis("a"), _avis("sans", etiquette=None)])
    _ecrire(reel / "val_gemini.jsonl", [_avis("b")])
    demo = tmp_path / "demo" / "etablissements" / "pizza"
    _ecrire(demo / "fiche.json", [{"etablissement_id": "pizza", "nom": "P", "synthetique": True}])
    _ecrire(demo / "avis.jsonl", [_avis("demo-1", etablissement_id="pizza")])
    return tmp_path


def test_reels_et_synthetiques_separes(dossier):
    t = jeux_bigquery.preparer(dossier)
    assert {a["review_id"]: a["jeu"] for a in t["jeux_entrainement"]} == {"a": "train", "b": "val"}
    assert [a["review_id"] for a in t["demo_avis"]] == ["demo-1"]
    assert t["demo_avis"][0]["themes"] == [{"theme": "prix", "polarite": "positif"}]


def test_fuite_train_val_refusee(dossier):
    _ecrire(dossier / "l'asdefalafel" / "val_gemini.jsonl", [_avis("a")])
    with pytest.raises(ValueError, match="deux fois"):
        jeux_bigquery.preparer(dossier)


def test_fiche_non_synthetique_refusee(dossier):
    _ecrire(dossier / "demo" / "etablissements" / "pizza" / "fiche.json",
            [{"etablissement_id": "pizza", "nom": "P"}])
    with pytest.raises(ValueError, match="synthétique"):
        jeux_bigquery.preparer(dossier)
