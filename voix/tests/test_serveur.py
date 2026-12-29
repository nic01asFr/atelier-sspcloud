"""Le serveur qui tient l'échange, essayé avec une fausse séance."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import threading
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from atelier_voix import contrat, serveur
from atelier_voix.place import Place

JETON = "jeton-d-essai"
OCCUPE = {"type": "erreur", "code": "occupe", "phrase": "La voix est déjà utilisée ailleurs"}


class FausseSeance:
    """Renvoie le son tel qu'il arrive, et un « etat » à chaque message : l'essai s'y synchronise."""

    def __init__(self, ouverture: contrat.Ouvrir, acces: str, sortie: serveur.Sortie, consignes: Fabrique) -> None:
        self.ouverture = ouverture
        self.acces = acces
        self.sortie = sortie
        self.consignes = consignes
        self.blocs: list[bytes] = []
        self.messages: list[contrat.Message] = []
        self.fermetures = 0
        self.fermeture_commencee = threading.Event()

    async def recevoir_son(self, pcm: bytes) -> None:
        if self.consignes.echec_son:
            raise RuntimeError("phrase secrète entendue")
        self.blocs.append(pcm)
        await self.sortie.son(0, pcm)

    async def recevoir(self, message: contrat.Message) -> None:
        self.messages.append(message)
        await self.sortie.message("etat", etat="ecoute")

    async def fermer(self) -> None:
        self.fermetures += 1
        self.fermeture_commencee.set()
        while self.consignes.retenir_fermeture:
            await asyncio.sleep(0.005)
        if self.consignes.echec_fermeture:
            raise self.consignes.echec_fermeture


class Fabrique:
    def __init__(self) -> None:
        self.seances: list[FausseSeance] = []
        self.echec_fabrique = False
        self.echec_son = False
        self.echec_fermeture: BaseException | None = None
        self.retenir_fermeture = False

    def __call__(self, ouverture: contrat.Ouvrir, acces: str, sortie: serveur.Sortie) -> FausseSeance:
        if self.echec_fabrique:
            raise RuntimeError("moteur absent")
        seance = FausseSeance(ouverture, acces, sortie, self)
        self.seances.append(seance)
        return seance


class Monde:
    def __init__(self, client: TestClient, fabrique: Fabrique) -> None:
        self.client = client
        self.fabrique = fabrique
        self.place: Place = client.app.state.place

    def connecter(self, acces: str | None = "acces-1", autorisation: str | None = f"Bearer {JETON}"):
        entetes = {}
        if autorisation is not None:
            entetes["Authorization"] = autorisation
        if acces is not None:
            entetes["X-Atelier-Acces"] = acces
        return self.client.websocket_connect("/echange", headers=entetes)

    @contextlib.contextmanager
    def echange(self, mode: str = "conversation", acces: str | None = "acces-1"):
        """Un échange ouvert et prêt."""
        with self.connecter(acces=acces) as ws:
            ouvrir(ws, mode)
            pret(ws)
            yield ws

    def place_libre(self) -> None:
        """La place se rend après la fermeture de la séance : on l'attend, deux secondes au plus."""
        limite = time.monotonic() + 2
        while self.place.occupee:
            assert time.monotonic() < limite, "la place n'a pas été rendue"
            time.sleep(0.005)

    def un_autre_passe(self) -> None:
        with self.echange() as ws:
            ws.send_text('{"type":"fermer"}')
            assert code_de_fermeture(ws) == 1000


def ouvrir(ws, mode: str = "conversation") -> None:
    ws.send_text(json.dumps({"type": "ouvrir", "mode": mode, "canal": "page", "cadence_sortie": 24000}))


def envoyer(ws, donnee: str | bytes) -> None:
    if isinstance(donnee, bytes):
        ws.send_bytes(donnee)
    else:
        ws.send_text(donnee)


def pret(ws) -> None:
    ws.send_text('{"type":"couper"}')
    assert ws.receive_json() == {"type": "etat", "etat": "ecoute"}


