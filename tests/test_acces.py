import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from watchmybusiness import acces, boucle_cloud, onboarding, web  # noqa: E402

ETAB = {"nom": "Chez Léa", "url_maps": "https://x"}
ECRITURES = [
    ("/api/etablissements", ETAB),
    ("/api/corrections", {"review_id": "r", "etablissement_id": "e", "sentiment": "POSITIF"}),
    ("/api/boucle/reentrainer", {}),
]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "projet-test")
    monkeypatch.setattr(acces, "code", lambda cfg: "bon-code")
    monkeypatch.setattr(onboarding, "creer", lambda *a, **k: {"etablissement_id": "chez-lea"})
    for nom in ("enregistrer_correction", "declencher_job", "corrections_dernieres"):
        monkeypatch.setattr(boucle_cloud, nom, lambda *a, **k: pytest.fail("écriture non protégée"))
    web._essais_connexion.clear()
    return TestClient(web.creer_application(), base_url="https://test")


@pytest.mark.parametrize(("chemin", "corps"), ECRITURES)
def test_ecriture_refusee_sans_session(client, chemin, corps):
    assert client.post(chemin, json=corps).status_code == 401
    client.cookies.set(acces.COOKIE, "9999999999.faux")
    assert client.post(chemin, json=corps).status_code == 401


def test_connexion_puis_creation_puis_deconnexion(client):
    assert client.post("/api/session", json={"code": "mauvais"}).status_code == 401
    assert client.get("/api/session").json() == {"connecte": False}
    reponse = client.post("/api/session", json={"code": " bon-code "})
    assert reponse.status_code == 200
    cookie = reponse.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    assert "bon-code" not in cookie
    assert client.get("/api/session").json() == {"connecte": True}
    assert client.post("/api/etablissements", json=ETAB).status_code == 200
    client.delete("/api/session")
    assert client.post("/api/etablissements", json=ETAB).status_code == 401


def test_session_expiree_ou_code_change(monkeypatch):
    jeton = acces.creer_session("a")
    assert acces.session_valide(jeton, "a")
    assert not acces.session_valide(jeton, "b")
    monkeypatch.setattr(acces.time, "time", lambda: int(jeton.split(".")[0]) + 1)
    assert not acces.session_valide(jeton, "a")


def test_sans_code_configure_tout_est_refuse(client, monkeypatch):
    monkeypatch.setattr(acces, "code", lambda cfg: None)
    assert client.post("/api/session", json={"code": ""}).status_code == 503
    assert client.post("/api/etablissements", json=ETAB).status_code == 401


def test_connexion_limitee_apres_trop_d_essais(client):
    for _ in range(web.LIMITE_CONNEXION):
        assert client.post("/api/session", json={"code": "mauvais"}).status_code == 401
    # Au-delà de la limite, même le bon code est bloqué le temps de la fenêtre.
    assert client.post("/api/session", json={"code": "bon-code"}).status_code == 429
