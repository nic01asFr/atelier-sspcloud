"""Attendre la fin d'un job : `wait_until` avec interrogation.

L'étape lance rien : elle interroge un outil de statut à intervalle régulier
jusqu'à `done_when` (réussie), `failed_when` (échec) ou une limite (durée,
erreurs consécutives). Le run reste suspendu entre deux interrogations ; aucun
appel manuel n'est nécessaire.
"""

from __future__ import annotations

import asyncio
import functools
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.executor import CompositionDefinition
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.compositions.validate import DefinitionRefusee
from mcp_gateway.db import connect

def asynchrone(fonction):
    """Le projet n'a pas de greffon asyncio pour pytest : chaque épreuve asynchrone a sa boucle."""

    @functools.wraps(fonction)
    def enveloppe(*args, **kwargs):
        return asyncio.run(fonction(*args, **kwargs))

    return enveloppe


T0 = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)


def apres(secondes: float) -> datetime:
    return T0 + timedelta(seconds=secondes)


class Outils:
    """Un faux service de rendu : `lancer` rend un job, `statut` suit un scénario."""

    def __init__(self, etats: list[Any]) -> None:
        self.etats = list(etats)
        self.appels: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append((nom, arguments))
        if nom == "h3video__lancer":
            return {"content": [{"type": "text", "text": json.dumps({"job_id": "j-42"})}]}
        if nom == "h3video__statut":
            etat = self.etats.pop(0) if len(self.etats) > 1 else self.etats[0]
            if isinstance(etat, Exception):
                raise etat
            if etat == "erreur-outil":
                return {"isError": True, "content": [{"type": "text", "text": "panne"}]}
            return {"content": [{"type": "text", "text": json.dumps({"state": etat, "url": "http://x/v.mp4"})}]}
        if nom == "x__apres":
            return {"content": [{"type": "text", "text": json.dumps({"recu": arguments})}]}
        return {"content": [{"type": "text", "text": "{}"}]}

    def sondages(self) -> int:
        return sum(1 for nom, _ in self.appels if nom == "h3video__statut")


def definition(**poll: Any) -> dict[str, Any]:
    cfg = {
        "tool": "h3video__statut",
        "parameters": {"job_id": "${lancer.structured.job_id}"},
        "done_when": {"path": "structured.state", "in": ["done"]},
        "failed_when": {"path": "structured.state", "in": ["failed"]},
        "every_seconds": 30,
        "max_seconds": 600,
        "max_errors": 3,
    }
    cfg.update(poll)
    return {
        "name": "rendu",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "lancer", "type": "tool", "tool": "h3video__lancer", "parameters": {}},
            {"step_id": "rendu", "type": "wait_until", "rejouable": True, "wait_until": {"poll": cfg}},
            {"step_id": "apres", "type": "tool", "tool": "x__apres", "parameters": {"url": "${rendu.structured.url}"}},
        ],
    }


async def lancee(tmp_path: Path, etats: list[Any], **poll: Any) -> tuple[CompositionService, Outils, str]:
    outils = Outils(etats)
    svc = CompositionService(connect(tmp_path / "g.db"), outils)
    svc._horloge = lambda: T0
    comp = svc.create_composition(definition(**poll))
    resultat = await svc.execute(comp["id"], {})
    assert resultat["status"] == "suspended", resultat
    return svc, outils, resultat["run_id"]


# ── validation ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "poll, extrait",
    [
        ({"tool": ""}, "tool"),
        ({"done_when": None}, "done_when"),
        ({"done_when": {"path": "a"}}, "opérateur"),
        ({"failed_when": {"nimporte": 1}}, "failed_when"),
        ({"every_seconds": 0}, "every_seconds"),
        ({"every_seconds": "souvent"}, "every_seconds"),
        ({"max_seconds": -5}, "max_seconds"),
        ({"max_errors": 0}, "max_errors"),
        ({"parameters": "pas un objet"}, "parameters"),
    ],
)
def test_une_interrogation_mal_ecrite_est_refusee_en_clair(tmp_path, poll, extrait):
    svc = CompositionService(connect(tmp_path / "g.db"), Outils(["done"]))
    brut = definition()
    brut["steps"][1]["wait_until"]["poll"].update(poll)
    if poll.get("done_when", 1) is None:
        del brut["steps"][1]["wait_until"]["poll"]["done_when"]
    with pytest.raises(DefinitionRefusee) as exc:
        svc.create_composition(brut)
    assert extrait in str(exc.value)


