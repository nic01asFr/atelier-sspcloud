"""L'étape `agent` des compositions (docs/vision/agents-parametres.md, §4.3).

Une étape lance un agent du Pilote par `lancer_l_agent`, suspend l'exécution,
et la reprend à la fin du lancement avec son résultat.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from mcp_gateway.compositions.executor import CompositionDefinition, DurableCompositionExecutor
from mcp_gateway.compositions.validate import validate_for_promotion

RNB = "NBC3PCQMH64H"


def _resultat(etat: str = "fini", texte: str = "ok") -> dict[str, Any]:
    return {
        "etat": etat,
        "conversation": "conv-1",
        "lancement": "lc-1",
        "texte": texte,
        "conclusion": {},
        "modeles": ["qwen4-35b-moe"],
        "tours": 3,
        "duree_s": 12,
    }


def _definition(*, optional: bool = False, suite: bool = False, agent: Any = "agent-bati-3d") -> CompositionDefinition:
    etapes: list[dict[str, Any]] = [
        {
            "step_id": "construire",
            "type": "agent",
            "agent": agent,
            "parameters": {"rnb": "${input.rnb}"},
            "optional": optional,
        }
    ]
    if suite:
        etapes.append({"step_id": "noter", "type": "tool", "tool": "noter", "parameters": {"texte": "${construire.texte}"}})
    return CompositionDefinition.from_dict(
        {
            "name": "batir",
            "input_schema": {"type": "object", "properties": {"rnb": {"type": "string"}}},
            "steps": etapes,
        }
    )


class Appels:
    def __init__(self) -> None:
        self.agents: list[tuple[str, dict[str, Any]]] = []
        self.outils: list[tuple[str, dict[str, Any]]] = []

    async def lancer(self, ident: str, valeurs: dict[str, Any]) -> dict[str, Any]:
        self.agents.append((ident, valeurs))
        return {"lancement": "lc-1", "conversation": "conv-1"}

    async def outil(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.outils.append((nom, arguments))
        return {"content": [{"type": "text", "text": "noté"}]}


def _suspendre(appels: Appels, definition: CompositionDefinition) -> Any:
    executeur = DurableCompositionExecutor(appels.outil, lancer_agent=appels.lancer)
    return executeur, asyncio.run(executeur.run(definition, {"rnb": RNB}))


def test_une_etape_agent_suspend_sur_son_lancement() -> None:
    appels = Appels()
    _, issue = _suspendre(appels, _definition())
    assert appels.agents == [("agent-bati-3d", {"rnb": RNB})]
    assert issue.status == "suspended"
    assert issue.state.suspension["reason"] == "agent"
    assert issue.state.suspension["lancement"] == "lc-1"
    assert issue.state.suspension["conversation"] == "conv-1"
    assert issue.state.suspension["agent"] == "agent-bati-3d"


def test_un_agent_fini_reprend_avec_son_resultat() -> None:
    appels = Appels()
    definition = _definition(suite=True)
    executeur, issue = _suspendre(appels, definition)
    fin = asyncio.run(executeur.resume(definition, issue.state, _resultat(texte="maquette rendue")))
    assert fin.status == "completed"
    assert fin.state.step_results["construire"]["structured"]["texte"] == "maquette rendue"
    assert appels.outils == [("noter", {"texte": "maquette rendue"})]


def test_un_agent_en_delai_fait_echouer_l_etape() -> None:
    appels = Appels()
    definition = _definition(suite=True)
    executeur, issue = _suspendre(appels, definition)
    fin = asyncio.run(executeur.resume(definition, issue.state, _resultat(etat="delai")))
    assert fin.status == "failed"
    assert "delai" in (fin.state.error or "")
    assert appels.outils == []


def test_un_agent_facultatif_en_echec_laisse_continuer() -> None:
    appels = Appels()
    definition = _definition(optional=True, suite=True)
    executeur, issue = _suspendre(appels, definition)
    fin = asyncio.run(executeur.resume(definition, issue.state, _resultat(etat="echec")))
    assert fin.status == "completed"
    assert "construire" in fin.state.skipped_steps
    assert len(appels.outils) == 1


def test_un_refus_au_lancement_fait_echouer_l_etape() -> None:
    async def refuse(ident: str, valeurs: dict[str, Any]) -> dict[str, Any]:
        raise ValueError("budget atteint")

    issue = asyncio.run(DurableCompositionExecutor(Appels().outil, lancer_agent=refuse).run(_definition(), {"rnb": RNB}))
    assert issue.status == "failed"
    assert "budget" in (issue.state.error or "")


def test_sans_lanceur_l_etape_agent_echoue() -> None:
    issue = asyncio.run(DurableCompositionExecutor(Appels().outil).run(_definition(), {"rnb": RNB}))
    assert issue.status == "failed"
    assert issue.state.suspension is None


def test_une_etape_agent_sans_agent_est_refusee_a_la_validation() -> None:
    definition = _definition(agent="")
    with pytest.raises(ValueError):
        definition.validate_durable()
    assert any("agent requis" in e for e in validate_for_promotion(definition))
