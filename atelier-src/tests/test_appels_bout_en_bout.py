"""Un appel d'un bout à l'autre : le vrai serveur de la voix, l'Atelier servi, un faux relais et un faux téléphone.

Le téléphone fait ce que fait l'application « Ligne » : il prend la clé dans le lien, le billet dans l'ordre du relais.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from banc_acces import Banc, HarnaisTenu, attendre, servir
from banc_voix import JETON as JETON_VOIX
from banc_voix import ServiceDeTest
from faux_relais_ligne import JETON, FauxRelais
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME

SILENCE, PAROLE = bytes(640), b"\x10\x20" * 320  # 20 ms à 16 kHz


class FauxTelephone:
    def __init__(self, voix: ServiceDeTest, lien: str) -> None:
        adresse = urlsplit(lien)
        assert adresse.path == "/telephone" and adresse.fragment.startswith("cle=")
        self._cle = base64.urlsafe_b64decode(adresse.fragment[4:] + "=")
        self._ws = voix.url.replace("http", "ws", 1) + adresse.path
        self.reprise = ""

    def ouvrir(self, appel: str, billet: str = "") -> tuple[ClientConnection, dict[str, Any]]:
        preuve = hmac.digest(self._cle, f"voix/1|{appel}|{billet}".encode(), hashlib.sha256)
        qui = (
            {"billet": billet, "preuve": base64.urlsafe_b64encode(preuve).decode().rstrip("=")}
            if billet
            else {"reprise": self.reprise}
        )
        ligne = connect(self._ws, compression=None, proxy=None)
        ligne.send(json.dumps(
            {"type": "ouvrir", "mode": "conversation", "canal": "telephone", "cadence_sortie": 16000, "appel": appel, **qui}
        ))
        ouvert = json.loads(ligne.recv(20))
        assert ouvert["type"] == "ouvert", ouvert
        self.reprise = ouvert["reprise"]
        return ligne, ouvert


def _jusqu_a(ligne: ClientConnection, voulu: Any) -> Any:
    while True:
        recu = ligne.recv(20)
        if voulu(recu if isinstance(recu, bytes) else json.loads(recu)):
            return recu


def _code(ligne: ClientConnection) -> int:
    with pytest.raises(ConnectionClosed) as fin:
        while True:
            ligne.recv(20)
    assert fin.value.rcvd is not None, "coupée sans un mot"
    return fin.value.rcvd.code


@pytest.fixture()
def voix() -> Iterator[ServiceDeTest]:
    with ServiceDeTest() as service:
        yield service


@pytest.fixture()
def relais() -> Iterator[FauxRelais]:
    r = FauxRelais()
    r.appels_ouverts = True
    yield r
    r.fermer()


@pytest.fixture()
def banc(reglages: AtelierSettings, tmp_path: Path, voix: ServiceDeTest, relais: FauxRelais) -> Iterator[Banc]:
    reglages.voix_url, reglages.voix_jeton = voix.url, JETON_VOIX
    reglages.voix_telephone = "wss://voix.exemple.org/telephone"
    for banc in servir(reglages, HarnaisTenu(tmp_path / "decisions")):
        banc.client.headers.update({
            "Cookie": f"{COOKIE_NAME}={banc.app.state.auth.ouvrir_session()}",
            "X-Atelier-Interface": "1",
            "Sec-Fetch-Site": "same-origin",
        })
        _faire(banc, "PUT", "", {"adresse": relais.adresse, "jeton": JETON, "sms": True})
        banc.lien = _faire(banc, "POST", "/liaison")["lien"]
        _faire(banc, "PUT", "", {"appels": True})
        attendre(lambda: _faire(banc, "GET")["connexion"] == "connectee")
        yield banc


def _faire(banc: Banc, methode: str, chemin: str = "", corps: Any = None) -> dict[str, Any]:
    r = banc.client.request(methode, f"/v1/ligne{chemin}", json=corps)
    assert r.status_code == 200, r.text
    return r.json()


def _decroche(banc: Banc, relais: FauxRelais, appel: str) -> str:
    """La personne appuie, son téléphone appelle : le billet que reçoit le téléphone de l'Atelier."""
    _faire(banc, "POST", "/attente")
    relais.appeler(appel)
    return attendre(lambda: [o["billet"] for o in relais.ordres if o["id"] == appel])[0]


def _parler(banc: Banc) -> ClientConnection:
    sid = banc.store.create(kind="assistant").session_id
    ligne = connect(
        f"{banc.base.replace('http', 'ws', 1)}/v1/voix/conversation/{sid}", origin=banc.base, compression=None, proxy=None,
        additional_headers={"Cookie": banc.client.headers["Cookie"]},
    )
    ligne.send(json.dumps({"type": "ouvrir", "mode": "conversation", "canal": "page", "cadence_sortie": 24000}))
    return ligne