def code_de_fermeture(ws) -> int:
    recu = ws.receive()
    assert recu["type"] == "websocket.close", recu
    return recu["code"]


def refus(ws) -> tuple[dict, int]:
    erreur = ws.receive_json()
    return erreur, code_de_fermeture(ws)


@pytest.fixture
def monde() -> Iterator[Monde]:
    fabrique = Fabrique()
    with TestClient(serveur.creer(fabrique, JETON)) as client:
        yield Monde(client, fabrique)


# --- à l'ouverture ---


@pytest.mark.parametrize(
    "autorisation",
    [None, "Bearer autre", JETON, f"Basic {JETON}", "Bearer ", "Bearer é"],
)
def test_sans_jeton_du_service_la_connexion_est_refusee(monde: Monde, autorisation: str | None) -> None:
    # Un en-tête hors ASCII ne se passe au client d'essai qu'en octets.
    presentee = autorisation if autorisation is None or autorisation.isascii() else autorisation.encode("latin-1")
    with pytest.raises(WebSocketDisconnect) as ferme:
        with monde.connecter(autorisation=presentee):
            pass
    assert ferme.value.code == 4401
    assert monde.fabrique.seances == []


def test_un_jeton_vide_est_refuse_au_demarrage() -> None:
    with pytest.raises(ValueError):
        serveur.creer(Fabrique(), "")


def test_la_fabrique_recoit_l_ouverture_et_l_acces(monde: Monde) -> None:
    with monde.echange(acces="acces-de-conversation"):
        seance = monde.fabrique.seances[0]
        assert seance.ouverture == contrat.Ouvrir("conversation", "page", 24000)
        assert seance.acces == "acces-de-conversation"


@pytest.mark.parametrize("acces", [None, ""])
def test_conversation_sans_acces_refusee(monde: Monde, acces: str | None) -> None:
    with monde.connecter(acces=acces) as ws:
        ouvrir(ws)
        erreur, code = refus(ws)
    assert (erreur["code"], code) == ("acces_manquant", 4403)
    assert monde.fabrique.seances == []
    assert not monde.place.occupee


def test_dictee_avec_acces_ignore_l_acces(monde: Monde) -> None:
    with monde.echange(mode="dictee", acces="ne-doit-pas-passer"):
        assert monde.fabrique.seances[0].acces == ""


def test_dix_secondes_pour_ouvrir(monde: Monde, monkeypatch: pytest.MonkeyPatch) -> None:
    assert serveur.DELAI_OUVERTURE_S == 10
    monkeypatch.setattr(serveur, "DELAI_OUVERTURE_S", 0.05)
    with monde.connecter() as ws:
        erreur, code = refus(ws)
    assert (erreur["code"], code) == ("ouverture_attendue", 4400)
    assert monde.fabrique.seances == []


@pytest.mark.parametrize("premier", ['{"type":"couper"}', "pas du json", b"\x00\x00"])
def test_rien_avant_ouvrir(monde: Monde, premier: str | bytes) -> None:
    with monde.connecter() as ws:
        envoyer(ws, premier)
        _, code = refus(ws)
    assert code == 4400
    assert monde.fabrique.seances == []
    assert not monde.place.occupee


def test_un_type_inconnu_avant_ouvrir_est_ignore(monde: Monde) -> None:
    with monde.connecter() as ws:
        ws.send_text('{"type":"bonjour"}')
        ouvrir(ws)
        pret(ws)


# --- pendant l'échange ---


def test_les_messages_vont_a_la_seance(monde: Monde) -> None:
    with monde.echange() as ws:
        ouvrir(ws)  # un second « ouvrir » ne change rien
        ws.send_text('{"type":"fin_de_parole"}')
        ws.receive_json()
        ws.send_text('{"type":"joue","actif":false,"generation":2}')
        ws.receive_json()
        assert monde.fabrique.seances[0].messages == [contrat.Couper(), contrat.FinDeParole(), contrat.Joue(False, 2)]


