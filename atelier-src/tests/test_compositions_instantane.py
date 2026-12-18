"""Un run garde la définition qu'il a reçue au lancement.

Avant, la reprise relisait la composition telle qu'elle était devenue : la
modifier pendant qu'un run attendait une réponse changeait ses étapes
restantes, et personne ne pouvait plus dire ce que le run avait réellement
exécuté.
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
    """Un faux serveur d'outils : il note ce qu'on lui demande."""

    def __init__(self) -> None:
        self.appels: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append((nom, arguments))
        return {"content": [{"type": "text", "text": json.dumps({"ok": True})}]}


@pytest.fixture
def outils() -> Outils:
    return Outils()


@pytest.fixture
def service(tmp_path: Path, outils: Outils) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), outils)


def avec_pause(outil: str = "x__ancien") -> dict[str, Any]:
    return {
        "name": "avec_pause",
        "description": "",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "demander",
                "type": "elicit",
                "elicit": {
                    "message": "Quel nom ?",
                    "schema": {
                        "type": "object",
                        "properties": {"nom": {"type": "string"}},
                        "required": ["nom"],
                    },
                },
            },
            {
                "step_id": "agir",
                "type": "tool",
                "tool": outil,
                "parameters": {"nom": "${demander.structured.nom}"},
            },
        ],
    }


def simple() -> dict[str, Any]:
    return {
        "name": "simple",
        "description": "",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [{"step_id": "a", "type": "tool", "tool": "x__ancien", "parameters": {}}],
    }


def instantane(service: CompositionService, run_id: str) -> dict[str, Any] | None:
    ligne = service.db.execute(
        "SELECT definition_json FROM composition_runs WHERE id = ?", (run_id,)
    ).fetchone()
    return json.loads(ligne["definition_json"]) if ligne["definition_json"] else None


def test_un_run_suspendu_garde_la_definition_du_lancement(service) -> None:
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))

    assert run["status"] == "suspended"
    figee = instantane(service, run["run_id"])
    assert figee is not None
    assert [e.get("tool") for e in figee["steps"]] == [None, "x__ancien"]


def test_un_run_termine_garde_aussi_sa_definition(service) -> None:
    cree = service.create_composition(simple())
    run = asyncio.run(service.execute(cree["id"], {}))

    assert run["status"] == "completed"
    assert instantane(service, run["run_id"]) is not None


def test_modifier_la_composition_ne_change_pas_un_run_en_attente(service, outils) -> None:
    cree = service.create_composition(avec_pause("x__ancien"))
    run = asyncio.run(service.execute(cree["id"], {}))

    service.update_composition(cree["id"], avec_pause("x__nouveau"))
    reprise = asyncio.run(service.resume(run["run_id"], {"nom": "Lille"}))

    assert reprise["status"] == "completed"
    assert [nom for nom, _ in outils.appels] == ["x__ancien"]


def test_un_nouveau_run_prend_la_definition_modifiee(service, outils) -> None:
    cree = service.create_composition(avec_pause("x__ancien"))
    service.update_composition(cree["id"], avec_pause("x__nouveau"))

    run = asyncio.run(service.execute(cree["id"], {}))
    asyncio.run(service.resume(run["run_id"], {"nom": "Lille"}))

    assert [nom for nom, _ in outils.appels] == ["x__nouveau"]


def test_un_run_sans_instantane_prend_la_composition_courante_puis_la_fige(service, outils) -> None:
    """Les runs écrits avant cette version n'ont pas d'instantané : on le crée à la reprise."""
    cree = service.create_composition(avec_pause("x__ancien"))
    run = asyncio.run(service.execute(cree["id"], {}))
    service.db.execute("UPDATE composition_runs SET definition_json = NULL WHERE id = ?", (run["run_id"],))
    service.db.commit()

    asyncio.run(service.resume(run["run_id"], {"nom": "Lille"}))

    assert [nom for nom, _ in outils.appels] == ["x__ancien"]
    assert instantane(service, run["run_id"]) is not None


def test_supprimer_la_composition_ne_perd_pas_la_definition_d_un_run_en_attente(service, outils) -> None:
    """Le run garde ce qu'il faut pour être repris : seule la liste des compositions change."""
    cree = service.create_composition(avec_pause("x__ancien"))
    run = asyncio.run(service.execute(cree["id"], {}))

    figee = instantane(service, run["run_id"])

    assert figee is not None and figee["name"] == "avec_pause"