def test_une_reference_vers_une_etape_inconnue_est_refusee(tmp_path):
    svc = CompositionService(connect(tmp_path / "g.db"), Outils(["done"]))
    brut = definition(parameters={"job_id": "${fantome.structured.job_id}"})
    with pytest.raises(DefinitionRefusee) as exc:
        svc.create_composition(brut)
    assert "fantome" in str(exc.value)


def test_l_interrogation_et_une_echeance_ne_se_cumulent_pas(tmp_path):
    svc = CompositionService(connect(tmp_path / "g.db"), Outils(["done"]))
    brut = definition()
    brut["steps"][1]["wait_until"]["wait_seconds"] = 30
    with pytest.raises(DefinitionRefusee) as exc:
        svc.create_composition(brut)
    assert "poll" in str(exc.value)


# ── la suspension décrit ce qu'elle attend ───────────────────────────────────


@asynchrone
async def test_le_run_se_suspend_sans_rien_demander_a_la_personne(tmp_path):
    svc, outils, run_id = await lancee(tmp_path, ["done"])
    susp = svc.get_run(run_id)["state"]["suspension"]
    assert susp["reason"] == "poll"
    assert susp["step_id"] == "rendu"
    assert susp["polls"] == 0
    assert outils.sondages() == 0, "la première interrogation est celle du planificateur"


# ── interroger ───────────────────────────────────────────────────────────────


@asynchrone
async def test_tant_que_le_job_tourne_le_run_reste_suspendu_et_replanifie(tmp_path):
    svc, outils, run_id = await lancee(tmp_path, ["running"])
    assert await svc.sonder(run_id, apres(0)) is None
    assert outils.sondages() == 1
    suite = svc.get_run(run_id)
    assert suite["status"] == "suspended"
    assert suite["state"]["suspension"]["polls"] == 1
    # pas encore l'heure : aucun nouvel appel
    assert await svc.sonder(run_id, apres(10)) is None
    assert outils.sondages() == 1
    # à l'échéance : un second appel
    await svc.sonder(run_id, apres(31))
    assert outils.sondages() == 2


@asynchrone
async def test_le_job_fini_reprend_le_run_et_nourrit_l_etape_suivante(tmp_path):
    svc, outils, run_id = await lancee(tmp_path, ["running", "running", "done"])
    for t in (0, 31, 62):
        resultat = await svc.sonder(run_id, apres(t))
    assert resultat is not None and resultat["status"] == "completed", resultat
    run = svc.get_run(run_id)
    assert run["status"] == "completed"
    rendu = run["state"]["step_results"]["rendu"]
    assert rendu["structured"]["state"] == "done"
    assert rendu["polls"] == 3
    assert rendu["waited_seconds"] == 62
    # l'étape suivante a reçu l'url du dernier statut lu
    assert ("x__apres", {"url": "http://x/v.mp4"}) in outils.appels


@asynchrone
async def test_le_param_de_l_interrogation_lit_les_etapes_precedentes(tmp_path):
    svc, outils, run_id = await lancee(tmp_path, ["done"])
    await svc.sonder(run_id, apres(0))
    assert ("h3video__statut", {"job_id": "j-42"}) in outils.appels


@asynchrone
async def test_failed_when_fait_echouer_l_etape_avec_le_dernier_statut(tmp_path):
    svc, _, run_id = await lancee(tmp_path, ["running", "failed"])
    await svc.sonder(run_id, apres(0))
    resultat = await svc.sonder(run_id, apres(31))
    assert resultat["status"] == "failed"
    erreur = svc.get_run(run_id)["state"]["error"]
    assert "rendu" in erreur and "failed" in erreur


