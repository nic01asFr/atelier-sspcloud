"""Un service amont qui a oublié la session : la passerelle en rouvre une.

En « streamable-http », l'identifiant de session obtenu à la connexion était
gardé à vie. Le serveur qui ne le reconnaît plus répond 400 ou 404, et chaque
appel échouait ensuite jusqu'au redémarrage de la passerelle.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from mcp_gateway.upstream.client import UpstreamClient


class Amont:
    """Un serveur MCP minimal qui ne connaît que la dernière session ouverte."""

    def __init__(self, statut_si_inconnue: int) -> None:
        self.statut = statut_si_inconnue
        self.session = 0
        self.executions = 0
        self.refuse_tout = False

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        corps = json.loads(requete.content)
        methode = corps["method"]
        if methode == "initialize":
            self.session += 1
            return httpx.Response(
                200,
                headers={"mcp-session-id": str(self.session)},
                json={"jsonrpc": "2.0", "id": corps["id"], "result": {}},
            )
        if requete.headers.get("mcp-session-id") != str(self.session) or (
            self.refuse_tout and methode == "tools/call"
        ):
            return httpx.Response(self.statut, text="session inconnue")
        if methode == "notifications/initialized":
            return httpx.Response(202)
        resultat = {"tools": []}
        if methode == "tools/call":
            self.executions += 1
            resultat = {"content": []}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": corps["id"], "result": resultat})


async def _client(amont: Amont) -> UpstreamClient:
    client = UpstreamClient("essai", "https://amont.invalid/mcp")
    await client._client.aclose()
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(amont))
    assert await client.connect()
    return client


@pytest.mark.parametrize("statut", [400, 404])
def test_une_session_oubliee_est_rouverte_et_l_appel_rejoue(statut: int) -> None:
    async def scenario() -> None:
        amont = Amont(statut)
        client = await _client(amont)
        amont.session += 1  # le serveur a redémarré ou expiré la session
        assert await client.call_tool("outil", {}) == {"content": []}
        assert amont.executions == 1
        await client.close()

    asyncio.run(scenario())


def test_un_refus_qui_persiste_remonte_apres_un_seul_nouvel_essai() -> None:
    async def scenario() -> None:
        amont = Amont(400)
        client = await _client(amont)
        amont.refuse_tout = True
        avant = amont.session
        with pytest.raises(httpx.HTTPStatusError):
            await client.call_tool("outil", {})
        assert amont.session == avant + 1
        await client.close()

    asyncio.run(scenario())
