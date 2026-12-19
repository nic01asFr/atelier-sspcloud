"""Un service qui gagne des outils après la connexion les montre à la passerelle.

Le pont `unreal` a gagné les outils `bim_*` après la dernière connexion de la
passerelle : la liste n'était lue qu'à la connexion, et `gateway_call_tool`
refusait un outil qui existait pourtant (« non exposé par le profil actif »).
Ces tests parlent à un vrai processus dont la liste d'outils change.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from mcp_gateway.catalog import load_catalog
from mcp_gateway.db import connect
from mcp_gateway.registry import import_registry
from mcp_gateway.upstream import UpstreamPool

SERVEUR = r'''
import json, os, sys
journal = os.environ["JOURNAL"]
liste = os.environ["LISTE"]
def ecrire(m):
    sys.stdout.write(json.dumps(m) + "\n"); sys.stdout.flush()
open(journal, "a").write("lance\n")
for ligne in sys.stdin:
    m = json.loads(ligne)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        ecrire({"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "faux", "version": "1"}}})
    elif m["method"] == "tools/list":
        noms = open(liste).read().split()
        ecrire({"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [{"name": n, "inputSchema": {"type": "object"}} for n in noms]}})
    elif m["method"] == "tools/call":
        ecrire({"jsonrpc": "2.0", "id": m["id"], "result": {"content": [{"type": "text", "text": "ok " + m["params"]["name"]}]}})
'''


class Horloge:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture()
def banc(tmp_path: Path):
    script = tmp_path / "faux.py"
    script.write_text(SERVEUR, encoding="utf-8")
    liste = tmp_path / "liste.txt"
    liste.write_text("ue_status ue_call", encoding="utf-8")
    journal = tmp_path / "journal.txt"
    catalogue = tmp_path / "catalog.yaml"
    catalogue.write_text("servers: {}\nbundles: {}\n", encoding="utf-8")
    conn = connect(tmp_path / "gateway.db")
    commande = {
        "command": sys.executable,
        "args": [str(script)],
        "env": {"JOURNAL": str(journal), "LISTE": str(liste)},
    }
    import_registry(conn, {"mcpServers": {"faux": commande}})
    horloge = Horloge()
    pool = UpstreamPool(load_catalog(catalogue), conn, stdio_lances={"faux": {}}, horloge=horloge)
    return pool, liste, journal, horloge


def _noms(pool: UpstreamPool) -> set[str]:
    return {
        t["name"]
        for t in pool.prefixed_tools(["registry:faux"], {"registry:faux": "faux"})
    }


def _lancements(journal: Path) -> int:
    return len(journal.read_text(encoding="utf-8").split()) if journal.exists() else 0


def test_un_outil_apparu_apres_la_connexion_est_vu_apres_relecture(banc) -> None:
    pool, liste, _, horloge = banc

    async def scenario() -> None:
        await pool.startup()
        assert _noms(pool) == {"faux__ue_status", "faux__ue_call"}

        horloge.t += 120
        liste.write_text("ue_status ue_call bim_lister", encoding="utf-8")
        assert "faux__bim_lister" not in _noms(pool), "sans relecture, la liste reste celle de la connexion"

        assert await pool.relire_les_outils("faux") is True
        assert "faux__bim_lister" in _noms(pool)
        resultat = await pool.call("faux__bim_lister", {})
        assert resultat["content"][0]["text"] == "ok bim_lister"

    asyncio.run(scenario())


def test_une_relecture_sans_changement_le_dit(banc) -> None:
    pool, _, _, horloge = banc

    async def scenario() -> None:
        await pool.startup()
        horloge.t += 120
        assert await pool.relire_les_outils("faux") is False

    asyncio.run(scenario())


def test_un_prefixe_inconnu_ne_relit_rien(banc) -> None:
    pool, _, journal, horloge = banc

    async def scenario() -> None:
        await pool.startup()
        avant = _lancements(journal)
        horloge.t += 120
        assert await pool.relire_les_outils("inconnu") is False
        assert _lancements(journal) == avant

    asyncio.run(scenario())


def test_la_relecture_est_espacee_pour_ne_pas_marteler_un_service(banc) -> None:
    pool, liste, journal, horloge = banc

    async def scenario() -> None:
        await pool.startup()
        horloge.t += 120
        await pool.relire_les_outils("faux")
        apres_premiere = _lancements(journal)

        # Un nom faux redemandé en boucle ne relance pas le service à chaque fois.
        liste.write_text("ue_status ue_call bim_lister", encoding="utf-8")
        horloge.t += 5
        assert await pool.relire_les_outils("faux") is False
        assert _lancements(journal) == apres_premiere

        # Une fois le délai passé, la relecture a lieu et voit le changement.
        horloge.t += 60
        assert await pool.relire_les_outils("faux") is True

    asyncio.run(scenario())


def test_un_service_qui_ne_repond_plus_garde_sa_derniere_liste(banc) -> None:
    pool, liste, _, horloge = banc

    async def scenario() -> None:
        await pool.startup()
        liste.unlink()
        horloge.t += 120
        assert await pool.relire_les_outils("faux") is False
        assert {"faux__ue_status", "faux__ue_call"} <= _noms(pool), "une relecture ratée n'efface pas les outils connus"

    asyncio.run(scenario())


# ── Par la passerelle : ce que voit un client réel ────────────────────────────

CATALOGUE_TOUT = """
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
    meta_tools: [gateway_find_tools, gateway_call_tool]
