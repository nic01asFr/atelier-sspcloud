"""Un appel attendu est décroché une fois, et remis au service voix ; tout le reste laisse sonner."""

from __future__ import annotations

import json
import logging
import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from banc_acces import attendre
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from fastapi.testclient import TestClient
from faux_relais_ligne import JETON, FauxRelais

from mcp_gateway.atelier.appels import ATTENTE_S, DUREE_S, chemin_de_la_liaison
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.ligne_sms import TITRE, ecrire_les_reglages, lire_les_reglages

JETON_VOIX = "jeton-du-service-voix-pour-essais"
ADRESSE = "wss://voix.exemple.org/telephone"
BILLET = "billet_d_essai_0001"


class FausseVoix:
    """Les routes du service voix dont l'Atelier se sert ; `place` : l'appel qui la tient."""

    def __init__(self) -> None:
        self.place = ""
        self.reserves: list[dict[str, Any]] = []
        self.acces: list[str] = []
        self.rendus: list[str] = []
        self.lacher = threading.Event()  # retient la réservation tant qu'il n'est pas posé
        self.lacher.set()
        app = FastAPI()

        @app.get("/sante")
        def sante() -> dict[str, Any]:
            return {"contrat": "voix/1", "occupee": bool(self.place)}

        @app.websocket("/echange")
        async def echange(websocket: WebSocket) -> None:
            await websocket.accept()

        @app.post("/appel")
        def reserver(corps: dict[str, Any], request: Request) -> Response:
            assert request.headers["authorization"] == f"Bearer {JETON_VOIX}"
            self.reserves.append(corps)
            self.acces.append(request.headers["x-atelier-acces"])
            assert self.lacher.wait(10)
            if self.place not in ("", corps["appel"]):
                return JSONResponse({"detail": "occupe"}, status_code=409)
            self.place = corps["appel"]
            return JSONResponse({"billet": BILLET})

        @app.delete("/appel/{appel}")
        def rendre(appel: str, request: Request) -> Response:
            assert request.headers["authorization"] == f"Bearer {JETON_VOIX}"
            self.rendus.append(appel)
            if self.place == appel:
                self.place = ""
            return Response(status_code=204)

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self._serveur = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, timeout_graceful_shutdown=2)
        )
        self._fil = threading.Thread(target=self._serveur.run, daemon=True)
        self._fil.start()
        attendre(lambda: self._serveur.started, 20)

    def arreter(self) -> None:
        self.lacher.set()
        self._serveur.should_exit = True
        self._fil.join(10)


@pytest.fixture()
def relais() -> Iterator[FauxRelais]:
    r = FauxRelais()
    r.appels_ouverts = True
    yield r
    r.fermer()


@pytest.fixture()
def voix() -> Iterator[FausseVoix]:
    v = FausseVoix()
    yield v
    v.arreter()


@pytest.fixture()
def reglages(reglages: AtelierSettings, voix: FausseVoix) -> AtelierSettings:
    reglages.voix_url, reglages.voix_jeton, reglages.voix_telephone = voix.url, JETON_VOIX, ADRESSE
    return reglages


@pytest.fixture()
def personne(atelier: TestClient, cle_du_proprietaire: str) -> TestClient:
    r = atelier.post("/v1/auth/cookie", headers={"Authorization": f"Bearer {cle_du_proprietaire}"})
    assert r.status_code == 200, r.text
    atelier.headers.update({"X-Atelier-Interface": "1", "Sec-Fetch-Site": "same-origin"})
    return atelier


@pytest.fixture()
def pret(personne: TestClient, relais: FauxRelais) -> TestClient:
    """SMS et appels ouverts, téléphone lié et joignable."""
    corps = {"adresse": relais.adresse, "jeton": JETON, "sms": True}
    assert personne.put("/v1/ligne", json=corps).status_code == 200
    assert personne.post("/v1/ligne/liaison").status_code == 200
    r = personne.put("/v1/ligne", json={"appels": True})
    assert r.status_code == 200, r.text
    attendre(lambda: personne.get("/v1/ligne").json()["connexion"] == "connectee")
    return personne


def appels(client: TestClient) -> dict[str, Any]:
    return client.get("/v1/ligne").json()["appels"]


def attendre_un_appel(client: TestClient) -> float:
    r = client.post("/v1/ligne/attente")
    assert r.status_code == 200, r.text
    return r.json()["jusqu_a"]


