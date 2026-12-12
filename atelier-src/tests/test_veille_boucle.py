"""Une boucle serveur bloquée se dit, avec l'endroit : sans cela, les sondes expirent sans trace."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager

from mcp_gateway.atelier.veille_boucle import SurveillanceDeLaBoucle, avec_surveillance_de_la_boucle


def _travail_qui_bloque() -> None:
    time.sleep(0.6)


def test_un_blocage_est_note_une_fois_avec_l_endroit(caplog) -> None:
    async def scenario() -> None:
        surveillance = SurveillanceDeLaBoucle(seuil_s=0.2, pas_s=0.05)
        surveillance.demarrer()
        await asyncio.sleep(0.2)
        _travail_qui_bloque()
        await asyncio.sleep(0.2)
        await surveillance.arreter()

    with caplog.at_level(logging.WARNING):
        asyncio.run(scenario())

    bloquees = [r for r in caplog.records if "boucle bloquée" in r.getMessage()]
    assert len(bloquees) == 1
    assert "_travail_qui_bloque" in bloquees[0].getMessage()
    assert any("boucle repartie" in r.getMessage() for r in caplog.records)


def test_une_boucle_libre_ne_dit_rien(caplog) -> None:
    async def scenario() -> None:
        surveillance = SurveillanceDeLaBoucle(seuil_s=0.5, pas_s=0.05)
        surveillance.demarrer()
        await asyncio.sleep(0.4)
        await surveillance.arreter()

    with caplog.at_level(logging.WARNING):
        asyncio.run(scenario())

    assert not [r for r in caplog.records if "boucle" in r.getMessage()]


def test_la_vie_du_service_est_surveillee_du_demarrage_a_l_arret(caplog, monkeypatch) -> None:
    traces: list[str] = []
    monkeypatch.setattr(SurveillanceDeLaBoucle, "demarrer", lambda self: traces.append("veille"))

    async def arreter(self) -> None:
        traces.append("fin de veille")

    monkeypatch.setattr(SurveillanceDeLaBoucle, "arreter", arreter)

    @asynccontextmanager
    async def vie(app):
        traces.append("démarrage")
        yield
        traces.append("arrêt")

    async def scenario() -> None:
        async with avec_surveillance_de_la_boucle(vie)(None):
            pass

    asyncio.run(scenario())

    assert traces == ["veille", "démarrage", "arrêt", "fin de veille"]
