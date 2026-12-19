"""Annuler un run : en attente, ou en cours entre deux étapes.

Un appel d'outil en cours va à son terme (on ne sait pas défaire ce qu'un outil a
commencé) ; le run, lui, ne part pas sur l'étape suivante, et sa fin ne réécrit
pas l'annulation.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect


class Outils:
    """`x__lent` attend qu'on le libère ; les autres répondent aussitôt."""

    def __init__(self) -> None:
        self.appels: list[str] = []
        self.commence = asyncio.Event()
        self.libere = asyncio.Event()

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        if nom == "x__lent":
            self.commence.set()
            await self.libere.wait()
        return {"content": [{"type": "text", "text": json.dumps({"ok": True})}]}


def trois_etapes() -> dict[str, Any]:
    return {
        "name": "trois",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}},
            {"step_id": "lent", "type": "tool", "tool": "x__lent", "parameters": {}},
            {"step_id": "c", "type": "tool", "tool": "x__c", "parameters": {}},
        ],
    }


def avec_pause() -> dict[str, Any]:
    return {
        "name": "pause",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "q",
                "type": "elicit",
                "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}},
            },
            {"step_id": "b", "type": "tool", "tool": "x__b", "parameters": {}},
        ],
    }


def un_run(service: CompositionService) -> str:
    return service.db.execute("SELECT id FROM composition_runs").fetchone()["id"]


def test_annuler_un_run_en_attente_le_termine(tmp_path) -> None:
    service = CompositionService(connect(tmp_path / "g.db"), Outils())
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))

    annule = service.cancel_run(run["run_id"], "plus utile")

    assert annule["status"] == "abandoned"
    assert annule["state"]["error"] == "plus utile"


def test_annuler_un_run_termine_est_refuse(tmp_path) -> None:
    service = CompositionService(connect(tmp_path / "g.db"), Outils())
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))
    asyncio.run(service.resume(run["run_id"], {}))

    with pytest.raises(ValueError, match="en attente ou en cours"):
        service.cancel_run(run["run_id"])


def test_annuler_un_run_inconnu_rend_rien(tmp_path) -> None:
    service = CompositionService(connect(tmp_path / "g.db"), Outils())
    assert service.cancel_run("inconnu") is None


def test_l_ancien_nom_reste_disponible(tmp_path) -> None:
    """Les routes et l'écran appellent `abandon_run` : il fait la même chose."""
    service = CompositionService(connect(tmp_path / "g.db"), Outils())
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))
    assert service.abandon_run(run["run_id"])["status"] == "abandoned"


def test_un_run_en_cours_annule_ne_part_pas_sur_l_etape_suivante(tmp_path) -> None:
    outils = Outils()
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    cree = service.create_composition(trois_etapes())

    async def scenario() -> dict[str, Any]:
        tache = asyncio.create_task(service.execute(cree["id"], {}))
        await outils.commence.wait()
        service.cancel_run(un_run(service), "on arrête")
        outils.libere.set()
        return await tache

    resultat = asyncio.run(scenario())

    assert outils.appels == ["x__a", "x__lent"]
    assert resultat["status"] == "abandoned"


def test_la_fin_de_l_etape_ne_reecrit_pas_l_annulation(tmp_path) -> None:
    outils = Outils()
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    cree = service.create_composition(trois_etapes())

    async def scenario() -> None:
        tache = asyncio.create_task(service.execute(cree["id"], {}))
        await outils.commence.wait()
        service.cancel_run(un_run(service), "on arrête")
        outils.libere.set()
        await tache

    asyncio.run(scenario())

    ligne = service.get_run(un_run(service))
    assert ligne["status"] == "abandoned"
    assert ligne["state"]["error"] == "on arrête"
    assert ligne["finished_at"]


def test_la_chronologie_dit_que_le_run_a_ete_annule(tmp_path) -> None:
    outils = Outils()
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    cree = service.create_composition(trois_etapes())

    async def scenario() -> None:
        tache = asyncio.create_task(service.execute(cree["id"], {}))
        await outils.commence.wait()
        service.cancel_run(un_run(service), "on arrête")
        outils.libere.set()
        await tache

    asyncio.run(scenario())

    genres = [e["kind"] for e in service.evenements(un_run(service))]
    assert "run_abandoned" in genres
    assert "run_completed" not in genres
    assert [e["step_id"] for e in service.evenements(un_run(service)) if e["kind"] == "step_started"] == [
        "a",
        "lent",
    ]
