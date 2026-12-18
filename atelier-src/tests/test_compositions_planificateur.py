"""Le planificateur : ce qui reprend un run sans que personne n'y touche.

Une tâche du service passe toutes les 5 s : elle reprend les attentes échues,
interroge les jobs dont l'heure est venue et fait expirer les demandes laissées
sans réponse. L'horloge est injectable : on avance le temps sans dormir.
"""

from __future__ import annotations

import asyncio
import functools
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from mcp_gateway.compositions.planificateur import Planificateur
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect

T0 = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)


def apres(secondes: float) -> datetime:
    return T0 + timedelta(seconds=secondes)


def asynchrone(fonction):
    @functools.wraps(fonction)
    def enveloppe(*args, **kwargs):
        return asyncio.run(fonction(*args, **kwargs))

    return enveloppe


class Outils:
    """Un job de rendu qui finit au bout de `duree_s` secondes de l'horloge simulée."""

    def __init__(self, horloge: dict[str, datetime], duree_s: float = 180) -> None:
        self.horloge = horloge
        self.duree_s = duree_s
        self.appels: list[str] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        if nom == "h3video__statut":
            fini = (self.horloge["maintenant"] - T0).total_seconds() >= self.duree_s
            return {"content": [{"type": "text", "text": json.dumps({"state": "done" if fini else "running"})}]}
        return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


def monter(tmp_path: Path, duree_s: float = 180) -> tuple[CompositionService, Outils, dict[str, datetime]]:
    horloge = {"maintenant": T0}
    outils = Outils(horloge, duree_s)
    svc = CompositionService(connect(tmp_path / "g.db"), outils)
    svc._horloge = lambda: horloge["maintenant"]
    return svc, outils, horloge


def pause(secondes: int) -> dict[str, Any]:
    return {
        "name": "pause",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "attente", "type": "wait_until", "wait_until": {"wait_seconds": secondes}},
            {"step_id": "apres", "type": "tool", "tool": "x__apres", "parameters": {}},
        ],
    }


def job() -> dict[str, Any]:
    return {
        "name": "job",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "rendu",
                "type": "wait_until",
                "rejouable": True,
                "wait_until": {
                    "poll": {
                        "tool": "h3video__statut",
                        "done_when": {"path": "structured.state", "equals": "done"},
                        "every_seconds": 30,
                        "max_seconds": 3600,
                    }
                },
            },
            {"step_id": "apres", "type": "tool", "tool": "x__apres", "parameters": {}},
        ],
    }


def demande(**cfg: Any) -> dict[str, Any]:
    return {
        "name": "demande",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "q",
                "type": "elicit",
                "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}, **cfg},
            }
        ],
    }


# ── les échéances ────────────────────────────────────────────────────────────


@asynchrone
async def test_une_attente_de_duree_reprend_seule_a_l_echeance(tmp_path):
    svc, outils, horloge = monter(tmp_path)
    comp = svc.create_composition(pause(60))
    run = await svc.execute(comp["id"], {})
    assert run["status"] == "suspended"
    planificateur = Planificateur(svc)

    horloge["maintenant"] = apres(30)
    await planificateur.passer()
    assert svc.get_run(run["run_id"])["status"] == "suspended"

    horloge["maintenant"] = apres(61)
    await planificateur.passer()
    assert svc.get_run(run["run_id"])["status"] == "completed"
    assert "x__apres" in outils.appels


@asynchrone
async def test_une_echeance_n_est_reprise_qu_une_fois(tmp_path):
    svc, outils, horloge = monter(tmp_path)
    comp = svc.create_composition(pause(10))
    run = await svc.execute(comp["id"], {})
    horloge["maintenant"] = apres(11)
    planificateur = Planificateur(svc)
    await asyncio.gather(planificateur.passer(), planificateur.passer())
    assert outils.appels.count("x__apres") == 1
    assert svc.get_run(run["run_id"])["status"] == "completed"


# ── le faux job de trois minutes ─────────────────────────────────────────────


