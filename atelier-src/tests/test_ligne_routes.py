"""Régler la ligne : à la personne seule, et le jeton n'en ressort jamais."""

from __future__ import annotations

from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from faux_relais_ligne import JETON, FauxRelais
from mcp_gateway.atelier.ligne_sms import chemin_du_jeton


@pytest.fixture()
def relais() -> Iterator[FauxRelais]:
    r = FauxRelais()
    yield r
    r.fermer()


@pytest.fixture()
def personne(atelier: TestClient, cle_du_proprietaire: str) -> TestClient:
    r = atelier.post("/v1/auth/cookie", headers={"Authorization": f"Bearer {cle_du_proprietaire}"})
    assert r.status_code == 200, r.text
    atelier.headers.update({"X-Atelier-Interface": "1", "Sec-Fetch-Site": "same-origin"})
    return atelier


def test_au_depart_tout_est_coupe(personne: TestClient) -> None:
    r = personne.get("/v1/ligne").json()
    assert (r["sms"], r["adresse"], r["jeton_present"], r["connexion"]) == (False, "", False, "coupee")


def test_un_agent_avec_la_cle_ne_regle_rien(atelier: TestClient, cle_du_proprietaire: str) -> None:
    cle = {"Authorization": f"Bearer {cle_du_proprietaire}"}
    assert atelier.get("/v1/ligne", headers=cle).status_code == 200
    assert atelier.put("/v1/ligne", headers=cle, json={"sms": True}).status_code == 403
    assert atelier.delete("/v1/ligne/jeton", headers=cle).status_code == 403
    assert atelier.get("/v1/ligne").status_code == 401


def test_ouvrir_puis_fermer(personne: TestClient, relais: FauxRelais) -> None:
    r = personne.put("/v1/ligne", json={"adresse": relais.adresse + "/", "jeton": f" {JETON} ", "sms": True})
    assert r.status_code == 200, r.text
    assert r.json()["adresse"] == relais.adresse and r.json()["jeton_present"] is True
    assert JETON not in r.text and JETON not in personne.get("/v1/ligne").text
    chemin = chemin_du_jeton(personne.app.state.settings)
    assert chemin.read_text(encoding="utf-8") == JETON
    assert chemin.name not in personne.get("/v1/secrets").text
    r = personne.delete("/v1/ligne/jeton").json()
    assert (r["sms"], r["jeton_present"], r["connexion"]) == (False, False, "coupee")
    assert not chemin.exists()


def test_on_n_ouvre_pas_sans_adresse_ni_jeton(personne: TestClient) -> None:
    r = personne.put("/v1/ligne", json={"sms": True})
    assert r.status_code == 422 and "jeton" in r.json()["detail"]
    assert personne.get("/v1/ligne").json()["sms"] is False


@pytest.mark.parametrize(
    "adresse",
    ["http://exemple.fr", "ftp://exemple.fr", "https://moi:mdp@exemple.fr", "https://", "exemple.fr", "https://exemple.fr/?a=1"],
)
def test_une_adresse_douteuse_est_refusee(personne: TestClient, adresse: str) -> None:
    assert personne.put("/v1/ligne", json={"adresse": adresse}).status_code == 422


def test_changer_d_adresse_redemande_le_jeton(personne: TestClient) -> None:
    """Sinon le jeton d'un relais partirait vers un autre."""
    assert personne.put("/v1/ligne", json={"adresse": "https://un.exemple.fr", "jeton": JETON}).status_code == 200
    r = personne.put("/v1/ligne", json={"adresse": "https://deux.exemple.fr"})
    assert r.status_code == 422 and "jeton" in r.json()["detail"]
    assert personne.get("/v1/ligne").json()["adresse"] == "https://un.exemple.fr"


@pytest.mark.parametrize("jeton", ["", "avec espace", "ligne\nretour", "x" * 9000, "é" * 20])
def test_un_jeton_mal_forme_est_refuse_sans_etre_repete(personne: TestClient, jeton: str) -> None:
    r = personne.put("/v1/ligne", json={"adresse": "https://un.exemple.fr", "jeton": jeton})
    assert r.status_code == 422 and (not jeton or jeton not in r.text)


def test_le_reglage_est_au_journal_sans_le_jeton(personne: TestClient) -> None:
    personne.put("/v1/ligne", json={"adresse": "https://un.exemple.fr", "jeton": JETON})
    lignes: list[Any] = list(personne.app.state.settings.work_dir.rglob("*.jsonl"))
    texte = "".join(p.read_text(encoding="utf-8", errors="replace") for p in lignes)
    assert "ligne_regler" in texte and JETON not in texte
