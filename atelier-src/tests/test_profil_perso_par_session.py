"""Un client MCP lie sa session à un profil perso : il n'en voit que la limite.

Avant : `gateway_use_profile` d'un profil perso réécrivait le profil de
l'interface (celui du propriétaire) et laissait la session du client sur le
preset par défaut. La limite d'outils d'un profil perso (`tool_allowlist`) ne
atteignait donc que l'interface. On vérifie ici, par la passerelle réelle et un
faux serveur MCP, que la limite atteint le client qui la demande, et seulement
lui.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from mcp_gateway.bundles import BundleSession, PlafondDepasse
from mcp_gateway.catalog import load_catalog, load_catalog_text
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect
from mcp_gateway.mcp.gateway import McpGateway
from mcp_gateway.profile_tools import use_profile_mcp
from mcp_gateway.profiles import (
    META_KEY_WEB_PROFILE,
    _get_meta,
    create_custom_profile,
    delete_custom_profile,
    resolve_web_profile,
)
from mcp_gateway.registry import import_registry
from mcp_gateway.upstream import UpstreamPool

SERVEUR = r'''
import json, sys
def ecrire(m):
    sys.stdout.write(json.dumps(m) + "\n"); sys.stdout.flush()
for ligne in sys.stdin:
    m = json.loads(ligne)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        ecrire({"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "faux", "version": "1"}}})
    elif m["method"] == "tools/list":
        ecrire({"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [{"name": n, "inputSchema": {"type": "object"}} for n in ("ue_status", "ue_call", "bim_lister")]}})
    elif m["method"] == "tools/call":
        ecrire({"jsonrpc": "2.0", "id": m["id"], "result": {"content": [{"type": "text", "text": "ok " + m["params"]["name"]}]}})
'''

META = [
    "gateway_find_tools",
    "gateway_call_tool",
    "gateway_use_bundle",
    "gateway_use_profile",
    "gateway_list_profiles",
    "gateway_status",
]

CATALOGUE = f"""
version: 1
enforce_envelope: false
default_bundle: tout
mcp_default_bundle: tout
bundles:
  tout:
    label: Atelier
    description: essai
    audience: catalog
    servers: []
    tool_exposure: discover
    meta_tools: {json.dumps(META)}
servers: {{}}
"""


def _jouer(pool, scenario) -> None:
    """Joue un scénario asynchrone et ferme les services lancés, même s'il échoue."""

    async def cadre() -> None:
        try:
            await scenario()
        finally:
            await pool.shutdown()

    asyncio.run(cadre())


@pytest.fixture()
def banc(tmp_path: Path):
    script = tmp_path / "faux.py"
    script.write_text(SERVEUR, encoding="utf-8")
    vide = tmp_path / "catalog.yaml"
    vide.write_text("servers: {}\nbundles: {}\n", encoding="utf-8")
    conn = connect(tmp_path / "gateway.db")
    import_registry(conn, {"mcpServers": {"faux": {"command": sys.executable, "args": [str(script)]}}})
    pool = UpstreamPool(load_catalog(vide), conn, stdio_lances={"faux": {}})
    catalogue = load_catalog_text(CATALOGUE)
    pool.catalog = catalogue

    async def rien(nom, arguments):  # pragma: no cover - jamais appelé ici
        return {"content": []}

    bundles = BundleSession(catalogue)
    passerelle = McpGateway(catalogue, bundles, pool, CompositionService(conn, rien))
    return passerelle, pool, conn, catalogue, bundles


def _texte(reponse: dict) -> str:
    return "\n".join(b.get("text", "") for b in reponse["content"] if b.get("type") == "text")


def _profil_limite(conn, catalogue, **plus):
    """Un profil perso comme le formulaire de l'interface l'écrit : sans méta-outils."""
    return create_custom_profile(
        conn,
        catalogue,
        profile_id="limite",
        name="Limite",
        registry_servers=["faux"],
        tool_allowlist=["faux__ue_status"],
        **plus,
    )


async def _noms(passerelle, session: str) -> set[str]:
    reponse = await passerelle.tools_call("gateway_find_tools", {"server": "faux"}, session)
    assert not reponse.get("isError"), _texte(reponse)
    return {t["name"] for t in json.loads(_texte(reponse))["tools"]}


async def _lier(passerelle, session: str, identifiant: str = "limite") -> dict:
    return await passerelle.tools_call(
        "gateway_use_profile", {"kind": "custom", "id": identifiant}, session
    )


TOUS = {"faux__ue_status", "faux__ue_call", "faux__bim_lister"}


def test_un_client_qui_lie_sa_session_ne_voit_que_la_limite_du_profil(banc) -> None:
    passerelle, pool, conn, catalogue, _ = banc
    _profil_limite(conn, catalogue)

    async def scenario() -> None:
        await pool.startup()
        assert await _noms(passerelle, "s1") == TOUS
        reponse = await _lier(passerelle, "s1")
        assert not reponse.get("isError"), _texte(reponse)
        assert await _noms(passerelle, "s1") == {"faux__ue_status"}
        # Un autre client ne change pas : la limite est celle d'une session.
        assert await _noms(passerelle, "s2") == TOUS

    _jouer(pool, scenario)


