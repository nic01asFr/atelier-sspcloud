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
    fin = asyncio.run(executeur.resume(definition, issue.state, {**_resultat(etat="delai"), "erreur": "durée dépassée (1200 s)"}))
    assert fin.status == "failed"
    assert "delai" in (fin.state.error or "")
    assert "durée dépassée (1200 s)" in (fin.state.error or "")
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


# ── Le service reprend les exécutions qui attendent un agent ─────────────────

from mcp_gateway.compositions.service import CompositionService  # noqa: E402
from mcp_gateway.db import connect  # noqa: E402


class Monde:
    """Un service réel sur une base neuve ; un lanceur et un registre faux."""

    def __init__(self, tmp_path: Any, *, trois_parametres: bool = False) -> None:
        self.lances: list[tuple[str, dict[str, Any], str]] = []
        self.fins: dict[str, dict[str, Any]] = {}
        self.outils: list[tuple[str, dict[str, Any], Any]] = []

        if trois_parametres:
            async def outil(nom: str, arguments: dict[str, Any], session_id: Any = None) -> dict[str, Any]:
                self.outils.append((nom, arguments, session_id))
                return {"content": [{"type": "text", "text": "noté"}]}
        else:
            async def outil(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:  # type: ignore[misc]
                self.outils.append((nom, arguments, None))
                return {"content": [{"type": "text", "text": "noté"}]}

        self.service = CompositionService(connect(tmp_path / "g.db"), outil)
        self.service.brancher_les_agents(self.lancer, self.fins.get)
        comp = self.service.create_composition(_definition(suite=True).to_dict())
        self.comp_id = comp["id"]

    async def lancer(self, ident: str, valeurs: dict[str, Any], acteur: str) -> dict[str, Any]:
        self.lances.append((ident, valeurs, acteur))
        return {"lancement": "lc-1", "conversation": "conv-1"}

    def executer(self, session_id: Any = None) -> dict[str, Any]:
        return asyncio.run(self.service.execute(self.comp_id, {"rnb": RNB}, session_id=session_id))

    def statut(self, run_id: str) -> str:
        return self.service.get_run(run_id)["status"]


def test_le_lancement_porte_l_execution_en_acteur(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.executer()
    assert run["status"] == "suspended"
    assert monde.lances == [("agent-bati-3d", {"rnb": RNB}, f"composition:{run['run_id']}")]


def test_la_fin_du_lancement_reprend_l_execution(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.executer()
    assert asyncio.run(monde.service.lancement_fini("lc-1")) == []
    monde.fins["lc-1"] = _resultat(texte="maquette")
    assert asyncio.run(monde.service.lancement_fini("lc-1")) == [run["run_id"]]
    assert monde.statut(run["run_id"]) == "completed"
    assert [o[:2] for o in monde.outils] == [("noter", {"texte": "maquette"})]


def test_un_lancement_deja_fini_a_l_attente_reprend_tout_de_suite(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    monde.fins["lc-1"] = _resultat(etat="echec")
    run = monde.executer()
    assert run["status"] == "failed"
    assert monde.statut(run["run_id"]) == "failed"


def test_la_relecture_reprend_les_attentes_finies(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.executer()
    monde.fins["lc-1"] = _resultat()
    assert asyncio.run(monde.service.reprendre_les_agents_finis()) == [run["run_id"]]
    assert monde.statut(run["run_id"]) == "completed"


def test_une_reprise_manuelle_d_une_etape_agent_est_refusee(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.executer()
    with pytest.raises(RuntimeError) as e:
        asyncio.run(monde.service.resume(run["run_id"], _resultat()))
    assert "reprend seule" in str(e.value)
    assert monde.statut(run["run_id"]) == "suspended"
    assert monde.outils == []


def test_deux_avis_de_fin_ne_jouent_la_suite_qu_une_fois(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    monde.executer()
    monde.fins["lc-1"] = _resultat()

    async def deux() -> None:
        await asyncio.gather(monde.service.lancement_fini("lc-1"), monde.service.reprendre_les_agents_finis())

    asyncio.run(deux())
    assert len(monde.outils) == 1


def test_la_reprise_garde_la_session_de_l_appelant(tmp_path: Any) -> None:
    monde = Monde(tmp_path, trois_parametres=True)
    monde.executer(session_id="session-restreinte")
    monde.fins["lc-1"] = _resultat()
    asyncio.run(monde.service.lancement_fini("lc-1"))
    assert monde.outils[0][2] == "session-restreinte"


def test_une_attente_d_agent_ne_previent_personne(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import mcp_gateway.notifications as notifications

    envois: list[Any] = []
    monkeypatch.setattr(notifications, "prevenir", lambda *a, **k: envois.append((a, k)))
    monde = Monde(tmp_path)
    monde.executer()
    monde.fins["lc-1"] = _resultat()
    asyncio.run(monde.service.lancement_fini("lc-1"))
    assert envois == []


# ── L'Atelier branche l'étape sur son lanceur ────────────────────────────────

import time  # noqa: E402

from mcp_gateway.atelier.etape_agent import resultat_du_lancement  # noqa: E402
from mcp_gateway.atelier.lancements import Lancement  # noqa: E402


def test_resultat_du_lancement_a_la_forme_de_la_note() -> None:
    l = Lancement(
        id="lc-9",
        origine="agent:agent-bati-3d",
        acteur="composition:r1",
        projet="bati-3d",
        conversation="conv-9",
        etat="fini",
        texte="x" * 5000,
        fin={"modeles": ["qwen4-35b-moe"], "tours": 7, "duree_ms": 61400},
        conclusion={"livre": False},
    )
    resultat = resultat_du_lancement(l)
    assert {"etat", "conversation", "lancement", "texte", "conclusion", "modeles", "tours", "duree_s"} <= set(resultat)
    assert resultat["lancement"] == "lc-9" and resultat["conversation"] == "conv-9"
    assert len(resultat["texte"]) == 4000
    assert resultat["modeles"] == ["qwen4-35b-moe"] and resultat["tours"] == 7 and resultat["duree_s"] == 61
    for etat in ("en_cours", "en_attente"):
        l.etat = etat
        assert resultat_du_lancement(l) is None
    assert resultat_du_lancement(None) is None


def test_une_composition_lance_l_agent_et_reprend_seule(
    atelier: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from mcp_gateway.atelier import agents_lancement
    from mcp_gateway.atelier.etape_agent import brancher_l_etape_agent
    from test_agents_lancement import _agent
    from test_commandes_agents import FauxPilote, _brancher

    pilote = FauxPilote()
    _brancher(atelier, pilote)
    monkeypatch.setattr(agents_lancement, "modeles_de_l_api", lambda s, en_direct: ["qwen4-35b-moe"])
    monkeypatch.setattr(agents_lancement, "modeles_des_fournisseurs", lambda s, en_direct: [])
    (atelier.app.state.settings.projects_dir / "bati-3d").mkdir(parents=True)
    ident = _agent(atelier)
    pilote.triggers[ident]["enabled"] = True  # l'activation, geste de la personne

    # En mode factice la passerelle ne démarre pas : son service est monté ici,
    # et branché dans la boucle de l'application, comme `gateway_startup` le fait.
    async def aucun_outil(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"content": []}

    service = CompositionService(connect(tmp_path / "g.db"), aucun_outil)
    atelier.app.state.compositions = service

    async def brancher() -> None:
        brancher_l_etape_agent(atelier.app)

    atelier.portal.call(brancher)
    comp = service.create_composition(_definition(agent=ident).to_dict())

    run = atelier.portal.call(service.execute, comp["id"], {"rnb": RNB})
    lanceur = atelier.app.state.lancements
    lancement = next(l for l in lanceur.tous() if l.acteur == f"composition:{run['run_id']}")
    assert lancement.origine == f"agent:{ident}"
    lanceur.attendre(lancement.id, 10)

    limite = time.monotonic() + 5
    while service.get_run(run["run_id"])["status"] != "completed" and time.monotonic() < limite:
        time.sleep(0.05)
    fini = service.get_run(run["run_id"])
    assert fini["status"] == "completed", fini
    assert fini["output"]["etat"] == "fini"
    assert fini["output"]["lancement"] == lancement.id


# ── Corrections de la relecture ──────────────────────────────────────────────


def test_les_etats_finaux_suivent_ceux_du_lanceur() -> None:
    from mcp_gateway.atelier import lancements
    from mcp_gateway.compositions.executor import ETATS_FINAUX_D_AGENT

    assert ETATS_FINAUX_D_AGENT == {
        lancements.FINI, lancements.ECHEC, lancements.DELAI, lancements.ARRETE, lancements.INTERROMPU
    }


def test_la_session_ne_sort_jamais(tmp_path: Any) -> None:
    monde = Monde(tmp_path, trois_parametres=True)
    run = monde.executer(session_id="session-secrete")
    vues = [run, monde.service.get_run(run["run_id"])]
    vues += monde.service.list_runs(include_state=True) + monde.service.list_runs()
    assert "session-secrete" not in repr(vues)


def test_sans_persistance_aucun_agent_n_est_lance(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = asyncio.run(monde.service.execute(monde.comp_id, {"rnb": RNB}, persist=False))
    assert run["status"] == "failed"
    assert monde.lances == []


def test_une_ligne_illisible_n_arrete_pas_la_relecture(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.executer()
    monde.service.db.execute(
        "INSERT INTO composition_runs (id, composition_id, status, state_json) VALUES ('casse', ?, 'suspended', '{pas du json')",
        (monde.comp_id,),
    )
    monde.service.db.commit()
    monde.fins["lc-1"] = _resultat()
    assert asyncio.run(monde.service.reprendre_les_agents_finis()) == [run["run_id"]]


def test_une_reprise_en_panne_ne_laisse_pas_l_execution_en_cours(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_gateway.compositions import service as module

    monde = Monde(tmp_path)
    run = monde.executer()
    monde.fins["lc-1"] = _resultat()

    def panne(*a: Any, **k: Any) -> None:
        raise RuntimeError("journal en panne")

    monkeypatch.setattr(module, "log_audit", panne)
    asyncio.run(monde.service.lancement_fini("lc-1"))
    assert monde.statut(run["run_id"]) == "failed"


class FauxEtat:
    pass


class FausseApp:
    def __init__(self, service: Any, lanceur: Any) -> None:
        self.state = FauxEtat()
        self.state.compositions = service
        self.state.lancements = lanceur


class FauxLanceurDeFin:
    def __init__(self) -> None:
        self.fins: list[Any] = []

    def lire(self, ident: str) -> Any:
        return None


def test_le_branchement_ne_reprend_rien_avant_la_passerelle(tmp_path: Any) -> None:
    # Les serveurs d'outils se connectent après le branchement : une reprise
    # lancée là ferait échouer l'étape suivante. La relecture vient après eux.
    from mcp_gateway.atelier.etape_agent import brancher_l_etape_agent

    monde = Monde(tmp_path)
    run = monde.executer()
    lanceur = FauxLanceurDeFin()
    fin = Lancement(id="lc-1", origine="agent:agent-bati-3d", acteur="x", projet="p", etat="fini")
    lanceur.lire = lambda ident: fin  # type: ignore[method-assign]
    app = FausseApp(monde.service, lanceur)

    async def brancher() -> None:
        brancher_l_etape_agent(app)
        await asyncio.sleep(0.1)

    asyncio.run(brancher())
    assert monde.statut(run["run_id"]) == "suspended"


def test_pendant_l_arret_la_fin_d_un_agent_ne_reprend_rien(tmp_path: Any) -> None:
    from mcp_gateway.atelier.etape_agent import brancher_l_etape_agent

    monde = Monde(tmp_path)
    run = monde.executer()
    lanceur = FauxLanceurDeFin()
    app = FausseApp(monde.service, lanceur)
    fin = Lancement(id="lc-1", origine="agent:agent-bati-3d", acteur="x", projet="p", etat="fini")
    lanceur.lire = lambda ident: fin  # type: ignore[method-assign]

    async def scenario() -> None:
        brancher_l_etape_agent(app)
        app.state.arret_en_cours = True
        lanceur.fins[0](fin)
        await asyncio.sleep(0.1)

    asyncio.run(scenario())
    assert monde.statut(run["run_id"]) == "suspended"


def test_une_etape_agent_ne_lance_qu_un_agent_active(atelier: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_gateway.atelier import agents_lancement
    from mcp_gateway.atelier.commandes.modele import Refus
    from test_agents_lancement import FauxLanceur, _agent
    from test_commandes_agents import FauxPilote, _brancher

    pilote = FauxPilote()
    _brancher(atelier, pilote)
    atelier.app.state.lancements = FauxLanceur()
    monkeypatch.setattr(agents_lancement, "modeles_de_l_api", lambda s, en_direct: ["qwen4-35b-moe"])
    monkeypatch.setattr(agents_lancement, "modeles_des_fournisseurs", lambda s, en_direct: [])
    (atelier.app.state.settings.projects_dir / "bati-3d").mkdir(parents=True)
    ident = _agent(atelier)
    with pytest.raises(Refus) as e:
        asyncio.run(agents_lancement.lancer_l_agent(atelier.app, ident, {"rnb": RNB}, acteur="composition:r", exiger_actif=True))
    assert "activ" in str(e.value)
    assert atelier.app.state.lancements.demandes == []
