"""L'appel téléphonique : `POST /appel`, `DELETE /appel/{appel}` et `WS /telephone`.

L'Atelier réserve la voix pour un appel et reçoit un billet ; le téléphone ouvre avec ce billet et la preuve qu'il
connaît la clé. Une seule tâche mène l'appel, de la réservation à la fin. Les liaisons se succèdent au gré du réseau :
elles ne font que lire et remettre, et la séance leur survit.

Aucun envoi n'est attendu par qui mène : une liaison morte peut le retenir. Ni clé, ni billet, ni preuve, ni jeton de
reprise ne va au journal ou dans une réponse d'erreur.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Request, Response, WebSocket
from fastapi.responses import JSONResponse

from . import contrat, serveur
from .cadence import Vers16k
from .place import Place

INCONNUS_MAX = 8  # liaisons dont on attend encore le premier message
RESERVATION_S = 60.0
PREMIER_SON_S = 45.0  # depuis l'ouverture
REPRISE_S = 10.0  # depuis la coupure
ENVOI_S = 2.0
ACCUEIL_REPLI_S = 6.0  # depuis la première trame, comme les deux suivantes
PREVENIR_S = 29 * 60.0
DUREE_MAX_S = 30 * 60.0
AVANCE_S = 0.2  # le son envoyé avant d'être entendu
RACCROCHER_S = 2.0  # ce que `DELETE` attend de la fin : l'Atelier, lui, attend trois secondes
ARRIVEES_MAX = 50  # au-delà, la séance ne suit plus et la lecture attend

CADENCE = 16000
FERME_REMPLACEE = 1001
FERME_COMPLET = 1013

_CLE = re.compile(r"[A-Za-z0-9_-]{43}")  # 32 octets

Dormir = Callable[[float], Awaitable[None]]


def preuve(cle: bytes, appel: str, billet: str) -> str:
    empreinte = hmac.digest(cle, f"{contrat.VERSION}|{appel}|{billet}".encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(empreinte).decode().rstrip("=")


def routes(appels: Appels, jeton: str) -> APIRouter:
    """Les deux premières sont à l'Atelier, avec le jeton du service ; la dernière est publique."""
    routeur = APIRouter()

    @routeur.post("/appel")
    async def reserver(request: Request) -> Response:
        if not serveur.jeton_valide(request.headers.get("authorization"), jeton):
            return Response(status_code=401)
        acces = request.headers.get("x-atelier-acces", "").strip()
        if not acces:
            return Response(status_code=403)
        demande = _lire_la_demande(await request.body())
        if demande is None:
            return Response(status_code=400)
        billet = appels.reserver(*demande, acces)
        return Response(status_code=409) if billet is None else JSONResponse({"billet": billet})

    @routeur.delete("/appel/{appel}")
    async def raccrocher(appel: str, request: Request) -> Response:
        if not serveur.jeton_valide(request.headers.get("authorization"), jeton):
            return Response(status_code=401)
        await appels.raccrocher(appel)
        return Response(status_code=204)

    @routeur.websocket("/telephone")
    async def telephone(websocket: WebSocket) -> None:
        await appels.repondre(websocket)

    return routeur


def _lire_la_demande(corps: bytes) -> tuple[str, bytes] | None:
    """L'appel et la clé, ou None si le corps n'est pas exactement cela."""
    try:
        objet = json.loads(corps)
    except (ValueError, RecursionError):
        return None
    if not isinstance(objet, dict) or objet.keys() != {"appel", "cle"}:
        return None
    appel, cle = objet["appel"], objet["cle"]
    if not isinstance(appel, str) or not contrat.APPEL.fullmatch(appel):
        return None
    if not isinstance(cle, str) or not _CLE.fullmatch(cle):
        return None
    return appel, base64.urlsafe_b64decode(cle + "=")


