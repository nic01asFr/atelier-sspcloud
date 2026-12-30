"""Le service voix vu de l'Atelier : où il est, s'il répond, et un seul échange à la fois.

Son adresse et son jeton viennent des réglages (`voix_url`, `voix_jeton`), jamais d'une demande. Le jeton ne sort
d'ici que vers le service : ni dans un journal, ni dans une erreur, ni vers la page.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import ssl
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import websockets
from websockets.asyncio.client import connect

log = logging.getLogger("atelier.voix")

FERME_REMPLACE = 4409  # un autre échange de la même personne a pris la suite

SONDE_S = 1.5  # `etat` répond en moins de deux secondes
ETAT_GARDE_S = 5.0  # s'il est bon : après un échec, « Réessayer » doit voir le service dès son retour
# Ce que le service peut mettre à rendre sa place une fois la liaison fermée : sa séance a 10 s pour finir.
PLACE_RENDUE_S = 13.0
PAS_S = 0.1
DELAI_D_APPEL = httpx.Timeout(3.0, connect=2.0)  # réserver ou rendre : 5 s au plus


class VoixRefusee(Exception):
    """Le service ne prend pas l'appel ; le texte est pour la personne."""


class ServiceVoix:
    def __init__(self, url: str, jeton: str) -> None:
        self._sonde = asyncio.Lock()
        self._panne = ""
        self._client: httpx.AsyncClient | None = None
        self.regler(url, jeton)

    def regler(self, url: str, jeton: str) -> None:
        self._url, self._jeton = url.strip().rstrip("/"), jeton.strip()
        # Ici, au démarrage, et non à chaque sonde : lire les certificats bloque la boucle.
        self._tls = ssl.create_default_context() if self._url.startswith("https://") else None
        if self.installe and self._client is None:
            une_ligne_par_demande = httpx.Limits(max_keepalive_connections=0)  # gardée, elle survivrait au service
            self._client = httpx.AsyncClient(timeout=SONDE_S, trust_env=False, limits=une_ligne_par_demande)
        self._perimer_l_etat()
        self._place_rendue_a = 0.0  # passé cette heure, notre échange d'avant ne tient plus la place

    async def fermer(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    @property
    def installe(self) -> bool:
        return self._url.startswith(("http://", "https://")) and bool(self._jeton)

    @property
    def echange(self) -> str:
        return "ws" + self._url.removeprefix("http") + "/echange"

    def entetes(self, acces: str = "") -> list[tuple[str, str]]:
        """Ce que le service attend de l'Atelier. Sans accès (dictée), il ne peut toucher aucune conversation."""
        entetes = [("Authorization", f"Bearer {self._jeton}")]
        return [*entetes, ("X-Atelier-Acces", acces)] if acces else entetes

    # -- son état ----------------------------------------------------------------------------------

    async def etat(self) -> dict[str, bool]:
        if not self.installe:
            return {"installee": False, "joignable": False, "occupee": False}
        async with self._sonde:
            if time.monotonic() >= self._perime_a:
                self._perime_a = time.monotonic() + ETAT_GARDE_S
                self._etat = await self._sonder()
                if not self._etat["joignable"]:
                    self._perime_a = 0.0
            return {"installee": True, **self._etat}

    def _perimer_l_etat(self) -> None:
        self._etat = {"joignable": False, "occupee": False}
        self._perime_a = 0.0

    async def _sonder(self) -> dict[str, bool]:
        """Joignable : il va bien, et il accepte notre jeton. L'échange ouvert pour le savoir ne prend pas la place."""
        occupee, panne = False, ""
        try:
            async with asyncio.timeout(SONDE_S):
                occupee = await self._occupee()
                options = {"additional_headers": self.entetes(), "close_timeout": PAS_S, "proxy": None}
                async with connect(self.echange, ssl=self._tls, **options):
                    pass
        except websockets.InvalidStatus as exc:
            statut = exc.response.status_code
            refus = "le service refuse le jeton de l'Atelier (ATELIER_VOIX_JETON)"
            panne = refus if statut in (401, 403) else f"HTTP {statut}"
        except httpx.HTTPStatusError as exc:
            panne = f"le service n'est pas prêt (HTTP {exc.response.status_code})"
        except (OSError, ValueError, httpx.HTTPError, websockets.WebSocketException) as exc:
            panne = f"le service ne répond pas ({type(exc).__name__})"
        if panne and panne != self._panne:
            log.warning("voix : %s", panne)
        self._panne = panne
        return {"joignable": not panne, "occupee": occupee and not panne}

    async def _occupee(self) -> bool:
        assert self._client is not None  # le service est installé
        reponse = await self._client.get(f"{self._url}/sante")
        reponse.raise_for_status()
        return bool(reponse.json().get("occupee"))

    # -- sa place ----------------------------------------------------------------------------------

    @contextlib.asynccontextmanager
    async def occuper(self, arret: asyncio.Future[int]) -> AsyncIterator[None]:
        """Le temps d'un échange. Attend d'abord que le précédent ait rendu la place, ou que `arret` soit résolu."""
        with contextlib.suppress(OSError, ValueError, httpx.HTTPError):  # muet : la liaison le dira
            async with asyncio.timeout(max(0.0, self._place_rendue_a - time.monotonic())):
                while not arret.done() and time.monotonic() < self._place_rendue_a and await self._occupee():
                    await asyncio.wait({arret}, timeout=PAS_S)
        try:
            self._perimer_l_etat()
            yield
        finally:
            self._place_rendue_a = time.monotonic() + PLACE_RENDUE_S
            self._perimer_l_etat()

    # -- un appel du téléphone, hors de la boucle ----------------------------------------------------

    def reserver(self, appel: str, cle: str, acces: str) -> str:
        """Tient la place pour cet appel et rend son billet."""
        try:
            reponse = self._demander("POST", "/appel", acces, json={"appel": appel, "cle": cle})
            reponse.raise_for_status()
            return str(reponse.json()["billet"])
        except httpx.HTTPStatusError as exc:
            statut = exc.response.status_code
            log.warning("réservation d'un appel : HTTP %s", statut)
            if statut == 409:
                raise VoixRefusee("la voix est déjà utilisée ailleurs") from None
            raise VoixRefusee(f"le service voix a refusé l'appel (HTTP {statut})") from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.warning("réservation d'un appel : %s", type(exc).__name__)
            raise VoixRefusee("le service voix ne répond pas") from None

    def rendre(self, appel: str) -> None:
        """Met fin à cet appel. Un service injoignable la rend de lui-même : sans ouverture, ou l'accès fermé."""
        try:
            self._demander("DELETE", f"/appel/{appel}").raise_for_status()
        except (httpx.HTTPError, VoixRefusee) as exc:
            log.warning("fin d'un appel : %s", type(exc).__name__)

    def _demander(self, methode: str, chemin: str, acces: str = "", **options: Any) -> httpx.Response:
        if not self.installe:
            raise VoixRefusee("le service voix n'est pas installé")
        try:
            with httpx.Client(timeout=DELAI_D_APPEL, trust_env=False, verify=self._tls or True) as client:
                return client.request(methode, self._url + chemin, headers=self.entetes(acces), **options)
        finally:
            self._perimer_l_etat()


class UnSeulEchange:
    """Le dernier venu l'emporte : il arrête celui d'avant, attend sa fermeture, puis commence."""

    def __init__(self) -> None:
        self._verrou = asyncio.Lock()  # sert dans l'ordre d'arrivée
        self._dernier: asyncio.Future[int] | None = None

    @contextlib.asynccontextmanager
    async def prendre(self) -> AsyncIterator[asyncio.Future[int]]:
        """Rend l'arrêt de cet échange, résolu quand un autre prend la suite. Déjà résolu : ne pas commencer."""
        arret: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        avant, self._dernier = self._dernier, arret
        if avant is not None and not avant.done():
            avant.set_result(FERME_REMPLACE)
        tour = asyncio.ensure_future(self._verrou.acquire())
        try:
            await asyncio.wait({tour, arret}, return_when=asyncio.FIRST_COMPLETED)
            yield arret
        finally:
            if not tour.cancel():  # déjà fini : le verrou était à nous
                self._verrou.release()


__all__ = ["FERME_REMPLACE", "ServiceVoix", "UnSeulEchange", "VoixRefusee"]
