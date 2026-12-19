"""Chaque appel d'outil d'une composition laisse une ligne au journal unique.

La passerelle journalisait les compositions (créer, lancer, promouvoir) mais pas
ce qu'elles faisaient : on savait qu'un run avait eu lieu, pas quels outils il
avait appelés, pour qui, ni en combien de temps.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect


class Outils:
    def __init__(self, echecs: set[str] | None = None) -> None:
        self.echecs = echecs or set()

    async def __call__(self, nom: str, arguments: dict[str, Any], session_id: str | None = None) -> dict[str, Any]:
        await asyncio.sleep(0.005)
        if nom in self.echecs:
            return {"isError": True, "content": [{"type": "text", "text": "panne"}]}
        return {"content": [{"type": "text", "text": json.dumps({"secret_du_resultat": "zzz"})}]}


def definition() -> dict[str, Any]:
    return {
        "name": "deux",
        "input_schema": {"type": "object", "properties": {"mot": {"type": "string"}}},
        "steps": [
            {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {"jeton": "${input.mot}"}},
            {"step_id": "b", "type": "tool", "tool": "x__b", "parameters": {}},
        ],
    }


def lignes(svc: CompositionService) -> list[dict[str, Any]]:
    return [
        json.loads(r["detail_json"])
        for r in svc.db.execute("SELECT detail_json FROM audit_log WHERE event = 'composition.step' ORDER BY id")
    ]


def fabrique(tmp_path: Path, echecs: set[str] | None = None) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), Outils(echecs))


def test_chaque_appel_d_outil_est_journalise(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(definition())
    run = asyncio.run(svc.execute(cree["id"], {"mot": "hunter2"}, session_id="session-7", acteur="Nicolas"))

    journal = lignes(svc)
    assert [(l["step_id"], l["tool"], l["statut"]) for l in journal] == [("a", "x__a", "ok"), ("b", "x__b", "ok")]
    assert all(l["run_id"] == run["run_id"] and l["composition"] == "deux" for l in journal)


def test_la_ligne_porte_l_acteur_et_la_duree(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(definition())
    asyncio.run(svc.execute(cree["id"], {"mot": "x"}, session_id="session-7", acteur="Nicolas"))

    premiere = lignes(svc)[0]
    assert premiere["acteur"] == "Nicolas"
    assert isinstance(premiere["duree_ms"], int) and premiere["duree_ms"] >= 0


def test_un_appel_en_echec_dit_pourquoi(tmp_path) -> None:
    svc = fabrique(tmp_path, echecs={"x__a"})
    cree = svc.create_composition(definition())
    asyncio.run(svc.execute(cree["id"], {"mot": "x"}))

    journal = lignes(svc)
    assert [(l["step_id"], l["statut"]) for l in journal] == [("a", "echec")]
    assert "panne" in journal[0]["erreur"]


def test_ni_les_valeurs_envoyees_ni_le_resultat_n_entrent_au_journal(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(definition())
    asyncio.run(svc.execute(cree["id"], {"mot": "hunter2"}))

    brut = json.dumps(lignes(svc))
    assert "hunter2" not in brut and "zzz" not in brut


def test_une_etape_qui_n_est_pas_un_outil_n_entre_pas_au_journal(tmp_path) -> None:
    svc = fabrique(tmp_path)
    pause = {
        "name": "pause",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "q",
                "type": "elicit",
                "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}},
            }
        ],
    }
    cree = svc.create_composition(pause)
    asyncio.run(svc.execute(cree["id"], {}))
    assert lignes(svc) == []


def test_le_run_garde_qui_l_a_lance(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(definition())
    run = asyncio.run(svc.execute(cree["id"], {"mot": "x"}, session_id="session-7", acteur="Nicolas"))
    assert svc.get_run(run["run_id"])["launched_by"] == "Nicolas"


def test_l_identifiant_de_session_n_apparait_nulle_part(tmp_path) -> None:
    """Une session est un secret : ni le run, ni sa chronologie, ni le journal ne la portent."""
    svc = fabrique(tmp_path)
    cree = svc.create_composition(definition())
    run = asyncio.run(svc.execute(cree["id"], {"mot": "x"}, session_id="session-secrete"))

    partout = json.dumps(
        [svc.get_run(run["run_id"]), svc.evenements(run["run_id"]), lignes(svc)], default=str
    )
    assert "session-secrete" not in partout
    assert svc.get_run(run["run_id"])["launched_by"] == "session"


def test_un_essai_sans_enregistrement_ne_journalise_pas_les_etapes(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(definition())
    asyncio.run(svc.execute(cree["id"], {"mot": "x"}, persist=False))
    assert lignes(svc) == []