def decrocher(client: TestClient, relais: FauxRelais, ident: str = "a1") -> None:
    """Un appel attendu, dont le relais a accepté le décroché."""
    attendre_un_appel(client)
    relais.appeler(ident)
    attendre(lambda: client.app.state.appels._en_cours and client.app.state.appels._en_cours.decroche)


def occuper(client: TestClient, voix: FausseVoix, qui: str) -> None:
    """La place change de mains hors de l'Atelier : ce qu'il sait de la voix, gardé 5 s, est oublié."""
    voix.place = qui
    client.app.state.voix._perimer_l_etat()


def acces_ouverts(client: TestClient) -> int:
    return len(client.app.state.acces_conversation._acces)


def refus(client: TestClient) -> str:
    r = client.post("/v1/ligne/attente")
    assert r.status_code == 409, r.text
    assert appels(client)["attente_jusqu_a"] is None
    return r.json()["detail"]


# -- régler ----------------------------------------------------------------------------------------


def test_au_depart_les_appels_sont_coupes(personne: TestClient) -> None:
    assert appels(personne) == {
        "ouverts": False, "possibles": True, "lie": False, "attente_jusqu_a": None, "en_cours": False, "dernier": None,
    }


def test_une_cle_d_agent_n_ecrit_rien(atelier: TestClient, cle_du_proprietaire: str) -> None:
    cle = {"Authorization": f"Bearer {cle_du_proprietaire}"}
    assert atelier.put("/v1/ligne", headers=cle, json={"appels": True}).status_code == 403
    assert atelier.post("/v1/ligne/liaison", headers=cle).status_code == 403
    assert atelier.post("/v1/ligne/attente", headers=cle).status_code == 403
    assert atelier.delete("/v1/ligne/attente", headers=cle).status_code == 403
    assert not chemin_de_la_liaison(atelier.app.state.settings).exists()


def test_on_n_ouvre_pas_les_appels_sans_ce_qu_il_faut(personne: TestClient, relais: FauxRelais, reglages) -> None:
    def refuse(corps: dict[str, Any]) -> str:
        r = personne.put("/v1/ligne", json=corps)
        assert r.status_code == 422 and appels(personne)["ouverts"] is False
        return r.json()["detail"]

    assert "SMS" in refuse({"appels": True})
    assert "relié" in refuse({"adresse": relais.adresse, "jeton": JETON, "sms": True, "appels": True})
    assert personne.get("/v1/ligne").json()["sms"] is False, "un refus n'écrit rien"
    personne.put("/v1/ligne", json={"adresse": relais.adresse, "jeton": JETON, "sms": True})
    reglages.voix_telephone = ""
    assert "adresse" in refuse({"appels": True})
    assert appels(personne)["possibles"] is False
    assert personne.post("/v1/ligne/liaison").status_code == 409


@pytest.mark.parametrize("geste", ["sms", "jeton"])
def test_couper_les_sms_coupe_les_appels(pret: TestClient, geste: str) -> None:
    attendre_un_appel(pret)
    if geste == "sms":
        assert pret.put("/v1/ligne", json={"sms": False}).status_code == 200
    else:
        assert pret.delete("/v1/ligne/jeton").status_code == 200
    assert (appels(pret)["ouverts"], appels(pret)["attente_jusqu_a"]) == (False, None)
    if geste == "sms":  # rouvrir les SMS ne rouvre pas les appels
        assert pret.put("/v1/ligne", json={"sms": True}).json()["appels"]["ouverts"] is False


def test_couper_les_sms_l_ecrit_aussi_pour_les_appels(reglages: AtelierSettings) -> None:
    ecrire_les_reglages(reglages, {"sms": True, "appels": True})
    ecrire_les_reglages(reglages, {"sms": False})
    assert ecrire_les_reglages(reglages, {"sms": True})["appels"] is False
    assert lire_les_reglages(reglages)["appels"] is False


def test_ouvrir_les_appels_ne_fait_pas_attendre_la_ligne(pret: TestClient) -> None:
    """Relancer la relève coûterait jusqu'à 25 s avant de pouvoir appeler."""
    pret.put("/v1/ligne", json={"appels": False})
    assert pret.put("/v1/ligne", json={"appels": True}).json()["connexion"] == "connectee"


