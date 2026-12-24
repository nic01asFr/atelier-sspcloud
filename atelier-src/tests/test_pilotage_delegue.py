"""Le délégué de la personne : un client MCP qu'elle désigne décide à sa place, et lance des agents autonomes.

Sans désignation, rien ne change : un client distant a le périmètre d'un lanceur.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.auth import OwnerAuth
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.decisions import Demande
from mcp_gateway.atelier.lancements import COMMANDES_D_UN_AGENT_AUTONOME, ECHANGES_D_UN_AGENT_AUTONOME, Lancement
from mcp_gateway.atelier.mcp_endpoint import register_mcp_endpoint
from mcp_gateway.atelier.outils_conversation import (
    APPEL_INTERACTIF,
    DELEGUE_DE_LA_PERSONNE,
    OutilsAtelier,
    _Refus,
)
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME
from mcp_gateway.auth import client_delegue, issue_token

ORIGINE = "https://testserver"
AUTORISES = ["mcp__blender", "mcp__webtools", *ECHANGES_D_UN_AGENT_AUTONOME, *COMMANDES_D_UN_AGENT_AUTONOME]


def _client(reglages: AtelierSettings) -> TestClient:
    return TestClient(build_app(settings=reglages, use_fake=True), base_url=ORIGINE)


def _personne(client: TestClient) -> dict[str, str]:
    sid = client.app.state.auth.ouvrir_session()  # type: ignore[attr-defined]
    return {"Cookie": f"{COOKIE_NAME}={sid}", "X-Atelier-Interface": "1", "Origin": ORIGINE}


def _enregistrer(client: TestClient) -> str:
    r = client.post("/register", json={"client_name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
    assert r.status_code == 201, r.text
    return r.json()["client_id"]


def _deleguer(client: TestClient, client_id: str, oui: bool = True) -> Any:
    return client.put(f"/v1/oauth/clients/{client_id}/delegue", headers=_personne(client), json={"oui": oui})


def test_seule_la_personne_designe_un_delegue(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        identifiant = _enregistrer(client)
        cle = reglages.owner_key_path.read_text(encoding="utf-8").strip()
        refus = client.put(
            f"/v1/oauth/clients/{identifiant}/delegue", headers={"Authorization": f"Bearer {cle}"}, json={"oui": True}
        )
        assert refus.status_code == 403, "la clé, un agent la lit"
        jeton = issue_token(client.app.state.db, client_id=identifiant, label="essai")
        assert client_delegue(client.app.state.db, jeton) == "", "par défaut, personne n'est délégué"

        assert _deleguer(client, identifiant).status_code == 200
        assert client_delegue(client.app.state.db, jeton) == identifiant
        liste = client.get("/v1/oauth/clients", headers=_personne(client)).json()["clients"]
        assert [c["delegue"] for c in liste if c["client_id"] == identifiant] == [True]

        assert _deleguer(client, identifiant, oui=False).status_code == 200
        assert client_delegue(client.app.state.db, jeton) == ""
        assert _deleguer(client, "inconnu").status_code == 404


def test_la_porte_mcp_reconnait_le_delegue(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        identifiant = _enregistrer(client)
        jeton = issue_token(client.app.state.db, client_id=identifiant, label="essai")
        vus: list[str] = []

        class Passerelle:
            async def handle_jsonrpc(self, corps: Any, session: Any) -> dict[str, Any]:
                vus.append(DELEGUE_DE_LA_PERSONNE.get())
                return {"jsonrpc": "2.0", "id": 1, "result": {}}

        app = FastAPI()
        app.state.db = client.app.state.db
        app.state.mcp = Passerelle()
        register_mcp_endpoint(app, OwnerAuth(reglages))
        porte = TestClient(app, base_url=ORIGINE)
        appel = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

        def _appeler(porteur: str) -> None:
            r = porte.post("/mcp", headers={"Authorization": f"Bearer {porteur}"}, json=appel)
            assert r.status_code == 200, r.text

        _appeler(jeton)
        _deleguer(client, identifiant)
        _appeler(jeton)
        _appeler(reglages.owner_key_path.read_text(encoding="utf-8").strip())
        assert vus == ["", identifiant, ""]
        assert DELEGUE_DE_LA_PERSONNE.get() == ""


def test_le_delegue_decide_aussi_hors_du_perimetre(tmp_path: Path) -> None:
    rec = SimpleNamespace(supervise=True, slug=tmp_path.name)
    outils = OutilsAtelier(store=None, projects=None, harness=None, apps=None)
    outils.store = SimpleNamespace(get=lambda _id: rec, settings=SimpleNamespace(projects_dir=tmp_path.parent))
    demande = Demande(request_id="r1", session_id="s1", outil="mcp__webtools__webtools_search", arguments={"query": "x"})
    try:
        outils._garder_le_perimetre_du_lanceur(demande)
        raise AssertionError("sans délégation, la demande reste à la personne")
    except _Refus:
        pass
    marque = DELEGUE_DE_LA_PERSONNE.set("c1")
    try:
        outils._garder_le_perimetre_du_lanceur(demande)
    finally:
        DELEGUE_DE_LA_PERSONNE.reset(marque)


def test_le_delegue_lit_ce_qu_il_accorde(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        lanceur = client.app.state.lancements
        demande = Demande(
            request_id="r1", session_id="s1", outil="mcp__webtools__webtools_search", arguments={"query": "colonnade"}
        )
        lanceur.store.harness.decisions = SimpleNamespace(en_attente=lambda _c: [demande], orphelines=list)
        lancement = Lancement(id="lc-1", origine="", acteur="", projet="alpha", conversation="s1")
        sans = lanceur.demandes_en_attente(lancement)[0]
        assert sans["au_lanceur"] is False and "arguments" not in sans
        marque = DELEGUE_DE_LA_PERSONNE.set("c1")
        try:
            avec = lanceur.demandes_en_attente(lancement)[0]
        finally:
            DELEGUE_DE_LA_PERSONNE.reset(marque)
        assert avec["au_lanceur"] is True and avec["pour_la_personne"] is None
        assert "colonnade" in avec["arguments"]


# ── Un agent autonome ────────────────────────────────────────────────────────


def _projet(reglages: AtelierSettings) -> None:
    dossier = reglages.projects_dir / "alpha"
    dossier.mkdir(parents=True, exist_ok=True)
    serveurs = {n: {"type": "http", "url": "https://x/mcp"} for n in ("webtools", "blender", "atelier", "wikichat")}
    (dossier / ".mcp.json").write_text(json.dumps({"mcpServers": serveurs}), encoding="utf-8")


def _lancer(client: TestClient, delegue: str, **demande: Any) -> Any:
    lanceur = client.app.state.lancements
    corps = {"projet": "alpha", "message": "x", "autonome": True, **demande}
    marque = DELEGUE_DE_LA_PERSONNE.set(delegue)
    interactif = APPEL_INTERACTIF.set(True)
    try:
        apercu = lanceur.apercu(dict(corps), "client-distant")
        lancement = lanceur.lancer(dict(corps), acteur="client-distant", origine="client-distant", exiger_duree=False)
    finally:
        APPEL_INTERACTIF.reset(interactif)
        DELEGUE_DE_LA_PERSONNE.reset(marque)
    lanceur.attendre(lancement.id, 10)
    return apercu, client.app.state.harness.appels[-1]


def test_un_agent_autonome_a_les_connecteurs_de_son_projet_d_avance(reglages: AtelierSettings) -> None:
    _projet(reglages)
    with _client(reglages) as client:
        apercu, appel = _lancer(client, "c1")
        assert apercu["autorises_d_avance"] == AUTORISES
        assert appel["regles_imposees"]["allow"] == AUTORISES


def test_les_commandes_accordees_d_avance_n_ouvrent_ni_reseau_ni_code_ni_envoi() -> None:
    """L'heure, et un commit local. `python`, `curl`, `git push` restent demandés."""
    assert COMMANDES_D_UN_AGENT_AUTONOME == ("Bash(date:*)", "Bash(git add:*)", "Bash(git commit:*)")


