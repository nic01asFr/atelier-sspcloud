"""Dire où la boucle du serveur reste bloquée.

Quand un appel synchrone occupe la boucle, plus rien ne répond : les sondes de
Kubernetes expirent au bout d'une seconde, et les journaux n'en gardent aucune
trace. Un fil à part voit que la boucle ne bat plus et note la pile du fil qui
la tient. Il note des fichiers, des fonctions et des lignes de code, jamais de
valeur.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
import traceback
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

log = logging.getLogger(__name__)


class SurveillanceDeLaBoucle:
    def __init__(self, seuil_s: float = 1.0, pas_s: float = 0.2) -> None:
        self._seuil_s = seuil_s
        self._pas_s = pas_s
        self._dernier = 0.0
        self._fil_de_la_boucle = 0
        self._arret = threading.Event()
        self._tache: asyncio.Task[None] | None = None
        self._veilleur: threading.Thread | None = None

    def demarrer(self) -> None:
        """À appeler depuis la boucle à surveiller."""
        self._fil_de_la_boucle = threading.get_ident()
        self._dernier = time.monotonic()
        self._arret.clear()
        self._tache = asyncio.get_running_loop().create_task(self._battre())
        self._veilleur = threading.Thread(target=self._veiller, daemon=True, name="veille-boucle")
        self._veilleur.start()

    async def arreter(self) -> None:
        self._arret.set()
        if self._tache is not None:
            self._tache.cancel()
            try:
                await self._tache
            except asyncio.CancelledError:
                pass
        if self._veilleur is not None:
            self._veilleur.join(timeout=2 * self._pas_s + 1.0)

    async def _battre(self) -> None:
        while True:
            self._dernier = time.monotonic()
            await asyncio.sleep(self._pas_s)

    def _veiller(self) -> None:
        bloquee_depuis = 0.0
        while not self._arret.wait(self._pas_s):
            dernier = self._dernier
            if time.monotonic() - dernier <= self._seuil_s:
                if bloquee_depuis:
                    log.warning("boucle repartie après %.1f s", dernier - bloquee_depuis)
                    bloquee_depuis = 0.0
                continue
            if bloquee_depuis:
                continue
            bloquee_depuis = dernier
            cadre = sys._current_frames().get(self._fil_de_la_boucle)
            pile = "".join(traceback.format_stack(cadre, limit=15)) if cadre else "pile inconnue"
            log.warning("boucle bloquée depuis plus de %.1f s :\n%s", self._seuil_s, pile)


Vie = Callable[[Any], AbstractAsyncContextManager[None]]


def avec_surveillance_de_la_boucle(vie: Vie) -> Vie:
    """La vie du service, surveillée du démarrage à l'arrêt."""

    @asynccontextmanager
    async def surveillee(app: Any) -> AsyncIterator[None]:
        surveillance = SurveillanceDeLaBoucle()
        surveillance.demarrer()
        try:
            async with vie(app):
                yield
        finally:
            await surveillance.arreter()

    return surveillee