def test_le_son_sorti_porte_sa_generation(monde: Monde) -> None:
    with monde.echange() as ws:
        ws.send_bytes(b"\x01\x02")
        assert ws.receive_bytes() == b"\x00\x00\x00\x00\x01\x02"


def test_messages_inconnus_ou_trop_grands(monde: Monde) -> None:
    with monde.echange() as ws:
        ws.send_text('{"type":"image","donnees":"x"}')
        pret(ws)  # ignoré : l'échange continue
        ws.send_bytes(bytes(64 * 1024))  # juste à la limite
        assert len(ws.receive_bytes()) == 4 + 64 * 1024
    monde.place_libre()

    for trop in ('{"type":"couper","x":"' + "a" * 8192 + '"}', bytes(64 * 1024 + 1), '{"type":"joue"}'):
        with monde.echange() as ws:
            envoyer(ws, trop)
            erreur, code = refus(ws)
        assert erreur["type"] == "erreur" and erreur["code"] in ("trop_grand", "message_invalide")
        assert code == 4400
        assert monde.fabrique.seances[-1].fermetures == 1
        assert not monde.place.occupee


def test_trames_de_20_et_40_ms_et_octet_impair(monde: Monde) -> None:
    """20 ms à 16 kHz font 640 octets, 40 ms en font 1280. L'octet en trop attend la trame suivante."""
    son = bytes(i % 251 for i in range(640 + 1280 + 640))
    with monde.echange() as ws:
        for debut, fin, attendu in ((0, 641, 640), (641, 1920, 1280), (1920, 2560, 640)):
            ws.send_bytes(son[debut:fin])
            assert len(ws.receive_bytes()) == 4 + attendu
        ws.send_bytes(b"\x07")  # un octet seul : rien à remettre
        ws.send_bytes(b"\x08")
        assert ws.receive_bytes()[4:] == b"\x07\x08"
        blocs = monde.fabrique.seances[0].blocs
        assert b"".join(blocs) == son + b"\x07\x08"
        assert [len(bloc) for bloc in blocs] == [640, 1280, 640, 2]


# --- un seul à la fois ---


def test_la_place_seule() -> None:
    temps = [100.0]
    place = Place(horloge=lambda: temps[0])
    assert place.duree_max_s == 7200
    assert place.reste_s() == 7200 and not place.occupee
    assert place.prendre()
    assert place.occupee and not place.prendre()
    temps[0] += 7199
    assert place.reste_s() == 1
    temps[0] += 5
    assert place.reste_s() == 0
    assert not place.prendre(), "la place ne se rend pas d'elle-même : la séance doit d'abord être fermée"
    place.rendre()
    assert place.prendre() and place.reste_s() == 7200


def test_un_seul_echange_a_la_fois(monde: Monde) -> None:
    with monde.echange() as premier:
        with monde.connecter(acces="acces-2") as second:
            ouvrir(second)
            erreur, code = refus(second)
        assert erreur == OCCUPE
        assert code == 4409
        assert len(monde.fabrique.seances) == 1
        pret(premier)  # le premier n'est pas coupé
        assert monde.fabrique.seances[0].fermetures == 0


def test_l_acces_se_verifie_avant_la_place(monde: Monde) -> None:
    with monde.echange():
        with monde.connecter(acces=None) as second:
            ouvrir(second)
            _, code = refus(second)
        assert code == 4403


def test_la_place_se_libere_apres_fermer(monde: Monde) -> None:
    with monde.echange() as ws:
        ws.send_text('{"type":"fermer"}')
        assert code_de_fermeture(ws) == 1000
        # Quand le client apprend la fermeture, la place est déjà rendue.
        assert not monde.place.occupee
    seance = monde.fabrique.seances[0]
    assert seance.fermetures == 1
    assert contrat.Fermer() not in seance.messages
    monde.un_autre_passe()


def test_la_place_se_libere_apres_une_coupure_brutale(monde: Monde) -> None:
    with monde.echange() as ws:
        ws.close(1006)
        monde.place_libre()
    assert monde.fabrique.seances[0].fermetures == 1
    monde.un_autre_passe()


