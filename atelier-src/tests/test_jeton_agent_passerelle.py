"""Ce que la passerelle répond à un jeton d'agent (docs/vision/agents-parametres.md, §4.5).

Trois gestes : lister l'outil de cet agent, l'appeler, lire le statut des
exécutions qu'il a lancées. Passerelle et service réels, lanceur faux ; la
variable de contexte que pose `/mcp` est posée ici à la main.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from test_outil_agent import IDENT, RNB, SCHEMA, Monde

from mcp_gateway import jetons_agents as J
from mcp_gateway.mcp.gateway import McpGateway

OUTIL = "agent_bati_3d"


class Banc:
    def __init__(self, tmp_path: Any) -> None:
        self.monde = Monde(tmp_path)
        self.monde.exposes.append(
            {"agent": "agent-autre", "outil": "agent_autre", "description": "Autre", "schema": SCHEMA}
        )
        self.pool: list[str] = []

        async def call(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
            self.pool.append(nom)
            return {"content": [{"type": "text", "text": "amont"}]}

        self.passerelle = McpGateway(
            catalog=None, bundles=None, pool=SimpleNamespace(db=None, call=call), compositions=self.monde.service
        )
        self.db = self.monde.service.db
        _, fiche = J.emettre(self.db, IDENT, "Script RNB")
        self.jeton = J.JetonDAgent(agent=IDENT, ident=fiche["ident"], libelle="Script RNB")

    def rpc(self, methode: str, params: dict[str, Any] | None = None, jeton: Any = "le sien") -> dict[str, Any]:
        porte = self.jeton if jeton == "le sien" else jeton

        async def faire() -> dict[str, Any]:
            marque = J.JETON_D_AGENT.set(porte)
            try:
                return await self.passerelle.handle_jsonrpc(
                    {"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}, None
                )
            finally:
                J.JETON_D_AGENT.reset(marque)

        return asyncio.run(faire())

    def appeler(self, nom: str, arguments: dict[str, Any], jeton: Any = "le sien") -> dict[str, Any]:
        return self.rpc("tools/call", {"name": nom, "arguments": arguments}, jeton)["result"]


def _charge(resultat: dict[str, Any]) -> Any:
    return json.loads(resultat["content"][0]["text"])


@pytest.fixture
def banc(tmp_path: Any) -> Banc:
    return Banc(tmp_path)


def test_la_liste_ne_contient_que_l_outil_de_l_agent_et_le_suivi(banc: Banc) -> None:
    outils = banc.rpc("tools/list")["result"]["tools"]
    assert {o["name"] for o in outils} == {OUTIL, "gateway_composition_run_status"}
    de_l_agent = next(o for o in outils if o["name"] == OUTIL)
    assert de_l_agent["inputSchema"]["required"] == ["rnb"]


def test_agent_masque_liste_sans_son_outil_et_appel_refuse(banc: Banc) -> None:
    banc.monde.exposes[:] = [e for e in banc.monde.exposes if e["agent"] != IDENT]
    assert {o["name"] for o in banc.rpc("tools/list")["result"]["tools"]} == {"gateway_composition_run_status"}
    resultat = banc.appeler(OUTIL, {"rnb": RNB})
    assert resultat.get("isError")
    assert "n'est plus exposé" in resultat["content"][0]["text"]
    assert banc.monde.lances == []


def test_l_appel_lance_avec_le_libelle_en_acteur(banc: Banc) -> None:
    resultat = banc.appeler(OUTIL, {"rnb": RNB})
    assert not resultat.get("isError"), resultat
    charge = _charge(resultat)
    assert banc.monde.lances == [(IDENT, {"rnb": RNB, "echantillons": 16}, "jeton:Script RNB")]
    assert J.a_lance(banc.db, banc.jeton.ident, charge["execution"])


def test_des_valeurs_invalides_ne_lancent_rien(banc: Banc) -> None:
    resultat = banc.appeler(OUTIL, {"rnb": "pas-un-rnb"})
    assert resultat.get("isError")
    assert banc.monde.lances == []


@pytest.mark.parametrize(
    "nom, arguments",
    [
        ("agent_autre", {"rnb": RNB}),
        ("gateway_call_tool", {"name": OUTIL, "arguments": {"rnb": RNB}}),
        ("gateway_find_tools", {"query": "agent"}),
        ("gateway_run_composition", {"composition_id": f"agent:{IDENT}", "inputs": {"rnb": RNB}}),
        ("gateway_list_compositions", {}),
        ("atelier_conversations", {}),
        ("un_outil_amont", {}),
    ],
)
def test_un_autre_outil_est_refuse(banc: Banc, nom: str, arguments: dict[str, Any]) -> None:
    resultat = banc.appeler(nom, arguments)
    assert resultat.get("isError")
    assert "portée de ce jeton" in resultat["content"][0]["text"]
    assert banc.monde.lances == [] and banc.pool == []


def test_le_statut_d_une_execution_d_autrui_est_introuvable(banc: Banc) -> None:
    # Une exécution lancée par la personne (sans jeton), puis par un autre jeton.
    de_la_personne = asyncio.run(banc.monde.service.executer_l_agent(IDENT, {"rnb": RNB}, None))
    _, fiche = J.emettre(banc.db, IDENT, "Autre script")
    autre = J.JetonDAgent(agent=IDENT, ident=fiche["ident"], libelle="Autre script")
    d_un_autre = _charge(banc.appeler(OUTIL, {"rnb": RNB}, jeton=autre))["execution"]
    inconnu = banc.appeler("gateway_composition_run_status", {"run_id": "nexistepas"})
    assert inconnu.get("isError")
    for execution in (de_la_personne["run_id"], d_un_autre):
        resultat = banc.appeler("gateway_composition_run_status", {"run_id": execution})
        assert resultat.get("isError")
        assert resultat["content"][0]["text"] == inconnu["content"][0]["text"].replace("nexistepas", execution)


def test_le_statut_de_sa_propre_execution_se_lit(banc: Banc) -> None:
    execution = _charge(banc.appeler(OUTIL, {"rnb": RNB}))["execution"]
    banc.monde.fins["lc-1"] = {"etat": "fini", "conversation": "conv-1", "lancement": "lc-1", "texte": "maquette faite",
                               "conclusion": {}, "modeles": [], "tours": 1, "duree_s": 3}
    asyncio.run(banc.monde.service.lancement_fini("lc-1"))
    resultat = banc.appeler("gateway_composition_run_status", {"run_id": execution})
    assert not resultat.get("isError"), resultat
    assert _charge(resultat)["status"] == "completed"


def test_plafond_d_executions_en_cours(banc: Banc) -> None:
    for _ in range(J.PLAFOND_EN_COURS):
        assert not banc.appeler(OUTIL, {"rnb": RNB}).get("isError")
    resultat = banc.appeler(OUTIL, {"rnb": RNB})
    assert resultat.get("isError")
    assert "en cours" in resultat["content"][0]["text"]
    assert len(banc.monde.lances) == J.PLAFOND_EN_COURS


def test_prompts_et_ressources_hors_portee(banc: Banc) -> None:
    assert banc.rpc("prompts/list")["result"] == {"prompts": []}
    assert banc.rpc("resources/list")["result"] == {"resources": []}
    for methode, params in (("prompts/get", {"name": "active_profile"}), ("resources/read", {"uri": "profile://active"})):
        assert "error" in banc.rpc(methode, params)
    assert "error" in banc.rpc("methode/inconnue")
    assert banc.rpc("notifications/initialized") == {}


def test_initialize_nomme_l_agent(banc: Banc) -> None:
    resultat = banc.rpc("initialize")["result"]
    consignes = resultat["instructions"]
    assert OUTIL in consignes and "gateway_composition_run_status" in consignes
    assert "gateway_find_tools" not in consignes


def test_sans_jeton_d_agent_rien_ne_change(banc: Banc) -> None:
    resultat = banc.appeler("agent_autre", {"rnb": RNB}, jeton=None)
    assert not resultat.get("isError"), resultat
    assert banc.monde.lances[-1][2].startswith("composition:")
