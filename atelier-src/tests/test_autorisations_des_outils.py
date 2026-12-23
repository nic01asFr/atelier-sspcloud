"""Demander ou exécuter : la table par défaut, les profils, et les règles d'un tour."""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier import autorisations
from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.harness import fondre_les_regles
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME
from mcp_gateway.catalog import load_catalog
from mcp_gateway.db import connect
from mcp_gateway.profiles import create_custom_profile, get_custom_profile, update_custom_profile
from mcp_gateway.tool_cache import save_upstream_tools


@pytest.fixture
def conn() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    save_upstream_tools(
        c,
        "registry:webtools",
        "webtools",
        [
            {"name": "search", "annotations": {"readOnlyHint": True}},
            {"name": "publish", "annotations": {"readOnlyHint": False}},
            {"name": "plain"},
        ],
    )
    return c


def _regles(conn: sqlite3.Connection, *profils: SimpleNamespace, connecteurs=("webtools",)) -> dict:
    return autorisations.regles(
        list(connecteurs), autorisations.outils_declares(conn), list(profils), autorisations.table(conn)
    )


def _profil(**valeurs: str) -> SimpleNamespace:
    return SimpleNamespace(autorisations=valeurs)


def test_ce_que_l_outil_declare_est_garde(conn: sqlite3.Connection) -> None:
    outils = {o["short"]: o["lecture"] for o in autorisations.outils_declares(conn)["webtools"]}
    assert outils == {"search": True, "publish": False, "plain": False}


def test_sans_reglage_rien_n_est_impose(conn: sqlite3.Connection) -> None:
    assert _regles(conn) == {"allow": [], "ask": []}


def test_les_lectures_declarees_deviennent_libres_d_un_geste(conn: sqlite3.Connection) -> None:
    assert autorisations.rendre_libres_les_lectures(conn, "webtools") == 1
    assert _regles(conn) == {"allow": ["mcp__webtools__search"], "ask": []}


def test_un_outil_qui_n_est_plus_en_lecture_seule_redemande(conn: sqlite3.Connection) -> None:
    autorisations.rendre_libres_les_lectures(conn, "webtools")
    save_upstream_tools(conn, "registry:webtools", "webtools", [{"name": "search"}, {"name": "nouveau"}])
    assert _regles(conn) == {"allow": [], "ask": ["mcp__webtools__search"]}


def test_le_reglage_a_la_main_s_efface(conn: sqlite3.Connection) -> None:
    autorisations.regler(conn, "webtools", "plain", "libre")
    assert autorisations.table(conn)[("webtools", "plain")] == ("libre", "personne")
    autorisations.regler(conn, "webtools", "plain", "")
    assert ("webtools", "plain") not in autorisations.table(conn)
    with pytest.raises(ValueError):
        autorisations.regler(conn, "webtools", "plain", "toujours")


def test_le_profil_l_emporte_et_l_outil_sur_le_service(conn: sqlite3.Connection) -> None:
    autorisations.regler(conn, "webtools", "search", "demander")
    profil = _profil(webtools="libre", webtools__publish="demander")
    assert _regles(conn, profil) == {"allow": ["mcp__webtools"], "ask": ["mcp__webtools__publish"]}


def test_deux_profils_en_desaccord_demandent(conn: sqlite3.Connection) -> None:
    regles = _regles(conn, _profil(webtools__search="libre"), _profil(webtools__search="demander"))
    assert regles == {"allow": [], "ask": ["mcp__webtools__search"]}


def test_un_connecteur_aux_outils_inconnus_se_libere_par_son_service(conn: sqlite3.Connection) -> None:
    assert _regles(conn, _profil(blender="libre"), connecteurs=("blender",)) == {
        "allow": ["mcp__blender"],
        "ask": [],
    }


@pytest.mark.parametrize("service", ["atelier", "wikichat", "Onyxia", "chrome-devtools-mcp"])
def test_les_connecteurs_a_regles_propres_ne_sont_jamais_accordes(
    conn: sqlite3.Connection, service: str
) -> None:
    profil = SimpleNamespace(autorisations={service: "libre"})
    assert _regles(conn, profil, connecteurs=(service,))["allow"] == []