@asynchrone
async def test_un_job_de_trois_minutes_est_attendu_sans_appel_manuel(tmp_path):
    svc, outils, horloge = monter(tmp_path, duree_s=180)
    comp = svc.create_composition(job())
    run = await svc.execute(comp["id"], {})
    planificateur = Planificateur(svc)
    for seconde in range(0, 400, 5):  # un passage toutes les 5 s
        horloge["maintenant"] = apres(seconde)
        await planificateur.passer()
        if svc.get_run(run["run_id"])["status"] == "completed":
            break
    fini = svc.get_run(run["run_id"])
    assert fini["status"] == "completed"
    rendu = fini["state"]["step_results"]["rendu"]
    assert 180 <= rendu["waited_seconds"] < 215
    assert rendu["polls"] == 7  # à 0, 30, 60, 90, 120, 150, 180 s : pas une interrogation par passage
    assert "x__apres" in outils.appels


# ── l'expiration des demandes ────────────────────────────────────────────────


@asynchrone
async def test_une_demande_avec_delai_explicite_expire(tmp_path):
    svc, _, horloge = monter(tmp_path)
    comp = svc.create_composition(demande(ttl_seconds=60))
    run = await svc.execute(comp["id"], {})
    planificateur = Planificateur(svc)
    horloge["maintenant"] = apres(30)
    await planificateur.passer()
    assert svc.get_run(run["run_id"])["status"] == "suspended"
    horloge["maintenant"] = apres(61)
    await planificateur.passer()
    expire = svc.get_run(run["run_id"])
    assert expire["status"] == "failed"
    assert "q" in expire["state"]["error"] and "60" in expire["state"]["error"]


@asynchrone
async def test_une_demande_sans_delai_explicite_n_expire_jamais(tmp_path):
    """Une personne qui revient le lendemain doit retrouver sa question."""
    svc, _, horloge = monter(tmp_path)
    comp = svc.create_composition(demande())
    run = await svc.execute(comp["id"], {})
    horloge["maintenant"] = apres(30 * 86400)
    await Planificateur(svc).passer()
    assert svc.get_run(run["run_id"])["status"] == "suspended"


# ── la tenue du planificateur ────────────────────────────────────────────────


@asynchrone
async def test_une_panne_sur_un_run_ne_prive_pas_les_autres(tmp_path):
    svc, outils, horloge = monter(tmp_path)
    comp = svc.create_composition(pause(10))
    premier = await svc.execute(comp["id"], {})
    second = await svc.execute(comp["id"], {})
    horloge["maintenant"] = apres(11)
    reprendre = svc._reprendre_seul
    appels = {"n": 0}

    async def capricieux(*args: Any, **kwargs: Any):
        appels["n"] += 1
        if appels["n"] == 1:
            raise RuntimeError("panne")
        return await reprendre(*args, **kwargs)

    svc._reprendre_seul = capricieux
    await Planificateur(svc).passer()
    statuts = {svc.get_run(r["run_id"])["status"] for r in (premier, second)}
    assert "completed" in statuts


@asynchrone
async def test_la_tache_reprend_un_run_echu_puis_s_arrete_proprement(tmp_path):
    outils_horloge = {"maintenant": datetime.now(timezone.utc)}
    svc = CompositionService(connect(tmp_path / "g.db"), Outils(outils_horloge))
    comp = svc.create_composition(
        {
            "name": "p",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [
                {
                    "step_id": "attente",
                    "type": "wait_until",
                    "wait_until": {"resume_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()},
                },
                {"step_id": "apres", "type": "tool", "tool": "x__apres", "parameters": {}},
            ],
        }
    )
    run = await svc.execute(comp["id"], {})
    planificateur = Planificateur(svc, intervalle_s=0.01)
    tache = planificateur.demarrer()
    for _ in range(100):
        if svc.get_run(run["run_id"])["status"] == "completed":
            break
        await asyncio.sleep(0.02)
    await planificateur.arreter()
    assert svc.get_run(run["run_id"])["status"] == "completed"
    assert tache.done()