def test_un_outil_hors_limite_est_refuse_a_l_appel(banc) -> None:
    passerelle, pool, conn, catalogue, _ = banc
    _profil_limite(conn, catalogue)

    async def scenario() -> None:
        await pool.startup()
        await _lier(passerelle, "s1")
        permis = await passerelle.tools_call(
            "gateway_call_tool", {"name": "faux__ue_status", "arguments": {}}, "s1"
        )
        assert not permis.get("isError"), _texte(permis)
        refuse = await passerelle.tools_call(
            "gateway_call_tool", {"name": "faux__ue_call", "arguments": {}}, "s1"
        )
        assert refuse["isError"] is True
        assert "non exposé" in _texte(refuse)

    _jouer(pool, scenario)


def test_lier_la_session_d_un_client_ne_reecrit_pas_le_profil_de_l_interface(banc) -> None:
    passerelle, pool, conn, catalogue, bundles = banc
    _profil_limite(conn, catalogue)

    async def scenario() -> None:
        await pool.startup()
        await _lier(passerelle, "s1")

    _jouer(pool, scenario)
    assert _get_meta(conn, META_KEY_WEB_PROFILE) is None
    profil_web = resolve_web_profile(conn, catalogue, bundles)
    assert profil_web.kind == "org" and profil_web.id == "tout"


def test_un_profil_sans_meta_outils_laisse_de_quoi_en_sortir(banc) -> None:
    """Un profil écrit par le formulaire n'a aucun méta-outil : le client ne doit pas s'y enfermer."""
    passerelle, pool, conn, catalogue, _ = banc
    assert _profil_limite(conn, catalogue).meta_tools == []

    async def scenario() -> None:
        await pool.startup()
        await _lier(passerelle, "s1")
        # La recherche marche : sinon le client ne verrait rien de ce que le profil permet.
        assert await _noms(passerelle, "s1") == {"faux__ue_status"}
        sortie = await passerelle.tools_call("gateway_use_bundle", {"name": "tout"}, "s1")
        assert not sortie.get("isError"), _texte(sortie)
        assert await _noms(passerelle, "s1") == TOUS

    _jouer(pool, scenario)


def test_la_liaison_suit_le_client_quand_il_se_reconnecte(banc) -> None:
    passerelle, pool, conn, catalogue, bundles = banc
    _profil_limite(conn, catalogue)

    async def scenario() -> None:
        await pool.startup()
        bundles.bind_client("s1", "cle-du-client")
        await _lier(passerelle, "s1")
        # Nouvelle session du même client : sa limite le suit.
        bundles.bind_client("s3", "cle-du-client")
        bundles.restore_for_client("cle-du-client", "s3")
        assert await _noms(passerelle, "s3") == {"faux__ue_status"}
        # Un autre client n'hérite de rien.
        bundles.bind_client("s4", "cle-d-un-autre")
        bundles.restore_for_client("cle-d-un-autre", "s4")
        assert await _noms(passerelle, "s4") == TOUS

    _jouer(pool, scenario)


def test_choisir_un_preset_leve_la_liaison_et_la_session_terminee_est_oubliee(banc) -> None:
    passerelle, pool, conn, catalogue, bundles = banc
    _profil_limite(conn, catalogue)

    async def scenario() -> None:
        await pool.startup()
        bundles.bind_client("s1", "cle")
        await _lier(passerelle, "s1")
        await passerelle.tools_call("gateway_use_bundle", {"name": "tout"}, "s1")
        # Le choix du preset remplace aussi ce que le client retient pour ses reconnexions.
        bundles.bind_client("s5", "cle")
        bundles.restore_for_client("cle", "s5")
        assert await _noms(passerelle, "s5") == TOUS

        await _lier(passerelle, "s6")
        bundles.drop("s6")
        assert bundles.custom_for("s6") is None

    _jouer(pool, scenario)


def test_un_profil_supprime_ne_laisse_pas_la_session_sans_outils(banc) -> None:
    passerelle, pool, conn, catalogue, _ = banc
    _profil_limite(conn, catalogue)

    async def scenario() -> None:
        await pool.startup()
        await _lier(passerelle, "s1")
        assert delete_custom_profile(conn, "limite") is True
        assert await _noms(passerelle, "s1") == TOUS

    _jouer(pool, scenario)


def test_un_profil_perso_plus_large_que_le_plafond_reste_refuse(tmp_path: Path) -> None:
    catalogue = load_catalog_text(
        f"""
version: 1
default_bundle: etroit
mcp_default_bundle: etroit
mcp_ceiling: etroit
bundles:
  etroit:
    label: Étroit
    description: essai
    audience: catalog
    servers: []
    registry_servers: [faux]
    meta_tools: {json.dumps(META)}
  large:
    label: Large
    description: essai
    audience: advanced
    servers: []
    meta_tools: {json.dumps(META)}
servers: {{}}
"""
    )
    conn = connect(tmp_path / "gateway.db")
    bundles = BundleSession(catalogue)
    # Aucune restriction de registre : « tout » le registre, au-delà du plafond.
    create_custom_profile(conn, catalogue, profile_id="grand", name="Grand", registry_servers=[])
    with pytest.raises(PlafondDepasse):
        use_profile_mcp(conn, catalogue, bundles, kind="custom", profile_id="grand", session_id="s1")
    assert bundles.custom_for("s1") is None
