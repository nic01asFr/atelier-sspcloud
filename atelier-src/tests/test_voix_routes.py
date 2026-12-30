"""La page parle au service voix par l'Atelier : le relais, sa garde, et ce que l'Atelier dit du service."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Any, Iterator

import pytest
from banc_acces import Banc, HarnaisTenu, attendre, servir
from banc_voix import JETON, ServiceDeTest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

from mcp_gateway.atelier import assistant_projet, voix_routes
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.voix import ServiceVoix
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME

OUVRIR = {"type": "ouvrir", "mode": "conversation", "canal": "page", "cadence_sortie": 24000}


@pytest.fixture()
def voix() -> Iterator[ServiceDeTest]:
    with ServiceDeTest() as service:
        yield service


@pytest.fixture()
def banc(reglages: AtelierSettings, tmp_path: Path, voix: ServiceDeTest) -> Iterator[Banc]:
    reglages.voix_url, reglages.voix_jeton = voix.url, JETON
    for banc in servir(reglages, HarnaisTenu(tmp_path / "decisions")):
        banc.sid = banc.store.create(kind="assistant").session_id
        yield banc


def _entetes(banc: Banc, origine: str = "", session: bool = True) -> dict[str, str]:
    entetes = {"Origin": origine or banc.base}
    if session:
        entetes["Cookie"] = f"{COOKIE_NAME}={banc.app.state.auth.ouvrir_session()}"
    return entetes


def _joindre(banc: Banc, chemin: str = "", **options: Any) -> ClientConnection:
    entetes = _entetes(banc, **options)
    adresse = f"{banc.base.replace('http', 'ws', 1)}/v1/voix/{chemin or f'conversation/{banc.sid}'}"
    return connect(
        adresse, origin=entetes.pop("Origin"), additional_headers=entetes, compression=None, open_timeout=30, proxy=None
    )


def _parler(banc: Banc, chemin: str = "", mode: str = "conversation") -> ClientConnection:
    """Un échange ouvert : le service écoute."""
    ligne = _joindre(banc, chemin)
    ligne.send(json.dumps({**OUVRIR, "mode": mode}))
    assert json.loads(ligne.recv(20)) == {"type": "etat", "etat": "ecoute"}
    return ligne


def _fin(ligne: ClientConnection) -> tuple[int, list[Any]]:
    """Le code de fermeture, et ce qui l'a précédé."""
    recus: list[Any] = []
    try:
        while True:
            recus.append(ligne.recv(20))
    except ConnectionClosed as exc:
        assert exc.rcvd is not None, "coupée sans un mot"
        return exc.rcvd.code, recus


def _ouverts(banc: Banc) -> int:
    return len(banc.acces._acces)


# -- qui entre -------------------------------------------------------------------------------------


@pytest.mark.parametrize("chemin", ["", "dictee"])
def test_origine_etrangere_refusee(banc: Banc, voix: ServiceDeTest, chemin: str) -> None:
    assert _fin(_joindre(banc, chemin, origine="https://ailleurs.exemple.org"))[0] == 4403
    assert voix.vus == []


@pytest.mark.parametrize("chemin", ["", "dictee"])
def test_sans_session_refusee(banc: Banc, voix: ServiceDeTest, chemin: str) -> None:
    assert _fin(_joindre(banc, chemin, session=False))[0] == 4401
    assert voix.vus == []


def _de_code(banc: Banc) -> str:
    return banc.store.create(slug="essai").session_id


def _lancee(banc: Banc) -> str:
    rec = banc.store.get(banc.sid)
    rec.lance_par = "l-1"
    banc.store.save(rec)
    return banc.sid


def _rangee(banc: Banc) -> str:
    assert banc.store.ranger_si_libre(banc.sid)
    return banc.sid


@pytest.mark.parametrize(
    ("choisir", "statut", "phrase"),
    [
        (_de_code, 409, "Parler s'adresse à l'Assistant du projet"),
        (_lancee, 409, "Parler s'adresse à l'Assistant du projet"),
        (_rangee, 409, "Cette conversation est rangée"),
        (lambda banc: "inconnue", 404, "Conversation introuvable"),
    ],
    ids=["code", "agent lancé", "rangée", "inconnue"],
)
def test_seulement_un_assistant(banc: Banc, voix: ServiceDeTest, choisir: Any, statut: int, phrase: str) -> None:
    sid = choisir(banc)
    code, recus = _fin(_joindre(banc, f"conversation/{sid}"))
    assert code == 4403 and json.loads(recus[0]) == {"type": "erreur", "code": "refuse", "phrase": phrase}
    reponse = banc.client.post("/v1/voix/preparer", headers=banc.cle, json={"session_id": sid})
    assert (reponse.status_code, reponse.json()["detail"]) == (statut, phrase)
    assert voix.vus == [] and _ouverts(banc) == 1  # celui du banc


