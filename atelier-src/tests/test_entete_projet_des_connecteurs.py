"""Le projet passé en en-tête aux connecteurs qui travaillent par projet.

Contrat : docs/vision/apps-bureau-contrat.md, section 2. Un connecteur dont
l'entrée du pool porte `atelier.projets` reçoit `X-Atelier-Projet: <slug>`
dans la liste d'un projet ; un connecteur qui ne déclare rien reste tel quel.
"""

from __future__ import annotations

import json
from pathlib import Path

from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore
from mcp_gateway.atelier.mcp_sync import compute_binding_merged, lier_le_projet
from mcp_gateway.db import connect

ENTETE = "X-Atelier-Projet"
BLENDER = {
    "type": "http",
    "url": "http://blender-remote-mcp:8100/mcp",
    "headers": {"Authorization": "Bearer jeton-blender-0123456789"},
}
PROJETS = {
    "amont": "http://blender-remote-mcp:8100",
    "echange": "/v1/projets/{slug}/fichiers",
}


def _pool(reglages: AtelierSettings, **serveurs: dict) -> None:
    conn = connect(reglages.gateway_db_path)
    try:
        store = IntegratedMcpStore(conn)
        for nom, cfg in serveurs.items():
            store.upsert(nom, cfg)
    finally:
        conn.close()


def _store(reglages: AtelierSettings) -> tuple:
    conn = connect(reglages.gateway_db_path)
    return conn, IntegratedMcpStore(conn)


def test_connecteurs_par_projet_lus_dans_le_registre(reglages: AtelierSettings) -> None:
    _pool(reglages, blender={**BLENDER, "atelier": {"projets": PROJETS}}, qgis=dict(BLENDER))
    conn, store = _store(reglages)
    try:
        assert store.connecteurs_par_projet() == {"blender"}
    finally:
        conn.close()


def test_entete_projet_pour_un_connecteur_declarant(reglages: AtelierSettings) -> None:
    _pool(reglages, blender={**BLENDER, "atelier": {"projets": PROJETS}})
    projet = reglages.projects_dir / "bati-3d"
    projet.mkdir(parents=True)
    sortie = compute_binding_merged(reglages, kind="code", cwd=projet)
    assert sortie["blender"]["headers"][ENTETE] == "bati-3d"
    assert sortie["blender"]["headers"]["Authorization"] == BLENDER["headers"]["Authorization"]


def test_entete_dans_le_mcp_json_du_projet(reglages: AtelierSettings) -> None:
    _pool(reglages, blender={**BLENDER, "atelier": {"projets": PROJETS}})
    projet = reglages.projects_dir / "bati-3d"
    lier_le_projet(reglages, projet)
    ecrit = json.loads((projet / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert ecrit["blender"]["headers"][ENTETE] == "bati-3d"
    assert "jeton-blender" not in (projet / ".mcp.json").read_text(encoding="utf-8")


def test_pas_d_entete_sans_declaration(reglages: AtelierSettings) -> None:
    _pool(reglages, blender=dict(BLENDER))
    projet = reglages.projects_dir / "bati-3d"
    projet.mkdir(parents=True)
    sortie = compute_binding_merged(reglages, kind="code", cwd=projet)
    assert ENTETE not in sortie["blender"]["headers"]


def test_pas_d_entete_pour_l_assistant(reglages: AtelierSettings) -> None:
    _pool(reglages, blender={**BLENDER, "atelier": {"projets": PROJETS}})
    reglages.assistant_root.mkdir(parents=True, exist_ok=True)
    (reglages.assistant_root / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"blender": {"enabled": True}}}), encoding="utf-8"
    )
    sortie = compute_binding_merged(reglages, kind="assistant", cwd=reglages.assistant_root)
    assert "blender" in sortie
    assert ENTETE not in (sortie["blender"].get("headers") or {})


def test_la_cle_atelier_n_est_jamais_ecrite(reglages: AtelierSettings) -> None:
    _pool(reglages, blender={**BLENDER, "atelier": {"projets": PROJETS}})
    projet = reglages.projects_dir / "bati-3d"
    projet.mkdir(parents=True)
    sortie = compute_binding_merged(reglages, kind="code", cwd=projet)
    assert all("atelier" not in cfg for cfg in sortie.values() if isinstance(cfg, dict))


def test_l_entree_du_pool_n_est_pas_modifiee(reglages: AtelierSettings) -> None:
    _pool(reglages, blender={**BLENDER, "atelier": {"projets": PROJETS}})
    projet = reglages.projects_dir / "bati-3d"
    projet.mkdir(parents=True)
    compute_binding_merged(reglages, kind="code", cwd=projet)
    conn, store = _store(reglages)
    try:
        assert ENTETE not in store.enabled_mcp_servers()["blender"]["headers"]
    finally:
        conn.close()