@asynchrone
async def test_depasser_max_seconds_fait_echouer_l_etape(tmp_path):
    svc, _, run_id = await lancee(tmp_path, ["running"], max_seconds=60)
    await svc.sonder(run_id, apres(0))
    await svc.sonder(run_id, apres(31))
    resultat = await svc.sonder(run_id, apres(62))
    assert resultat["status"] == "failed"
    erreur = svc.get_run(run_id)["state"]["error"]
    assert "60" in erreur and "3" in erreur  # la limite et le nombre d'interrogations


@asynchrone
async def test_des_erreurs_consecutives_font_echouer_l_etape(tmp_path):
    svc, outils, run_id = await lancee(tmp_path, [RuntimeError("réseau")], max_errors=3)
    assert await svc.sonder(run_id, apres(0)) is None
    assert await svc.sonder(run_id, apres(31)) is None
    resultat = await svc.sonder(run_id, apres(62))
    assert resultat["status"] == "failed"
    assert "réseau" in svc.get_run(run_id)["state"]["error"]
    assert outils.sondages() == 3


@asynchrone
async def test_une_reussite_remet_le_compte_d_erreurs_a_zero(tmp_path):
    svc, outils, run_id = await lancee(
        tmp_path, [RuntimeError("a"), RuntimeError("b"), "running", RuntimeError("c"), RuntimeError("d"), "done"],
        max_errors=3,
    )
    for t in range(0, 31 * 6, 31):
        resultat = await svc.sonder(run_id, apres(t))
    assert resultat is not None and resultat["status"] == "completed", resultat


@asynchrone
async def test_un_outil_qui_signale_isError_compte_comme_une_erreur(tmp_path):
    svc, _, run_id = await lancee(tmp_path, ["erreur-outil"], max_errors=2)
    await svc.sonder(run_id, apres(0))
    resultat = await svc.sonder(run_id, apres(31))
    assert resultat["status"] == "failed"
    assert "panne" in svc.get_run(run_id)["state"]["error"]


@asynchrone
async def test_chaque_interrogation_entre_dans_la_chronologie(tmp_path):
    svc, _, run_id = await lancee(tmp_path, ["running", "done"])
    await svc.sonder(run_id, apres(0))
    await svc.sonder(run_id, apres(31))
    sondages = [e for e in svc.evenements(run_id) if e["kind"] == "poll"]
    assert [e["detail"]["n"] for e in sondages] == [1, 2]
    assert sondages[0]["detail"]["issue"] == "en_cours"
    assert sondages[1]["detail"]["issue"] == "fini"


@asynchrone
async def test_un_run_annule_n_est_plus_interroge(tmp_path):
    svc, outils, run_id = await lancee(tmp_path, ["running"])
    svc.cancel_run(run_id, "inutile")
    assert await svc.sonder(run_id, apres(0)) is None
    assert outils.sondages() == 0


@asynchrone
async def test_un_run_qui_n_attend_pas_une_interrogation_est_ignore(tmp_path):
    outils = Outils(["done"])
    svc = CompositionService(connect(tmp_path / "g.db"), outils)
    comp = svc.create_composition(
        {
            "name": "q",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [
                {
                    "step_id": "q",
                    "type": "elicit",
                    "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}},
                }
            ],
        }
    )
    run = await svc.execute(comp["id"], {})
    assert await svc.sonder(run["run_id"], apres(0)) is None
    assert svc.get_run(run["run_id"])["status"] == "suspended"


@asynchrone
async def test_les_secrets_ne_sont_pas_ecrits_dans_la_chronologie(tmp_path):
    outils = Outils(["done"])

    async def avec_secret(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if nom == "h3video__statut":
            return {"content": [{"type": "text", "text": json.dumps({"state": "running", "api_key": "sk-zzz"})}]}
        return await outils(nom, arguments)

    svc = CompositionService(connect(tmp_path / "g.db"), avec_secret)
    svc._horloge = lambda: T0
    comp = svc.create_composition(definition())
    run = await svc.execute(comp["id"], {})
    await svc.sonder(run["run_id"], apres(0))
    brut = json.dumps(svc.evenements(run["run_id"]))
    assert "sk-zzz" not in brut


def test_la_definition_sait_se_relire_avec_son_interrogation():
    d = CompositionDefinition.from_dict(definition())
    assert d.steps[1].wait_until["poll"]["tool"] == "h3video__statut"