def test_l_assistant_d_un_projet_se_parle(banc: Banc) -> None:
    banc.app.state.projects.create("pont", title="Pont")
    banc.sid = assistant_projet.ouvrir(banc.store, "pont").session_id
    _parler(banc).close()


# -- l'accès ---------------------------------------------------------------------------------------


def test_l_acces_est_donne_au_service_jamais_a_la_page(
    banc: Banc, voix: ServiceDeTest, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    with _parler(banc) as ligne:
        (seance,) = voix.seances
        assert banc.acces.conversation(seance.acces) == banc.sid
        assert banc.dire("bonjour", jeton=seance.acces).status_code == 200
        ligne.send(b"\x01\x00" * 320)
        assert ligne.recv(10)[4:] == b"\x01\x00" * 320, "le son passe tel quel"
        entetes = dict(voix.vus)["/echange"]
        assert entetes["authorization"] == f"Bearer {JETON}" and "cookie" not in entetes
        ligne.send(json.dumps({"type": "fermer"}))
        code, recus = _fin(ligne)
    assert code == 1000
    vu = repr(recus) + repr(ligne.response.headers) + caplog.text + repr(banc.reglages)
    assert JETON not in vu and seance.acces not in vu


@pytest.mark.parametrize("cote", ["page", "service"])
def test_il_tombe_a_la_fermeture(banc: Banc, voix: ServiceDeTest, cote: str) -> None:
    ligne = _parler(banc)
    (seance,) = voix.seances
    if cote == "page":
        ligne.close()
    else:
        ligne.send(json.dumps({"type": "couper"}))  # la séance de carton y met fin
        assert _fin(ligne)[0] == 1000
    assert seance.fermee.wait(10)
    attendre(lambda: banc.acces.conversation(seance.acces) is None)
    assert banc.dire("encore", jeton=seance.acces).status_code == 401
    assert banc.acces.conversation(banc.jeton), "les autres accès restent"


def test_il_tombe_meme_si_le_relais_echoue(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    ouverts: list[int] = []

    async def tomber(*args: Any, **options: Any) -> None:
        ouverts.append(_ouverts(banc))
        raise RuntimeError("relais")

    monkeypatch.setattr(voix_routes, "relayer", tomber)
    with _joindre(banc):
        attendre(lambda: ouverts)
        attendre(lambda: _ouverts(banc) == 1)
    assert ouverts == [2]


def test_dictee_sans_acces(banc: Banc, voix: ServiceDeTest) -> None:
    with _parler(banc, "dictee", mode="dictee"):
        assert "x-atelier-acces" not in dict(voix.vus)["/echange"]
        assert voix.seances[0].acces == "" and _ouverts(banc) == 1


# -- un échange à la fois --------------------------------------------------------------------------


@pytest.mark.parametrize("fermeture_s", [0.0, 1.5])
def test_un_nouvel_echange_remplace_l_ancien_du_premier_coup(
    banc: Banc, voix: ServiceDeTest, fermeture_s: float
) -> None:
    """Le service rend sa place après la fermeture de la ligne : le relais l'attend, la page ne lit pas « occupé »."""
    voix.fermeture_s = fermeture_s
    premier = _parler(banc)
    second = _parler(banc)
    assert _fin(premier)[0] == 4409
    un, deux = voix.seances
    assert un.fermee.is_set() and banc.acces.conversation(un.acces) is None
    assert banc.acces.conversation(deux.acces) == banc.sid
    second.close()


def test_revenir_juste_apres_avoir_ferme_passe_du_premier_coup(banc: Banc, voix: ServiceDeTest) -> None:
    voix.fermeture_s = 1.0
    _parler(banc).close()
    _parler(banc).close()


def test_la_page_est_admise_pendant_qu_elle_attend_la_place(banc: Banc, voix: ServiceDeTest) -> None:
    """Le serveur coupe une poignée de main de plus de 10 s ; le service peut en mettre 12 à rendre sa place."""
    voix.fermeture_s = 2.0
    _parler(banc)
    with _joindre(banc):
        assert not voix.seances[0].fermee.is_set()


def test_un_echange_remplace_pendant_qu_il_attend_la_place_l_apprend_aussitot(banc: Banc, voix: ServiceDeTest) -> None:
    voix.fermeture_s = 5.0
    premier = _parler(banc)
    deuxieme = _joindre(banc)
    assert _fin(premier)[0] == 4409, "le deuxième a pris la suite"
    with _joindre(banc):
        assert _fin(deuxieme)[0] == 4409
        assert not voix.seances[0].fermee.is_set(), "sans attendre la place"


def test_trois_echanges_d_affilee_seul_le_dernier_reste(banc: Banc, voix: ServiceDeTest) -> None:
    voix.fermeture_s = 1.0
    premier = _parler(banc)
    codes: dict[int, Any] = {}

    def ouvrir(rang: int) -> None:
        ligne = _joindre(banc)
        try:
            ligne.send(json.dumps(OUVRIR))
            codes[rang] = json.loads(ligne.recv(20))["type"]
            attendre(lambda: len(codes) == 2, 20)
            ligne.close()
        except ConnectionClosed as exc:
            codes[rang] = exc.rcvd.code

    fils = [threading.Thread(target=ouvrir, args=(rang,)) for rang in (2, 3)]
    for fil in fils:
        fil.start()
    assert _fin(premier)[0] == 4409
    for fil in fils:
        fil.join(30)
    assert sorted(map(str, codes.values())) == ["4409", "etat"]


def _ligne_morte(banc: Banc) -> socket.socket:
    """Une page qui a disparu sans rien dire : sa connexion est ouverte, plus rien n'y répond."""
    hote, port = banc.base.removeprefix("http://").split(":")
    prise = socket.create_connection((hote, int(port)))
    entetes = {
        "Host": f"{hote}:{port}",
        "Upgrade": "websocket",
        "Connection": "Upgrade",
        "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode(),
        "Sec-WebSocket-Version": "13",
        **_entetes(banc),
    }
    lignes = "".join(f"{nom}: {valeur}\r\n" for nom, valeur in entetes.items())
    prise.sendall(f"GET /v1/voix/conversation/{banc.sid} HTTP/1.1\r\n{lignes}\r\n".encode())
    # Comme un navigateur : une trame lue avec la demande serait perdue par le serveur.
    reponse = b""
    while not reponse.endswith(b"\r\n\r\n"):
        octet = prise.recv(1)
        assert octet, "coupée avant la réponse"
        reponse += octet
    assert reponse.startswith(b"HTTP/1.1 101 ")
    texte = json.dumps(OUVRIR).encode()
    assert len(texte) < 126
    prise.sendall(bytes([0x81, 0x80 | len(texte), 0, 0, 0, 0]) + texte)  # masque nul
    return prise


def test_une_page_disparue_ne_bloque_pas_son_retour(banc: Banc, voix: ServiceDeTest) -> None:
    morte = _ligne_morte(banc)
    try:
        attendre(lambda: voix.seances)
        debut = time.monotonic()
        _parler(banc).close()
        assert time.monotonic() - debut < 6, "la fermeture d'une ligne morte est bornée"
    finally:
        morte.close()


# -- le service ------------------------------------------------------------------------------------


def _etat(banc: Banc) -> dict[str, bool]:
    reponse = banc.client.get("/v1/voix/etat", headers=banc.cle)
    assert reponse.status_code == 200
    return reponse.json()


def test_l_etat_et_le_reveil_demandent_la_personne(banc: Banc) -> None:
    assert banc.client.get("/v1/voix/etat").status_code == 401
    assert banc.client.post("/v1/voix/preparer", json={"session_id": banc.sid}).status_code == 401


def test_l_etat_dit_si_la_voix_est_prise(banc: Banc, voix: ServiceDeTest) -> None:
    assert _etat(banc) == {"installee": True, "joignable": True, "occupee": False}
    ligne = _parler(banc)
    assert _etat(banc)["occupee"] is True, "ouvrir un échange périme l'état gardé"
    ligne.close()
    assert voix.seances[0].fermee.wait(10)
    attendre(lambda: _etat(banc)["occupee"] is False)


def test_l_etat_ne_sonde_pas_a_chaque_appel(banc: Banc, voix: ServiceDeTest) -> None:
    for _ in range(5):
        _etat(banc)
    assert [chemin for chemin, _ in voix.vus] == ["/sante", "/echange"]
    assert not voix.place.occupee and voix.seances == [], "sonder ne prend pas la place"


def test_le_service_revenu_est_joignable_aussitot(banc: Banc, voix: ServiceDeTest) -> None:
    """« Réessayer » lit l'état : gardé, un « injoignable » le refuserait encore cinq secondes."""
    voix.en_panne = True
    assert _etat(banc)["joignable"] is False
    voix.en_panne = False
    assert _etat(banc)["joignable"] is True


@pytest.mark.parametrize("schema", ["http", "https"])
def test_une_sonde_ne_recharge_pas_les_certificats(
    voix: ServiceDeTest, monkeypatch: pytest.MonkeyPatch, schema: str
) -> None:
    """Les lire arrête l'Atelier entier, deux dixièmes de seconde sur un poste Windows."""
    charges: list[int] = []
    charger = ssl.create_default_context

    def compter(*args: Any, **options: Any) -> ssl.SSLContext:
        charges.append(1)
        return charger(*args, **options)

    monkeypatch.setattr(ssl, "create_default_context", compter)
    service = ServiceVoix(voix.url.replace("http", schema, 1), JETON)
    if schema == "https":  # le service d'essai n'a pas de certificat : seule la liaison est essayée

        async def libre() -> bool:
            return False

        monkeypatch.setattr(service, "_occupee", libre)
    charges.clear()

    async def sonder() -> list[bool]:
        try:
            return [(await service._sonder())["joignable"] for _ in range(3)]
        finally:
            await service.fermer()

    assert asyncio.run(sonder()) == [schema == "http"] * 3
    assert charges == []


def test_la_sonde_se_ferme_avec_l_atelier(reglages: AtelierSettings, tmp_path: Path, voix: ServiceDeTest) -> None:
    reglages.voix_url, reglages.voix_jeton = voix.url, JETON
    for banc in servir(reglages, HarnaisTenu(tmp_path / "decisions")):
        assert _etat(banc)["joignable"] is True
        client = banc.app.state.voix._client
        assert not client.is_closed
    assert client.is_closed


def test_la_voix_ne_passe_jamais_par_un_proxy(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    """Le jeton y passerait."""
    for nom in ("ws_proxy", "http_proxy", "https_proxy", "all_proxy", "socks_proxy"):
        monkeypatch.setenv(nom, "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "exemple.org")
    assert _etat(banc)["joignable"] is True
    _parler(banc).close()


def test_une_voix_en_panne_n_est_pas_joignable(banc: Banc, voix: ServiceDeTest) -> None:
    voix.en_panne = True
    assert _etat(banc) == {"installee": True, "joignable": False, "occupee": False}


@pytest.mark.parametrize("etat", ["arrêté", "muet"])
def test_service_absent(banc: Banc, etat: str) -> None:
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        if etat == "muet":
            prise.listen()  # accepte, ne répond jamais
        banc.app.state.voix.regler(f"http://127.0.0.1:{prise.getsockname()[1]}", JETON)
        debut = time.monotonic()
        assert _etat(banc) == {"installee": True, "joignable": False, "occupee": False}
        assert time.monotonic() - debut < 2
        if etat == "arrêté":
            assert _fin(_joindre(banc))[0] == 1011
            attendre(lambda: _ouverts(banc) == 1)


@pytest.mark.parametrize(("chemin", "mode"), [("", "conversation"), ("dictee", "dictee")])
def test_une_ligne_rompue_vers_le_service_n_est_pas_une_fin_ordinaire(
    banc: Banc, voix: ServiceDeTest, chemin: str, mode: str
) -> None:
    """La page ne revient pas d'elle-même après un 1000 ; après un 1011, si."""
    ligne = _parler(banc, chemin, mode)
    voix.rompre()
    assert _fin(ligne)[0] == 1011
    _parler(banc, chemin, mode).close()


def test_sans_adresse_la_voix_n_est_pas_installee(banc: Banc, voix: ServiceDeTest) -> None:
    banc.app.state.voix.regler("", JETON)
    assert _etat(banc) == {"installee": False, "joignable": False, "occupee": False}
    assert _fin(_joindre(banc))[0] == 1011
    assert voix.vus == []


def test_un_jeton_refuse_se_lit_dans_le_journal(banc: Banc, caplog: pytest.LogCaptureFixture) -> None:
    banc.app.state.voix.regler(banc.reglages.voix_url, "un-autre-jeton")
    assert _etat(banc) == {"installee": True, "joignable": False, "occupee": False}
    assert "refuse le jeton" in caplog.text and "un-autre-jeton" not in caplog.text
    assert _fin(_joindre(banc))[0] == 1011


def test_preparer_reveille_l_agent(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    demandes: list[str] = []
    monkeypatch.setattr(banc.store, "reveiller", lambda sid: demandes.append(sid) or True)
    reponse = banc.client.post("/v1/voix/preparer", headers=banc.cle, json={"session_id": banc.sid})
    assert reponse.json() == {"ok": True, "reveille": True} and demandes == [banc.sid]