async def _borner(travail: Awaitable[Any], *limites: Awaitable[Any]) -> Any | None:
    """Ce que rend `travail`, ou None si une limite arrive avant : il est alors annulé, sans l'attendre."""
    taches = [asyncio.ensure_future(attente) for attente in (travail, *limites)]
    try:
        await asyncio.wait(taches, return_when=asyncio.FIRST_COMPLETED)
        return taches[0].result() if taches[0].done() else None
    finally:
        for tache in taches:
            tache.cancel()
            tache.add_done_callback(serveur.lire_l_echec)


class Appels:
    """L'appel en cours, s'il y en a un, et ceux qui frappent à la porte."""

    def __init__(
        self, fabrique: serveur.Fabrique, place: Place, *, horloge: Callable[[], float], dormir: Dormir
    ) -> None:
        self._fabrique = fabrique
        self._place = place
        self._horloge = horloge
        self._dormir = dormir
        self._appel: Appel | None = None
        self._inconnus: list[_Liaison] = []  # de la plus ancienne à la plus récente

    def reserver(self, id: str, cle: bytes, acces: str) -> str | None:
        """Le billet, ou None si la voix est prise."""
        if self._appel is None or self._appel.id != id or not self._appel.a_ouvrir:
            if not self._place.prendre():
                return None
            self._appel = Appel(id, self._fabrique, self._place, self._horloge, self._dormir)
            self._appel.tache.add_done_callback(self._oublier)
        return self._appel.reserver(cle, acces)

    def _oublier(self, tache: asyncio.Task[None]) -> None:
        if self._appel is not None and self._appel.tache is tache:
            self._appel = None

    async def raccrocher(self, id: str) -> None:
        appel = self._appel
        if appel is not None and appel.id == id:
            appel.finir(serveur.FERME_NORMAL)
            await asyncio.wait({appel.tache}, timeout=RACCROCHER_S)

    async def repondre(self, websocket: WebSocket) -> None:
        await websocket.accept()
        liaison = _Liaison(websocket, self._dormir)
        await liaison.fermer(await self._servir(liaison))

    async def _servir(self, liaison: _Liaison) -> int:
        """Rend le code de fermeture."""
        if len(self._inconnus) >= INCONNUS_MAX:
            # La plus ancienne, et non celle-ci : le téléphone parle dès l'ouverture, une muette ne lui barre pas la route.
            self._inconnus.pop(0).finir(FERME_COMPLET)
        self._inconnus.append(liaison)
        try:
            recu = await _borner(liaison.recevoir(), liaison.finie.wait(), self._dormir(serveur.DELAI_OUVERTURE_S))
        finally:
            if liaison in self._inconnus:
                self._inconnus.remove(liaison)
        if liaison.finie.is_set():
            return liaison.code
        try:
            ouverture = contrat.lire_appel((recu or {}).get("text") or "")
        except contrat.Refus:
            return serveur.FERME_MESSAGE_REFUSE
        appel = self._appel
        ouvert = None if appel is None else appel.relier(liaison, ouverture)
        if ouvert is None:
            return serveur.FERME_NON_AUTHENTIFIE
        # Rien n'attend entre `relier` et cet envoi : « ouvert » part avant tout le reste.
        return await appel.tenir(liaison, ouvert)


class _Liaison:
    """Un WebSocket. Une fois `finie`, plus rien n'y part, et ce qui partait est abandonné."""

    def __init__(self, websocket: WebSocket, dormir: Dormir) -> None:
        self._websocket = websocket
        self._dormir = dormir
        self._verrou = asyncio.Lock()  # la séance envoie depuis plusieurs tâches
        self.recevoir = websocket.receive
        self.generation = 0  # la première qu'elle a annoncée
        self.finie = asyncio.Event()
        self.code = serveur.FERME_NORMAL

    def finir(self, code: int) -> None:
        if not self.finie.is_set():
            self.code = code
            self.finie.set()

    async def envoyer(self, donnee: str | bytes) -> bool:
        """Faux si l'envoi a échoué, a tardé, ou si la liaison a fini entre-temps."""
        async with self._verrou:
            if self.finie.is_set():
                return False
            return bool(await _borner(self._partir(donnee), self.finie.wait(), self._dormir(ENVOI_S)))

    async def _partir(self, donnee: str | bytes) -> bool:
        try:
            if isinstance(donnee, str):
                await self._websocket.send_text(donnee)
            else:
                await self._websocket.send_bytes(donnee)
        except Exception:  # le téléphone est parti
            return False
        return True

    async def fermer(self, code: int) -> None:
        with contextlib.suppress(Exception):  # il est peut-être déjà parti
            await _borner(self._websocket.close(code), self._dormir(ENVOI_S))


