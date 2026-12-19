"""Un outil qui dit son échec dans son résultat fait échouer l'étape.

Essai réel du 19/12 : le pont BIM d'Unreal rend `{"ok": false, "code":
"OBJET_INCONNU", ...}` sans marquer la réponse comme une erreur MCP. L'étape
passait pour réussie et la suivante partait sur un résultat qui n'en était pas
un. Un échec qui porte un code ou un message d'erreur est un échec ; un
`ok: false` sans explication reste une donnée, et une étape `optional` garde son
droit d'échouer.
"""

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
        self.reponse: dict[str, Any] = {"ok": True}
        self.appels: list[str] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        if nom == "x__pont":
            return {"content": [{"type": "text", "text": json.dumps(self.reponse)}]}
        return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


@pytest.fixture
def banc(tmp_path: Path):
    outils = Outils()
    return CompositionService(connect(tmp_path / "g.db"), outils), outils


def _lancer(service: CompositionService, etapes: list[dict[str, Any]], **entrees: Any) -> dict[str, Any]:
    cree = service.create_composition({"name": "essai", "steps": etapes})
    return asyncio.run(service.execute(cree["id"], entrees))


def _pont(**plus: Any) -> dict[str, Any]:
    return {"step_id": "pont", "type": "tool", "tool": "x__pont", "parameters": {}, **plus}


def _apres() -> dict[str, Any]:
    return {"step_id": "apres", "type": "tool", "tool": "x__apres", "parameters": {}}


def test_un_ok_faux_avec_un_code_fait_echouer_l_etape_et_arrete_le_run(banc) -> None:
    service, outils = banc
    outils.reponse = {"ok": False, "code": "OBJET_INCONNU", "corrige": "ids: "}
    run = _lancer(service, [_pont(), _apres()])
    assert run["status"] == "failed"
    assert run["steps"]["pont"] == "failed"
    assert "OBJET_INCONNU" in run["error"]
    assert "x__apres" not in outils.appels, "l'étape suivante ne part pas sur un résultat qui n'en est pas un"


def test_un_ok_faux_avec_une_erreur_en_clair_fait_echouer_l_etape(banc) -> None:
    service, outils = banc
    outils.reponse = {"ok": False, "error": "modèle verrouillé"}
    run = _lancer(service, [_pont(), _apres()])
    assert run["steps"]["pont"] == "failed"
    assert "modèle verrouillé" in run["error"]


def test_un_ok_faux_sans_explication_reste_une_donnee(banc) -> None:
    service, outils = banc
    outils.reponse = {"ok": False, "n": 0}
    run = _lancer(service, [_pont(), _apres()])
    assert run["status"] == "completed"
    assert run["steps"]["pont"] == "succeeded"


def test_un_ok_faux_qui_n_a_qu_un_message_d_information_reste_une_donnee(banc) -> None:
    service, outils = banc
    outils.reponse = {"ok": False, "message": "aucun objet dans cet espace"}
    run = _lancer(service, [_pont(), _apres()])
    assert run["status"] == "completed"


def test_un_ok_vrai_ne_change_rien(banc) -> None:
    service, outils = banc
    outils.reponse = {"ok": True, "code": "DEJA_FAIT"}
    run = _lancer(service, [_pont(), _apres()])
    assert run["status"] == "completed"


def test_une_etape_optionnelle_peut_echouer_sans_arreter_le_run(banc) -> None:
    service, outils = banc
    outils.reponse = {"ok": False, "code": "OBJET_INCONNU"}
    run = _lancer(service, [_pont(optional=True), _apres()])
    assert run["status"] == "completed"
    assert "x__apres" in outils.appels


def test_un_element_de_foreach_qui_dit_son_echec_est_range_dans_les_erreurs(banc) -> None:
    service, outils = banc
    outils.reponse = {"ok": False, "code": "OBJET_INCONNU"}
    etape = {
        "step_id": "boucle",
        "type": "foreach",
        "foreach": {"items": ["a", "b"], "do": {"tool": "x__pont", "parameters": {}}, "on_error": "continue"},
    }
    run = _lancer(service, [etape])
    resultat = run["output"]
    assert resultat["count"] == 0 and len(resultat["errors"]) == 2, resultat
    assert "OBJET_INCONNU" in resultat["errors"][0]["erreur"]
