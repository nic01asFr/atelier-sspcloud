"""Une boucle serveur bloquée se dit, avec l'endroit : sans cela, les sondes expirent sans trace."""

from __future__ import annotations

import asyncio
import logging
import time

from mcp_gateway.atelier.veille_boucle import SurveillanceDeLaBoucle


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