class Appel:
    """Un appel, et la `serveur.Sortie` de sa séance. À créer une fois la place prise : il la rend en finissant.

    Les générations de la bouche ne disent rien des coupures : ce qui part porte un décalage, qui grandit à chaque
    liaison, et ce qui arrive le perd.
    """

    def __init__(
        self,
        id: str,
        fabrique: serveur.Fabrique,
        place: Place,
        horloge: Callable[[], float],
        dormir: Dormir,
    ) -> None:
        self.id = id
        self._fabrique = fabrique
        self._place = place
        self._horloge = horloge
        self._dormir = dormir

        self._cle = b""
        self._acces = ""
        self._billet = ""
        self._jetons: list[str] = []  # de reprise : le dernier donné, après celui qui l'a obtenu

        self._reserve_a = horloge()
        self._ouvert_a: float | None = None
        self._coupe_a = 0.0
        self._premiere_a: float | None = None  # la première trame de son
        self._a_dire: list[tuple[float, Callable[[], None]]] = []  # à quel instant, dans l'ordre
        self._accueilli = False
        self._fin: int | None = None  # le code qui fermera la liaison
        self._signal = asyncio.Event()  # quelque chose a changé pour qui mène l'appel

        self._seance: serveur.Seance | None = None
        self._remise: asyncio.Task[None] | None = None
        self._arrivees: asyncio.Queue[tuple[_Liaison, bytes | contrat.Message]] = asyncio.Queue(ARRIVEES_MAX)

        self._liaison: _Liaison | None = None
        self._reliee = asyncio.Event()
        self._decalage = 0
        self._generation = 0  # celle de la bouche
        self._vers_16k = Vers16k()
        self._fin_du_son = 0.0  # quand le son parti aura été entendu

        self.tache = asyncio.get_running_loop().create_task(self._mener())

    # -- ce qui change l'état, sans rien attendre ---------------------------------------------------------------------

    @property
    def _vivant(self) -> bool:
        """À l'horloge aussi : la fin n'est peut-être pas encore constatée."""
        return self._fin is None and self._horloge() < self._echeance()

    @property
    def a_ouvrir(self) -> bool:
        return self._ouvert_a is None and self._vivant

    def reserver(self, cle: bytes, acces: str) -> str:
        """Un billet neuf ; celui d'avant ne vaut plus rien."""
        self._cle, self._acces = cle, acces
        self._billet = secrets.token_urlsafe(24)
        self._reserve_a = self._horloge()
        self._signal.set()
        return self._billet

    def relier(self, liaison: _Liaison, ouverture: contrat.OuvrirAppel) -> str | None:
        """Le message « ouvert », ou None si cette ouverture n'est pas admise : rien n'a alors changé."""
        if ouverture.appel != self.id or not self._vivant or not self._admettre(ouverture):
            return None
        if self._liaison is not None:
            self._liaison.finir(FERME_REMPLACEE)
        self._decalage += 1
        self._fin_du_son = 0.0  # le téléphone a jeté ce qu'il n'avait pas joué
        liaison.generation = self._decalage + self._generation
        self._liaison = liaison
        self._reliee.set()
        self._signal.set()
        return contrat.ecrire("ouvert", reprise=self._jetons[-1], generation=liaison.generation)

    def _admettre(self, ouverture: contrat.OuvrirAppel) -> bool:
        neuf = secrets.token_urlsafe(24)
        if ouverture.reprise is not None:
            if not any(hmac.compare_digest(ouverture.reprise, jeton) for jeton in self._jetons):
                return False
            # Le téléphone n'a peut-être jamais reçu le neuf : le sien vaut encore, jusqu'à sa première trame.
            self._jetons = [ouverture.reprise, neuf]
            return True
        attendue = preuve(self._cle, self.id, self._billet)
        bonne = hmac.compare_digest(ouverture.preuve, attendue)
        if not (hmac.compare_digest(ouverture.billet, self._billet) and bonne) or self._ouvert_a is not None:
            return False
        self._ouvert_a = self._horloge()
        self._jetons = [neuf]
        return True

    def _couper(self, liaison: _Liaison) -> None:
        """La liaison est perdue. Sans effet si elle est déjà remplacée, ou si l'appel finit."""
        if liaison is self._liaison and self._fin is None:
            self._liaison = None
            self._reliee.clear()
            self._coupe_a = self._horloge()
            liaison.finir(FERME_REMPLACEE)
            self._signal.set()

    def finir(self, code: int) -> None:
        if self._fin is None:
            self._fin = code
            self._signal.set()

    # -- la vie de l'appel --------------------------------------------------------------------------------------------

    def _echeance(self) -> float:
        """Quand l'appel finit si rien ne change."""
        if self._ouvert_a is None:
            return self._reserve_a + RESERVATION_S
        if self._premiere_a is None:
            fin = self._ouvert_a + PREMIER_SON_S
        else:
            fin = self._premiere_a + DUREE_MAX_S
        return fin if self._liaison is not None else min(fin, self._coupe_a + REPRISE_S)

    async def _mener(self) -> None:
        try:
            await self._vivre()
        except Exception as exc:
            serveur.noter_echec("l'appel", exc)
        finally:
            self.finir(serveur.FERME_NORMAL)
            if self._remise is not None:
                await serveur.faire_ceder(self._remise)
            await serveur.clore(self._seance, self._place)
            if self._liaison is not None:
                self._liaison.finir(self._fin)

    async def _vivre(self) -> None:
        while self._vivant:
            if self._ouvert_a is not None and self._seance is None:
                ouverture = contrat.Ouvrir("conversation", "telephone", CADENCE)
                self._seance = self._fabrique(ouverture, self._acces, self)
                self._remise = asyncio.get_running_loop().create_task(self._remettre(self._seance))
                self._remise.add_done_callback(self._constater)
            while self._a_dire and self._a_dire[0][0] <= self._horloge():
                self._a_dire.pop(0)[1]()
            prochain = min([self._echeance(), *(quand for quand, _ in self._a_dire)])
            await _borner(self._signal.wait(), self._dormir(max(0.0, prochain - self._horloge())))
            self._signal.clear()

    def _constater(self, remise: asyncio.Task[None]) -> None:
        """Une séance qui échoue met fin à l'appel, en 1000 : tout autre code ferait réessayer le téléphone."""
        if self._fin is None:
            exc = RuntimeError() if remise.cancelled() else remise.exception()
            serveur.noter_echec("la séance de l'appel", exc)
            self.finir(serveur.FERME_NORMAL)

    # -- ce qui arrive ------------------------------------------------------------------------------------------------

    async def tenir(self, liaison: _Liaison, ouvert: str) -> int:
        """Lit la liaison jusqu'à sa fin, et rend le code qui la ferme."""
        lecture: asyncio.Task[None] | None = None
        try:
            if await liaison.envoyer(ouvert):
                lecture = asyncio.get_running_loop().create_task(self._lire(liaison))
            else:
                self._couper(liaison)
            await liaison.finie.wait()
            return liaison.code
        finally:
            self._couper(liaison)
            if lecture is not None:
                lecture.cancel()

    async def _lire(self, liaison: _Liaison) -> None:
        reste = b""  # l'octet d'un échantillon coupé en deux, qui attend la trame suivante
        try:
            while True:
                recu = await liaison.recevoir()
                if liaison is not self._liaison:
                    return
                if recu["type"] == "websocket.disconnect":
                    if recu.get("code") == serveur.FERME_NORMAL:
                        self.finir(serveur.FERME_NORMAL)
                    return
                trame = recu.get("bytes")
                if trame is None:
                    message = serveur.lire_texte(recu["text"])
                    if isinstance(message, contrat.Fermer):
                        self.finir(serveur.FERME_NORMAL)
                        return
                    if message is not None and not isinstance(message, contrat.Ouvrir):
                        await self._arrivees.put((liaison, message))
                    continue
                if len(trame) > contrat.TAILLE_TRAME_MAX:
                    raise contrat.Refus("trop_grand", "Trame de son trop grande.")
                son = reste + trame
                entier = len(son) - len(son) % 2
                son, reste = son[:entier], son[entier:]
                if son:
                    await self._arrivees.put((liaison, son))
        except contrat.Refus:
            self.finir(serveur.FERME_MESSAGE_REFUSE)
        except Exception as exc:
            serveur.noter_echec("la lecture de la liaison", exc)
        finally:
            self._couper(liaison)

    async def _remettre(self, seance: serveur.Seance) -> None:
        """Seule à parler à la séance : deux liaisons ne lui remettent jamais du son ensemble."""
        while True:
            liaison, recu = await self._arrivees.get()
            if liaison is not self._liaison:
                continue
            if isinstance(recu, bytes):
                self._noter_le_son(seance, recu)
                await seance.recevoir_son(recu)
            elif not isinstance(recu, contrat.Joue):
                await seance.recevoir(recu)
            elif recu.generation >= liaison.generation:  # sinon, il parle d'un son d'avant la coupure
                await seance.recevoir(contrat.Joue(recu.actif, recu.generation - self._decalage))

    def _noter_le_son(self, seance: serveur.Seance, son: bytes) -> None:
        del self._jetons[:-1]
        if self._premiere_a is None:
            self._premiere_a = self._horloge()
            self._a_dire = [
                (self._premiere_a + ACCUEIL_REPLI_S, self._accueillir),
                (self._premiere_a + PREVENIR_S, seance.prevenir_de_la_fin),
            ]
            self._signal.set()
        if any(son):  # la ligne ne porte que des zéros tant que la personne n'y est pas
            self._accueillir()

    def _accueillir(self) -> None:
        if not self._accueilli:
            self._accueilli = True
            self._seance.accueillir()

    # -- ce que la séance envoie --------------------------------------------------------------------------------------

    async def terminer(self) -> None:
        self.finir(serveur.FERME_NORMAL)

    async def message(self, type: str, **champs: Any) -> None:
        """Perdu pendant une coupure."""
        if type == "vider":
            self._generation = champs["generation"]
            self._vers_16k = Vers16k()
            self._fin_du_son = 0.0
            champs["generation"] += self._decalage
        liaison = self._liaison
        if liaison is None or self._fin is not None:
            return
        if not await liaison.envoyer(contrat.ecrire(type, **champs)):
            self._couper(liaison)

    async def son(self, generation: int, pcm: bytes) -> None:
        """Attend que l'avance le permette et, pendant une coupure, la reprise."""
        for morceau in serveur.en_trames(self._vers_16k.passer(pcm), serveur.octets_par_trame(CADENCE)):
            duree = len(morceau) / 2 / CADENCE
            while self._fin is None:
                liaison = self._liaison
                if liaison is None:
                    await self._reliee.wait()
                    continue
                attente = self._fin_du_son + duree - AVANCE_S - self._horloge()
                if attente > 0:
                    await self._dormir(attente)
                    continue
                self._fin_du_son = max(self._fin_du_son, self._horloge()) + duree
                if await liaison.envoyer(contrat.trame(generation + self._decalage, morceau)):
                    break
                self._couper(liaison)
