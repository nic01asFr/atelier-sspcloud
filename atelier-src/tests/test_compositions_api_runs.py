"""Les exécutions de compositions, lisibles et pilotables depuis l'Atelier (API de l'écran)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect


class Outils:
    def __init__(self) -> None:
        self.echecs: set[str] = set()

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if nom in self.echecs:
            return {"isError": True, "content": [{"type": "text", "text": "panne"}]}
        return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


def deux() -> dict[str, Any]:
    return {
        "name": "deux",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}},
            {"step_id": "b", "type": "tool", "tool": "x__b", "parameters": {}},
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
            }
        ],
    }


@pytest.fixture
def banc(atelier, cle_du_proprietaire, tmp_path):
    outils = Outils()
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    atelier.app.state.compositions = service
    entetes = {"Authorization": f"Bearer {cle_du_proprietaire}"}
    return atelier, service, outils, entetes


def test_la_liste_des_runs_dit_ou_en_est_chacun(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(deux())
    asyncio.run(service.execute(cree["id"], {}))

    r = client.get("/v1/composition-runs", headers=entetes)

    assert r.status_code == 200, r.text
    run = r.json()["runs"][0]
    assert run["composition_name"] == "deux" and run["status"] == "completed"
    assert run["finished_at"] and "launched_by" in run


def test_la_liste_se_filtre_par_statut(banc) -> None:
    client, service, _, entetes = banc
    a = service.create_composition(deux())
    p = service.create_composition(avec_pause())
    asyncio.run(service.execute(a["id"], {}))
    asyncio.run(service.execute(p["id"], {}))

    r = client.get("/v1/composition-runs?status=suspended", headers=entetes)

    assert [x["status"] for x in r.json()["runs"]] == ["suspended"]


def test_la_liste_se_filtre_par_composition(banc) -> None:
    client, service, _, entetes = banc
    a = service.create_composition(deux())
    p = service.create_composition(avec_pause())
    asyncio.run(service.execute(a["id"], {}))
    asyncio.run(service.execute(p["id"], {}))

    r = client.get(f"/v1/composition-runs?composition_id={p['id']}", headers=entetes)

    assert [x["composition_name"] for x in r.json()["runs"]] == ["pause"]


def test_le_detail_porte_la_chronologie(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(deux())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.get(f"/v1/composition-runs/{run['run_id']}", headers=entetes)

    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["status"] == "completed"
    assert [e["kind"] for e in corps["events"]][0] == "run_started"
    assert [e["kind"] for e in corps["events"]][-1] == "run_completed"


def test_un_run_inconnu_est_404(banc) -> None:
    client, _, _, entetes = banc
    assert client.get("/v1/composition-runs/inconnu", headers=entetes).status_code == 404


def test_annuler_un_run_en_attente(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.post(
        f"/v1/composition-runs/{run['run_id']}/cancel", headers=entetes, json={"raison": "plus utile"}
    )

    assert r.status_code == 200, r.text
    assert r.json()["status"] == "abandoned"


def test_annuler_un_run_termine_est_400(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(deux())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.post(f"/v1/composition-runs/{run['run_id']}/cancel", headers=entetes, json={})

    assert r.status_code == 400
    assert "en attente ou en cours" in r.text


def test_annuler_un_run_inconnu_est_404(banc) -> None:
    client, _, _, entetes = banc
    assert client.post("/v1/composition-runs/inconnu/cancel", headers=entetes, json={}).status_code == 404


def test_relancer_un_run_en_echec(banc) -> None:
    client, service, outils, entetes = banc
    cree = service.create_composition(deux())
    outils.echecs.add("x__b")
    run = asyncio.run(service.execute(cree["id"], {}))
    outils.echecs.clear()

    r = client.post(f"/v1/composition-runs/{run['run_id']}/retry", headers=entetes, json={})

    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"


def test_relancer_un_run_termine_est_400(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(deux())
    run = asyncio.run(service.execute(cree["id"], {}))

    r = client.post(f"/v1/composition-runs/{run['run_id']}/retry", headers=entetes, json={})

    assert r.status_code == 400
    assert "interrompue ou en échec" in r.text


def test_relancer_un_run_inconnu_est_404(banc) -> None:
    client, _, _, entetes = banc
    assert client.post("/v1/composition-runs/inconnu/retry", headers=entetes, json={}).status_code == 404


def test_une_etape_incertaine_demande_confirmation_par_la_route(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(deux())
    from mcp_gateway.compositions.executor import RunState, new_run_id

    run_id = new_run_id()
    service._insert_run(run_id, cree["id"], "running", RunState(), service._load_definition(cree["id"]))
    service._noter(run_id, "step_started", "a", {})
    asyncio.run(service.reprendre_apres_redemarrage())

    sans = client.post(f"/v1/composition-runs/{run_id}/retry", headers=entetes, json={})
    avec = client.post(f"/v1/composition-runs/{run_id}/retry", headers=entetes, json={"confirmer": True})

    assert sans.status_code == 409 and "peut-être" in sans.text
    assert avec.status_code == 200 and avec.json()["status"] == "completed"
    detail = client.get(f"/v1/composition-runs/{run_id}", headers=entetes).json()
    assert detail["etape_incertaine"] is None


def test_le_detail_d_un_run_interrompu_nomme_l_etape_incertaine(banc) -> None:
    client, service, _, entetes = banc
    cree = service.create_composition(deux())
    from mcp_gateway.compositions.executor import RunState, new_run_id

    run_id = new_run_id()
    service._insert_run(run_id, cree["id"], "running", RunState(), service._load_definition(cree["id"]))
    service._noter(run_id, "step_started", "a", {})
    asyncio.run(service.reprendre_apres_redemarrage())

    detail = client.get(f"/v1/composition-runs/{run_id}", headers=entetes).json()

    assert detail["status"] == "interrupted"
    assert detail["etape_incertaine"] == "a"


def test_sans_la_cle_du_proprietaire_rien_ne_passe(banc) -> None:
    client, _, _, _ = banc
    assert client.get("/v1/composition-runs").status_code in (401, 403)
    assert client.post("/v1/composition-runs/x/cancel", json={}).status_code in (401, 403)
    assert client.post("/v1/composition-runs/x/retry", json={}).status_code in (401, 403)
