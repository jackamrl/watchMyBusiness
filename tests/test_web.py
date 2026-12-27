from datetime import date

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from watchmybusiness import web  # noqa: E402


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "projet-test")
    (tmp_path / "index.html").write_text("<title>WatchMyBusiness</title>", encoding="utf-8")
    monkeypatch.setattr(web, "STATIQUE", tmp_path)
    web._cache.clear()
    web._essais_connexion.clear()
    return TestClient(web.creer_application())


def test_page_servie(client):
    reponse = client.get("/")
    assert reponse.status_code == 200
    assert "WatchMyBusiness" in reponse.text


def test_ancienne_adresse_redirigee(client):
    for chemin in ("/watchy", "/watchy/", "/watchy/index.html"):
        reponse = client.get(chemin, follow_redirects=False)
        assert (reponse.status_code, reponse.headers["location"]) == (307, "/")


def test_api_sans_front(monkeypatch, tmp_path):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "projet-test")
    monkeypatch.setattr(web, "STATIQUE", tmp_path / "absent")
    assert TestClient(web.creer_application()).get("/api/sante").status_code == 200


def test_sentiment_inconnu_refuse(client):
    reponse = client.get(
        "/api/avis",
        params={
            "etablissement": "x",
            "debut": "2026-10-12",
            "fin": "2026-10-18",
            "sentiment": "POSITIVE",
        },
    )
    assert reponse.status_code == 400


def test_periode_trop_longue_refusee(client):
    reponse = client.get(
        "/api/avis", params={"etablissement": "x", "debut": "2026-01-01", "fin": "2026-10-18"}
    )
    assert reponse.status_code == 400


def test_avis_mis_en_cache(client, monkeypatch):
    appels = []

    def faux(cfg, etab, debut, fin, sentiment, moteur):
        appels.append((etab, debut, fin, sentiment, moteur))
        return [{"review_id": "r1"}]

    monkeypatch.setattr(web, "liste_avis", faux)
    params = {"etablissement": "x", "debut": "2026-10-12", "fin": "2026-10-18"}
    assert client.get("/api/avis", params=params).json() == {"nb": 1, "avis": [{"review_id": "r1"}]}
    client.get("/api/avis", params=params)
    assert appels == [("x", date(2026, 10, 12), date(2026, 10, 18), None, "maison")]


def test_rapport_absent_404(client, monkeypatch):
    monkeypatch.setattr(web, "detail_rapport", lambda cfg, etab, semaine, moteur: None)
    assert client.get("/api/rapports/2026-W01", params={"etablissement": "x"}).status_code == 404


def _tableau(tmp_path):
    rapport = {"etablissement_id": "x", "semaine_id": "2026-W45", "periode_debut": "2026-11-02",
               "periode_fin": "2026-11-08", "nb_avis": 1, "note_moyenne": 4.0,
               "pct_positif": 100.0, "pct_negatif": 0.0, "pct_neutre": 0.0, "pct_mixte": 0.0,
               "tendance": "positive", "top_negatifs": [], "top_positifs": []}
    avis = {"etablissement_id": "x", "review_id": "r1", "date_avis": "2026-11-03", "note": 5,
            "texte": "Excellent", "sentiment": "POSITIF", "confiance": None, "themes": []}
    chemin = tmp_path / "tableau.json"
    import json

    chemin.write_text(json.dumps({"etablissements": [{"etablissement_id": "x", "nom": "X"}],
                                  "rapports": [rapport], "avis": [avis]}), encoding="utf-8")
    return chemin


def test_watchy_inactif_renvoie_503_et_le_front_prend_le_relais(monkeypatch, tmp_path):
    from watchmybusiness import assistant

    monkeypatch.setenv("SOURCE_DONNEES", "local")
    monkeypatch.setenv("DONNEES_LOCALES", str(_tableau(tmp_path)))
    monkeypatch.delenv("WATCHY_PAQUET", raising=False)
    monkeypatch.delenv("WATCHY_GEMINI", raising=False)
    assistant.reinitialiser()
    web._cache.clear()
    c = TestClient(web.creer_application())
    corps = {"etablissement_id": "x", "question": "hello"}
    assert c.post("/api/watchy", json=corps).status_code == 503
    assert c.post("/api/watchy", json={**corps, "question": " "}).status_code == 400
    assistant.reinitialiser()


def test_watchy_repond_avec_les_faits_de_la_source(monkeypatch, tmp_path):
    from watchmybusiness import assistant

    vus = {}

    class FauxWatchy:
        def repondre(self, question, faits):
            vus.update(faits)
            return {"texte": "Bonjour !", "citations": [], "actions": [], "moteur": "maison"}

    monkeypatch.setenv("SOURCE_DONNEES", "local")
    monkeypatch.setenv("DONNEES_LOCALES", str(_tableau(tmp_path)))
    monkeypatch.setattr(assistant, "assistant", lambda cfg=None: FauxWatchy())
    web._cache.clear()
    c = TestClient(web.creer_application())
    r = c.post("/api/watchy", json={"etablissement_id": "x", "question": "hello"})
    assert r.status_code == 200 and r.json()["moteur"] == "maison"
    assert vus["etablissement"] == "X" and vus["semaines"]["precedente"] is None
    assert [l["semaine_id"] for l in vus["historique"]] == ["2026-W45"]
    assert vus["avis"]["courante"][0]["confiance"] == 1.0  # confiance vide → sûre
    r = c.post("/api/watchy", json={"etablissement_id": "inconnu", "question": "hello"})
    assert r.status_code == 404


def test_entetes_securite(client):
    entetes = client.get("/").headers
    assert entetes["x-content-type-options"] == "nosniff"
    assert entetes["x-frame-options"] == "DENY"
    assert entetes["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "max-age=" in entetes["strict-transport-security"]
    assert "default-src 'self'" in entetes["content-security-policy"]


def test_cache_borne(monkeypatch):
    monkeypatch.setattr(web, "CACHE_MAX", 3)
    web._cache.clear()
    for i in range(10):
        web._memoriser(f"k{i}", lambda i=i: [i])
    assert len(web._cache) <= web.CACHE_MAX
    web._cache.clear()
