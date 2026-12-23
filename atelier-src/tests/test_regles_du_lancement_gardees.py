"""Un agent lancé garde ses règles quand un message arrive après son lancement.

Mesuré sur le pod le 23/12 : un message envoyé à un agent lancé `autonome`
repartait sans ses connecteurs accordés d'avance, et l'agent demandait à chaque
outil. Du même coup il perdait ses interdits : ceux de ses profils, et les
gardes de sa branche.
"""

from __future__ import annotations

import json
import time
from types import SimpleNamespace
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier import lancements as module
from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.lancements import COMMANDES_D_UN_AGENT_AUTONOME, ECHANGES_D_UN_AGENT_AUTONOME, REGLES_REFUSEES_SUR_BRANCHE
from mcp_gateway.atelier.outils_conversation import DELEGUE_DE_LA_PERSONNE, OutilsAtelier
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME

ORIGINE = "https://testserver"
AUTONOMIE = sorted(["mcp__blender", "mcp__webtools", *ECHANGES_D_UN_AGENT_AUTONOME, *COMMANDES_D_UN_AGENT_AUTONOME])


def _client(reglages: AtelierSettings) -> TestClient:
    dossier = reglages.projects_dir / "alpha"
    dossier.mkdir(parents=True, exist_ok=True)
    serveurs = {n: {"type": "http", "url": "https://x/mcp"} for n in ("webtools", "blender", "atelier")}
    (dossier / ".mcp.json").write_text(json.dumps({"mcpServers": serveurs}), encoding="utf-8")
    return TestClient(build_app(settings=reglages, use_fake=True), base_url=ORIGINE)


def _lancer(client: TestClient, delegue: str = "c1", **demande: Any) -> str:
    """Lance un agent autonome, attend sa fin, rend sa conversation."""
    lanceur = client.app.state.lancements  # type: ignore[attr-defined]
    corps = {"projet": "alpha", "message": "x", "autonome": True, **demande}
    marque = DELEGUE_DE_LA_PERSONNE.set(delegue)
    try:
        lancement = lanceur.lancer(corps, acteur="client-distant", origine="client-distant", exiger_duree=False)
    finally:
        DELEGUE_DE_LA_PERSONNE.reset(marque)
    lanceur.attendre(lancement.id, 10)
    return lanceur.lire(lancement.id).conversation


def _apres(client: TestClient, envoyer: Callable[[], Any]) -> dict[str, Any]:
    """Ce que le harnais a reçu pour le tour que `envoyer` déclenche."""
    appels = client.app.state.harness.appels  # type: ignore[attr-defined]
    avant = len(appels)
    envoyer()
    fin = time.monotonic() + 10
    while len(appels) == avant and time.monotonic() < fin:
        time.sleep(0.02)
    assert len(appels) == avant + 1
    return appels[-1]


def _par_mcp(client: TestClient, conversation: str, delegue: str) -> dict[str, Any]:
    etat = client.app.state  # type: ignore[attr-defined]
    outils = OutilsAtelier(store=etat.store, projects=None, harness=etat.harness)

    def envoyer() -> None:
        marque = DELEGUE_DE_LA_PERSONNE.set(delegue)
        try:
            outils._outil_envoyer({"conversation": conversation, "message": "continue"})
        finally:
            DELEGUE_DE_LA_PERSONNE.reset(marque)

    return _apres(client, envoyer)


def _accords(appel: dict[str, Any]) -> list[str]:
    return sorted((appel.get("regles_imposees") or {}).get("allow") or [])


def _refus(appel: dict[str, Any]) -> list[str]:
    return list((appel.get("regles_imposees") or {}).get("deny") or [])


