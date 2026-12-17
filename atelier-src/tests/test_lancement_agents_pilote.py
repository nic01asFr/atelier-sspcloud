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


# ── Tâche 2 : POST /v1/lancements avec `agent` ───────────────────────────────

ORIGINE_CRON = "wikichat:trigger:agent-bati-3d:cron"
BRANCHE_CRON = "agent/trigger-agent-bati-3d/2026-12-17-agent-bati-3d"


def _cle(atelier: Any) -> dict[str, str]:
    from mcp_gateway.atelier.lancements import ENTETE_CLE, lire_la_cle

    return {ENTETE_CLE: lire_la_cle(atelier.app.state.settings)}


def _poster(atelier: Any, **corps: Any) -> Any:
    base = {
        "origine": ORIGINE_CRON,
        "projet": "bati-3d",
        "message": "Message envoyé par wikichat, à ignorer.",
        "plafonds": {"duree_s": 300},
    }
    return atelier.post("/v1/lancements", headers=_cle(atelier), json={**base, **corps})


@pytest.fixture()
def reel(atelier: Any) -> Any:
    """Le vrai lanceur, que tient la commande du chemin d'avant ; à demander avant `monde`."""
    return atelier.app.state.lancements


def _avant(reel: Any) -> list[str]:
    return [l.origine for l in reel.lister(limite=50)]


def _agent_sans_parametre(atelier: Any, **plus: Any) -> str:
    return _agent(atelier, consigne="Ranger le projet.", parametres=None, nom="Rangeur", **plus)


def test_le_cron_d_un_agent_passe_par_lancer_l_agent(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent_sans_parametre(atelier)
    r = _poster(atelier, agent=ident, branche=BRANCHE_CRON)
    assert r.status_code == 202, r.text
    assert r.json()["statut"] == "fait"
    assert r.json()["lancement"]["origine"] == f"agent:{ident}"
    demande = monde["lanceur"].demandes[0]
    assert "Ranger le projet." in demande["message"]
    assert "à ignorer" not in demande["message"]
    assert demande["branche"] == BRANCHE_CRON
    assert demande["_acteur"] == f"automate:{ORIGINE_CRON}"
    assert "plafonds" not in demande  # la durée vient de l'agent, pas de wikichat


def test_un_budget_epuise_refuse_le_cron_sans_repli(atelier: Any, reel: Any, monde: dict[str, Any]) -> None:
    from test_commandes_agents import BUDGET

    ident = _agent_sans_parametre(atelier, budget={**BUDGET, "par_jour": 1, "pause_s": 60})
    assert _poster(atelier, agent=ident).status_code == 202
    r = _poster(atelier, agent=ident)
    assert r.status_code == 403, r.text
    assert r.json()["statut"] == "refus"
    assert "par jour" in r.json()["erreur"]
    assert len(monde["lanceur"].demandes) == 1
    assert _avant(reel) == []


def test_un_parametre_obligatoire_sans_valeur_refuse_le_cron(atelier: Any, reel: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)  # rnb obligatoire, sans défaut
    r = _poster(atelier, agent=ident)
    assert r.status_code == 403, r.text
    assert "rnb" in r.json()["erreur"]
    assert _avant(reel) == []


def test_un_agent_inconnu_garde_le_lancement_d_avant(atelier: Any, reel: Any, monde: dict[str, Any]) -> None:
    r = _poster(atelier, agent="trigger-qui-n-est-pas-un-agent")
    assert r.status_code == 202, r.text
    assert monde["lanceur"].demandes == []
    assert _avant(reel) == [ORIGINE_CRON]


def test_sans_agent_rien_ne_change(atelier: Any, reel: Any, monde: dict[str, Any]) -> None:
    ident = _agent_sans_parametre(atelier)
    r = _poster(atelier)
    assert r.status_code == 202, r.text
    assert monde["lanceur"].demandes == []
    assert _avant(reel) == [ORIGINE_CRON]
    assert ident  # l'agent existe, mais rien ne le désigne




# ── Tâche 3 : « Lancer maintenant » de la vue Agents ─────────────────────────


def _lancer_depuis_la_vue(atelier: Any, ident: str) -> Any:
    from test_vue_agents import INTERFACE, _ouvrir_la_session

    _ouvrir_la_session(atelier)
    return atelier.post("/v1/automates/action", json={"id": f"trigger.{ident}", "geste": "lancer"}, headers=INTERFACE)


@pytest.fixture()
def tirs(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Les appels au `/fire` du Pilote : le chemin d'avant."""
    from mcp_gateway.atelier import automates

    appels: list[str] = []

    async def faux_pilote(app: Any, methode: str, chemin: str) -> Any:
        appels.append(f"{methode} {chemin}")
        return {"ok": True}

    monkeypatch.setattr(automates, "_pilote", faux_pilote)
    return appels


def test_lancer_un_agent_depuis_la_vue_passe_par_lancer_l_agent(
    atelier: Any, monde: dict[str, Any], tirs: list[str]
) -> None:
    ident = _agent_sans_parametre(atelier)
    r = _lancer_depuis_la_vue(atelier, ident)
    assert r.status_code == 200, r.text
    assert r.json()["lancement"]["origine"] == f"agent:{ident}"
    demande = monde["lanceur"].demandes[0]
    assert demande["_acteur"] == "personne"
    assert "branche" not in demande  # la personne : dans le dossier du projet
    assert tirs == []
    from test_vue_agents import _gestes_au_journal

    gestes = [(e["acteur"], e["action"]["commande"], e["resultat"]) for e in _gestes_au_journal(atelier)]
    assert ("personne", "automate_lancer", "fait") in gestes


def test_un_agent_sans_projet_se_lance_comme_avant(atelier: Any, monde: dict[str, Any], tirs: list[str]) -> None:
    ident = _agent(atelier, projet=None, nom="Libre", consigne="Ranger.", parametres=None)
    atelier.app.state.use_fake = False  # le Pilote est le faux `tirs`
    r = _lancer_depuis_la_vue(atelier, ident)
    assert r.status_code == 200, r.text
    assert tirs == [f"POST /pilote/api/agent/{ident}/fire"]
    assert monde["lanceur"].demandes == []


def test_un_budget_epuise_se_dit_dans_la_vue(atelier: Any, monde: dict[str, Any], tirs: list[str]) -> None:
    from test_commandes_agents import BUDGET

    ident = _agent_sans_parametre(atelier, budget={**BUDGET, "par_jour": 1, "pause_s": 60})
    assert _lancer_depuis_la_vue(atelier, ident).status_code == 200
    r = _lancer_depuis_la_vue(atelier, ident)
    assert r.status_code == 403
    assert "par jour" in r.json()["detail"]
    assert tirs == []
    assert len(monde["lanceur"].demandes) == 1
