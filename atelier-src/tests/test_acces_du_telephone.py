"""Un numéro se falsifie : dans une conversation du téléphone, lire est libre, modifier attend la personne."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier import acces_du_telephone
from mcp_gateway.atelier.acces_du_telephone import reserves
from mcp_gateway.atelier.agents_parametres import RegistreDesParametres
from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, LECTURE, RESERVEE, REVERSIBLE
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.decisions import Demande
from mcp_gateway.atelier.gateway_runtime import gateway_shutdown, gateway_startup
from mcp_gateway.atelier.harness import FakeHarness
from mcp_gateway.atelier.ligne_sms import Boite
from mcp_gateway.atelier.sessions import SessionStore, dossier_transcripts_claude


def commande(classe: str, *, allegee: bool = False, exposee: bool = True) -> Any:
    return SimpleNamespace(classe=classe, allegement=(lambda _a: REVERSIBLE) if allegee else None, exposee_mcp=exposee)


COMMANDES = {
    "atelier_carte": commande(LECTURE),
    "atelier_envoyer": commande(REVERSIBLE),
    "atelier_lancer_agent": commande(ENGAGEANTE),
    "atelier_decider": commande(ENGAGEANTE, allegee=True),
    "atelier_a_valider_accepter": commande(RESERVEE),
    "atelier_signaler": commande(REVERSIBLE),
}


def regles(**options: Any) -> dict[str, list[str]]:
    return reserves(**{"commandes": COMMANDES, "compositions": [], "agents": [], "du_pool": [], "connecteurs": [], **options})


@pytest.fixture()
def harnais() -> FakeHarness:
    return FakeHarness()


@pytest.fixture()
def store(reglages: AtelierSettings, harnais: FakeHarness) -> SessionStore:
    reglages.ensure_dirs()
    return SessionStore(reglages, harnais)


def test_ce_qui_modifie_se_demande_et_ce_qui_lit_reste_libre() -> None:
    demandes = regles()["ask"]
    assert "mcp__atelier__atelier_envoyer" in demandes
    assert "mcp__atelier__atelier_carte" not in demandes


def test_une_autorisation_qui_peut_se_passer_du_oui_se_demande_aussi() -> None:
    """`atelier_decider` s'allège quand l'Assistant est le lanceur : au téléphone, non."""
    assert "mcp__atelier__atelier_decider" in regles()["ask"]


def test_une_commande_a_apercu_n_est_pas_demandee_deux_fois() -> None:
    assert "mcp__atelier__atelier_lancer_agent" not in regles()["ask"]


def test_les_connecteurs_passent_tous_par_la_personne() -> None:
    demandes = regles(connecteurs=["atelier", "wikichat", "Onyxia", "chrome-devtools-mcp"])["ask"]
    assert "mcp__atelier__gateway_call_tool" in demandes
    assert "mcp__Onyxia" in demandes and "mcp__chrome-devtools-mcp" in demandes
    assert "mcp__atelier" not in demandes and "mcp__wikichat" not in demandes


def test_les_meta_outils_qui_lisent_restent_libres() -> None:
    demandes = regles()["ask"]
    for libre in ("gateway_find_tools", "gateway_status", "gateway_list_compositions"):
        assert f"mcp__atelier__{libre}" not in demandes, libre
    for demande in ("gateway_run_composition", "gateway_save_composition", "gateway_use_bundle", "gateway_use_profile"):
        assert f"mcp__atelier__{demande}" in demandes, demande


def test_une_composition_et_un_outil_annonce_du_pool_se_demandent() -> None:
    demandes = regles(compositions=["composition_veille"], du_pool=["qgis__export"])["ask"]
    assert "mcp__atelier__composition_veille" in demandes and "mcp__atelier__qgis__export" in demandes


def test_un_agent_pret_a_lancer_se_demande() -> None:
    assert "mcp__atelier__agent_bati_3d" in regles(agents=["agent_bati_3d"])["ask"]


def test_ouvrir_une_adresse_se_demande_dans_tous_les_modes() -> None:
    """Une adresse peut emporter ce qui a été lu : la réponse, elle, ne part qu'au vrai numéro."""
    assert "WebFetch" in regles()["ask"]


def test_ce_que_l_assistant_ecrit_de_lui_meme_est_refuse_et_non_demande() -> None:
    """Une note ou un signalement endormirait le SMS sur un accord que personne n'attend."""
    refus = regles()["deny"]
    assert {"Edit", "Write", "mcp__atelier__atelier_signaler", "mcp__wikichat__send_message", "mcp__wikichat__remember"} <= set(refus)
    assert "mcp__wikichat__search_knowledge" not in refus and "mcp__wikichat__list_projects" not in refus
    assert "mcp__atelier__atelier_signaler" not in regles()["ask"]


