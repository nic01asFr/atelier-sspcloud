"""Le serveur qui tient l'échange, essayé avec une fausse séance."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import struct
import threading
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from atelier_voix import contrat, serveur
from atelier_voix.bouche import Bouche
from atelier_voix.cadence import Vers16k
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
        self.accueils = self.prevenances = 0
        self.fermetures = 0
        self.fermeture_commencee = threading.Event()
        self.son_bloque = threading.Event()
        self.son_annule = False
        self.son_annule_avant_fermeture = False
        self.taches: list[asyncio.Task[None]] = []

    def en_fond(self, coroutine) -> None:
        self.taches.append(asyncio.get_running_loop().create_task(coroutine))

    async def recevoir_son(self, pcm: bytes) -> None:
        if self.consignes.bloquer_son:
            self.son_bloque.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.son_annule = True
                while self.consignes.ignorer_l_annulation:
                    await asyncio.sleep(0.005)
                raise
        if self.consignes.echec_son:
            raise self.consignes.echec_son
        self.blocs.append(pcm)
        if self.consignes.terminer_au_son:
            await self.sortie.terminer()
            return
        await self.sortie.son(0, pcm)

    async def recevoir(self, message: contrat.Message) -> None:
        self.messages.append(message)
        await self.sortie.message("etat", etat="ecoute")

    def accueillir(self) -> None:
        self.accueils += 1

    def prevenir_de_la_fin(self) -> None:
        self.prevenances += 1

    async def fermer(self) -> None:
        self.fermetures += 1
        self.son_annule_avant_fermeture = self.son_annule
        self.fermeture_commencee.set()
        while self.consignes.retenir_fermeture:
            await asyncio.sleep(0.005)
        if self.consignes.echec_fermeture:
            raise self.consignes.echec_fermeture


class Fabrique:
    def __init__(self) -> None:
        self.seances: list[FausseSeance] = []
        self.echec_fabrique = False
        self.echec_son: BaseException | None = None
        self.echec_fermeture: BaseException | None = None
        self.retenir_fermeture = False
        self.bloquer_son = False
        self.ignorer_l_annulation = False
        self.terminer_d_emblee = False
        self.terminer_au_son = False

    def __call__(self, ouverture: contrat.Ouvrir, acces: str, sortie: serveur.Sortie) -> FausseSeance:
        if self.echec_fabrique:
            raise RuntimeError("moteur absent")
        seance = FausseSeance(ouverture, acces, sortie, self)
        self.seances.append(seance)
        if self.terminer_d_emblee:
            seance.en_fond(sortie.terminer())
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

    def seance_fermee(self) -> FausseSeance:
        """Attend deux secondes au plus que la séance soit fermée et la place rendue."""
        limite = time.monotonic() + 2
        while not (self.fabrique.seances and self.fabrique.seances[-1].fermeture_commencee.is_set()):
            assert time.monotonic() < limite, "la séance n'a pas été fermée"
            time.sleep(0.005)
        self.place_libre()
        return self.fabrique.seances[-1]

    def un_autre_passe(self) -> None:
        with self.echange() as ws:
            ws.send_text('{"type":"fermer"}')
            assert code_de_fermeture(ws) == 1000


def ouvrir(ws, mode: str = "conversation", canal: str = "page", cadence: int = 24000) -> None:
    ws.send_text(json.dumps({"type": "ouvrir", "mode": mode, "canal": canal, "cadence_sortie": cadence}))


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


def test_les_blancs_autour_du_jeton_configure_ne_comptent_pas() -> None:
    """Un secret monté depuis un fichier finit souvent par un retour à la ligne."""
    fabrique = Fabrique()
    with TestClient(serveur.creer(fabrique, f" {JETON}\n")) as client:
        with Monde(client, fabrique).echange():
            assert len(fabrique.seances) == 1
    with pytest.raises(ValueError):
        serveur.creer(fabrique, " \n")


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


def test_au_telephone_le_son_sort_a_16_khz(monde: Monde) -> None:
    with monde.connecter() as ws:
        ouvrir(ws, canal="telephone", cadence=16000)
        pret(ws)
        for _ in range(3):
            ws.send_bytes(b"\x00\x10" * 480)  # la fausse séance le rend comme un son à 24 kHz
            trame = ws.receive_bytes()
            assert trame[:4] == bytes(4) and len(trame) == 4 + 2 * 320


def test_messages_inconnus_ou_trop_grands(monde: Monde) -> None:
    with monde.echange() as ws:
        ws.send_text('{"type":"image","donnees":"x"}')
        pret(ws)  # ignoré : l'échange continue
        ws.send_bytes(bytes(64 * 1024))  # juste à la limite
        recu = 0
        while recu < 64 * 1024:  # rendu en trames de 40 ms au plus
            recu += len(ws.receive_bytes()) - 4
        assert recu == 64 * 1024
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


@pytest.mark.parametrize("echec", [RuntimeError("phrase secrète"), asyncio.CancelledError("phrase secrète")])
def test_la_seance_qui_echoue_est_fermee_une_fois(
    monde: Monde, caplog: pytest.LogCaptureFixture, echec: BaseException
) -> None:
    """Une annulation venue de la séance est un échec aussi, pas une fin normale."""
    caplog.set_level(logging.DEBUG)
    monde.fabrique.echec_son = echec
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


# --- la séance met fin à l'échange ---


async def retirer_l_acces(seance: FausseSeance) -> None:
    await seance.sortie.message("erreur", code="acces_retire", phrase="La conversation n'est plus accessible")
    await seance.sortie.terminer()


def test_la_seance_termine_depuis_une_tache_de_fond(monde: Monde) -> None:
    with monde.echange() as ws:
        seance = monde.fabrique.seances[0]

        async def lancer() -> None:
            seance.en_fond(retirer_l_acces(seance))

        monde.client.portal.call(lancer)  # rien n'arrive du client pendant ce temps
        assert monde.seance_fermee() is seance
        # L'erreur envoyée juste avant part avant la fermeture.
        assert ws.receive_json()["code"] == "acces_retire"
        assert code_de_fermeture(ws) == 1000
    assert seance.fermetures == 1
    monde.un_autre_passe()


def test_terminer_deux_fois_ou_trop_tard_est_sans_effet(monde: Monde) -> None:
    with monde.echange() as ws:
        seance = monde.fabrique.seances[0]

        async def deux_fois() -> None:
            await asyncio.gather(seance.sortie.terminer(), seance.sortie.terminer())

        monde.client.portal.call(deux_fois)
        monde.seance_fermee()
        assert code_de_fermeture(ws) == 1000
    assert seance.fermetures == 1

    with monde.echange() as ws:
        monde.client.portal.call(seance.sortie.terminer)  # la sortie de l'échange précédent
        time.sleep(0.05)
        pret(ws)
        assert monde.fabrique.seances[1].fermetures == 0


def test_terminer_pendant_que_le_son_est_bloque(monde: Monde) -> None:
    monde.fabrique.bloquer_son = True
    with monde.echange() as ws:
        ws.send_bytes(b"\x00\x00")
        seance = monde.fabrique.seances[0]
        assert seance.son_bloque.wait(2)
        monde.client.portal.call(seance.sortie.terminer)
        monde.seance_fermee()
        assert code_de_fermeture(ws) == 1000
    assert seance.fermetures == 1
    assert seance.son_annule_avant_fermeture, "la séance ne doit pas être fermée pendant qu'elle reçoit"


def test_une_seance_sourde_a_l_annulation_ne_retient_pas_la_place(
    monde: Monde, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(serveur, "DELAI_ANNULATION_S", 0.05)
    monde.fabrique.bloquer_son = monde.fabrique.ignorer_l_annulation = True
    with monde.echange() as ws:
        ws.send_bytes(b"\x00\x00")
        seance = monde.fabrique.seances[0]
        assert seance.son_bloque.wait(2)
        monde.client.portal.call(seance.sortie.terminer)
        try:
            monde.seance_fermee()
            assert code_de_fermeture(ws) == 1000
        finally:
            monde.fabrique.ignorer_l_annulation = False
    assert seance.fermetures == 1


def jouer_sans_ceder(app, *trames: bytes, envoi_bloque: bool = False) -> list[dict]:
    """Un échange au niveau ASGI, tout déjà en file : `receive` rend sans céder la main, comme sous uvicorn.

    Le client d'essai, lui, la cède à chaque lecture et laisserait la fin arriver à temps de toute façon.
    """
    ouverture = json.dumps({"type": "ouvrir", "mode": "conversation", "canal": "page", "cadence_sortie": 24000})
    arrivees = [{"type": "websocket.connect"}, {"type": "websocket.receive", "text": ouverture}]
    arrivees += [{"type": "websocket.receive", "bytes": trame} for trame in trames]
    envoyes: list[dict] = []
    scope = {
        "type": "websocket",
        "path": "/echange",
        "root_path": "",
        "scheme": "ws",
        "query_string": b"",
        "headers": [(b"authorization", f"Bearer {JETON}".encode()), (b"x-atelier-acces", b"acces-1")],
        "subprotocols": [],
    }

    async def receive() -> dict:
        if not arrivees:
            await asyncio.Event().wait()
        return arrivees.pop(0)

    async def send(message: dict) -> None:
        if envoi_bloque and message["type"] == "websocket.send":
            await asyncio.Event().wait()
        envoyes.append(message)

    async def jouer() -> None:
        if not envoi_bloque:
            await asyncio.wait_for(app(scope, receive, send), 2)
            return
        echange = asyncio.create_task(app(scope, receive, send))
        try:
            for _ in range(200):
                if app.state.place.occupee:
                    break
                await asyncio.sleep(0)
            else:
                raise AssertionError("l'échange n'a pas pris la place")
            for _ in range(400):
                if not app.state.place.occupee:
                    return
                await asyncio.sleep(0.001)
            raise AssertionError("la place n'a pas été rendue")
        finally:
            echange.cancel()
            await asyncio.wait([echange])

    asyncio.run(jouer())
    return envoyes


@pytest.mark.parametrize(
    "consigne, remis",
    [
        ("terminer_d_emblee", []),  # la fabrique, synchrone, passe par une tâche
        ("terminer_au_son", [b"\x01\x00"]),
    ],
)
def test_apres_terminer_rien_n_est_plus_remis_a_la_seance(consigne: str, remis: list[bytes]) -> None:
    """Même ce qui attendait déjà d'être lu."""
    fabrique = Fabrique()
    setattr(fabrique, consigne, True)
    app = serveur.creer(fabrique, JETON)
    envoyes = jouer_sans_ceder(app, b"\x01\x00", b"\x02\x00")
    assert envoyes[-1]["type"] == "websocket.close" and envoyes[-1]["code"] == 1000
    [seance] = fabrique.seances
    assert seance.blocs == remis
    assert seance.fermetures == 1
    assert not app.state.place.occupee


