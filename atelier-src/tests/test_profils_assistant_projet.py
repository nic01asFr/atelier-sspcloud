"""Le profil `assistant_projet` : une liste fermée, et chaque argument du projet.

Contrat : `docs/vision/profils-acces.md`. Les appels passent par la vraie porte
`/mcp`, la vraie passerelle et le vrai catalogue, comme `test_profils_acces.py`.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier import assistant_projet as AP
from mcp_gateway.atelier.commandes import profils
from test_profils_acces import OUTILS_CODE, Porte, atelier, conversation, porte  # noqa: F401 — fixtures

# La liste entière, écrite à la main : en ajouter un est une décision, pas un effet de bord.
OUTILS = {
    "atelier_artefacts",
    "atelier_artefact_verifier",
    "atelier_artefact_demarrer",
    "atelier_artefact_arreter",
    "atelier_artefact_journal",
    "atelier_montrer",
    "atelier_navigateur_ouvrir",
    "atelier_rappel",
    "atelier_fiche",
    "atelier_app_rapatrier",
    "atelier_app_deposer",
    # Les versions de ses applications (leur partage n'est annoncé que là où il est installé).
    "atelier_version_figer",
    "atelier_versions",
    "atelier_version_servir",
    "atelier_signaler",
    "atelier_carte",
    "atelier_assistants",
    "atelier_lancer_agent",
    "atelier_lancements",
    "atelier_conversations",
    "atelier_transcript",
    "atelier_suivre",
    "atelier_envoyer",
    "atelier_interrompre",
    "atelier_decider",
}


@pytest.fixture(autouse=True)
def maison(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Ouvrir un Assistant approuve son dossier dans `~/.claude.json` : jamais celui de la machine."""
    m = tmp_path / "maison"
    m.mkdir(exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: m)
    return m


def _store(porte: Porte) -> Any:
    return porte.atelier.app.state.store


@pytest.fixture()
def lui(porte: Porte) -> str:  # noqa: F811
    return AP.ouvrir(_store(porte), "demo").session_id


# ── La liste ───────────────────────────────────────────────────────────


def test_la_liste_est_exactement_celle_ci(porte: Porte, lui: str) -> None:  # noqa: F811
    assert porte.noms(conv=lui, profil="assistant_projet") == OUTILS
    assert porte.noms(conv=lui) == OUTILS


def test_un_outil_hors_de_la_liste_est_refuse_a_l_appel(porte: Porte, lui: str) -> None:  # noqa: F811
    for nom in ("gateway_call_tool", "gateway_find_tools", "composition_resume", "wikichat__recall",
                "atelier_connecteur_ajouter", "atelier_projet_creer", "atelier_artefact_creer", "atelier_a_valider"):
        charge, erreur = porte.appeler(nom, {"name": "x", "arguments": {}}, conv=lui)
        assert erreur, nom
        assert "Assistant de projet" in str(charge), nom
    assert porte.pool.appels == []


def test_ses_consignes_ne_sont_pas_celles_d_un_agent_code(porte: Porte, lui: str) -> None:  # noqa: F811
    texte = porte.rpc("initialize", conv=lui)["result"]["instructions"]
    assert texte == profils.INSTRUCTIONS_ASSISTANT_PROJET
    assert "gateway_" not in texte


# ── Qui le reçoit ──────────────────────────────────────────────────────


def test_l_annoncer_ne_le_donne_pas(porte: Porte) -> None:  # noqa: F811
    code = conversation(porte.atelier)
    assert porte.noms(conv=code, profil="assistant_projet") == OUTILS_CODE
    assert porte.noms(conv="inconnue-1234", profil="assistant_projet", projet="demo") == OUTILS_CODE


def test_l_annoncer_sans_conversation_n_ouvre_pas_tout(porte: Porte) -> None:  # noqa: F811
    assert "gateway_call_tool" not in porte.noms(profil="assistant_projet")


def test_annoncer_assistant_ne_l_elargit_pas(porte: Porte, lui: str) -> None:  # noqa: F811
    assert porte.noms(conv=lui, profil="assistant") == OUTILS


def test_annoncer_code_le_restreint_encore(porte: Porte, lui: str) -> None:  # noqa: F811
    assert porte.noms(conv=lui, profil="code") == OUTILS_CODE


def test_l_assistant_general_qui_l_annonce_est_restreint(porte: Porte) -> None:  # noqa: F811
    general = _store(porte).create(kind="assistant").session_id
    assert porte.noms(conv=general, profil="assistant_projet") == OUTILS_CODE
    assert "gateway_call_tool" in porte.noms(conv=general, profil="assistant")


