"""`timeout_seconds` d'une étape d'outil est appliqué.

Le champ était lu, conservé, renvoyé… et jamais appliqué : un outil qui ne
répondait pas bloquait le run sans limite.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from mcp_gateway.compositions.executor import CompositionDefinition, DurableCompositionExecutor
from mcp_gateway.compositions.validate import DefinitionRefusee, valider_pour_ecriture


class OutilLent:
    def __init__(self, duree: float) -> None:
        self.duree = duree
        self.annule = False
        self.termine = False

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if nom != "x__lent":
            return {"content": [{"type": "text", "text": "{}"}]}
        try:
            await asyncio.sleep(self.duree)
        except asyncio.CancelledError:
            self.annule = True
            raise
        self.termine = True
        return {"content": [{"type": "text", "text": "{}"}]}


def composition(timeout: Any, *, optional: bool = False) -> CompositionDefinition:
    return CompositionDefinition.from_dict(
        {
            "name": "lente",
            "steps": [
                {
                    "step_id": "lent",
                    "type": "tool",
                    "tool": "x__lent",
                    "parameters": {},
                    "timeout_seconds": timeout,
                    "optional": optional,
                },
                {"step_id": "apres", "type": "tool", "tool": "x__apres", "parameters": {}},
            ],
        }
    )


def jouer(outil: OutilLent, definition: CompositionDefinition):
    return asyncio.run(DurableCompositionExecutor(outil).run(definition, {}))


def test_un_outil_trop_lent_fait_echouer_l_etape_et_nomme_le_delai() -> None:
    outil = OutilLent(duree=5)

    sortie = jouer(outil, composition(0.05))

    assert sortie.status == "failed"
    assert "délai" in sortie.state.error
    assert "lent" in sortie.state.error
    assert sortie.state.step_status["lent"] == "failed"


def test_l_appel_trop_lent_est_interrompu() -> None:
    outil = OutilLent(duree=5)
    jouer(outil, composition(0.05))
    assert outil.annule is True


def test_l_etape_suivante_ne_part_pas_apres_un_delai_depasse() -> None:
    outil = OutilLent(duree=5)
    sortie = jouer(outil, composition(0.05))
    assert "apres" not in sortie.state.step_status


def test_un_outil_assez_rapide_n_est_pas_coupe() -> None:
    outil = OutilLent(duree=0.01)

    sortie = jouer(outil, composition(5))

    assert sortie.status == "completed"
    assert outil.termine is True


def test_sans_delai_declare_l_etape_n_est_pas_limitee() -> None:
    outil = OutilLent(duree=0.05)
    sortie = jouer(outil, composition(None))
    assert sortie.status == "completed"


def test_une_etape_facultative_trop_lente_n_arrete_pas_le_run() -> None:
    outil = OutilLent(duree=5)

    sortie = jouer(outil, composition(0.05, optional=True))

    assert "lent" in sortie.state.skipped_steps
    assert "délai" in sortie.state.skipped_steps["lent"]
    assert sortie.state.step_status["apres"] == "succeeded"
    assert sortie.status == "completed"


@pytest.mark.parametrize("invalide", [0, -3, "dix", True])
def test_un_delai_qui_n_est_pas_un_nombre_positif_est_refuse(invalide) -> None:
    with pytest.raises(DefinitionRefusee, match="timeout_seconds"):
        valider_pour_ecriture(composition(invalide))
