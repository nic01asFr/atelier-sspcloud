"""Suivre une conversation attend sans figer le service.

`atelier_suivre` patiente jusqu'à 30 s. Fait sur la boucle du serveur, cela
arrêtait tout : l'écran, les autres conversations et les sondes de santé.
Relevé sur le pod : « boucle repartie après 30.2 s ».
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from mcp_gateway.atelier.outils_conversation import OutilsAtelier, _Suivi


def test_pendant_un_suivi_la_boucle_continue_de_tourner(atelier: TestClient, cle_du_proprietaire: str) -> None:
    entete = {"Authorization": f"Bearer {cle_du_proprietaire}"}
    r = atelier.post("/v1/sessions", headers=entete, json={"slug": "suivi"})
    conversation = r.json()["session_id"]
    etat = atelier.app.state
    outils = OutilsAtelier(store=etat.store, projects=etat.projects, harness=etat.harness)
    outils._suivis[conversation] = _Suivi()  # un tour en cours qui ne produit rien

    async def scenario() -> int:
        battements = 0

        async def battre() -> None:
            nonlocal battements
            while True:
                await asyncio.sleep(0.05)
                battements += 1

        battement = asyncio.create_task(battre())
        await asyncio.sleep(0)
        await outils.appeler("atelier_suivre", {"conversation": conversation, "attendre_s": 1})
        battement.cancel()
        return battements

    assert asyncio.run(scenario()) >= 5
