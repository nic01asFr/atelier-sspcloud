"""Le serveur qui tient l'échange voix/1 : `GET /sante` et `WS /echange`. Les appels sont dans `telephone.py`.

`/sante` répond 503 quand la voix ou l'écoute est en panne.

Il ne connaît ni moteurs ni agent : une fabrique lui rend une séance, à qui il remet le son et les messages.
Il vérifie qui appelle, n'admet qu'un échange à la fois, le borne dans le temps et ferme toujours la séance.

Les journaux ne portent ni son ni texte : d'une exception, seulement son type et l'endroit.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import time
import traceback
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, WebSocket
from fastapi.responses import JSONResponse
from starlette.websockets import WebSocketDisconnect

from atelier_voix import __version__, contrat
from atelier_voix.cadence import Vers16k
from atelier_voix.place import Place

journal = logging.getLogger("atelier_voix.serveur")

DELAI_OUVERTURE_S = 10.0
DELAI_FERMETURE_S = 10.0
# À quel rythme on regarde si la durée de l'échange est atteinte.
PAS_VEILLE_S = 1.0
# Ce qu'on laisse à la séance pour céder quand on annule ce qu'elle recevait.
DELAI_ANNULATION_S = 2.0

FERME_NORMAL = 1000
FERME_ERREUR_INTERNE = 1011
FERME_MESSAGE_REFUSE = 4400
FERME_NON_AUTHENTIFIE = 4401
FERME_SANS_ACCES = 4403
FERME_OCCUPE = 4409


class Sortie(Protocol):
    """Ce que la séance envoie au client. Après la fin de l'échange, les envois sont ignorés.

    Le son est donné à 24 kHz (`CADENCE_VOIX`) ; il part à la cadence que le client a demandée à l'ouverture.
    """

    async def message(self, type: str, **champs: Any) -> None: ...

    async def son(self, generation: int, pcm: bytes) -> None: ...

    async def terminer(self) -> None:
        """Met fin à l'échange, comme un « fermer » du client ; depuis n'importe quelle tâche.

        Rend la main sans attendre la fermeture. Plus rien n'est remis ensuite à la séance, et un
        `recevoir_son` ou un `recevoir` en cours est annulé. Répété ou tardif, l'appel est sans effet.
        """
        ...


class Seance(Protocol):
    """Un échange. `recevoir_son` et `recevoir` rendent vite : rien d'autre n'est lu pendant ce temps."""

    async def recevoir_son(self, pcm: bytes) -> None:
        """Des échantillons entiers, à 16 kHz."""
        ...

    async def recevoir(self, message: contrat.Message) -> None:
        """« couper », « fin_de_parole » ou « joue » : l'ouverture et la fermeture restent au serveur."""
        ...

    def accueillir(self) -> None:
        """Au téléphone seulement, une fois : dit qui répond."""
        ...

    def prevenir_de_la_fin(self) -> None:
        """Au téléphone seulement, une fois : dit que l'appel finit dans une minute."""
        ...

    async def fermer(self) -> None:
        """Appelée une fois, quoi qu'il arrive."""
        ...


# Appelée dans la boucle asyncio, une fois la place prise : la séance peut y lancer ses tâches.
# L'accès est vide en dictée.
Fabrique = Callable[[contrat.Ouvrir, str, Sortie], Seance]