def test_le_harnais_transmet_les_demandes() -> None:
    reglages = fondre_les_regles(
        {"permissions": {"allow": ["mcp__webtools"]}}, {"ask": ["mcp__webtools__publish"], "deny": []}
    )
    assert reglages["permissions"]["ask"] == ["mcp__webtools__publish"]
    assert reglages["permissions"]["allow"] == ["mcp__webtools"]


# ── Le profil, l'interface et les agents lancés ──────────────────────────────

ORIGINE = "https://testserver"


def _client(reglages: AtelierSettings) -> TestClient:
    return TestClient(build_app(settings=reglages, use_fake=True), base_url=ORIGINE)


def _personne(client: TestClient) -> dict[str, str]:
    sid = client.app.state.auth.ouvrir_session()  # type: ignore[attr-defined]
    return {"Cookie": f"{COOKIE_NAME}={sid}", "X-Atelier-Interface": "1", "Origin": ORIGINE}


def _cle(reglages: AtelierSettings) -> dict[str, str]:
    return {"Authorization": f"Bearer {reglages.owner_key_path.read_text(encoding='utf-8').strip()}"}


def test_un_profil_garde_ses_autorisations(reglages: AtelierSettings) -> None:
    conn = connect(reglages.gateway_db_path)
    catalogue = load_catalog()
    create_custom_profile(conn, catalogue, profile_id="reco", name="Reco", autorisations={"webtools": "libre"})
    update_custom_profile(conn, catalogue, "reco", name="Reconstitution")
    assert get_custom_profile(conn, catalogue, "reco").autorisations == {"webtools": "libre"}
    update_custom_profile(conn, catalogue, "reco", autorisations={})
    assert get_custom_profile(conn, catalogue, "reco").autorisations == {}
    with pytest.raises(ValueError):
        update_custom_profile(conn, catalogue, "reco", autorisations={"webtools": "toujours"})
    conn.close()


def test_seule_la_personne_accorde(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        refus = client.put("/v1/mcp/autorisations/webtools", headers=_cle(reglages), json={"valeur": "libre"})
        assert refus.status_code == 403, "la clé, un agent la lit"
        assert client.post("/v1/mcp/autorisations/webtools/lectures", headers=_cle(reglages)).status_code == 403
        profil = {"id": "p", "name": "P", "autorisations": {"webtools": "libre"}}
        assert client.post("/v1/mcp/profiles/custom", headers=_cle(reglages), json=profil).status_code == 403
        assert client.put("/v1/mcp/profiles/custom/p", headers=_cle(reglages), json=profil).status_code == 403

        ok = client.put(
            "/v1/mcp/autorisations/webtools", headers=_personne(client), json={"outil": "publish", "valeur": "demander"}
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["reglages"] == {"webtools": {"publish": "demander"}}
        mauvais = client.put("/v1/mcp/autorisations/webtools", headers=_personne(client), json={"valeur": "toujours"})
        assert mauvais.status_code == 400
        assert client.get("/v1/mcp/autorisations", headers=_cle(reglages)).status_code == 200


def test_un_agent_lance_recoit_les_regles(reglages: AtelierSettings) -> None:
    dossier = reglages.projects_dir / "alpha"
    dossier.mkdir(parents=True, exist_ok=True)
    serveurs = {"webtools": {"type": "http", "url": "https://x/mcp"}}
    (dossier / ".mcp.json").write_text(json.dumps({"mcpServers": serveurs}), encoding="utf-8")
    with _client(reglages) as client:
        base = client.app.state.db
        save_upstream_tools(base, "registry:webtools", "webtools", [{"name": "search"}, {"name": "publish"}])
        autorisations.regler(base, "webtools", "search", "libre")
        autorisations.regler(base, "webtools", "publish", "demander")
        lanceur = client.app.state.lancements
        lancement = lanceur.lancer(
            {"projet": "alpha", "message": "x"}, acteur="personne", origine="personne", exiger_duree=False
        )
        lanceur.attendre(lancement.id, 10)
        regles: Any = client.app.state.harness.appels[-1]["regles_imposees"]
        assert regles["allow"] == ["mcp__webtools__search"]
        assert regles["ask"] == ["mcp__webtools__publish"]
