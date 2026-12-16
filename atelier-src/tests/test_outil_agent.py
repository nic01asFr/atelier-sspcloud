"""L'outil `agent_<id>` de la passerelle (docs/vision/agents-parametres.md, §4.4).

Un agent exposé apparaît comme outil ; l'appel crée une exécution d'une
composition implicite à une étape `agent`, qui n'est pas enregistrée, et répond
tout de suite. Le service est réel, sur une base neuve ; le lanceur est faux.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from mcp_gateway.compositions.entrees import EntreesInvalides
from mcp_gateway.compositions.service import CompositionService, definition_d_agent
from mcp_gateway.db import connect

RNB = "NBC3PCQMH64H"
IDENT = "agent-bati-3d"
SCHEMA = {
    "type": "object",
    "properties": {
        "rnb": {"type": "string", "pattern": "^[A-Z0-9]{12}$", "maxLength": 200},
        "echantillons": {"type": "integer", "minimum": 4, "maximum": 64, "default": 16},
    },
    "required": ["rnb"],
    "additionalProperties": False,
}


def _fin(etat: str = "fini") -> dict[str, Any]:
    return {"etat": etat, "conversation": "conv-1", "lancement": "lc-1", "texte": "maquette faite",
            "conclusion": {}, "modeles": ["qwen4-35b-moe"], "tours": 2, "duree_s": 12}


class Monde:
    def __init__(self, tmp_path: Any) -> None:
        self.lances: list[tuple[str, dict[str, Any], str]] = []
        self.fins: dict[str, dict[str, Any]] = {}
        self.exposes = [{"agent": IDENT, "outil": "agent_bati_3d", "description": "Modélise un bâtiment", "schema": SCHEMA}]
        self.chemin = tmp_path / "g.db"

        async def aucun_outil(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return {"content": []}

        self.service = CompositionService(connect(self.chemin), aucun_outil)
        self.service.brancher_les_agents(self.lancer, self.fins.get, exposes=lambda: list(self.exposes))

    async def lancer(self, ident: str, valeurs: dict[str, Any], acteur: str) -> dict[str, Any]:
        self.lances.append((ident, valeurs, acteur))
        return {"lancement": "lc-1", "conversation": "conv-1"}

    def appeler(self, valeurs: dict[str, Any] | None = None, ident: str = IDENT) -> dict[str, Any]:
        return asyncio.run(self.service.executer_l_agent(ident, {"rnb": RNB} if valeurs is None else valeurs, None))


# ── Le service ──────────────────────────────────────────────────────────


def test_l_outil_designe_l_agent_expose(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    assert monde.service.agent_pour_l_outil("agent_bati_3d") == IDENT
    assert monde.service.agent_pour_l_outil("agent_autre") is None
    assert monde.service.agent_pour_l_outil("agent__amont") is None


def test_l_appel_suspend_sur_le_lancement_sans_enregistrer_de_composition(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.appeler()
    assert run["status"] == "suspended"
    assert run["composition_id"] == f"agent:{IDENT}"
    assert run["suspension"]["lancement"] == "lc-1" and run["suspension"]["conversation"] == "conv-1"
    assert monde.lances == [(IDENT, {"rnb": RNB, "echantillons": 16}, f"composition:{run['run_id']}")]
    assert monde.service.list_compositions() == []
    assert monde.service.get_run(run["run_id"])["composition_name"] == f"Agent {IDENT}"


def test_la_fin_du_lancement_termine_l_execution(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.appeler()
    monde.fins["lc-1"] = _fin()
    assert asyncio.run(monde.service.lancement_fini("lc-1")) == [run["run_id"]]
    fini = monde.service.get_run(run["run_id"])
    assert fini["status"] == "completed"
    assert fini["output"]["texte"] == "maquette faite"


def test_des_valeurs_invalides_ne_creent_aucune_execution(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    with pytest.raises(EntreesInvalides):
        monde.appeler({"rnb": "pas-un-rnb"})
    with pytest.raises(EntreesInvalides):
        monde.appeler({"rnb": RNB, "inconnu": 1})
    assert monde.lances == []
    assert monde.service.db.execute("SELECT COUNT(*) FROM composition_runs").fetchone()[0] == 0


def test_un_agent_qui_n_est_plus_expose_est_refuse(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    monde.exposes.clear()
    with pytest.raises(KeyError):
        monde.appeler()
    assert monde.lances == []


def test_la_reprise_apres_redemarrage_reconstruit_la_definition(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    run = monde.appeler()
    # Un nouveau service sur la même base, sans liste d'agents exposés.
    async def aucun_outil(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"content": []}

    neuf = CompositionService(connect(monde.chemin), aucun_outil)
    neuf.brancher_les_agents(monde.lancer, {"lc-1": _fin()}.get)
    assert asyncio.run(neuf.reprendre_les_agents_finis()) == [run["run_id"]]
    assert neuf.get_run(run["run_id"])["status"] == "completed"


def test_la_definition_implicite_cite_chaque_entree() -> None:
    d = definition_d_agent(IDENT, ["rnb", "echantillons"], SCHEMA)
    assert [s.type for s in d.steps] == ["agent"]
    assert d.steps[0].parameters == {"rnb": "${input.rnb}", "echantillons": "${input.echantillons}"}
    assert d.input_schema == SCHEMA


# ── La passerelle ───────────────────────────────────────────────────────


def _passerelle(monde: Monde, pool_appels: list[str]) -> Any:
    from mcp_gateway.mcp.gateway import McpGateway

    async def call(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        pool_appels.append(nom)
        return {"content": [{"type": "text", "text": "amont"}]}

    return McpGateway(catalog=None, bundles=None, pool=SimpleNamespace(db=None, call=call), compositions=monde.service)


def test_l_appel_de_l_outil_repond_tout_de_suite(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    reponse = asyncio.run(_passerelle(monde, []).tools_call("agent_bati_3d", {"rnb": RNB}, None))
    assert not reponse.get("isError"), reponse
    charge = json.loads(reponse["content"][0]["text"])
    assert charge["lancement"] == "lc-1" and charge["conversation"] == "conv-1"
    assert charge["voir"] == "/?session=conv-1"
    assert monde.service.get_run(charge["execution"])["status"] == "suspended"
    assert "gateway_composition_run_status" in charge["suivi"]


def test_des_valeurs_invalides_sont_une_erreur_de_l_outil(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    reponse = asyncio.run(_passerelle(monde, []).tools_call("agent_bati_3d", {"rnb": "x"}, None))
    assert reponse["isError"] is True
    assert "rnb" in reponse["content"][0]["text"]
    assert monde.lances == []


def test_un_refus_du_lancement_est_une_erreur_de_l_outil(tmp_path: Any) -> None:
    monde = Monde(tmp_path)

    async def refuse(ident: str, valeurs: dict[str, Any], acteur: str) -> dict[str, Any]:
        raise ValueError(f"{ident} n'est pas activé")

    monde.service.brancher_les_agents(refuse, monde.fins.get, exposes=lambda: list(monde.exposes))
    reponse = asyncio.run(_passerelle(monde, []).tools_call("agent_bati_3d", {"rnb": RNB}, None))
    assert reponse["isError"] is True
    assert "n'est pas activé" in reponse["content"][0]["text"]


def test_un_nom_agent_qui_n_est_pas_un_agent_expose_part_vers_l_amont(tmp_path: Any) -> None:
    monde = Monde(tmp_path)
    appels: list[str] = []
    reponse = asyncio.run(_passerelle(monde, appels).tools_call("agent__outil_amont", {}, None))
    assert appels == ["agent__outil_amont"]
    assert reponse["content"][0]["text"] == "amont"


# ── La liste des outils ─────────────────────────────────────────────────


def test_les_agents_exposes_deviennent_des_outils(tmp_path: Any) -> None:
    from mcp_gateway.tools_exposure import outils_d_agents

    monde = Monde(tmp_path)
    (outil,) = outils_d_agents(monde.service)
    assert outil["name"] == "agent_bati_3d" and outil["kind"] == "agent"
    assert outil["description"].startswith("Modélise un bâtiment")
    assert outil["inputSchema"] == SCHEMA


def test_sans_agents_branches_aucun_outil(tmp_path: Any) -> None:
    from mcp_gateway.tools_exposure import outils_d_agents

    async def aucun_outil(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"content": []}

    assert outils_d_agents(CompositionService(connect(tmp_path / "v.db"), aucun_outil)) == []


def test_une_liste_blanche_de_profil_filtre_aussi_les_agents() -> None:
    from mcp_gateway.profiles import ResolvedProfile, apply_tool_allowlist

    profil = ResolvedProfile(
        kind="custom", id="p", label="p", description="", org_servers=[], registry_server_ids=[],
        bundle_id=None, editable=True, tool_allowlist=["autre"], meta_tools=None,
    )
    outils, _ = apply_tool_allowlist(profil, [{"name": "agent_bati_3d", "kind": "agent", "source": "agents"}], [])
    assert outils == []


# ── De bout en bout dans l'Atelier de test ─────────────────────────────


def test_un_agent_expose_par_la_personne_se_lance_par_son_outil(
    atelier: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    import time

    from test_agents_lancement import _agent
    from test_commandes_agents import FauxPilote, _brancher, _executer

    from mcp_gateway.atelier import agents_lancement
    from mcp_gateway.atelier.agents_parametres import nom_d_outil
    from mcp_gateway.atelier.commandes.catalogue import FAIT, contexte_interface
    from mcp_gateway.atelier.etape_agent import brancher_l_etape_agent

    pilote = FauxPilote()
    _brancher(atelier, pilote)
    monkeypatch.setattr(agents_lancement, "modeles_de_l_api", lambda s, en_direct: ["qwen4-35b-moe"])
    monkeypatch.setattr(agents_lancement, "modeles_des_fournisseurs", lambda s, en_direct: [])
    (atelier.app.state.settings.projects_dir / "bati-3d").mkdir(parents=True)
    ident = _agent(atelier)
    pilote.triggers[ident]["enabled"] = True  # l'activation, geste de la personne
    assert _executer(atelier, "atelier_agent_exposer", {"agent": ident}, contexte_interface()).statut == FAIT

    async def aucun_outil(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"content": []}

    service = CompositionService(connect(tmp_path / "g.db"), aucun_outil)
    atelier.app.state.compositions = service

    async def brancher() -> None:
        brancher_l_etape_agent(atelier.app)

    atelier.portal.call(brancher)
    outil = nom_d_outil(ident)
    assert service.agent_pour_l_outil(outil) == ident

    from mcp_gateway.mcp.gateway import McpGateway

    passerelle = McpGateway(catalog=None, bundles=None, pool=SimpleNamespace(db=None), compositions=service)
    reponse = atelier.portal.call(passerelle.tools_call, outil, {"rnb": RNB}, None)
    assert not reponse.get("isError"), reponse
    charge = json.loads(reponse["content"][0]["text"])
    lanceur = atelier.app.state.lancements
    lancement = lanceur.lire(charge["lancement"])
    assert lancement.origine == f"agent:{ident}"
    assert lancement.acteur == f"composition:{charge['execution']}"
    lanceur.attendre(lancement.id, 10)

    limite = time.monotonic() + 5
    while service.get_run(charge["execution"])["status"] != "completed" and time.monotonic() < limite:
        time.sleep(0.05)
    fini = service.get_run(charge["execution"])
    assert fini["status"] == "completed", fini
    assert fini["output"]["lancement"] == lancement.id

    # Masqué : l'outil disparaît, et un appel n'est plus reçu.
    _executer(atelier, "atelier_agent_masquer", {"agent": ident})
    assert service.agent_pour_l_outil(outil) is None


def test_une_execution_agent_ne_se_lance_pas_comme_une_composition(tmp_path: Any) -> None:
    """Sinon `gateway_run_composition("agent:<id>")` lancerait un agent non exposé."""
    monde = Monde(tmp_path)
    monde.exposes.clear()
    with pytest.raises(KeyError):
        asyncio.run(monde.service.execute(f"agent:{IDENT}", {}))
    assert monde.lances == []
    assert monde.service.db.execute("SELECT COUNT(*) FROM composition_runs").fetchone()[0] == 0
