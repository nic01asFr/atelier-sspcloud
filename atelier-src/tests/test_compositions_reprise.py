"""Un redémarrage de l'Atelier ne perd ni ne rejoue le travail d'un run.

Règle de l'étape incertaine : si l'Atelier s'arrête entre deux étapes, le run
repart seul à la suivante. S'il s'arrête pendant l'appel d'un outil, on ne sait
pas si l'outil a agi (un job GPU a peut-être été lancé) : le run attend la
confirmation de la personne, sauf si l'étape se déclare rejouable.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.executor import RunState, new_run_id
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect


class Outils:
    def __init__(self, echecs: set[str] | None = None, bloque: str | None = None) -> None:
        self.appels: list[str] = []
        self.echecs = echecs or set()
        self.bloque = bloque
        self.commence = asyncio.Event()

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        if nom == self.bloque:
            self.commence.set()
            await asyncio.Event().wait()  # ne rend jamais : l'Atelier s'arrête là
        if nom in self.echecs:
            return {"isError": True, "content": [{"type": "text", "text": "panne"}]}
        return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


def trois(rejouable_b: bool = False) -> dict[str, Any]:
    b = {"step_id": "b", "type": "tool", "tool": "x__b", "parameters": {}}
    if rejouable_b:
        b["rejouable"] = True
    return {
        "name": "trois",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}},
            b,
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
        ],
    }


def service(tmp_path: Path, outils: Outils) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), outils)


def run_arrete_apres(svc: CompositionService, comp_id: str, finies: list[str], commencee: str | None = None) -> str:
    """Un run « en cours » tel que l'Atelier l'a laissé en s'arrêtant."""
    definition = svc._load_definition(comp_id)
    run_id = new_run_id()
    state = RunState(
        step_results={e: {"text": "{}", "structured": {"ok": e}, "image": None, "isError": False} for e in finies},
        step_status={e: "succeeded" for e in finies},
        next_step_index=len(finies),
    )
    svc._insert_run(run_id, comp_id, "running", state, definition)
    for e in finies:
        svc._noter(run_id, "step_started", e, {})
        svc._noter(run_id, "step_succeeded", e, {})
    if commencee:
        svc._noter(run_id, "step_started", commencee, {})
    return run_id


def statut(svc: CompositionService, run_id: str) -> str:
    return svc.get_run(run_id)["status"]


# ── L'état est écrit après chaque étape ────────────────────────────────────


def test_l_etat_d_un_run_en_cours_porte_les_etapes_deja_faites(tmp_path) -> None:
    outils = Outils(bloque="x__b")
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())

    async def scenario() -> None:
        tache = asyncio.create_task(svc.execute(cree["id"], {}))
        await outils.commence.wait()
        tache.cancel()  # l'Atelier s'arrête pendant l'appel de b
        with pytest.raises(asyncio.CancelledError):
            await tache

    asyncio.run(scenario())

    ligne = svc.get_run(svc.db.execute("SELECT id FROM composition_runs").fetchone()["id"])
    assert ligne["status"] == "running"
    assert ligne["state"]["step_status"]["a"] == "succeeded"
    assert ligne["state"]["step_results"]["a"]["structured"] == {"ok": "x__a"}


# ── Redémarrage ────────────────────────────────────────────────────────────


def test_apres_une_etape_terminee_le_run_repart_seul_a_la_suivante(tmp_path) -> None:
    outils = Outils()
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run_id = run_arrete_apres(svc, cree["id"], ["a"])

    repris = asyncio.run(svc.reprendre_apres_redemarrage())

    assert repris == [run_id]
    assert statut(svc, run_id) == "completed"
    assert outils.appels == ["x__b", "x__c"]


def test_un_run_repris_seul_dit_qu_il_a_ete_interrompu_puis_repris(tmp_path) -> None:
    svc = service(tmp_path, Outils())
    cree = svc.create_composition(trois())
    run_id = run_arrete_apres(svc, cree["id"], ["a"])

    asyncio.run(svc.reprendre_apres_redemarrage())

    genres = [e["kind"] for e in svc.evenements(run_id)]
    assert genres.index("run_interrupted") < genres.index("run_retried") < genres.index("run_completed")


def test_pendant_l_appel_d_un_outil_le_run_attend_la_confirmation(tmp_path) -> None:
    outils = Outils()
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run_id = run_arrete_apres(svc, cree["id"], ["a"], commencee="b")

    repris = asyncio.run(svc.reprendre_apres_redemarrage())

    assert repris == []
    assert statut(svc, run_id) == "interrupted"
    assert outils.appels == []
    interruption = next(e for e in svc.evenements(run_id) if e["kind"] == "run_interrupted")
    assert interruption["detail"]["etape_incertaine"] == "b"
    assert "peut-être" in svc.get_run(run_id)["state"]["error"]


def test_la_relance_d_une_etape_incertaine_demande_confirmation(tmp_path) -> None:
    outils = Outils()
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run_id = run_arrete_apres(svc, cree["id"], ["a"], commencee="b")
    asyncio.run(svc.reprendre_apres_redemarrage())

    with pytest.raises(ValueError, match="peut-être"):
        asyncio.run(svc.retry_run(run_id))

    assert outils.appels == []
    assert statut(svc, run_id) == "interrupted"


