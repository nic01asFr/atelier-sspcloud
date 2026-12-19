"""La file du GPU et la libération du détenteur, depuis l'écran (routes réservées au propriétaire)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from mcp_gateway.compositions.ressources import EtatDuGpu
from mcp_gateway.compositions.service import CompositionService, EngagementsAConfirmer
from mcp_gateway.db import connect


class Pods:
    def __init__(self, detenteur: str | None, externe: bool = False) -> None:
        self.detenteur, self.externe = detenteur, externe
        self.liberes: list[str] = []

    async def etat_service(self, service: str) -> str:
        return "pret"

    async def reveiller_service(self, service: str) -> None: ...

    async def arreter_service(self, service: str) -> None: ...

    async def etat_gpu(self) -> EtatDuGpu:
        return EtatDuGpu(self.detenteur, self.externe)

    async def basculer_gpu(self, projet: str) -> None:
        self.detenteur = projet

    async def rendre_gpu(self, projet: str) -> None:
        self.liberes.append(projet)
        if self.detenteur == projet:
            self.detenteur = None


async def outils(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


def en_file(service: CompositionService) -> str:
    cree = service.create_composition(
        {
            "name": "studio",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [
                {"step_id": "v", "type": "tool", "tool": "h3video__animate", "parameters": {}, "gpu": {"projet": "h3video"}}
            ],
        }
    )
    try:
        return asyncio.run(service.execute(cree["id"], {}))["run_id"]
    except EngagementsAConfirmer as exc:
        return asyncio.run(service.execute(cree["id"], {}, confirmation=exc.apercu["jeton"]))["run_id"]


@pytest.fixture
def banc(atelier, cle_du_proprietaire, tmp_path):
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    pods = Pods("autre-projet")
    service.brancher_les_pods(pods)
    atelier.app.state.compositions = service
    return atelier, service, pods, {"Authorization": f"Bearer {cle_du_proprietaire}"}


def test_la_file_du_gpu_dit_qui_attend_et_qui_tient(banc) -> None:
    client, service, _, entetes = banc
    run_id = en_file(service)
    r = client.get("/v1/composition-gpu", headers=entetes)
    assert r.status_code == 200, r.text
    file = r.json()["file"]
    assert [(f["run_id"], f["projet"], f["position"], f["detenteur"]) for f in file] == [
        (run_id, "h3video", 1, "autre-projet")
    ]


def test_liberer_le_detenteur_rend_le_slot(banc) -> None:
    client, service, pods, entetes = banc
    run_id = en_file(service)
    r = client.post(f"/v1/composition-runs/{run_id}/liberer-le-detenteur", headers=entetes)
    assert r.status_code == 200, r.text
    assert pods.liberes == ["autre-projet"]


def test_un_detenteur_externe_se_refuse_en_clair(banc) -> None:
    client, service, pods, entetes = banc
    pods.detenteur, pods.externe = "ue-desktop-0", True
    run_id = en_file(service)
    r = client.post(f"/v1/composition-runs/{run_id}/liberer-le-detenteur", headers=entetes)
    assert r.status_code == 400
    assert "ue-desktop-0" in r.text
    assert pods.liberes == []


def test_liberer_pour_un_run_inconnu_est_404(banc) -> None:
    client, _, _, entetes = banc
    assert client.post("/v1/composition-runs/inconnu/liberer-le-detenteur", headers=entetes).status_code == 404


def test_ces_routes_sont_reservees_au_proprietaire(banc) -> None:
    client, service, _, _ = banc
    run_id = en_file(service)
    assert client.get("/v1/composition-gpu").status_code in (401, 403)
    assert client.post(f"/v1/composition-runs/{run_id}/liberer-le-detenteur").status_code in (401, 403)


# ── l'aperçu des engagements, côté écran et côté agents ──────────────────────


def avec_gpu_comp(service: CompositionService) -> str:
    return service.create_composition(
        {
            "name": "studio",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [
                {"step_id": "v", "type": "tool", "tool": "h3video__animate", "parameters": {}, "gpu": {"projet": "h3video"}}
            ],
        }
    )["id"]


def test_lancer_depuis_l_ecran_rend_d_abord_l_apercu(banc) -> None:
    client, service, pods, entetes = banc
    pods.detenteur = None
    comp_id = avec_gpu_comp(service)
    r = client.post(f"/v1/compositions/{comp_id}/execute", headers=entetes, json={"inputs": {}})
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["status"] == "confirmation_requise"
    assert corps["engagements"][0]["reference"] == "h3video"
    assert service.list_runs() == []

    r = client.post(
        f"/v1/compositions/{comp_id}/execute", headers=entetes, json={"inputs": {}, "confirmation": corps["jeton"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"


def test_promouvoir_depuis_l_ecran_rend_d_abord_l_apercu(banc) -> None:
    client, service, pods, entetes = banc
    comp_id = avec_gpu_comp(service)
    r = client.post(f"/v1/compositions/{comp_id}/promote", headers=entetes)
    assert r.status_code == 200 and r.json()["status"] == "confirmation_requise", r.text
    r = client.post(
        f"/v1/compositions/{comp_id}/promote", headers=entetes, json={"confirmation": r.json()["jeton"]}
    )
    assert r.status_code == 200 and r.json()["status"] == "production", r.text


def test_le_meta_outil_rend_l_apercu_comme_une_reponse(banc) -> None:
    from mcp_gateway.mcp.gateway import _Appel, _gerer_run_composition

    _, service, pods, _ = banc
    pods.detenteur = None
    comp_id = avec_gpu_comp(service)

    class Passerelle:
        compositions = service

    def appel(**arguments: Any) -> _Appel:
        return _Appel("gateway_run_composition", arguments, None, False, None, None)

    resultat = asyncio.run(_gerer_run_composition(Passerelle(), appel(composition_id=comp_id)))
    assert not resultat.get("isError")
    corps = json.loads(resultat["content"][0]["text"])
    assert corps["status"] == "confirmation_requise"
    resultat = asyncio.run(
        _gerer_run_composition(Passerelle(), appel(composition_id=comp_id, confirmation=corps["jeton"]))
    )
    assert json.loads(resultat["content"][0]["text"])["status"] == "completed"


def test_trop_de_runs_est_un_429_lisible(banc) -> None:
    client, service, pods, entetes = banc
    service.limite_de_runs = 0
    cree = service.create_composition(
        {
            "name": "q",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
        }
    )
    r = client.post(f"/v1/compositions/{cree['id']}/execute", headers=entetes, json={"inputs": {}})
    assert r.status_code == 429, r.text
    assert "en même temps" in r.text