@pytest.mark.parametrize("echec", [RuntimeError("panne"), contrat.Refus("refuse", "Refusé.")])
def test_un_client_qui_ne_lit_plus_ne_retient_pas_la_place(echec: Exception) -> None:
    """L'erreur à lui dire reste bloquée : la séance est fermée et la place rendue sans l'attendre."""
    fabrique = Fabrique()
    fabrique.echec_son = echec
    jouer_sans_ceder(serveur.creer(fabrique, JETON), b"\x01\x00", envoi_bloque=True)
    assert fabrique.seances[0].fermetures == 1


# --- santé ---


def test_sante(monde: Monde) -> None:
    assert monde.client.get("/sante").json() == {"contrat": "voix/1", "occupee": False}
    with monde.echange():
        assert monde.client.get("/sante").json() == {"contrat": "voix/1", "occupee": True}


# --- le son sorti, en trames ---


class FauxWebSocket:
    """Envoie sans jamais céder la main, comme un client qui suit."""

    def __init__(self) -> None:
        self.sons: list[bytes] = []
        self.textes: list[str] = []
        self.au_son = None  # ce qui arrive à la n-ième trame

    async def send_bytes(self, donnee: bytes) -> None:
        self.sons.append(donnee)
        if self.au_son is not None:
            self.au_son(len(self.sons))

    async def send_text(self, texte: str) -> None:
        self.textes.append(texte)