def creer(
    fabrique: Fabrique,
    jeton: str,
    *,
    en_panne: Callable[[], bool] = lambda: False,
    horloge: Callable[[], float] = time.monotonic,
    dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> FastAPI:
    """L'application. `app.state.place` est la place unique. `horloge` et `dormir` ne servent qu'aux appels."""
    from atelier_voix import telephone  # ici seulement : il se sert de ce module

    jeton = jeton.strip()  # lu dans un fichier, il finit souvent par un retour à la ligne
    if not jeton:
        raise ValueError("le jeton du service est vide")
    app = FastAPI(title="Service voix", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    place = app.state.place = Place()
    appels = telephone.Appels(fabrique, place, horloge=horloge, dormir=dormir)
    app.include_router(telephone.routes(appels, jeton))

    @app.get("/sante")
    async def sante() -> JSONResponse:
        etat = {"contrat": contrat.VERSION, "occupee": place.occupee}
        return JSONResponse(etat, status_code=503 if en_panne() else 200)

    @app.websocket("/echange")
    async def echange(websocket: WebSocket) -> None:
        if not jeton_valide(websocket.headers.get("authorization"), jeton):
            await websocket.close(FERME_NON_AUTHENTIFIE)
            return
        await websocket.accept()
        sortie = _SortieWebSocket(websocket)

        try:
            ouverture = await asyncio.wait_for(_attendre_ouvrir(websocket), DELAI_OUVERTURE_S)
        except WebSocketDisconnect:
            return
        except TimeoutError:
            await sortie.refuser(FERME_MESSAGE_REFUSE, "ouverture_attendue", "L'ouverture n'est pas arrivée à temps.")
            return
        except contrat.Refus as refus:
            await sortie.refuser(FERME_MESSAGE_REFUSE, refus.code, refus.phrase)
            return

        acces = ""
        if ouverture.mode == "conversation":
            acces = websocket.headers.get("x-atelier-acces", "").strip()
            if not acces:
                await sortie.refuser(FERME_SANS_ACCES, "acces_manquant", "La conversation n'est pas accessible.")
                return

        sortie.cadence(ouverture.cadence_sortie)

        if not place.prendre():
            await sortie.refuser(FERME_OCCUPE, "occupe", "La voix est déjà utilisée ailleurs")
            return

        seance: Seance | None = None
        code = FERME_NORMAL
        erreur: tuple[str, str] | None = None
        try:
            seance = fabrique(ouverture, acces, sortie)
            if not await _tenir(websocket, seance, place, sortie.fin_demandee):
                erreur = ("duree_depassee", "L'échange a atteint sa durée maximale.")
        except contrat.Refus as refus:
            code = FERME_MESSAGE_REFUSE
            erreur = (refus.code, refus.phrase)
        except Exception as exc:
            noter_echec("l'échange", exc)
            code = FERME_ERREUR_INTERNE
            erreur = ("interne", "La voix a rencontré une erreur.")
        finally:
            # La place est rendue avant tout envoi : un client qui ne lit plus ne la retient pas,
            # et celui qui apprend la fermeture peut revenir aussitôt.
            await clore(seance, place)
            if erreur is not None:
                await sortie.refuser(code, *erreur)
            else:
                await sortie.fermer(code)

    return app


def jeton_valide(autorisation: str | None, jeton: str) -> bool:
    schema, _, presente = (autorisation or "").partition(" ")
    # En octets : `compare_digest` refuse les chaînes hors ASCII.
    egal = hmac.compare_digest(presente.strip().encode("utf-8"), jeton.encode("utf-8"))
    return egal and schema.lower() == "bearer"


async def _attendre_ouvrir(websocket: WebSocket) -> contrat.Ouvrir:
    attendu = contrat.Refus("ouverture_attendue", "Le premier message doit ouvrir l'échange.")
    while True:
        recu = await websocket.receive()
        if recu["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(recu.get("code", FERME_NORMAL))
        if recu.get("text") is None:
            raise attendu
        message = lire_texte(recu["text"])
        if message is None:
            continue
        if not isinstance(message, contrat.Ouvrir):
            raise attendu
        return message


def lire_texte(brut: str) -> contrat.Message | None:
    """Le message, ou None pour un type inconnu, qu'on ignore."""
    try:
        return contrat.lire(brut)
    except contrat.Refus as refus:
        if refus.code == contrat.TYPE_INCONNU:
            return None
        raise


async def _lire(websocket: WebSocket, seance: Seance, fin: asyncio.Event) -> None:
    """Remet à la séance ce qui arrive, jusqu'à « fermer », la coupure ou la fin demandée."""
    reste = b""  # l'octet d'un échantillon coupé en deux, qui attend la trame suivante
    while True:
        recu = await websocket.receive()
        if recu["type"] == "websocket.disconnect" or fin.is_set():
            return
        trame = recu.get("bytes")
        if trame is not None:
            if len(trame) > contrat.TAILLE_TRAME_MAX:
                raise contrat.Refus("trop_grand", "Trame de son trop grande.")
            son = reste + trame
            entier = len(son) - len(son) % 2
            son, reste = son[:entier], son[entier:]
            if son:
                await seance.recevoir_son(son)
            continue
        message = lire_texte(recu["text"])
        if isinstance(message, contrat.Fermer):
            return
        if message is not None and not isinstance(message, contrat.Ouvrir):
            await seance.recevoir(message)


async def _attendre_echeance(place: Place) -> None:
    while (reste := place.reste_s()) > 0:
        await asyncio.sleep(min(reste, PAS_VEILLE_S))


async def _tenir(websocket: WebSocket, seance: Seance, place: Place, fin: asyncio.Event) -> bool:
    """Lit jusqu'à la fin de l'échange. Faux si c'est la durée qui y met fin."""
    lecture = asyncio.ensure_future(_lire(websocket, seance, fin))
    veille = asyncio.ensure_future(_attendre_echeance(place))
    demande = asyncio.ensure_future(fin.wait())
    taches = (lecture, veille, demande)
    try:
        await asyncio.wait(taches, return_when=asyncio.FIRST_COMPLETED)
        if lecture.done():
            if lecture.cancelled():  # personne ici ne l'a encore annulée
                raise RuntimeError("la séance a laissé échapper une annulation")
            lecture.result()
            return True
        return fin.is_set()
    finally:
        await faire_ceder(*taches)


async def faire_ceder(*taches: asyncio.Task[None]) -> None:
    """Annule ce qui est remis à la séance, avant de la fermer."""
    for tache in taches:
        tache.cancel()
        tache.add_done_callback(lire_l_echec)
    _, sourdes = await asyncio.wait(taches, timeout=DELAI_ANNULATION_S)
    if sourdes:
        journal.error("La séance n'a pas cédé à temps ce qu'elle recevait.")


def lire_l_echec(tache: asyncio.Future[Any]) -> None:
    """Sans cela, asyncio écrirait lui-même au journal une exception que personne n'attend plus."""
    if not tache.cancelled():
        tache.exception()


# Les fermetures en cours, pour que la boucle ne les perde pas si la connexion est annulée.
_fermetures: set[asyncio.Task[None]] = set()


def clore(seance: Seance | None, place: Place) -> Awaitable[None]:
    """Ferme la séance, puis rend la place, dans une tâche à part qu'une annulation n'interrompt pas."""

    async def clore() -> None:
        try:
            if seance is None:
                return
            fermeture = asyncio.ensure_future(seance.fermer())
            # `wait` ne lève ni l'exception ni l'annulation de la tâche attendue.
            finies, _ = await asyncio.wait({fermeture}, timeout=DELAI_FERMETURE_S)
            if not finies:
                fermeture.cancel()
                journal.error("La séance ne s'est pas fermée à temps.")
            elif not fermeture.cancelled() and (exc := fermeture.exception()) is not None:
                noter_echec("la fermeture de la séance", exc)
        finally:
            place.rendre()

    tache = asyncio.ensure_future(clore())
    _fermetures.add(tache)
    tache.add_done_callback(_fermetures.discard)
    return asyncio.shield(tache)


def noter_echec(quoi: str, exc: BaseException) -> None:
    """Le type et l'endroit, jamais le message : il peut reprendre ce qui a été dit."""
    cadres = traceback.extract_tb(exc.__traceback__)
    lieu = f"{Path(cadres[-1].filename).name}:{cadres[-1].lineno}" if cadres else "lieu inconnu"
    journal.error("Échec de %s : %s (%s)", quoi, type(exc).__name__, lieu)


def octets_par_trame(cadence: int) -> int:
    return 2 * cadence * contrat.DUREE_TRAME_SORTIE_MS // 1000


def en_trames(pcm: bytes, taille: int) -> Iterator[bytes]:
    """Des parts égales à un échantillon près, de `taille` octets au plus."""
    echantillons = len(pcm) // 2
    parts = -(-2 * echantillons // taille)
    for rang in range(parts):
        yield pcm[2 * (rang * echantillons // parts) : 2 * ((rang + 1) * echantillons // parts)]


class _SortieWebSocket:
    def __init__(self, websocket: WebSocket) -> None:
        self._websocket = websocket
        self._verrou = asyncio.Lock()  # la séance envoie depuis plusieurs tâches
        self._fermee = False
        self.fin_demandee = asyncio.Event()
        self._vers_16k: Vers16k | None = None
        self._generation = 0  # celle du son que tient le filtre
        self._trame = octets_par_trame(contrat.CADENCES_SORTIE[-1])

    def cadence(self, cadence: int) -> None:
        self._vers_16k = Vers16k() if cadence == 16000 else None
        self._trame = octets_par_trame(cadence)

    async def terminer(self) -> None:
        # Un signal seulement : attendre la fermeture bloquerait la séance qui attend elle-même cette tâche.
        self.fin_demandee.set()

    async def message(self, type: str, **champs: Any) -> None:
        await self._envoyer(self._websocket.send_text, contrat.ecrire(type, **champs))

    async def son(self, generation: int, pcm: bytes) -> None:
        if self._vers_16k is not None:
            if generation != self._generation:  # ce qui précédait a été jeté chez le client
                self._vers_16k = Vers16k()
                self._generation = generation
            pcm = self._vers_16k.passer(pcm)
        # La voix arrive par lectures du réseau, parfois d'une seconde : le client, lui, reçoit des trames courtes.
        for rang, morceau in enumerate(en_trames(pcm, self._trame)):
            if rang:
                await asyncio.sleep(0)  # une coupure arrivée entre-temps arrête ici les trames suivantes
            await self._envoyer(self._websocket.send_bytes, contrat.trame(generation, morceau))

    async def _envoyer(self, envoi: Callable[[Any], Awaitable[None]], donnee: str | bytes) -> None:
        async with self._verrou:
            if self._fermee:
                return
            try:
                await envoi(donnee)
            except Exception:  # le client est parti : la lecture l'apprendra
                self._fermee = True

    async def fermer(self, code: int) -> None:
        async with self._verrou:
            self._fermee = True
            with contextlib.suppress(Exception):
                await self._websocket.close(code)

    async def refuser(self, code_fermeture: int, code: str, phrase: str) -> None:
        await self.message("erreur", code=code, phrase=phrase)
        await self.fermer(code_fermeture)