def test_un_message_du_delegue_garde_l_autonomie(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        conversation = _lancer(client)
        assert _accords(_par_mcp(client, conversation, "c1")) == AUTONOMIE


def test_un_message_d_un_autre_agent_ne_se_sert_pas_de_l_autonomie(reglages: AtelierSettings) -> None:
    """L'autonomie est accordée par le délégué : un autre agent ne s'en sert pas en écrivant ici."""
    with _client(reglages) as client:
        conversation = _lancer(client, outils=["mcp__webtools"])
        # Les outils donnés au lancement, eux, sont ceux de l'agent.
        assert _accords(_par_mcp(client, conversation, "")) == ["mcp__webtools"]


def test_un_message_de_la_personne_garde_l_autonomie(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        conversation = _lancer(client)
        sid = client.app.state.auth.ouvrir_session()  # type: ignore[attr-defined]
        personne = {"Cookie": f"{COOKIE_NAME}={sid}", "X-Atelier-Interface": "1", "Origin": ORIGINE}
        cle = {"Authorization": f"Bearer {reglages.owner_key_path.read_text(encoding='utf-8').strip()}"}
        adresse = f"/v1/sessions/{conversation}/messages"

        def poster(entetes: dict[str, str]) -> Callable[[], None]:
            def envoyer() -> None:
                r = client.post(adresse, headers=entetes, json={"message": "continue"})
                assert r.status_code == 200, r.text

            return envoyer

        assert _accords(_apres(client, poster(personne))) == AUTONOMIE
        assert _accords(_apres(client, poster(cle))) == [], "la clé, un agent la lit"


@pytest.mark.parametrize("delegue", ["c1", ""])
def test_les_interdits_des_profils_de_l_agent_restent(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch, delegue: str
) -> None:
    def regles(_settings: Any, _slug: str, propres: list[str], _dossier: Any, _kind: str, regles: Any = None) -> Any:
        return {**(regles or {}), "deny": [*(regles or {}).get("deny", []), *(f"interdit-{p}" for p in propres)]}

    monkeypatch.setattr(module, "regles_du_tour", regles)
    with _client(reglages) as client:
        conversation = _lancer(client)
        lanceur = client.app.state.lancements  # type: ignore[attr-defined]
        lancement = next(l for l in lanceur.tous() if l.conversation == conversation)
        lancement.profils = ["lecteur"]
        lanceur._ecrire(lancement)
        assert _refus(_par_mcp(client, conversation, delegue)) == ["interdit-lecteur"]


def test_les_gardes_de_la_branche_restent(reglages: AtelierSettings, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "environnement_de_la_copie", lambda *_a: {"GARDE": "oui"})
    with _client(reglages) as client:
        conversation = _lancer(client)
        lanceur = client.app.state.lancements  # type: ignore[attr-defined]
        lancement = next(l for l in lanceur.tous() if l.conversation == conversation)
        lancement.branche, lancement.copie = "agent/essai", str(tmp_path)
        lanceur._ecrire(lancement)
        appel = _par_mcp(client, conversation, "")
        assert set(REGLES_REFUSEES_SUR_BRANCHE) <= set(_refus(appel))
        assert appel["env_en_plus"] == {"GARDE": "oui"}


def test_c_est_le_dernier_lancement_qui_compte(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        conversation = _lancer(client)
        time.sleep(1.1)  # `cree_le` est à la seconde
        assert _lancer(client, delegue="", conversation=conversation, autonome=False) == conversation
        assert _accords(_par_mcp(client, conversation, "c1")) == []


def test_une_conversation_jamais_lancee_ne_change_pas(reglages: AtelierSettings) -> None:
    with _client(reglages) as client:
        fiche = client.app.state.store.create(slug="alpha", title="à la main")  # type: ignore[attr-defined]
        assert not _par_mcp(client, fiche.session_id, "c1").get("regles_imposees")


def test_un_registre_illisible_arrete_le_tour(reglages: AtelierSettings) -> None:
    """Sans les règles de l'agent, le tour partirait sans ses interdits : mieux vaut le dire."""
    with _client(reglages) as client:
        conversation = _lancer(client)
        store = client.app.state.store  # type: ignore[attr-defined]

        def casse(_conversation: str, _autonome: bool) -> Any:
            raise OSError("registre illisible")

        store.regles_du_lancement = casse
        with pytest.raises(OSError):
            store.send(conversation, "continue")
        assert store.get(conversation).state != "running"
        assert SimpleNamespace(**vars(store.get(conversation))).cause
