"""« Lancer » de la vue Agents et le cron du Pilote passent par `lancer_l_agent`.

Plan : docs/superpowers/plans/2026-12-17-agents-parametres-lancement.md.
Le Pilote est le faux de `test_commandes_agents`, le lanceur celui de
`test_agents_lancement`.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from mcp_gateway.atelier.agents_lancement import HorsDuChemin, lancer_l_agent
from mcp_gateway.atelier.commandes.creations import ServicesCreations
from mcp_gateway.atelier.commandes.modele import Refus
from test_agents_lancement import _agent, monde  # noqa: F401 — la fixture `monde`

VALEURS = {"rnb": "NBC3PCQMH64H"}


def _lancer(atelier: Any, ident: str, valeurs: dict[str, Any], **plus: Any) -> Any:
    return asyncio.run(lancer_l_agent(atelier.app, ident, valeurs, acteur="personne", **plus))


# ── Tâche 1 : HorsDuChemin et branche ────────────────────────────────────────


def test_un_agent_inconnu_est_hors_du_chemin(atelier: Any, monde: dict[str, Any]) -> None:
    with pytest.raises(HorsDuChemin):
        _lancer(atelier, "agent-inconnu", {})
    assert monde["lanceur"].demandes == []


def test_un_agent_sans_projet_est_hors_du_chemin(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, projet=None, nom="Libre")
    with pytest.raises(HorsDuChemin):
        _lancer(atelier, ident, VALEURS)


def test_sans_pilote_on_est_hors_du_chemin(atelier: Any, monde: dict[str, Any]) -> None:
    atelier.app.state.creations = ServicesCreations(pilote=None)
    with pytest.raises(HorsDuChemin):
        _lancer(atelier, "agent-bati-3d", VALEURS)


def test_une_valeur_fausse_reste_un_refus_ordinaire(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, {"rnb": "court"})
    assert not isinstance(e.value, HorsDuChemin)


def test_un_budget_epuise_reste_un_refus_ordinaire(atelier: Any, monde: dict[str, Any]) -> None:
    from test_commandes_agents import BUDGET

    ident = _agent(atelier, budget={**BUDGET, "par_jour": 1, "pause_s": 60})
    _lancer(atelier, ident, VALEURS)
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, VALEURS)
    assert not isinstance(e.value, HorsDuChemin)


def test_la_branche_demandee_arrive_au_lanceur(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    _lancer(atelier, ident, VALEURS, branche="agent/trigger-agent-bati-3d/2026-12-17")
    assert monde["lanceur"].demandes[0]["branche"] == "agent/trigger-agent-bati-3d/2026-12-17"


def test_sans_branche_aucune_n_est_envoyee(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    _lancer(atelier, ident, VALEURS)
    assert "branche" not in monde["lanceur"].demandes[0]
