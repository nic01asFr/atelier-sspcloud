"""Le planificateur : ce qui reprend un run sans que personne n'y touche.

Une tâche du service passe à intervalle régulier (5 s) et fait quatre choses :

- reprendre les attentes de durée dont l'échéance est passée ;
- interroger les jobs que des étapes `wait_until.poll` attendent, quand
  c'est l'heure de la prochaine interrogation ;
- reprendre les parents dont une sous-composition a fini sans les prévenir ;
- faire échouer les demandes dont le délai déclaré est dépassé.

L'horloge est celle du service : les épreuves la règlent sans dormir. Un passage
ne lève jamais : ce qui échoue sur un run est consigné, les autres continuent.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from mcp_gateway.compositions.service import CompositionService

log = logging.getLogger(__name__)

INTERVALLE_S = 5.0


class Planificateur:
    def __init__(self, service: CompositionService, intervalle_s: float = INTERVALLE_S) -> None:
        self._service = service
        self._intervalle_s = intervalle_s
        self._tache: asyncio.Task[None] | None = None

    async def passer(self, maintenant: datetime | None = None) -> dict[str, Any]:
        """Un passage. Rend ce qui a bougé, par genre."""
        maintenant = maintenant or self._service._horloge()
        bilan: dict[str, Any] = {}
        for nom, etape in (
            # Rendre d'abord : ce qui se libère profite à la file dans le même passage.
            ("balayage", self._service.balayer_les_ressources),
            ("echeances", self._service.reprendre_les_echeances),
            ("sondages", self._service.sonder_les_jobs_dus),
            ("pods", self._service.avancer_les_ressources),
            # Un fils fini sans que personne ait prévenu son parent : annulé, expiré, fini pendant un arrêt.
            ("sous_compositions", self._service.reprendre_les_sous_compositions_finies),
        ):
            try:
                bilan[nom] = await etape(maintenant)
            except Exception:  # noqa: BLE001
                log.exception("planificateur : %s", nom)
                bilan[nom] = []
        try:
            bilan["expirees"] = self._service.faire_expirer(maintenant)
        except Exception:  # noqa: BLE001
            log.exception("planificateur : expirations")
            bilan["expirees"] = []
        return bilan

    def demarrer(self) -> asyncio.Task[None]:
        if self._tache is None or self._tache.done():
            self._tache = asyncio.get_running_loop().create_task(self._boucle(), name="planificateur-compositions")
        return self._tache

    async def arreter(self) -> None:
        tache, self._tache = self._tache, None
        if tache is None:
            return
        tache.cancel()
        try:
            await tache
        except asyncio.CancelledError:
            pass

    async def _boucle(self) -> None:
        while True:
            try:
                await self.passer()
            except Exception:  # noqa: BLE001 — la tâche ne s'arrête jamais sur une panne
                log.exception("planificateur : passage")
            await asyncio.sleep(self._intervalle_s)