servers: {}
"""


@pytest.fixture()
def passerelle(banc):
    from mcp_gateway.bundles import BundleSession
    from mcp_gateway.catalog import load_catalog_text
    from mcp_gateway.compositions.service import CompositionService
    from mcp_gateway.mcp.gateway import McpGateway

    pool, liste, journal, horloge = banc
    catalogue = load_catalog_text(CATALOGUE_TOUT)
    pool.catalog = catalogue

    async def rien(nom, arguments):  # pragma: no cover - jamais appelé ici
        return {"content": []}

    service = CompositionService(pool.db, rien)
    return McpGateway(catalogue, BundleSession(catalogue), pool, service), pool, liste, horloge


def _texte(reponse: dict) -> str:
    return "\n".join(b.get("text", "") for b in reponse["content"] if b.get("type") == "text")


def test_un_outil_apparu_apres_la_connexion_est_appelable_par_gateway_call_tool(passerelle) -> None:
    gateway, pool, liste, horloge = passerelle

    async def scenario() -> None:
        await pool.startup()
        horloge.t += 120
        liste.write_text("ue_status ue_call bim_lister", encoding="utf-8")

        reponse = await gateway.tools_call(
            "gateway_call_tool", {"name": "faux__bim_lister", "arguments": {}}, "s1"
        )
        assert not reponse.get("isError"), _texte(reponse)
        assert "ok bim_lister" in _texte(reponse)

    asyncio.run(scenario())


def test_un_nom_qui_n_existe_pas_reste_refuse_apres_relecture(passerelle) -> None:
    gateway, pool, _, horloge = passerelle

    async def scenario() -> None:
        await pool.startup()
        horloge.t += 120
        reponse = await gateway.tools_call(
            "gateway_call_tool", {"name": "faux__nexiste_pas", "arguments": {}}, "s1"
        )
        assert reponse["isError"] is True
        assert "non exposé" in _texte(reponse)

    asyncio.run(scenario())


def test_la_recherche_d_un_service_voit_ses_nouveaux_outils(passerelle) -> None:
    gateway, pool, liste, horloge = passerelle

    async def scenario() -> None:
        await pool.startup()
        horloge.t += 120
        liste.write_text("ue_status ue_call bim_lister", encoding="utf-8")

        reponse = await gateway.tools_call("gateway_find_tools", {"server": "faux"}, "s1")
        noms = {t["name"] for t in json.loads(_texte(reponse))["tools"]}
        assert "faux__bim_lister" in noms

    asyncio.run(scenario())
