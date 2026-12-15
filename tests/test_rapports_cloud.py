from datetime import date
from types import SimpleNamespace

from nlp import publier_cloud


def _avis(jour, sentiment):
    return {"review_id": str(jour), "etablissement_id": "e", "date_avis": jour, "note": 4,
            "texte": "ok", "sentiment": sentiment, "humeur": "joie", "confiance": 0.9,
            "themes": [{"theme": "prix", "polarite": "negatif"}]}


def test_seules_les_semaines_touchees_sont_ecrites(monkeypatch):
    avis = [_avis(date(2026, 11, 3), "POSITIF"), _avis(date(2026, 11, 10), "NEGATIF")]
    monkeypatch.setattr(publier_cloud.entrepot, "requete", lambda *a, **k: avis)
    ecrits = []
    monkeypatch.setattr(publier_cloud, "_ecrire_rapports", lambda cfg, r: ecrits.extend(r))
    n = publier_cloud.publier_semaines(
        SimpleNamespace(table=lambda t: t), "e", "v", 0.92, {date(2026, 11, 12)})
    assert n == 1
    r = ecrits[0]
    assert (r["semaine_id"], r["version_prompt"], r["pct_negatif"]) == ("2026-W46", "v", 100.0)
    assert r["nb_a_verifier"] == 1 and "100" in r["synthese"]  # comparée à la semaine d'avant
