"""Une transition d'état se fait d'un état attendu à un autre, en une instruction.

Le planificateur, une reprise manuelle, un agent qui termine, un abandon depuis
l'écran : plusieurs peuvent arriver ensemble sur le même run, parfois depuis
d'autres fils d'exécution. Lire l'état puis l'écrire en deux temps laisse passer
deux gagnants ; ici l'écriture est conditionnée à l'état attendu, et celui qui
perd le sait.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.executor import RunState
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect


class Outils:
    def __init__(self) -> None:
        self.appels: list[str] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        return {"content": [{"type": "text", "text": "{}"}]}


@pytest.fixture
def outils() -> Outils:
    return Outils()


@pytest.fixture
def service(tmp_path: Path, outils: Outils) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), outils)


def avec_pause() -> dict[str, Any]:
    return {
        "name": "avec_pause",
        "description": "",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "demander",
                "type": "elicit",
                "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}},
            },
            {"step_id": "agir", "type": "tool", "tool": "x__agir", "parameters": {}},
        ],
    }


def run_suspendu(service: CompositionService) -> str:
    cree = service.create_composition(avec_pause())
    return asyncio.run(service.execute(cree["id"], {}))["run_id"]


def statut(service: CompositionService, run_id: str) -> str:
    return service.db.execute("SELECT status FROM composition_runs WHERE id = ?", (run_id,)).fetchone()[
        "status"
    ]


def etat(service: CompositionService, run_id: str) -> RunState:
    ligne = service.db.execute("SELECT state_json FROM composition_runs WHERE id = ?", (run_id,)).fetchone()
    return RunState.from_dict(json.loads(ligne["state_json"]))


def test_la_transition_attendue_reussit_une_fois(service) -> None:
    run_id = run_suspendu(service)
    state = etat(service, run_id)

    premiere = service._update_run(run_id, "running", state, attendu="suspended")
    seconde = service._update_run(run_id, "running", state, attendu="suspended")

    assert (premiere, seconde) == (True, False)
    assert statut(service, run_id) == "running"


def test_une_transition_perdue_n_ecrit_rien(service) -> None:
    run_id = run_suspendu(service)
    state = etat(service, run_id)
    service._update_run(run_id, "abandoned", state, attendu={"suspended"})

    perdue = service._update_run(run_id, "running", state, attendu="suspended")

    assert perdue is False
    assert statut(service, run_id) == "abandoned"


def test_sans_etat_attendu_l_ecriture_reste_inconditionnelle(service) -> None:
    run_id = run_suspendu(service)
    state = etat(service, run_id)

    assert service._update_run(run_id, "failed", state) is True
    assert statut(service, run_id) == "failed"


def test_reprendre_deux_fois_ne_joue_l_etape_qu_une_fois(service, outils) -> None:
    run_id = run_suspendu(service)

    asyncio.run(service.resume(run_id, {}))
    with pytest.raises(RuntimeError, match="n'est pas suspendu"):
        asyncio.run(service.resume(run_id, {}))

    assert outils.appels == ["x__agir"]


def test_une_reprise_battue_de_vitesse_ne_rejoue_rien(service, outils, monkeypatch) -> None:
    """Un autre acteur a abandonné le run entre la lecture de l'état et son écriture."""
    run_id = run_suspendu(service)
    reelle = service._update_run

    def abandon_juste_avant(rid: str, statut_demande: str, state: RunState, **kw: Any):
        if statut_demande == "running":
            service.db.execute("UPDATE composition_runs SET status = 'abandoned' WHERE id = ?", (rid,))
            service.db.commit()
        return reelle(rid, statut_demande, state, **kw)

    monkeypatch.setattr(service, "_update_run", abandon_juste_avant)

    with pytest.raises(RuntimeError, match="n'est plus suspendu"):
        asyncio.run(service.resume(run_id, {}))

    assert outils.appels == []
    assert statut(service, run_id) == "abandoned"


def test_abandonner_un_run_deja_termine_est_refuse(service) -> None:
    run_id = run_suspendu(service)
    asyncio.run(service.resume(run_id, {}))

    with pytest.raises(ValueError, match="en attente"):
        service.abandon_run(run_id)

    assert statut(service, run_id) == "completed"
