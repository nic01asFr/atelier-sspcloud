"""L'Atelier branche le planificateur des compositions au démarrage et l'arrête à l'extinction."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from mcp_gateway.atelier.gateway_runtime import brancher_le_planificateur, gateway_shutdown


class ServiceBidon:
    """Assez de service pour qu'un passage du planificateur ne trouve rien à faire."""

    def __init__(self) -> None:
        self.passages = 0

    def _horloge(self):
        from datetime import datetime, timezone

        return datetime.now(timezone.utc)

    async def reprendre_les_echeances(self, maintenant):
        self.passages += 1
        return []

    async def sonder_les_jobs_dus(self, maintenant):
        return []

    def faire_expirer(self, maintenant):
        return []


def test_le_planificateur_est_branche_sur_le_service_des_compositions() -> None:
    app = SimpleNamespace(state=SimpleNamespace(compositions=ServiceBidon()))
    brancher_le_planificateur(app)
    assert app.state.planificateur._service is app.state.compositions


def test_l_extinction_arrete_la_tache() -> None:
    async def scenario() -> None:
        app = SimpleNamespace(state=SimpleNamespace(compositions=ServiceBidon()))
        brancher_le_planificateur(app)
        app.state.planificateur._intervalle_s = 0.01
        tache = app.state.planificateur.demarrer()
        await asyncio.sleep(0.05)
        assert not tache.done() and app.state.compositions.passages >= 1
        await gateway_shutdown(app)
        assert tache.done()

    asyncio.run(scenario())
