"""Au plus N runs en même temps : un flot de lancements ne noie pas le service, ni le GPU.

Comptent les runs qui occupent le moteur : en cours, ou en attente d'une
machine (job, pod, agent). Un run qui attend la personne ne compte pas : vingt
questions sans réponse ne doivent pas empêcher d'en lancer une vingt et unième.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from mcp_gateway.compositions.service import CompositionService, LimiteDeRuns
from mcp_gateway.db import connect


async def outils(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps({"state": "running"})}]}


def attend_un_job() -> dict[str, Any]:
    return {
        "name": "job",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "rendu",
                "type": "wait_until",
                "wait_until": {
                    "poll": {"tool": "x__statut", "done_when": {"path": "structured.state", "equals": "done"}}
                },
            }
        ],
    }


def attend_la_personne() -> dict[str, Any]:
    return {
        "name": "question",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "q",
                "type": "elicit",
                "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}},
            }
        ],
    }


@pytest.fixture
def svc(tmp_path):
    return CompositionService(connect(tmp_path / "g.db"), outils)


def lance(svc: CompositionService, comp_id: str) -> dict[str, Any]:
    return asyncio.run(svc.execute(comp_id, {}))


def test_au_dela_de_la_limite_un_lancement_est_refuse_en_clair(svc):
    svc.limite_de_runs = 2
    comp = svc.create_composition(attend_un_job())
    lance(svc, comp["id"])
    lance(svc, comp["id"])
    with pytest.raises(LimiteDeRuns) as exc:
        lance(svc, comp["id"])
    assert "2" in str(exc.value)
    assert len(svc.list_runs()) == 2, "rien n'est écrit pour le lancement refusé"


def test_un_run_termine_ou_annule_libere_sa_place(svc):
    svc.limite_de_runs = 1
    comp = svc.create_composition(attend_un_job())
    premier = lance(svc, comp["id"])
    svc.cancel_run(premier["run_id"], "inutile")
    assert lance(svc, comp["id"])["status"] == "suspended"


def test_une_demande_a_la_personne_ne_compte_pas(svc):
    svc.limite_de_runs = 1
    question = svc.create_composition(attend_la_personne())
    for _ in range(3):
        assert lance(svc, question["id"])["status"] == "suspended"
    job = svc.create_composition(attend_un_job())
    assert lance(svc, job["id"])["status"] == "suspended"


def test_la_limite_par_defaut_est_assez_large_pour_l_usage_courant(svc):
    assert svc.limite_de_runs >= 10
