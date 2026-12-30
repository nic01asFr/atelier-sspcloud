"""L'appel tenu malgré les coupures, essayé avec la fausse séance du voisin et une horloge tenue.

Le téléphone parle au serveur au niveau ASGI, dans la même boucle : rien n'attend pour de vrai.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import struct

import httpx
import pytest
from fastapi.testclient import TestClient
from test_echange import Temps, laisser_faire
from test_serveur import JETON, OCCUPE, Fabrique, Monde, ouvrir, refus

from atelier_voix import contrat, serveur, telephone

CLE = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"
APPEL = "appel-essai-1"
SON = b"\x01\x00" * 320  # 20 ms à 16 kHz
SILENCE = bytes(640)


def preuve(billet: str, appel: str = APPEL, cle: str = CLE) -> str:
    return telephone.preuve(base64.urlsafe_b64decode(cle + "="), appel, billet)


class Telephone:
    """Une liaison du téléphone. `muette` : ce qu'on lui envoie n'aboutit plus."""

    def __init__(self, app) -> None:
        self.arrivees: asyncio.Queue[dict] = asyncio.Queue()
        self.recus: list[dict | bytes] = []
        self.code: int | None = None
        self.muette = False
        self.arrivees.put_nowait({"type": "websocket.connect"})
        scope = {
            "type": "websocket",
            "path": "/telephone",
            "root_path": "",
            "scheme": "ws",
            "query_string": b"",
            "headers": [],
            "subprotocols": [],
        }
        self.tache = asyncio.create_task(app(scope, self.arrivees.get, self._envoi))

    async def _envoi(self, message: dict) -> None:
        if self.muette:
            await asyncio.Event().wait()
        if message["type"] == "websocket.close":
            self.code = message["code"]
        elif message["type"] == "websocket.send":
            son = message.get("bytes")
            self.recus.append(json.loads(message["text"]) if son is None else son)

    async def envoyer(self, donnee: dict | bytes | str) -> None:
        champ = "bytes" if isinstance(donnee, bytes) else "text"
        self.arrivees.put_nowait(
            {"type": "websocket.receive", champ: json.dumps(donnee) if isinstance(donnee, dict) else donnee}
        )
        await laisser_faire()

    async def ouvrir(self, **champs) -> None:
        message = {"type": "ouvrir", "mode": "conversation", "canal": "telephone", "cadence_sortie": 16000}
        await self.envoyer({**message, "appel": APPEL, **champs})

    async def partir(self, code: int = 1006) -> None:
        self.arrivees.put_nowait({"type": "websocket.disconnect", "code": code})
        await laisser_faire()

    @property
    def ouvert(self) -> dict:
        """Le premier message de la liaison, toujours."""
        assert self.recus[0]["type"] == "ouvert"
        return self.recus[0]

    @property
    def sons(self) -> list[tuple[int, bytes]]:
        return [(struct.unpack("<I", r[:4])[0], r[4:]) for r in self.recus if isinstance(r, bytes)]

    @property
    def duree_recue(self) -> float:
        return sum(len(pcm) for _, pcm in self.sons) / 32000


class Banc:
    def __init__(self) -> None:
        self.temps = Temps()
        self.fabrique = Fabrique()
        self.app = serveur.creer(self.fabrique, JETON, horloge=self.temps, dormir=self.temps.dormir)
        self.place = self.app.state.place
        self.liaisons: list[Telephone] = []
        self.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(self.app),
            base_url="http://voix.essai",
            headers={"Authorization": f"Bearer {JETON}", "X-Atelier-Acces": "acces-1"},
        )

    @property
    def seance(self):
        [seance] = self.fabrique.seances
        return seance

    async def demander(self, appel: str = APPEL, cle: str = CLE) -> httpx.Response:
        return await self.http.post("/appel", json={"appel": appel, "cle": cle})

    async def reserver(self) -> str:
        reponse = await self.demander()
        assert reponse.status_code == 200
        return reponse.json()["billet"]

    async def raccrocher(self, appel: str = APPEL) -> int:
        reponse = await self.http.delete(f"/appel/{appel}")
        await laisser_faire()
        return reponse.status_code

    async def relier(self, **champs) -> Telephone:
        ligne = Telephone(self.app)
        self.liaisons.append(ligne)
        await laisser_faire()
        if champs:
            await ligne.ouvrir(**champs)
        return ligne

    async def appeler(self) -> Telephone:
        """Un appel ouvert, sans aucun son encore."""
        billet = await self.reserver()
        ligne = await self.relier(billet=billet, preuve=preuve(billet))
        assert ligne.ouvert["generation"] == 1
        return ligne

    async def reprendre(self, ligne: Telephone) -> Telephone:
        return await self.relier(reprise=ligne.ouvert["reprise"])

    async def avancer(self, duree: float) -> None:
        await self.temps.avancer(duree)
        await laisser_faire()

    def dire(self, pcm: bytes, generation: int = 0) -> asyncio.Task:
        """Du son de la voix, à 24 kHz."""
        return asyncio.create_task(self.seance.sortie.son(generation, pcm))

    def fini(self, ligne: Telephone, code: int = 1000) -> None:
        assert ligne.code == code
        assert ligne.tache.done()
        assert not self.place.occupee
        assert all(seance.fermetures == 1 for seance in self.fabrique.seances)


def essai(scenario) -> None:
    async def jouer() -> None:
        banc = Banc()
        try:
            await asyncio.wait_for(scenario(banc), 20)
        finally:
            await banc.raccrocher()
            for ligne in banc.liaisons:
                ligne.tache.cancel()
            await asyncio.gather(*(ligne.tache for ligne in banc.liaisons), return_exceptions=True)
            await banc.http.aclose()
        await laisser_faire()
        assert not banc.place.occupee
        assert asyncio.all_tasks() == {asyncio.current_task()}, "aucune tâche ne reste"

    asyncio.run(jouer())


def test_vecteur_commun() -> None:
    assert preuve("billet_d_essai_0001") == "kAtpJsfMlW-uA4ZgA1_Jd8WMhFNmvtzqQZpU17Stedg"


# --- réserver ---


def test_qui_peut_reserver() -> None:
    async def scenario(banc) -> None:
        corps = {"appel": APPEL, "cle": CLE}
        for refuse in ({"Authorization": "Bearer autre"}, {"Authorization": ""}):
            assert (await banc.http.post("/appel", json=corps, headers=refuse)).status_code == 401
            assert (await banc.http.delete(f"/appel/{APPEL}", headers=refuse)).status_code == 401
        assert (await banc.http.post("/appel", json=corps, headers={"X-Atelier-Acces": " "})).status_code == 403
        assert not banc.place.occupee

    essai(scenario)


@pytest.mark.parametrize(
    "corps",
    [
        "pas du json",
        "[" * 5000,
        "[]",
        "{}",
        json.dumps({"appel": APPEL}),
        json.dumps({"appel": APPEL, "cle": CLE, "de": "x"}),
        json.dumps({"appel": "a b", "cle": CLE}),
        json.dumps({"appel": APPEL + "\n", "cle": CLE}),
        json.dumps({"appel": "a" * 65, "cle": CLE}),
        json.dumps({"appel": "", "cle": CLE}),
        json.dumps({"appel": 3, "cle": CLE}),
        json.dumps({"appel": APPEL, "cle": CLE + "="}),
        json.dumps({"appel": APPEL, "cle": CLE[:-1]}),
        json.dumps({"appel": APPEL, "cle": None}),
    ],
)
def test_un_corps_mal_forme(corps: str) -> None:
    async def scenario(banc) -> None:
        reponse = await banc.http.post("/appel", content=corps)
        assert reponse.status_code == 400
        assert CLE[:-1] not in reponse.text
        assert not banc.place.occupee

    essai(scenario)


def test_la_voix_n_est_qu_a_un_seul() -> None:
    async def scenario(banc) -> None:
        assert banc.place.prendre()  # un échange de la page
        assert (await banc.demander()).status_code == 409
        banc.place.rendre()
        await banc.reserver()
        assert (await banc.demander("un-autre")).status_code == 409
        assert (await banc.http.get("/sante")).json()["occupee"] is True

    essai(scenario)


def test_l_echange_de_la_page_est_refuse_pendant_une_reservation() -> None:
    fabrique = Fabrique()
    with TestClient(serveur.creer(fabrique, JETON)) as client:
        monde = Monde(client, fabrique)
        entetes = {"Authorization": f"Bearer {JETON}", "X-Atelier-Acces": "acces-1"}
        assert client.post("/appel", json={"appel": APPEL, "cle": CLE}, headers=entetes).status_code == 200
        with monde.connecter() as ws:
            ouvrir(ws)
            assert refus(ws) == (OCCUPE, 4409)
        assert client.delete(f"/appel/{APPEL}", headers=entetes).status_code == 204
        with monde.echange():
            assert client.post("/appel", json={"appel": APPEL, "cle": CLE}, headers=entetes).status_code == 409


def test_une_reservation_retombe_a_soixante_secondes() -> None:
    async def scenario(banc) -> None:
        billet = await banc.reserver()
        await banc.avancer(59.9)
        assert banc.place.occupee
        await banc.avancer(0.2)
        assert not banc.place.occupee
        ligne = await banc.relier(billet=billet, preuve=preuve(billet))
        assert ligne.code == 4401 and banc.fabrique.seances == []

    essai(scenario)


def test_redemander_remplace_le_billet() -> None:
    async def scenario(banc) -> None:
        ancien = await banc.reserver()
        await banc.avancer(50)
        billet = await banc.reserver()
        await banc.avancer(50)
        assert (await banc.relier(billet=ancien, preuve=preuve(ancien))).code == 4401
        ligne = await banc.relier(billet=billet, preuve=preuve(billet))
        assert ligne.ouvert
        assert (await banc.demander()).status_code == 409, "ouvert, il ne se redemande plus"

    essai(scenario)


def test_raccrocher() -> None:
    async def scenario(banc) -> None:
        assert await banc.raccrocher("inconnu") == 204
        ligne = await banc.appeler()
        assert await banc.raccrocher("inconnu") == 204
        assert ligne.code is None and banc.place.occupee
        assert await banc.raccrocher() == 204
        banc.fini(ligne)
        assert await banc.raccrocher() == 204
        await banc.reserver()
        assert await banc.raccrocher() == 204
        assert not banc.place.occupee

    essai(scenario)


# --- ouvrir ---


def test_ouvrir_un_appel() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        assert ligne.ouvert == {"type": "ouvert", "reprise": ligne.ouvert["reprise"], "generation": 1}
        assert len(ligne.ouvert["reprise"]) == 32
        assert banc.seance.ouverture == contrat.Ouvrir("conversation", "telephone", 16000)
        assert banc.seance.acces == "acces-1"

    essai(scenario)


def test_un_billet_ne_sert_qu_une_fois() -> None:
    async def scenario(banc) -> None:
        billet = await banc.reserver()
        ligne = await banc.relier(billet=billet, preuve=preuve(billet))
        encore = await banc.relier(billet=billet, preuve=preuve(billet))
        assert encore.code == 4401 and encore.recus == []
        assert ligne.code is None

    essai(scenario)


def test_les_refus_se_ressemblent_et_ne_consomment_rien() -> None:
    async def scenario(banc) -> None:
        assert (await banc.relier(billet="x", preuve="y")).code == 4401, "aucun appel réservé"
        billet = await banc.reserver()
        autre_cle = "B" + CLE[1:]
        for champs in (
            {"billet": billet, "preuve": preuve(billet, cle=autre_cle)},
            {"billet": billet, "preuve": ""},
            {"billet": "inconnu", "preuve": preuve("inconnu")},
            {"billet": billet, "preuve": preuve(billet, "un-autre"), "appel": "un-autre"},
            {"reprise": "inconnu"},
        ):
            ligne = await banc.relier(**champs)
            assert (ligne.code, ligne.recus) == (4401, [])
        ligne = await banc.relier(billet=billet, preuve=preuve(billet))
        assert ligne.ouvert["generation"] == 1

    essai(scenario)


@pytest.mark.parametrize(
    "champs",
    [
        {},
        {"billet": "b"},
        {"preuve": "p"},
        {"billet": "b", "preuve": "p", "reprise": "r"},
        {"billet": "b", "preuve": 3},
        {"billet": "é", "preuve": "p"},
        {"reprise": "\ud800"},
        {"reprise": "r", "mode": "dictee"},
        {"reprise": "r", "canal": "page"},
        {"reprise": "r", "cadence_sortie": 24000},
        {"reprise": "r", "appel": "a b"},
        {"reprise": "r", "appel": None},
        {"reprise": "r", "type": "couper"},
    ],
)
def test_une_ouverture_mal_formee(champs: dict) -> None:
    async def scenario(banc) -> None:
        await banc.reserver()
        ligne = await banc.relier()
        await ligne.ouvrir(**champs)
        assert (ligne.code, ligne.recus) == (4400, [])

    essai(scenario)


@pytest.mark.parametrize("premier", [b"\0\0", "pas du json"])
def test_rien_avant_ouvrir(premier) -> None:
    async def scenario(banc) -> None:
        ligne = await banc.relier()
        await ligne.envoyer(premier)
        assert ligne.code == 4400

    essai(scenario)


def test_dix_secondes_pour_le_premier_message() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.relier()
        await banc.avancer(9.9)
        assert ligne.code is None
        await banc.avancer(0.2)
        assert ligne.code == 4400 and ligne.tache.done()

    essai(scenario)


def test_huit_inconnus_au_plus() -> None:
    async def scenario(banc) -> None:
        inconnus = [await banc.relier() for _ in range(8)]
        neuvieme = await banc.relier()
        assert [inconnu.code for inconnu in [*inconnus, neuvieme]] == [1013] + [None] * 8
        ligne = await banc.appeler()  # ouvert, il n'est plus un inconnu
        assert [inconnu.code for inconnu in inconnus] == [1013] * 2 + [None] * 6
        await banc.relier()
        assert ligne.code is None and inconnus[2].code is None

    essai(scenario)


def test_des_liaisons_muettes_n_empechent_pas_une_reprise() -> None:
    """N'importe qui peut en ouvrir : elles cèdent leur tour au téléphone, qui parle dès l'ouverture."""

    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.partir()
        for _ in range(20):
            await banc.relier()
        assert (await banc.reprendre(ligne)).ouvert["generation"] == 2

    essai(scenario)


# --- le son qui arrive, l'accueil et les échéances ---


def test_quarante_cinq_secondes_pour_le_premier_son() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await banc.avancer(44.9)
        assert ligne.code is None
        await banc.avancer(0.2)
        banc.fini(ligne)

    essai(scenario)


def test_le_son_va_a_la_seance() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.envoyer(SON[:-1])
        await ligne.envoyer(SON[-1:] + SON)
        assert b"".join(banc.seance.blocs) == SON + SON
        await ligne.envoyer({"type": "couper"})
        await ligne.envoyer({"type": "nouveau"})
        assert banc.seance.messages == [contrat.Couper()] and ligne.code is None

    essai(scenario)


def test_l_accueil_au_premier_son_non_nul() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await banc.avancer(20)
        assert banc.seance.accueils == 0
        await ligne.envoyer(SILENCE)
        assert banc.seance.accueils == 0
        await ligne.envoyer(SON)
        assert banc.seance.accueils == 1
        await ligne.envoyer(SON)
        await banc.avancer(10)
        assert banc.seance.accueils == 1

    essai(scenario)


def test_l_accueil_six_secondes_apres_un_silence() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.envoyer(SILENCE)
        await banc.avancer(5.9)
        assert banc.seance.accueils == 0
        await banc.avancer(0.2)
        assert banc.seance.accueils == 1
        await ligne.partir()
        reprise = await banc.reprendre(ligne)
        await reprise.envoyer(SON)
        assert banc.seance.accueils == 1

    essai(scenario)


def test_trente_minutes_depuis_la_premiere_trame() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await banc.avancer(30)
        await ligne.envoyer(SON)
        await banc.avancer(29 * 60 - 1)
        assert banc.seance.prevenances == 0
        await banc.avancer(2)
        assert banc.seance.prevenances == 1
        await banc.avancer(58)
        assert banc.seance.prevenances == 1 and ligne.code is None
        await banc.avancer(2)
        banc.fini(ligne)

    essai(scenario)


# --- couper et reprendre ---


def test_reprendre_a_neuf_secondes() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.envoyer(SON)
        await ligne.partir()
        assert ligne.tache.done()
        await banc.avancer(9)
        reprise = await banc.reprendre(ligne)
        assert reprise.ouvert["generation"] > ligne.ouvert["generation"]
        assert reprise.ouvert["reprise"] != ligne.ouvert["reprise"]
        await reprise.envoyer(SON)
        await banc.avancer(20)
        assert banc.seance.blocs == [SON, SON] and banc.seance.fermetures == 0

    essai(scenario)


@pytest.mark.parametrize("code", [1001, 1005, 1006, 1011])
def test_a_onze_secondes_c_est_fini(code: int) -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.partir(code)
        await banc.avancer(9.9)
        assert banc.place.occupee
        await banc.avancer(1.1)
        assert not banc.place.occupee and banc.seance.fermetures == 1
        assert (await banc.reprendre(ligne)).code == 4401

    essai(scenario)


def test_une_reprise_a_l_echeance_est_refusee_meme_avant_la_fin() -> None:
    """L'horloge a passé dix secondes, mais la fin n'a pas encore été constatée."""

    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.partir()
        banc.temps.instant += 10
        assert (await banc.reprendre(ligne)).code == 4401

    essai(scenario)


def test_l_ancien_jeton_vaut_jusqu_a_la_premiere_trame() -> None:
    async def scenario(banc) -> None:
        premiere = await banc.appeler()
        await premiere.partir()
        perdue = await banc.reprendre(premiere)  # sa réponse s'est peut-être perdue en route
        await perdue.partir()
        reprise = await banc.reprendre(premiere)
        assert reprise.ouvert["generation"] == 3
        await reprise.envoyer(SON)
        await reprise.partir()
        assert (await banc.reprendre(premiere)).code == 4401
        assert (await banc.reprendre(perdue)).code == 4401
        assert (await banc.reprendre(reprise)).ouvert["generation"] == 4

    essai(scenario)


def test_reprendre_pendant_que_l_ancienne_est_crue_vivante() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.envoyer(SON)
        ligne.muette = True
        phrase = banc.dire(bytes(4800))  # 100 ms : l'envoi reste bloqué sur l'ancienne
        await laisser_faire()
        reprise = await banc.reprendre(ligne)
        assert reprise.ouvert["generation"] == 2, "sans attendre l'envoi bloqué"
        await phrase
        assert {generation for generation, _ in reprise.sons} == {2}
        assert reprise.duree_recue == pytest.approx(0.1, abs=0.001)
        await ligne.envoyer(SON + SON)
        await ligne.partir(1000)
        assert banc.seance.blocs == [SON], "l'ancienne n'est plus lue"
        await banc.avancer(20)
        assert reprise.code is None and banc.place.occupee

    essai(scenario)


def test_l_ancienne_liaison_est_fermee_en_1001() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        reprise = await banc.reprendre(ligne)
        assert ligne.code == 1001 and ligne.tache.done()
        assert reprise.code is None

    essai(scenario)


def test_deux_liaisons_ne_remettent_jamais_ensemble() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        banc.fabrique.bloquer_son = True
        await ligne.envoyer(SON)
        assert banc.seance.son_bloque.is_set()
        banc.fabrique.bloquer_son = False
        reprise = await banc.reprendre(ligne)
        await reprise.envoyer(SON)
        assert banc.seance.blocs == [], "le premier bloc est encore en main"
        assert await banc.raccrocher() == 204
        banc.fini(reprise)
        assert banc.seance.son_annule_avant_fermeture

    essai(scenario)


def test_un_envoi_qui_n_aboutit_pas_en_deux_secondes_est_une_coupure() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        ligne.muette = True
        envoi = asyncio.create_task(banc.seance.sortie.message("etat", etat="parle"))
        await banc.avancer(1.9)
        assert not envoi.done()
        await banc.avancer(0.2)
        assert envoi.done()
        await banc.avancer(9.8)
        assert banc.place.occupee
        await banc.avancer(0.2)
        assert not banc.place.occupee, "dix secondes après la coupure constatée"
        assert ligne.tache.done()

    essai(scenario)


def test_les_messages_d_une_coupure_sont_perdus() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.partir()
        await banc.seance.sortie.message("etat", etat="parle")
        reprise = await banc.reprendre(ligne)
        await banc.seance.sortie.message("etat", etat="ecoute")
        assert reprise.recus[1:] == [{"type": "etat", "etat": "ecoute"}]

    essai(scenario)


# --- le son qui part ---


def test_les_generations_sont_traduites() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        sortie = banc.seance.sortie
        await sortie.message("vider", generation=1)
        assert ligne.recus[-1] == {"type": "vider", "generation": 2}
        await ligne.partir()
        await sortie.message("vider", generation=2)  # perdu, mais la reprise en tient compte
        reprise = await banc.reprendre(ligne)
        assert reprise.ouvert["generation"] == 4
        await banc.dire(bytes(960), 2)
        assert reprise.sons[0][0] == 4
        await reprise.envoyer({"type": "joue", "actif": True, "generation": 2})  # d'avant la reprise
        await reprise.envoyer({"type": "joue", "actif": True, "generation": 0})
        await reprise.envoyer({"type": "joue", "actif": True, "generation": 4})
        assert banc.seance.messages == [contrat.Joue(True, 2)]

    essai(scenario)


def test_deux_cents_millisecondes_d_avance() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        depart = banc.temps.instant
        phrase = banc.dire(bytes(48000))  # une seconde
        await laisser_faire()
        for _ in range(40):
            avance = ligne.duree_recue - (banc.temps.instant - depart)
            assert avance <= 0.2001
            assert avance >= 0.15 or ligne.duree_recue > 0.99
            await banc.avancer(0.02)
        assert phrase.done() and ligne.duree_recue == pytest.approx(1, abs=0.001)
        assert all(20 * 32 <= len(pcm) <= 40 * 32 for _, pcm in ligne.sons)

    essai(scenario)


def test_vider_rend_l_avance() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        phrase = banc.dire(bytes(48000))
        await laisser_faire()
        assert ligne.duree_recue == pytest.approx(0.2, abs=0.041)
        phrase.cancel()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert phrase.cancelled(), "l'annulation est immédiate"
        await banc.seance.sortie.message("vider", generation=1)
        await banc.dire(bytes(4800), 1)
        assert [generation for generation, _ in ligne.sons][-1] == 2

    essai(scenario)


def test_la_phrase_reprend_apres_la_coupure() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        phrase = banc.dire(bytes(48000))
        await banc.avancer(0.3)
        await ligne.partir()
        deja = ligne.duree_recue
        await banc.avancer(5)
        assert not phrase.done()
        reprise = await banc.reprendre(ligne)
        await banc.avancer(1)
        assert phrase.done()
        assert {generation for generation, _ in ligne.sons} == {1}
        assert {generation for generation, _ in reprise.sons} == {2}
        assert reprise.duree_recue == pytest.approx(1 - deja, abs=0.001)

    essai(scenario)


def test_l_annulation_est_immediate_pendant_une_coupure() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.partir()
        phrase = banc.dire(bytes(4800))
        await laisser_faire()
        phrase.cancel()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert phrase.cancelled()

    essai(scenario)


# --- toutes les fins ---


async def par_fermer(banc, ligne) -> None:
    await ligne.envoyer({"type": "fermer"})


async def par_1000(banc, ligne) -> None:
    await ligne.partir(1000)


async def par_la_seance(banc, ligne) -> None:
    await banc.seance.sortie.terminer()


async def par_une_panne(banc, ligne) -> None:
    banc.fabrique.echec_son = RuntimeError("phrase secrète")
    await ligne.envoyer(SON)


async def par_une_annulation(banc, ligne) -> None:
    banc.fabrique.echec_son = asyncio.CancelledError()
    await ligne.envoyer(SON)


@pytest.mark.parametrize("fin", [par_fermer, par_1000, par_la_seance, par_une_panne, par_une_annulation])
def test_finir_en_1000(fin, caplog: pytest.LogCaptureFixture) -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.envoyer(SON)
        await fin(banc, ligne)
        await laisser_faire()
        banc.fini(ligne)
        assert (await banc.reprendre(ligne)).code == 4401
        await banc.reserver()

    essai(scenario)
    assert "secrète" not in caplog.text


@pytest.mark.parametrize("mauvais", ["pas du json", '{"type":"joue"}', bytes(64 * 1024 + 1)])
def test_un_message_mal_forme_finit_en_4400(mauvais) -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        await ligne.envoyer(mauvais)
        banc.fini(ligne, 4400)

    essai(scenario)


def test_une_seance_qui_ne_se_cree_pas_finit_en_1000() -> None:
    async def scenario(banc) -> None:
        banc.fabrique.echec_fabrique = True
        ligne = await banc.appeler()
        banc.fini(ligne)

    essai(scenario)


def test_la_fin_n_attend_pas_une_liaison_morte() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        ligne.muette = True
        envoi = asyncio.create_task(banc.seance.sortie.message("etat", etat="parle"))
        await laisser_faire()
        assert await banc.raccrocher() == 204
        assert not banc.place.occupee and banc.seance.fermetures == 1
        await envoi
        await banc.avancer(2.1)
        assert ligne.tache.done(), "la fermeture qui bloque est abandonnée"

    essai(scenario)


def test_la_place_se_rend_apres_la_seance_et_avant_la_liaison() -> None:
    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        banc.fabrique.retenir_fermeture = True
        await ligne.envoyer({"type": "fermer"})
        assert banc.seance.fermetures == 1
        assert banc.place.occupee and ligne.code is None
        assert (await banc.reprendre(ligne)).code == 4401
        banc.fabrique.retenir_fermeture = False
        for _ in range(100):
            if ligne.code is not None:
                break
            await asyncio.sleep(0.005)
        await laisser_faire()
        banc.fini(ligne)

    essai(scenario)


def test_une_seance_qui_ne_se_ferme_pas_rend_la_place(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(serveur, "DELAI_FERMETURE_S", 0.02)

    async def scenario(banc) -> None:
        ligne = await banc.appeler()
        banc.fabrique.retenir_fermeture = True
        await ligne.envoyer({"type": "fermer"})
        await asyncio.wait({ligne.tache}, timeout=1)
        banc.fini(ligne)

    essai(scenario)


def test_ni_secret_ni_texte_au_journal(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    secrets = [CLE, "acces-1", JETON, "phrase secrète"]

    async def scenario(banc) -> None:
        billet = await banc.reserver()
        faux = await banc.relier(billet=billet, preuve="fausse-preuve")
        assert faux.code == 4401
        ligne = await banc.relier(billet=billet, preuve=preuve(billet))
        await ligne.partir()
        reprise = await banc.reprendre(ligne)
        secrets.extend([billet, preuve(billet), "fausse-preuve", ligne.ouvert["reprise"], reprise.ouvert["reprise"]])
        await par_une_panne(banc, reprise)
        banc.fini(reprise)

    essai(scenario)
    assert "RuntimeError" in caplog.text
    assert not [secret for secret in secrets if secret in caplog.text]