def test_les_regles_ne_changent_pas_d_un_tour_a_l_autre() -> None:
    """Des règles dans un autre ordre feraient repartir le processus de l'agent à froid."""
    a = regles(compositions=["composition_a", "composition_b"], connecteurs=["x", "y"])
    b = regles(compositions=["composition_b", "composition_a"], connecteurs=["y", "x"])
    assert a == b


# ── la conversation, pas seulement le SMS ───────────────────────────────


def test_tout_tour_de_la_conversation_porte_les_reserves(store: SessionStore, harnais: FakeHarness) -> None:
    """La suite d'un « Oui », un rappel ou un message à l'écran : le texte du SMS est toujours dans le fil."""
    store.reserves_du_telephone = lambda _rec: {"ask": ["mcp__atelier__atelier_envoyer"], "deny": ["Write"]}
    rec = store.create(kind="assistant", title="Messages du téléphone")
    store.marquer_du_telephone(rec.session_id)
    store.send(rec.session_id, "un")
    store.send(rec.session_id, "deux", mode="bypassPermissions", regles={"ask": ["Bash"], "allow": ["Read"]})
    un, deux = [a["regles_imposees"] for a in harnais.appels]
    assert un == {"ask": ["mcp__atelier__atelier_envoyer"], "deny": ["Write"]}
    assert deux == {"ask": ["Bash", "mcp__atelier__atelier_envoyer"], "allow": ["Read"], "deny": ["Write"]}


def test_la_marque_reste_apres_un_redemarrage(store: SessionStore, reglages: AtelierSettings) -> None:
    rec = store.create(kind="assistant", title="Messages du téléphone")
    store.marquer_du_telephone(rec.session_id)
    assert SessionStore(reglages, FakeHarness()).est_du_telephone(rec.session_id)


def test_une_fiche_plus_ancienne_reecrite_n_efface_pas_la_marque(store: SessionStore) -> None:
    """Pendant une relève, l'ancien serveur finit son tour et réécrit la fiche qu'il a lue."""
    ancienne = store.create(kind="assistant")
    store.marquer_du_telephone(ancienne.session_id)
    store.save(ancienne)
    assert store.est_du_telephone(ancienne.session_id)


def test_une_conversation_reprise_garde_la_marque(store: SessionStore, harnais: FakeHarness) -> None:
    """La copie contient les messages de l'inconnu : elle n'a pas plus de droits que l'originale."""
    store.reserves_du_telephone = lambda _rec: {"ask": ["mcp__atelier__atelier_envoyer"]}
    rec = store.create(kind="assistant")
    store.marquer_du_telephone(rec.session_id)
    lignes = [
        {"type": "user", "uuid": "a", "parentUuid": None, "message": {"role": "user", "content": "un"}},
        {"type": "assistant", "uuid": "b", "parentUuid": "a", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}},
        {"type": "user", "uuid": "c", "parentUuid": "b", "message": {"role": "user", "content": "deux"}},
    ]
    fil = dossier_transcripts_claude(Path(rec.cwd)) / f"{rec.session_id}.jsonl"
    fil.parent.mkdir(parents=True, exist_ok=True)
    fil.write_text("\n".join(json.dumps(ligne) for ligne in lignes), encoding="utf-8")
    copie = store.forker(rec.session_id, 1)
    store.send(copie.session_id, "suite")
    assert harnais.appels[-1]["regles_imposees"] == {"ask": ["mcp__atelier__atelier_envoyer"]}


def test_une_autre_conversation_n_est_pas_touchee(store: SessionStore, harnais: FakeHarness) -> None:
    store.reserves_du_telephone = lambda _rec: {"ask": ["mcp__atelier__atelier_envoyer"]}
    store.send(store.create(kind="assistant").session_id, "bonjour")
    assert not harnais.appels[-1]["regles_imposees"]


def test_sans_ses_reserves_le_tour_ne_part_pas(store: SessionStore, harnais: FakeHarness) -> None:
    rec = store.create(kind="assistant")
    store.marquer_du_telephone(rec.session_id)
    with pytest.raises(RuntimeError, match="téléphone"):
        store.send(rec.session_id, "un")
    assert not harnais.appels


def test_le_vrai_catalogue_ne_laisse_rien_passer(atelier: TestClient) -> None:
    """Toute commande déclarée qui n'est ni une lecture, ni un aperçu, ni réservée est demandée ou refusée."""
    app = atelier.app
    rec = app.state.store.create(kind="assistant")
    posees = app.state.store.reserves_du_telephone(rec)
    tenues = set(posees["ask"]) | set(posees["deny"])
    libres = {
        nom for nom, c in app.state.commandes.commandes().items()
        if c.exposee_mcp and f"mcp__atelier__{nom}" not in tenues
    }
    assert {"atelier_carte", "atelier_a_valider"} <= libres
    for nom in libres:
        c = app.state.commandes.commandes()[nom]
        assert c.classe in (LECTURE, RESERVEE) or (c.classe == ENGAGEANTE and c.allegement is None), nom