@pytest.mark.parametrize("champs", [{"lance_par": "wikichat:trigger:x"}, {"cwd": "projects/demo"}, {"slug": "autre"}])
def test_une_fiche_qui_ne_colle_pas_est_en_code(porte: Porte, lui: str, champs: dict[str, str]) -> None:  # noqa: F811
    store = _store(porte)
    rec = store.get(lui)
    for cle, valeur in champs.items():
        setattr(rec, cle, str(store.settings.work_dir / valeur) if cle == "cwd" else valeur)
    store.save(rec)
    assert porte.noms(conv=lui) == OUTILS_CODE


def test_sa_conversation_reprise_dans_vs_code_garde_son_profil(porte: Porte, lui: str) -> None:  # noqa: F811
    store = _store(porte)
    rec = store.get(lui)
    rec.claude_session_id = "0f0f0f0f-1111-2222-3333-444444444444"
    store.save(rec)
    assert porte.noms(conv=rec.claude_session_id, profil="assistant_projet") == OUTILS


# ── Chaque argument est de son projet ──────────────────────────────────

PAR_PROJET = ("atelier_artefacts", "atelier_lancements", "atelier_conversations", "atelier_lancer_agent")
PAR_CONVERSATION = ("atelier_transcript", "atelier_suivre", "atelier_interrompre", "atelier_envoyer")


def _cadrer(porte: Porte, lui: str, nom: str, args: dict[str, Any]) -> dict[str, Any]:  # noqa: F811
    return profils.cadrer_les_arguments(
        nom, args, store=_store(porte), conversation=lui, profil=profils.PROFIL_ASSISTANT_PROJET
    )


def test_chaque_outil_de_plus_a_son_cadre() -> None:
    assert set(profils.CADRES) == set(profils.OUTILS_DE_L_ASSISTANT_DE_PROJET) - set(profils.OUTILS_DU_PROFIL_CODE)


@pytest.mark.parametrize("nom", PAR_PROJET)
def test_un_autre_projet_est_refuse(porte: Porte, lui: str, nom: str) -> None:  # noqa: F811
    charge, erreur = porte.appeler(nom, {"projet": "autre", "message": "va"}, conv=lui)
    assert erreur and "projet refusé : autre" in str(charge)


@pytest.mark.parametrize("nom", PAR_PROJET)
def test_son_projet_est_pris_par_defaut(porte: Porte, lui: str, nom: str) -> None:  # noqa: F811
    assert _cadrer(porte, lui, nom, {"message": "va"})["projet"] == "demo"


@pytest.mark.parametrize("nom", PAR_CONVERSATION)
def test_la_conversation_d_un_autre_projet_ne_se_distingue_pas_d_une_absente(porte: Porte, lui: str, nom: str) -> None:  # noqa: F811
    ailleurs = conversation(porte.atelier, "autre")
    general = _store(porte).create(kind="assistant").session_id
    for cible in (ailleurs, ailleurs[:8], general, "00000000-absente", "../demo", ""):
        charge, erreur = porte.appeler(nom, {"conversation": cible, "message": "bonjour"}, conv=lui)
        assert erreur, cible
        assert "introuvable dans ton projet" in str(charge)
        assert "autre" not in str(charge).replace("un autre projet", "")


@pytest.mark.parametrize("nom", PAR_CONVERSATION)
def test_une_conversation_de_son_projet_passe_meme_en_abrege(porte: Porte, lui: str, nom: str) -> None:  # noqa: F811
    ici = conversation(porte.atelier)
    for cible in (ici, ici[:8]):
        assert _cadrer(porte, lui, nom, {"conversation": cible, "message": "x"})["conversation"] == ici


def test_il_ne_s_ecrit_pas_a_lui_meme(porte: Porte, lui: str) -> None:  # noqa: F811
    charge, erreur = porte.appeler("atelier_envoyer", {"conversation": lui[:8], "message": "encore"}, conv=lui)
    assert erreur and "ta propre conversation" in str(charge)


def test_ecrire_ne_choisit_ni_le_mode_ni_l_attente(porte: Porte, lui: str) -> None:  # noqa: F811
    ici = conversation(porte.atelier)
    cadres = _cadrer(porte, lui, "atelier_envoyer",
                     {"conversation": ici, "message": "x", "mode": "bypassPermissions", "peut_attendre": True})
    assert set(cadres) == {"conversation", "message"}