def test_un_appel_du_bouton_au_raccroche(banc: Banc, voix: ServiceDeTest, relais: FauxRelais) -> None:
    telephone = FauxTelephone(voix, banc.lien)
    ligne, ouvert = telephone.ouvrir("a1", _decroche(banc, relais, "a1"))
    assert ouvert["generation"] == 1
    ligne.send(SILENCE)
    ligne.send(PAROLE)
    _jusqu_a(ligne, lambda m: isinstance(m, dict) and m.get("texte") == "Bonjour.")
    ligne.send(PAROLE)
    assert _jusqu_a(ligne, lambda m: isinstance(m, bytes))[:4] == b"\x02\x00\x00\x00"

    # L'accès remis à la voix ouvre la conversation du téléphone, et rien d'autre.
    acces = voix.seances[0].acces
    assert banc.acces.conversation(acces) == _faire(banc, "GET")["conversation"]

    # Le réseau tombe : la séance reste, et la liaison suivante porte une génération de plus.
    ligne.socket.close()
    ligne, ouvert = telephone.ouvrir("a1")
    assert ouvert["generation"] > 1 and len(voix.seances) == 1
    ligne.send(PAROLE)
    _jusqu_a(ligne, lambda m: isinstance(m, bytes))

    relais.dire_l_appel("a1", "termine")
    assert _code(ligne) == 1000
    attendre(lambda: not voix.place.occupee)
    assert voix.seances[0].fermee.is_set() and banc.acces.conversation(acces) is None
    assert _faire(banc, "GET")["appels"]["en_cours"] is False


def test_couper_les_appels_raccroche(banc: Banc, voix: ServiceDeTest, relais: FauxRelais) -> None:
    ligne, _ = FauxTelephone(voix, banc.lien).ouvrir("a1", _decroche(banc, relais, "a1"))
    _faire(banc, "PUT", "", {"appels": False})
    assert _code(ligne) == 1000 and not voix.place.occupee


def test_l_arret_de_l_atelier_raccroche_sans_attendre(banc: Banc, voix: ServiceDeTest, relais: FauxRelais) -> None:
    """La voix suit la conversation pendant tout l'appel, et uvicorn attend la fin de ce flux avant tout le reste."""
    banc._serveur.config.timeout_graceful_shutdown = None  # comme en production
    ligne, _ = FauxTelephone(voix, banc.lien).ouvrir("a1", _decroche(banc, relais, "a1"))
    ouvert = threading.Event()

    def suivre() -> None:
        jeton = {"Authorization": f"Bearer {voix.seances[0].acces}"}
        with httpx.stream("GET", f"{banc.base}/v1/acces/live", headers=jeton, timeout=30) as flux:
            for _ in flux.iter_raw():
                ouvert.set()

    suivi = threading.Thread(target=suivre, daemon=True)
    suivi.start()
    assert ouvert.wait(10)
    banc._serveur.should_exit = True
    try:
        attendre(lambda: not voix.place.occupee, 5)
    finally:
        banc.acces.fermer_tout()  # si l'essai échoue, le serveur attendrait sans fin
    assert _code(ligne) == 1000
    suivi.join(10)


def test_une_autre_cle_n_ouvre_rien(banc: Banc, voix: ServiceDeTest, relais: FauxRelais) -> None:
    """Le lien refait : l'ancien téléphone n'entre plus, le nouveau si."""
    ancien = FauxTelephone(voix, banc.lien)
    nouveau = FauxTelephone(voix, _faire(banc, "POST", "/liaison")["lien"])
    billet = _decroche(banc, relais, "a1")
    with pytest.raises(ConnectionClosed) as refus:
        ancien.ouvrir("a1", billet)
    assert refus.value.rcvd.code == 4401 and voix.seances == []
    nouveau.ouvrir("a1", billet)[0].close()


def test_parler_et_l_appel_ne_se_prennent_pas_la_voix(banc: Banc, voix: ServiceDeTest, relais: FauxRelais) -> None:
    ligne, _ = FauxTelephone(voix, banc.lien).ouvrir("a1", _decroche(banc, relais, "a1"))
    page = _parler(banc)
    assert json.loads(page.recv(20))["phrase"] == "La voix est déjà utilisée ailleurs"
    ligne.send(PAROLE)
    _jusqu_a(ligne, lambda m: isinstance(m, bytes))  # l'appel n'en a rien su
    ligne.close()
    attendre(lambda: not voix.place.occupee)
    relais.dire_l_appel("a1", "termine")
    attendre(lambda: not _faire(banc, "GET")["appels"]["en_cours"])

    page = _parler(banc)
    assert json.loads(page.recv(20)) == {"type": "etat", "etat": "ecoute"}
    refus = banc.client.post("/v1/ligne/attente")
    assert refus.status_code == 409 and "Parler" in refus.json()["detail"]
    page.close()
