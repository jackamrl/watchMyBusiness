import pytest

from watchmybusiness import onboarding

URL = "https://www.google.com/maps/place/X/data=!4m6!3m5!1s0x47e66e025d19942f:0x710304a633dfc4c2"


class _Cfg:
    @staticmethod
    def table(nom):
        return nom


@pytest.fixture
def appels(monkeypatch):
    faits = {"lances": [], "fiches": [], "actifs": 2}
    monkeypatch.setattr(onboarding.entrepot, "requete", lambda cfg, sql, p=None:
                        [{"nb": faits["actifs"]}] if "COUNT(*)" in sql else [])
    monkeypatch.setattr(onboarding.entrepot, "fusionner",
                        lambda cfg, t, lignes, cles: faits["fiches"].extend(lignes))
    monkeypatch.setattr(onboarding.jobs_run, "lancer",
                        lambda cfg, job, env: faits["lances"].append((job, env)))
    return faits


def test_creation_lance_une_seule_collecte_ciblee(appels):
    r = onboarding.creer(_Cfg, "Chez Léa", URL)
    assert r["etablissement_id"] == "chez-lea"
    assert appels["lances"] == [("wmb-collecte", {"ETABLISSEMENT_ID": "chez-lea"})]


def test_plafond_atteint_rien_n_est_lance(appels):
    appels["actifs"] = onboarding.MAX_ETABLISSEMENTS
    with pytest.raises(ValueError, match="limite"):
        onboarding.creer(_Cfg, "Chez Léa", URL)
    assert not appels["lances"] and not appels["fiches"]


def test_hote_autorise_accepte_google_refuse_le_reste():
    assert onboarding._hote_autorise("https://maps.app.goo.gl/abc")
    assert onboarding._hote_autorise("https://www.google.com/maps/place/X")
    assert not onboarding._hote_autorise("http://maps.app.goo.gl/abc")  # pas https
    assert not onboarding._hote_autorise("https://169.254.169.254/")
    assert not onboarding._hote_autorise("http://localhost:8080/")
    assert not onboarding._hote_autorise("https://google.com.evil.com/")
    assert not onboarding._hote_autorise("https://notgoogle.com/")


def test_resoudre_refuse_un_hote_hors_google_sans_requete():
    # Une URL non Google est refusée avant toute requête réseau (anti SSRF).
    with pytest.raises(ValueError, match="URL Maps invalide"):
        onboarding.resoudre_url_maps("https://169.254.169.254/latest/meta-data/")
    with pytest.raises(ValueError, match="URL Maps invalide"):
        onboarding.resoudre_url_maps("http://localhost:8080/")


def test_resoudre_accepte_une_url_longue_valide_sans_requete():
    assert onboarding.resoudre_url_maps(URL) == URL