def test_les_connecteurs_et_les_compositions_du_jour_sont_relus(atelier: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    app = atelier.app
    rec = app.state.store.create(kind="assistant")
    monkeypatch.setattr(acces_du_telephone, "_connecteurs_du_dossier", lambda *_a: ["atelier", "Onyxia"])
    app.state.compositions = SimpleNamespace(promoted_tools=lambda: [{"name": "composition_veille"}])
    assert {"mcp__Onyxia", "mcp__atelier__composition_veille"} <= set(app.state.store.reserves_du_telephone(rec)["ask"])


def test_tout_ce_que_la_passerelle_annonce_est_tenu_ou_lit(atelier: TestClient, reglages: AtelierSettings) -> None:
    """La vraie liste des outils : une famille ajoutée plus tard doit être rangée ici avant d'être libre."""
    app = atelier.app
    RegistreDesParametres(reglages).ecrire("agent-bati-3d", {"expose": True, "description": "essai"})

    async def annonces() -> tuple[list[str], dict[str, list[str]]]:
        await gateway_startup(app, reglages)
        try:
            outils = [str(o["name"]) for o in await app.state.mcp.tools_list(None)]
            return outils, app.state.store.reserves_du_telephone(app.state.store.create(kind="assistant"))
        finally:
            await gateway_shutdown(app)

    outils, posees = asyncio.run(annonces())
    assert "agent_bati_3d" in outils
    commandes = app.state.commandes.commandes()
    libres = {o for o in outils if f"mcp__atelier__{o}" not in {*posees["ask"], *posees["deny"]}} - set(commandes)
    assert libres == {
        "gateway_find_tools", "gateway_list_compositions",
        "gateway_composition_run_status", "gateway_composition_runs", "gateway_validate_composition",
    }


@pytest.mark.parametrize("au_telephone", [True, False])
def test_toujours_ne_rouvre_pas_la_porte_des_connecteurs(atelier: TestClient, cle_du_proprietaire: str, au_telephone: bool) -> None:
    """`gateway_call_tool` mène à tout : l'accorder pour une lecture l'accorderait pour écrire à un agent."""
    app = atelier.app
    rec = app.state.store.create(kind="assistant")
    if au_telephone:
        app.state.store.marquer_du_telephone(rec.session_id)
    decisions = app.state.harness.decisions
    demande = Demande(request_id="d1", session_id=rec.session_id, outil="mcp__atelier__gateway_call_tool", arguments={"name": "gouv__lire"})
    decisions.poser(demande)
    reponse = atelier.post("/v1/decisions/d1", headers={"Authorization": f"Bearer {cle_du_proprietaire}"}, json={"decision": "allow", "portee": "toujours"})
    assert reponse.status_code == 200, reponse.text
    assert bool(decisions.regles(rec.session_id)) is not au_telephone


@pytest.mark.parametrize("au_telephone", [True, False])
def test_l_accord_donne_depuis_une_autre_conversation_ne_la_rouvre_pas_non_plus(atelier: TestClient, au_telephone: bool) -> None:
    app = atelier.app
    rec = app.state.store.create(kind="assistant")
    if au_telephone:
        app.state.store.marquer_du_telephone(rec.session_id)
    decisions = app.state.harness.decisions
    decisions.poser(Demande(request_id="d1", session_id=rec.session_id, outil="mcp__atelier__gateway_call_tool", arguments={"name": "gouv__lire"}))
    outils, accord = app.state.commandes.outils, {"demande": "d1", "decision": "allow", "portee": "toujours"}
    assert outils.apercu_de_la_decision(accord)["portee"] == ("cette fois seulement" if au_telephone else "toujours")
    outils._outil_decider(accord)
    assert bool(decisions.regles(rec.session_id)) is not au_telephone


def test_un_disque_qui_refuse_n_empeche_ni_le_demarrage_ni_les_reserves(reglages: AtelierSettings) -> None:
    reglages.ensure_dirs()
    connue = SessionStore(reglages, FakeHarness()).create(kind="assistant")
    Boite.de(reglages).retenir_la_conversation(connue.session_id)
    (Path(reglages.work_dir) / ".atelier-etat" / "conversations-du-telephone").write_text("un fichier à la place du dossier", encoding="utf-8")
    app = build_app(settings=reglages, use_fake=True)
    assert app.state.store.est_du_telephone(connue.session_id)
