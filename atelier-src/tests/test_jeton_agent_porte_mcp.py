"""La porte `/mcp` de l'Atelier et le jeton d'agent (docs/vision/agents-parametres.md, §4.5).

Seule `/mcp` reconnaît un jeton de portée `agent:<id>` ; elle ne lui répond que
par les trois gestes de la passerelle. `/v1` lui reste fermée. Les valeurs de
jeton ne sont jamais affichées : elles ne servent qu'en en-tête.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_jeton_agent_passerelle import OUTIL, Banc
from test_outil_agent import IDENT, RNB

from mcp_gateway import jetons_agents as J
from mcp_gateway.atelier.mcp_endpoint import register_mcp_endpoint

CLE = "cle-maitre-de-test"


@pytest.fixture
def porte(tmp_path: Any) -> tuple[TestClient, Banc]:
    banc = Banc(tmp_path)
    app = FastAPI()
    app.state.db = banc.db
    app.state.mcp = banc.passerelle
    register_mcp_endpoint(app, SimpleNamespace(owner_key=CLE))
    return TestClient(app), banc


def _rpc(client: TestClient, jeton: str, methode: str, params: dict[str, Any] | None = None,
         session: str | None = None) -> Any:
    entetes = {"Authorization": f"Bearer {jeton}"}
    if session:
        entetes["Mcp-Session-Id"] = session
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}},
                       headers=entetes)


def test_un_jeton_d_agent_ne_voit_que_son_outil_par_mcp(porte: tuple[TestClient, Banc]) -> None:
    client, banc = porte
    valeur, _ = J.emettre(banc.db, IDENT, "Script RNB")
    reponse = _rpc(client, valeur, "tools/list")
    assert reponse.status_code == 200
    assert {o["name"] for o in reponse.json()["result"]["tools"]} == {OUTIL, "gateway_composition_run_status"}
    appel = _rpc(client, valeur, "tools/call", {"name": OUTIL, "arguments": {"rnb": RNB}}).json()["result"]
    assert not appel.get("isError"), appel
    assert banc.monde.lances[-1][2] == "jeton:Script RNB"
    refus = _rpc(client, valeur, "tools/call", {"name": "agent_autre", "arguments": {"rnb": RNB}}).json()["result"]
    assert refus.get("isError")


def test_un_jeton_revoque_est_refuse_dans_la_meme_session(porte: tuple[TestClient, Banc]) -> None:
    client, banc = porte
    valeur, fiche = J.emettre(banc.db, IDENT, "Script RNB")
    ouverture = _rpc(client, valeur, "initialize")
    assert ouverture.status_code == 200
    session = ouverture.headers["Mcp-Session-Id"]
    assert _rpc(client, valeur, "tools/list", session=session).status_code == 200
    assert J.revoquer(banc.db, IDENT, fiche["ident"])
    assert _rpc(client, valeur, "tools/list", session=session).status_code == 401


def test_un_jeton_inconnu_est_refuse(porte: tuple[TestClient, Banc]) -> None:
    client, _ = porte
    assert _rpc(client, "inconnu", "tools/list").status_code == 401


def test_la_cle_proprietaire_garde_toute_la_passerelle(porte: tuple[TestClient, Banc]) -> None:
    client, banc = porte
    J.emettre(banc.db, IDENT, "Script RNB")
    appel = _rpc(client, CLE, "tools/call", {"name": "agent_autre", "arguments": {"rnb": RNB}}).json()["result"]
    assert not appel.get("isError"), appel
    assert banc.monde.lances[-1][2].startswith("composition:")
    assert J.JETON_D_AGENT.get() is None


def test_un_jeton_d_agent_n_ouvre_pas_v1(atelier: Any) -> None:
    valeur, _ = J.emettre(atelier.app.state.db, IDENT, "Script RNB")
    entete = {"Authorization": f"Bearer {valeur}"}
    assert atelier.get("/v1/sessions", headers=entete).status_code == 401
    assert atelier.get("/v1/commandes", headers=entete).status_code == 401
    assert atelier.post("/v1/commandes/atelier_agent_jeton_emettre", json={"arguments": {}},
                        headers=entete).status_code == 401


class FauxBundles:
    def __init__(self) -> None:
        self.gestes: list[str] = []

    def bind_client(self, session: str, cle: str) -> None:
        self.gestes.append("bind")

    def restore_for_client(self, cle: str, session: str) -> None:
        self.gestes.append("restore")

    def drop(self, session: str) -> None:
        self.gestes.append("drop")


def test_un_jeton_d_agent_ne_touche_pas_aux_sessions(porte: tuple[TestClient, Banc]) -> None:
    """Trois gestes, pas un quatrième : ni fermer une session, ni s'y lier."""
    client, banc = porte
    bundles = FauxBundles()
    client.app.state.bundles = bundles
    valeur, _ = J.emettre(banc.db, IDENT, "Script RNB")
    entetes = {"Authorization": f"Bearer {valeur}", "Mcp-Session-Id": "une-session-d-autrui"}
    assert client.delete("/mcp", headers=entetes).status_code in (401, 403)
    assert _rpc(client, valeur, "tools/list", session="une-session-d-autrui").status_code == 200
    assert bundles.gestes == []
    # La clé, elle, garde ces gestes.
    assert client.delete("/mcp", headers={"Authorization": f"Bearer {CLE}", "Mcp-Session-Id": "s"}).status_code == 204
    assert bundles.gestes == ["drop"]