def un_son(duree_ms: int) -> bytes:
    """À 24 kHz, la cadence de la voix."""
    return bytes(i % 251 for i in range(48 * duree_ms))


def envoyer_le_son(cadence: int, pcm: bytes) -> list[bytes]:
    client = FauxWebSocket()
    sortie = serveur._SortieWebSocket(client)
    sortie.cadence(cadence)
    asyncio.run(sortie.son(3, pcm))
    assert all(trame[:4] == struct.pack("<I", 3) for trame in client.sons)
    return [trame[4:] for trame in client.sons]


@pytest.mark.parametrize("duree_ms", [45, 80, 625])
@pytest.mark.parametrize("cadence", [24000, 16000])
def test_le_son_sort_en_trames_de_20_a_40_ms(cadence: int, duree_ms: int) -> None:
    pcm = un_son(duree_ms)
    trames = envoyer_le_son(cadence, pcm)
    par_ms = cadence // 1000 * 2
    assert all(20 * par_ms <= len(trame) <= 40 * par_ms and len(trame) % 2 == 0 for trame in trames)
    assert b"".join(trames) == (Vers16k().passer(pcm) if cadence == 16000 else pcm)


def test_un_reste_plus_court_que_20_ms_part_quand_meme() -> None:
    assert envoyer_le_son(24000, un_son(5)) == [un_son(5)]


def test_une_coupure_de_parole_arrete_les_trames_suivantes() -> None:
    class GrosBloc:
        en_panne = False

        async def dire(self, texte: str):
            yield un_son(625)

    async def jouer() -> None:
        client = FauxWebSocket()
        bouche = Bouche(GrosBloc(), serveur._SortieWebSocket(client))
        coupures: list[asyncio.Task[None]] = []

        def au_son(rang: int) -> None:
            if rang == 3:
                coupures.append(asyncio.create_task(bouche.couper("tout")))

        client.au_son = au_son
        bouche.dire("Une longue phrase.", "reponse")
        for _ in range(100):
            await asyncio.sleep(0)
        await coupures[0]
        await bouche.fermer()
        assert len(client.sons) == 3, "rien de la phrase coupée ne part ensuite"
        assert json.loads(client.textes[-1]) == {"type": "vider", "generation": 1}

    asyncio.run(jouer())


def test_sante_dit_la_voix_en_panne() -> None:
    panne = [False]
    with TestClient(serveur.creer(Fabrique(), JETON, en_panne=lambda: panne[0])) as client:
        assert client.get("/sante").status_code == 200
        panne[0] = True
        reponse = client.get("/sante")
        assert reponse.status_code == 503
        assert reponse.json() == {"contrat": "voix/1", "occupee": False}