def test_le_lien_ne_se_lit_qu_une_fois(pret: TestClient, relais, voix, reglages, caplog) -> None:
    caplog.set_level(logging.INFO)
    premiere = chemin_de_la_liaison(reglages).read_text(encoding="utf-8")
    r = pret.post("/v1/ligne/liaison")
    assert r.headers["cache-control"] == "no-store"
    adresse, cle = r.json()["lien"].split("#cle=")
    assert list(r.json()) == ["lien"] and adresse == ADRESSE
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", cle) and cle != premiere
    assert chemin_de_la_liaison(reglages).read_text(encoding="utf-8") == cle
    decrocher(pret, relais)
    assert voix.reserves[0]["cle"] == cle
    for chemin in ("/v1/ligne", "/v1/secrets"):
        assert cle not in pret.get(chemin).text
    assert chemin_de_la_liaison(reglages).name not in pret.get("/v1/secrets").text
    relais.dire_l_appel("a1", "termine")
    attendre(lambda: voix.rendus)
    ecrit = caplog.text + "".join(
        p.read_text(encoding="utf-8", errors="replace") for p in Path(reglages.work_dir).rglob("*.jsonl")
    )
    assert "ligne_relier_le_telephone" in ecrit and "ligne_attendre_un_appel" in ecrit
    for secret in (cle, BILLET, JETON_VOIX, JETON, voix.acces[0]):
        assert secret not in ecrit


# -- attendre un appel -----------------------------------------------------------------------------


def test_l_attente_dure_deux_minutes_et_se_retire(pret: TestClient) -> None:
    avant = time.time()
    jusqu_a = attendre_un_appel(pret)
    assert avant + ATTENTE_S <= jusqu_a <= time.time() + ATTENTE_S and ATTENTE_S == 120
    assert appels(pret)["attente_jusqu_a"] == jusqu_a
    assert attendre_un_appel(pret) >= jusqu_a
    assert pret.delete("/v1/ligne/attente").status_code == 204
    assert appels(pret)["attente_jusqu_a"] is None


def test_l_attente_reveille_la_conversation_sans_faire_attendre(pret: TestClient, monkeypatch) -> None:
    vus: list[str] = []
    lacher = threading.Event()

    def reveiller(session_id: str) -> bool:
        assert lacher.wait(10)
        vus.append(session_id)
        return True

    monkeypatch.setattr(pret.app.state.store, "reveiller", reveiller)
    attendre_un_appel(pret)
    assert vus == []
    lacher.set()
    attendre(lambda: vus)
    assert vus == [pret.get("/v1/ligne").json()["conversation"]]