def test_la_place_se_libere_apres_deux_heures(monde: Monde, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(serveur, "PAS_VEILLE_S", 0.005)
    temps = [0.0]
    monde.place.horloge = lambda: temps[0]
    with monde.echange() as ws:
        temps[0] = 7199.0
        time.sleep(0.05)
        pret(ws)
        temps[0] = 7200.0
        monde.place_libre()  # borné : sans veille, l'essai échoue au lieu d'attendre sans fin
        erreur, code = refus(ws)
        assert (erreur["code"], code) == ("duree_depassee", 1000)
    assert monde.fabrique.seances[0].fermetures == 1
    monde.un_autre_passe()


def test_la_place_n_est_rendue_qu_apres_fermer(monde: Monde) -> None:
    monde.fabrique.retenir_fermeture = True
    with monde.echange() as premier:
        premier.send_text('{"type":"fermer"}')
        assert monde.fabrique.seances[0].fermeture_commencee.wait(2)
        assert monde.place.occupee
        with monde.connecter() as second:
            ouvrir(second)
            erreur, _ = refus(second)
        assert erreur == OCCUPE
        monde.fabrique.retenir_fermeture = False
        assert code_de_fermeture(premier) == 1000
    assert not monde.place.occupee


# --- quoi qu'il arrive ---


def test_la_seance_qui_echoue_est_fermee_une_fois(monde: Monde, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    monde.fabrique.echec_son = True
    with monde.echange() as ws:
        ws.send_bytes(b"\x00\x00")
        erreur, code = refus(ws)
        assert (erreur["code"], code) == ("interne", 1011)
    assert monde.fabrique.seances[0].fermetures == 1
    assert not monde.place.occupee
    assert "RuntimeError" in caplog.text
    assert "secrète" not in caplog.text and "secrète" not in json.dumps(erreur, ensure_ascii=False)


@pytest.mark.parametrize("echec", [RuntimeError("phrase secrète"), asyncio.CancelledError()])
def test_la_fermeture_qui_echoue_rend_la_place(
    monde: Monde, caplog: pytest.LogCaptureFixture, echec: BaseException
) -> None:
    caplog.set_level(logging.DEBUG)
    monde.fabrique.echec_fermeture = echec
    with monde.echange() as ws:
        ws.send_text('{"type":"fermer"}')
        assert code_de_fermeture(ws) == 1000
    assert monde.fabrique.seances[0].fermetures == 1
    assert not monde.place.occupee
    assert "secrète" not in caplog.text


def test_la_fermeture_qui_ne_finit_pas_rend_la_place(monde: Monde, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(serveur, "DELAI_FERMETURE_S", 0.05)
    monde.fabrique.retenir_fermeture = True
    with monde.echange() as ws:
        ws.send_text('{"type":"fermer"}')
        assert code_de_fermeture(ws) == 1000
    assert monde.fabrique.seances[0].fermetures == 1
    assert not monde.place.occupee


def test_la_fabrique_qui_echoue_rend_la_place(monde: Monde) -> None:
    monde.fabrique.echec_fabrique = True
    with monde.connecter() as ws:
        ouvrir(ws)
        erreur, code = refus(ws)
    assert (erreur["code"], code) == ("interne", 1011)
    assert not monde.place.occupee


def test_apres_la_fin_les_envois_sont_ignores(monde: Monde) -> None:
    with monde.echange() as ws:
        ws.send_text('{"type":"fermer"}')
        assert code_de_fermeture(ws) == 1000
    sortie = monde.fabrique.seances[0].sortie
    monde.client.portal.call(sortie.son, 1, b"\x00\x00")
    monde.client.portal.call(functools.partial(sortie.message, "etat", etat="parle"))


# --- santé ---


def test_sante(monde: Monde) -> None:
    assert monde.client.get("/sante").json() == {"contrat": "voix/1", "occupee": False}
    with monde.echange():
        assert monde.client.get("/sante").json() == {"contrat": "voix/1", "occupee": True}