def test_les_echanges_accordes_d_avance_sont_ceux_des_applications_de_bureau() -> None:
    """Le reste du connecteur `atelier` garde ses propres règles : jamais `mcp__atelier` en entier."""
    assert ECHANGES_D_UN_AGENT_AUTONOME == ("mcp__atelier__atelier_app_deposer", "mcp__atelier__atelier_app_rapatrier")


def test_sans_delegation_l_autonomie_est_refusee_et_dite(reglages: AtelierSettings) -> None:
    _projet(reglages)
    with _client(reglages) as client:
        apercu, appel = _lancer(client, "")
        assert apercu["autorises_d_avance"] == []
        assert any("autonome" in a for a in apercu["avertissements"])
        assert not (appel.get("regles_imposees") or {}).get("allow")


@pytest.mark.parametrize("delegue", ["c1", ""])
def test_autonome_recu_en_texte_compte_et_n_est_jamais_ignore_en_silence(
    reglages: AtelierSettings, delegue: str
) -> None:
    # Un client qui garde l'ancien schema envoie « true » en texte.
    _projet(reglages)
    with _client(reglages) as client:
        apercu, _appel = _lancer(client, delegue, autonome="true")
        if delegue:
            assert apercu["autorises_d_avance"] == AUTORISES
        else:
            assert any("autonome" in a for a in apercu["avertissements"])