def test_l_attente_dit_pourquoi_elle_est_refusee(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    relais.appels_ouverts = False
    attendre(lambda: pret.get("/v1/ligne").json()["telephone"]["appels_ouverts"] is False)
    assert "téléphone" in refus(pret)
    relais.appels_ouverts = True
    attendre(lambda: pret.get("/v1/ligne").json()["telephone"]["appels_ouverts"])
    occuper(pret, voix, "la-page")
    assert "voix" in refus(pret)
    occuper(pret, voix, "")
    decrocher(pret, relais)
    assert "en cours" in refus(pret)
    pret.put("/v1/ligne", json={"appels": False})
    assert "coupés" in refus(pret)


def test_l_attente_est_refusee_quand_le_relais_ou_la_voix_ne_repond_pas(pret: TestClient, relais, voix) -> None:
    voix.arreter()
    assert "voix" in refus(pret)
    pret.app.state.voix.regler("", "")
    assert "voix" in refus(pret)
    relais.code_general = 503
    attendre(lambda: pret.get("/v1/ligne").json()["connexion"] == "injoignable")
    assert "relais" in refus(pret)


# -- un appel arrive -------------------------------------------------------------------------------


def test_un_appel_attendu_est_decroche(pret: TestClient, relais: FauxRelais, voix: FausseVoix, reglages) -> None:
    decrocher(pret, relais)
    assert relais.ordres == [{"id": "a1", "action": "decrocher", "billet": BILLET}]
    assert voix.reserves == [{"appel": "a1", "cle": chemin_de_la_liaison(reglages).read_text(encoding="utf-8")}]
    etat = appels(pret)
    assert (etat["en_cours"], etat["attente_jusqu_a"], etat["dernier"]) == (True, None, None)
    acces = pret.app.state.acces_conversation
    assert acces.conversation(voix.acces[0]) == pret.get("/v1/ligne").json()["conversation"]
    assert 0 < acces._acces[0].echeance - time.monotonic() <= DUREE_S == 35 * 60
    relais.dire_l_appel("a1", "en_cours")
    relais.dire_l_appel("un-autre", "termine")
    attendre(lambda: "etat-appel:un-autre:termine" in relais.accuses)
    assert appels(pret)["en_cours"] and voix.rendus == []
    relais.dire_l_appel("a1", "termine", "r" * 300)
    attendre(lambda: voix.rendus == ["a1"])
    etat = appels(pret)
    assert etat["en_cours"] is False and acces_ouverts(pret) == 0
    assert (etat["dernier"]["etat"], etat["dernier"]["raison"]) == ("termine", "r" * 200)
    assert abs(etat["dernier"]["quand"] - time.time()) < 30


def test_sans_attente_le_telephone_sonne(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    relais.appeler("a1")
    attendre(lambda: appels(pret)["dernier"])
    assert appels(pret)["dernier"]["etat"] == "manque"
    # Le même, relu une fois l'attente ouverte, ne la prend pas.
    attendre_un_appel(pret)
    relais.accuses.clear()
    relais.appeler("a1")
    attendre(lambda: "appel:a1" in relais.accuses)
    assert appels(pret)["attente_jusqu_a"] is not None
    assert (voix.reserves, relais.ordres, acces_ouverts(pret)) == ([], [], 0)


def test_l_attente_depassee_d_une_seconde_ne_vaut_plus(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    jusqu_a = attendre_un_appel(pret)
    pret.app.state.appels.horloge = lambda: jusqu_a + 1
    relais.appeler("a1")
    attendre(lambda: appels(pret)["dernier"])
    assert appels(pret)["dernier"]["etat"] == "manque" and (voix.reserves, relais.ordres) == ([], [])


def test_deux_appels_un_seul_decroche(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    attendre_un_appel(pret)
    with relais.verrou:  # présentés ensemble, le premier deux fois
        relais.appeler("a1")
        relais.appeler("a1")
        relais.appeler("a2")
    attendre(lambda: relais.ordres and appels(pret)["dernier"])
    attendre(lambda: "appel:a2" in relais.accuses)
    assert [o["id"] for o in relais.ordres] == ["a1"] and len(voix.reserves) == 1
    assert appels(pret)["en_cours"] is True


def test_un_identifiant_douteux_ne_va_nulle_part(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    attendre_un_appel(pret)
    relais.appeler("../echange")
    attendre(lambda: "appel:../echange" in relais.accuses)
    assert (voix.reserves, relais.ordres) == ([], []) and appels(pret)["attente_jusqu_a"]


def test_la_releve_n_attend_ni_la_voix_ni_le_reveil(pret: TestClient, relais, voix, monkeypatch) -> None:
    lacher = threading.Event()
    monkeypatch.setattr(pret.app.state.store, "reveiller", lambda _sid: lacher.wait(10))
    voix.lacher.clear()
    try:
        attendre_un_appel(pret)
        relais.appeler("a1")
        attendre(lambda: voix.reserves)
        relais.recevoir("s1", "")
        attendre(lambda: "recu:s1" in relais.accuses, 3)
        assert relais.ordres == []
    finally:
        lacher.set()
        voix.lacher.set()
    attendre(lambda: relais.ordres)


# -- ce qui rate -----------------------------------------------------------------------------------


def test_voix_prise_on_ne_decroche_pas(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    attendre_un_appel(pret)
    voix.place = "la-page"
    relais.appeler("a1")
    dernier = attendre(lambda: appels(pret)["dernier"])
    assert dernier["etat"] == "echec" and "voix" in dernier["raison"]
    attendre(lambda: voix.rendus == ["a1"])
    assert (relais.ordres, acces_ouverts(pret), voix.place) == ([], 0, "la-page")
    assert appels(pret)["attente_jusqu_a"] is None, "consommée, même si la suite échoue"


def test_le_relais_refuse_la_place_est_rendue(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    relais.refus_d_appel = "appel trop vieux"
    attendre_un_appel(pret)
    relais.appeler("a1")
    dernier = attendre(lambda: appels(pret)["dernier"])
    assert dernier["etat"] == "echec" and "appel trop vieux" in dernier["raison"]
    attendre(lambda: voix.rendus == ["a1"])
    assert acces_ouverts(pret) == 0 and voix.place == "" and appels(pret)["en_cours"] is False


def test_la_personne_raccroche_avant_le_decroche(pret: TestClient, relais: FauxRelais, voix: FausseVoix) -> None:
    """L'appel finit pendant la réservation : rien ne reste pris, et rien n'est décroché."""
    voix.lacher.clear()
    attendre_un_appel(pret)
    relais.appeler("a1")
    attendre(lambda: voix.reserves)
    relais.dire_l_appel("a1", "termine", "raccroché")
    attendre(lambda: (appels(pret)["dernier"] or {}).get("etat") == "termine")
    voix.lacher.set()
    attendre(lambda: len(voix.rendus) == 2)
    assert (voix.place, relais.ordres, acces_ouverts(pret)) == ("", [], 0)
    assert appels(pret)["dernier"]["raison"] == "raccroché"


def test_couper_les_appels_finit_celui_qui_est_en_cours(pret: TestClient, relais, voix) -> None:
    decrocher(pret, relais)
    r = pret.put("/v1/ligne", json={"appels": False}).json()["appels"]
    assert (r["ouverts"], r["en_cours"]) == (False, False)
    assert voix.rendus == ["a1"] and acces_ouverts(pret) == 0


def test_un_appel_dont_la_fin_s_est_perdue_n_empeche_pas_le_suivant(pret: TestClient, relais, voix) -> None:
    """Le relais a redémarré, ou le téléphone s'est éteint : la place rendue dit que l'appel est fini."""
    decrocher(pret, relais)
    occuper(pret, voix, "")
    decrocher(pret, relais, "a2")
    attendre(lambda: voix.rendus == ["a1"])
    assert acces_ouverts(pret) == 1 and appels(pret)["en_cours"]


def test_un_vieil_appel_est_ferme_par_le_suivant(pret: TestClient, relais, voix) -> None:
    decrocher(pret, relais)
    plus_tard = time.time() + DUREE_S + 1
    pret.app.state.appels.horloge = lambda: plus_tard
    assert appels(pret)["en_cours"] is False
    occuper(pret, voix, "")
    decrocher(pret, relais, "a2")
    attendre(lambda: voix.rendus == ["a1"])
    assert acces_ouverts(pret) == 1


def test_l_extinction_finit_l_appel(reglages, relais, voix) -> None:
    from mcp_gateway.atelier.api import build_app

    with TestClient(build_app(settings=reglages, use_fake=True), base_url="https://testserver") as client:
        cle = reglages.owner_key_path.read_text(encoding="utf-8").strip()
        client.post("/v1/auth/cookie", headers={"Authorization": f"Bearer {cle}"})
        client.headers.update({"X-Atelier-Interface": "1", "Sec-Fetch-Site": "same-origin"})
        client.put("/v1/ligne", json={"adresse": relais.adresse, "jeton": JETON, "sms": True})
        client.post("/v1/ligne/liaison")
        client.put("/v1/ligne", json={"appels": True})
        attendre(lambda: client.get("/v1/ligne").json()["connexion"] == "connectee")
        decrocher(client, relais)
    assert voix.rendus == ["a1"] and acces_ouverts(client) == 0


# -- la conversation -------------------------------------------------------------------------------


def test_une_phrase_dite_au_telephone_subit_les_reserves(pret: TestClient, relais, voix) -> None:
    decrocher(pret, relais)
    r = pret.post("/v1/acces/message", headers={"Authorization": f"Bearer {voix.acces[0]}"}, json={"texte": "Allô ?"})
    assert r.status_code == 200, r.text
    harnais = pret.app.state.harness
    regles = attendre(lambda: harnais.appels)[-1]["regles_imposees"]
    assert "mcp__atelier__gateway_call_tool" in regles["ask"] and "Write" in regles["deny"]


def test_un_sms_et_un_appel_ensemble_n_ouvrent_qu_une_conversation(pret: TestClient, relais, monkeypatch) -> None:
    store = pret.app.state.store
    creer = store.create

    def lentement(**options: Any) -> Any:
        time.sleep(0.3)
        return creer(**options)

    monkeypatch.setattr(store, "create", lentement)
    relais.recevoir("s1", "Bonjour")
    attendre_un_appel(pret)
    relais.appeler("a1")
    attendre(lambda: relais.ordres and relais.envois)
    assert len([r for r in store.list_sessions() if r.title == TITRE]) == 1


def test_ces_fichiers_sont_proteges() -> None:
    zones = json.loads((Path(__file__).resolve().parents[2] / "zones.json").read_text(encoding="utf-8"))
    assert {"atelier-src/mcp_gateway/atelier/appels.py", "atelier-src/tests/test_appels.py"} <= set(zones["protegee"])