def test_confirmee_la_relance_rejoue_l_etape_incertaine_et_la_suite(tmp_path) -> None:
    outils = Outils()
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run_id = run_arrete_apres(svc, cree["id"], ["a"], commencee="b")
    asyncio.run(svc.reprendre_apres_redemarrage())

    resultat = asyncio.run(svc.retry_run(run_id, confirmer=True))

    assert resultat["status"] == "completed"
    assert outils.appels == ["x__b", "x__c"]


def test_une_etape_rejouable_est_rejouee_sans_confirmation(tmp_path) -> None:
    outils = Outils()
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois(rejouable_b=True))
    run_id = run_arrete_apres(svc, cree["id"], ["a"], commencee="b")

    repris = asyncio.run(svc.reprendre_apres_redemarrage())

    assert repris == [run_id]
    assert statut(svc, run_id) == "completed"
    assert outils.appels == ["x__b", "x__c"]


def test_un_run_sans_chronologie_n_est_pas_rejoue_a_l_aveugle(tmp_path) -> None:
    """Un run d'avant la chronologie : on ne sait pas où il en était, la personne décide."""
    outils = Outils()
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run_id = new_run_id()
    svc.db.execute(
        "INSERT INTO composition_runs (id, composition_id, status, state_json) VALUES (?, ?, 'running', ?)",
        (run_id, cree["id"], json.dumps(RunState().to_dict())),
    )
    svc.db.commit()

    repris = asyncio.run(svc.reprendre_apres_redemarrage())

    assert repris == []
    assert statut(svc, run_id) == "interrupted"
    assert outils.appels == []


def test_un_run_en_attente_n_est_pas_touche_par_le_redemarrage(tmp_path) -> None:
    svc = service(tmp_path, Outils())
    cree = svc.create_composition(avec_pause())
    run = asyncio.run(svc.execute(cree["id"], {}))

    asyncio.run(svc.reprendre_apres_redemarrage())

    assert statut(svc, run["run_id"]) == "suspended"


def test_le_redemarrage_rejoue_une_seule_fois(tmp_path) -> None:
    outils = Outils()
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run_arrete_apres(svc, cree["id"], ["a"])

    asyncio.run(svc.reprendre_apres_redemarrage())
    asyncio.run(svc.reprendre_apres_redemarrage())

    assert outils.appels == ["x__b", "x__c"]


# ── Relance ────────────────────────────────────────────────────────────────


def test_un_run_en_echec_reprend_a_l_etape_en_echec(tmp_path) -> None:
    outils = Outils(echecs={"x__b"})
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run = asyncio.run(svc.execute(cree["id"], {}))
    assert run["status"] == "failed"

    outils.echecs.clear()
    resultat = asyncio.run(svc.retry_run(run["run_id"]))

    assert resultat["status"] == "completed"
    assert outils.appels == ["x__a", "x__b", "x__b", "x__c"]
    assert svc.get_run(run["run_id"])["state"]["error"] is None


def test_la_relance_depuis_le_debut_ouvre_un_nouveau_run_lie_au_premier(tmp_path) -> None:
    outils = Outils(echecs={"x__b"})
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run = asyncio.run(svc.execute(cree["id"], {}))

    outils.echecs.clear()
    nouveau = asyncio.run(svc.retry_run(run["run_id"], depuis="debut"))

    assert nouveau["run_id"] != run["run_id"]
    assert nouveau["status"] == "completed"
    assert svc.get_run(nouveau["run_id"])["parent_run_id"] == run["run_id"]
    assert outils.appels.count("x__a") == 2
    assert statut(svc, run["run_id"]) == "failed"


def test_on_ne_relance_pas_un_run_termine(tmp_path) -> None:
    svc = service(tmp_path, Outils())
    cree = svc.create_composition(trois())
    run = asyncio.run(svc.execute(cree["id"], {}))

    with pytest.raises(ValueError, match="interrompue ou en échec"):
        asyncio.run(svc.retry_run(run["run_id"]))


def test_on_ne_relance_pas_un_run_en_cours(tmp_path) -> None:
    svc = service(tmp_path, Outils())
    cree = svc.create_composition(trois())
    run_id = run_arrete_apres(svc, cree["id"], ["a"])

    with pytest.raises(ValueError, match="interrompue ou en échec"):
        asyncio.run(svc.retry_run(run_id))


def test_une_relance_inconnue_est_une_cle_absente(tmp_path) -> None:
    svc = service(tmp_path, Outils())
    with pytest.raises(KeyError):
        asyncio.run(svc.retry_run("inconnu"))


def test_deux_relances_ensemble_n_en_font_passer_qu_une(tmp_path) -> None:
    outils = Outils(echecs={"x__b"})
    svc = service(tmp_path, outils)
    cree = svc.create_composition(trois())
    run = asyncio.run(svc.execute(cree["id"], {}))
    outils.echecs.clear()

    asyncio.run(svc.retry_run(run["run_id"]))
    with pytest.raises(ValueError):
        asyncio.run(svc.retry_run(run["run_id"]))

    assert outils.appels.count("x__c") == 1