def _demande(porte: Porte, monkeypatch: pytest.MonkeyPatch, session: str) -> None:  # noqa: F811
    registre = _store(porte).harness.decisions
    monkeypatch.setattr(registre, "demande", lambda i: SimpleNamespace(session_id=session) if i == "d1" else None)
    monkeypatch.setattr(registre, "demande_tracee", lambda _i: None)


def test_il_ne_tranche_que_les_demandes_de_son_projet(porte: Porte, lui: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    for session, identifiant in ((conversation(porte.atelier, "autre"), "d1"), (lui, "d1"), (lui, "absente"), (lui, "../x")):
        _demande(porte, monkeypatch, session)
        charge, erreur = porte.appeler("atelier_decider", {"demande": identifiant, "decision": "deny"}, conv=lui)
        assert erreur and "introuvable dans ton projet" in str(charge), (session, identifiant)
    _demande(porte, monkeypatch, conversation(porte.atelier))
    cadres = _cadrer(porte, lui, "atelier_decider", {"demande": "d1", "decision": "allow", "portee": "toujours"})
    assert cadres == {"demande": "d1", "decision": "allow"}


def test_lancer_montre_un_apercu_supervise_et_ne_lance_rien(porte: Porte, lui: str) -> None:  # noqa: F811
    avant = len(_store(porte).list_sessions(include_archived=True))
    charge, erreur = porte.appeler(
        "atelier_lancer_agent",
        {"message": "Refais le toit.", "supervise": False, "mode": "acceptEdits", "autonome": True}, conv=lui)
    assert not erreur and charge["confirmation_requise"] is True
    assert len(_store(porte).list_sessions(include_archived=True)) == avant
    cadres = _cadrer(porte, lui, "atelier_lancer_agent", {"message": "x", "supervise": False, "mode": "plan", "autonome": True, "profils": ["large"]})
    assert cadres == {"message": "x", "projet": "demo", "supervise": True}


def test_la_carte_d_ensemble_et_son_detail_mais_pas_celui_des_autres(porte: Porte, lui: str) -> None:  # noqa: F811
    assert _cadrer(porte, lui, "atelier_carte", {}) == {}
    assert _cadrer(porte, lui, "atelier_carte", {"forme": "synthetique"}) == {"forme": "synthetique"}
    assert _cadrer(porte, lui, "atelier_carte", {"forme": "projet"}) == {"forme": "projet", "projet": "demo"}
    for args in ({"forme": "complete"}, {"projet": "autre"}, {"forme": "projet", "projet": "autre"}, {"forme": ["complete"]}):
        assert porte.appeler("atelier_carte", args, conv=lui)[1], args


def test_la_carte_qu_il_demande_est_la_meme_pour_tous(porte: Porte, lui: str) -> None:  # noqa: F811
    """Calculée sous ses droits, elle perdait « À valider », et l'écran la relisait telle quelle vingt secondes."""
    app = porte.atelier.app
    app.state.a_valider.deposer("gardien", "Couper le trigger t1", "sans budget", acteur="gardien:entretien", projet="demo")
    app.state.carte.invalider("essai")
    charge, erreur = porte.appeler("atelier_carte", {"forme": "projet"}, conv=lui)
    assert not erreur
    assert charge["sources"]["a_valider"]["etat"] == "ok"
    assert [p["titre"] for p in charge["a_valider"]] == ["Couper le trigger t1"]
    # Lire la file lui reste refusé : seule la carte la lit, pour elle-même.
    assert porte.appeler("atelier_a_valider", {}, conv=lui)[1]


def test_ce_qui_est_retire_n_est_pas_annonce(porte: Porte, lui: str) -> None:  # noqa: F811
    outils = {t["name"]: t["inputSchema"] for t in porte.rpc("tools/list", conv=lui)["result"]["tools"]}
    assert not {"mode", "autonome", "supervise"} & set(outils["atelier_lancer_agent"]["properties"])
    assert outils["atelier_lancer_agent"]["required"] == ["message"]
    assert not {"mode", "peut_attendre"} & set(outils["atelier_envoyer"]["properties"])
    assert "portee" not in outils["atelier_decider"]["properties"]


def test_la_porte_http_tient_le_meme_profil(atelier: TestClient) -> None:  # noqa: F811
    from test_profils_acces import porteur

    rec = AP.ouvrir(atelier.app.state.store, "demo")
    entetes = {**porteur(atelier), "X-Atelier-Conversation": rec.session_id}
    noms = {c["nom"] for c in atelier.get("/v1/commandes", headers=entetes).json()["commandes"]}
    assert noms == OUTILS
    r = atelier.post("/v1/commandes/atelier_lancements", json={"arguments": {"projet": "autre"}}, headers=entetes)
    assert r.json()["statut"] == "refus"
