"""Le profil par défaut d'un projet : ses conversations et ses agents le reçoivent.

La personne seule le pose : il peut accorder des outils sans demande.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME
from mcp_gateway.catalog import load_catalog
from mcp_gateway.profiles import create_custom_profile, delete_custom_profile
from mcp_gateway.registry import normalize_server_config, upsert_registry_server
from mcp_gateway.tool_cache import save_upstream_tools

ORIGINE = "https://testserver"


def _client(reglages: AtelierSettings) -> TestClient:
    return TestClient(build_app(settings=reglages, use_fake=True), base_url=ORIGINE)


def _personne(client: TestClient) -> dict[str, str]:
    sid = client.app.state.auth.ouvrir_session()  # type: ignore[attr-defined]
    return {"Cookie": f"{COOKIE_NAME}={sid}", "X-Atelier-Interface": "1", "Origin": ORIGINE}


def _cle(reglages: AtelierSettings) -> dict[str, str]:
    return {"Authorization": f"Bearer {reglages.owner_key_path.read_text(encoding='utf-8').strip()}"}


def _preparer(reglages: AtelierSettings, client: TestClient) -> None:
    dossier = reglages.projects_dir / "alpha"
    dossier.mkdir(parents=True, exist_ok=True)
    serveurs = {nom: {"type": "http", "url": f"https://{nom}/mcp"} for nom in ("webtools", "blender")}
    (dossier / ".mcp.json").write_text(json.dumps({"mcpServers": serveurs}), encoding="utf-8")
    base = client.app.state.db
    for nom in ("webtools", "blender"):
        upsert_registry_server(base, normalize_server_config(nom, serveurs[nom]))
        save_upstream_tools(base, f"registry:{nom}", nom, [{"name": "search"}, {"name": "publish"}])
    create_custom_profile(
        base,
        load_catalog(),
        profile_id="reco",
        name="Reconstitution",
        registry_servers=["webtools"],
        autorisations={"webtools__search": "libre"},
    )


def _un_tour(client: TestClient, slug: str = "alpha") -> Any:
    magasin = client.app.state.store
    conversation = magasin.create(slug=slug)
    magasin.send(conversation.session_id, "bonjour")
    return client.app.state.harness.appels[-1].get("regles_imposees")


def _poser(client: TestClient, profils: list[str]) -> Any:
    return client.put("/v1/projects/alpha/profils", headers=_personne(client), json={"profils": profils})


def test_seule_la_personne_pose_le_profil_d_un_projet(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        _preparer(reglages, client)
        refus = client.put("/v1/projects/alpha/profils", headers=_cle(reglages), json={"profils": ["reco"]})
        assert refus.status_code == 403, "la clé, un agent la lit"
        assert _poser(client, ["inconnu"]).status_code == 400
        assert _poser(client, ["reco"]).status_code == 200
        lu = client.get("/v1/projects/alpha/profils", headers=_cle(reglages)).json()
        assert lu["profils"] == ["reco"]
        assert _poser(client, []).json()["profils"] == []


def test_une_conversation_du_projet_recoit_son_profil(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        _preparer(reglages, client)
        assert not _un_tour(client), "sans profil, rien ne change"
        _poser(client, ["reco"])
        regles = _un_tour(client)
        assert "mcp__blender" in regles["deny"], "hors du profil"
        assert "mcp__webtools" not in regles["deny"]
        assert regles["allow"] == ["mcp__webtools__search"]


def test_un_agent_lance_sans_profil_herite_de_celui_du_projet(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        _preparer(reglages, client)
        _poser(client, ["reco"])
        lanceur = client.app.state.lancements
        lancement = lanceur.lancer(
            {"projet": "alpha", "message": "x"}, acteur="personne", origine="personne", exiger_duree=False
        )
        lanceur.attendre(lancement.id, 10)
        regles = client.app.state.harness.appels[-1]["regles_imposees"]
        assert "mcp__blender" in regles["deny"]
        assert "mcp__webtools__search" in regles["allow"]


def test_un_profil_d_agent_ne_depasse_pas_celui_du_projet(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        _preparer(reglages, client)
        create_custom_profile(
            client.app.state.db,
            load_catalog(),
            profile_id="batisseur",
            name="Bâtisseur",
            registry_servers=["blender"],
            autorisations={"blender": "libre"},
        )
        _poser(client, ["reco"])
        lanceur = client.app.state.lancements
        lancement = lanceur.lancer(
            {"projet": "alpha", "message": "x", "profils": ["batisseur"]},
            acteur="personne",
            origine="personne",
            exiger_duree=False,
        )
        lanceur.attendre(lancement.id, 10)
        regles = client.app.state.harness.appels[-1]["regles_imposees"]
        assert "mcp__blender" in regles["deny"], "le projet ne donne pas blender"


def test_un_profil_supprime_ne_laisse_aucun_connecteur(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        _preparer(reglages, client)
        _poser(client, ["reco"])
        delete_custom_profile(client.app.state.db, "reco")
        regles = _un_tour(client)
        assert {"mcp__blender", "mcp__webtools"} <= set(regles["deny"])
