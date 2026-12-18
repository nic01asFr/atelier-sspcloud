"""Les runs terminés depuis longtemps s'effacent ; jamais un run encore vivant."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect

IMAGE = base64.b64encode(bytes(range(256)) * 400).decode()


class Outils:
    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if nom == "x__carte":
            return {"content": [{"type": "image", "data": IMAGE, "mimeType": "image/png"}]}
        return {"content": [{"type": "text", "text": json.dumps({"ok": True})}]}


def simple() -> dict[str, Any]:
    return {
        "name": "simple",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [{"step_id": "carte", "type": "tool", "tool": "x__carte", "parameters": {}}],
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
            }
        ],
    }


def vieillir(svc: CompositionService, run_id: str, jours: int) -> None:
    svc.db.execute(
        "UPDATE composition_runs SET finished_at = datetime('now', ?), updated_at = datetime('now', ?) WHERE id = ?",
        (f"-{jours} days", f"-{jours} days", run_id),
    )
    svc.db.commit()


def existe(svc: CompositionService, run_id: str) -> bool:
    return svc.db.execute("SELECT 1 FROM composition_runs WHERE id = ?", (run_id,)).fetchone() is not None


def fabrique(tmp_path: Path) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), Outils())


def test_un_run_termine_depuis_plus_de_90_jours_est_efface(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(simple())
    run = asyncio.run(svc.execute(cree["id"], {}))
    vieillir(svc, run["run_id"], 120)

    assert svc.purger() == 1

    assert not existe(svc, run["run_id"])
    assert svc.evenements(run["run_id"]) == []
    assert not (tmp_path / "runs" / run["run_id"]).exists()


def test_un_run_recent_reste(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(simple())
    run = asyncio.run(svc.execute(cree["id"], {}))
    vieillir(svc, run["run_id"], 10)

    assert svc.purger() == 0
    assert existe(svc, run["run_id"])


def test_la_duree_se_regle(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(simple())
    run = asyncio.run(svc.execute(cree["id"], {}))
    vieillir(svc, run["run_id"], 10)

    assert svc.purger(jours=7) == 1


def test_un_run_en_attente_n_est_jamais_efface(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(avec_pause())
    run = asyncio.run(svc.execute(cree["id"], {}))
    svc.db.execute(
        "UPDATE composition_runs SET updated_at = datetime('now', '-400 days') WHERE id = ?", (run["run_id"],)
    )
    svc.db.commit()

    assert svc.purger() == 0
    assert existe(svc, run["run_id"])


def test_un_run_en_cours_ou_interrompu_n_est_jamais_efface(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(simple())
    for statut in ("running", "interrupted"):
        run = asyncio.run(svc.execute(cree["id"], {}))
        svc.db.execute("UPDATE composition_runs SET status = ? WHERE id = ?", (statut, run["run_id"]))
        vieillir(svc, run["run_id"], 400)

    assert svc.purger() == 0


def test_un_run_en_echec_ou_annule_ancien_est_efface(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(simple())
    ids = []
    for statut in ("failed", "abandoned"):
        run = asyncio.run(svc.execute(cree["id"], {}))
        svc.db.execute("UPDATE composition_runs SET status = ? WHERE id = ?", (statut, run["run_id"]))
        vieillir(svc, run["run_id"], 400)
        ids.append(run["run_id"])

    assert svc.purger() == 2
    assert not any(existe(svc, i) for i in ids)


def test_un_ancien_run_sans_date_de_fin_se_date_de_sa_derniere_mise_a_jour(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(simple())
    run = asyncio.run(svc.execute(cree["id"], {}))
    svc.db.execute(
        "UPDATE composition_runs SET finished_at = NULL, updated_at = datetime('now', '-200 days') WHERE id = ?",
        (run["run_id"],),
    )
    svc.db.commit()

    assert svc.purger() == 1


def test_la_purge_garde_la_composition(tmp_path) -> None:
    svc = fabrique(tmp_path)
    cree = svc.create_composition(simple())
    run = asyncio.run(svc.execute(cree["id"], {}))
    vieillir(svc, run["run_id"], 120)

    svc.purger()

    assert svc.get_composition(cree["id"]) is not None
