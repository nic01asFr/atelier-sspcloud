"""Le profil d'un agent : la liste des outils qui lui sont refusés au lancement.

Claude Code retire un outil nommé dans `permissions.deny`, et une liste `allow`
ne retire rien : un profil se traduit donc en refus.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from mcp_gateway.atelier import agents_lancement
from mcp_gateway.atelier.agents_lancement import lancer_l_agent
from mcp_gateway.atelier.agents_parametres import RegistreDesParametres
from mcp_gateway.atelier.commandes.catalogue import FAIT, REFUSE
from mcp_gateway.atelier.outils_d_agent import refus_du_profil
from mcp_gateway.catalog import load_catalog
from mcp_gateway.db import connect
from mcp_gateway.profiles import create_custom_profile
from test_commandes_agents import BUDGET, FauxPilote, _brancher, _executer

POOL = {
    "registry:qgis": [
        {"name": "qgis__lire", "short": "lire"},
        {"name": "qgis__supprimer", "short": "supprimer"},
    ],
    "registry:web": [{"name": "web__search", "short": "search"}],
}
CONNECTEURS = ["atelier", "qgis", "web", "inconnu"]


def _profil(serveurs: list[str], outils: list[str] | None = None, meta: list[str] | None = None) -> Any:
    return SimpleNamespace(registry_server_ids=serveurs, tool_allowlist=outils, meta_tools=meta or [])


def test_un_connecteur_hors_du_profil_est_refuse_entier() -> None:
    refus = refus_du_profil([_profil(["qgis"])], CONNECTEURS, POOL)
    assert "mcp__web" in refus and "mcp__inconnu" in refus
    assert not [r for r in refus if r.startswith("mcp__qgis")]
    assert "mcp__atelier" not in refus


def test_un_outil_hors_de_la_liste_est_refuse_seul() -> None:
    refus = refus_du_profil([_profil(["qgis"], ["qgis__lire"])], CONNECTEURS, POOL)
    assert "mcp__qgis__supprimer" in refus
    assert "mcp__qgis__lire" not in refus and "mcp__qgis" not in refus


def test_un_connecteur_limite_aux_outils_inconnus_est_refuse_entier() -> None:
    refus = refus_du_profil([_profil(["inconnu"], ["inconnu__x"])], CONNECTEURS, POOL)
    assert "mcp__inconnu" in refus


def test_deux_profils_s_additionnent() -> None:
    refus = refus_du_profil([_profil(["qgis"], ["qgis__lire"]), _profil(["web"])], CONNECTEURS, POOL)
    assert "mcp__qgis__supprimer" in refus
    assert not [r for r in refus if r.startswith("mcp__web")]


def test_la_porte_vers_tous_les_outils_est_fermee_sauf_si_le_profil_la_donne() -> None:
    ferme = refus_du_profil([_profil(["qgis"])], CONNECTEURS, POOL)
    assert "mcp__atelier__gateway_call_tool" in ferme
    assert "mcp__atelier__gateway_run_composition" in ferme
    ouvert = refus_du_profil([_profil(["qgis"], meta=["gateway_call_tool"])], CONNECTEURS, POOL)
    assert "mcp__atelier__gateway_call_tool" not in ouvert


def test_un_profil_disparu_ne_laisse_aucun_connecteur() -> None:
    refus = refus_du_profil([None], CONNECTEURS, POOL)
    assert {"mcp__qgis", "mcp__web", "mcp__inconnu"} <= set(refus)


def test_les_noms_sont_ceux_que_claude_code_donne() -> None:
    refus = refus_du_profil([_profil([])], ["mon serveur.v2"], {})
    assert "mcp__mon_serveur_v2" in refus


def test_le_registre_garde_les_profils_seuls(tmp_path: Any) -> None:
    registre = RegistreDesParametres(SimpleNamespace(work_dir=tmp_path))
    registre.ranger("agent-x", {"parametres": None, "duree_min": None, "profils": ["lecteur"]})
    assert registre.lire("agent-x")["profils"] == ["lecteur"]
    registre.ranger("agent-x", {"parametres": None, "duree_min": None, "profils": []})
    assert registre.lire("agent-x") == {}


# ── Branché sur les commandes et le lanceur ─────────────────────────────


@pytest.fixture()
def monde(atelier: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    faux = FauxPilote()
    _brancher(atelier, faux)
    monkeypatch.setattr(agents_lancement, "modele_servi", lambda settings, modele: (True, ""))
    conn = connect(atelier.app.state.settings.gateway_db_path)
    create_custom_profile(conn, load_catalog(), profile_id="lecteur", name="Lecteur de cartes")
    conn.close()
    (atelier.app.state.settings.projects_dir / "bati-3d").mkdir(parents=True)
    return {"pilote": faux}


def _creer(atelier: Any, **plus: Any) -> Any:
    arguments = {"nom": "Cartographe", "consigne": "Lire la carte.", "budget": BUDGET, "projet": "bati-3d", **plus}
    return _executer(atelier, "atelier_agent_creer", arguments)


def _registre(atelier: Any) -> RegistreDesParametres:
    return RegistreDesParametres(atelier.app.state.settings)


def test_un_agent_se_cree_avec_un_profil_nomme_ou_identifie(atelier: Any, monde: dict[str, Any]) -> None:
    reponse = _creer(atelier, profils=["Lecteur de cartes"])
    assert reponse.statut == FAIT, reponse.charge
    assert _registre(atelier).lire(reponse.charge["agent"])["profils"] == ["lecteur"]


def test_un_profil_inconnu_est_refuse_et_les_profils_sont_listes(atelier: Any, monde: dict[str, Any]) -> None:
    reponse = _creer(atelier, profils=["absent"])
    assert reponse.statut == REFUSE
    assert "absent" in reponse.charge["erreur"] and "lecteur" in reponse.charge["erreur"]
    assert not monde["pilote"].triggers


def test_un_profil_se_pose_et_se_retire_par_modification(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _creer(atelier).charge["agent"]
    reponse = _executer(atelier, "atelier_agent_modifier", {"agent": ident, "profils": ["lecteur"]})
    assert reponse.statut == FAIT, reponse.charge
    assert _registre(atelier).lire(ident)["profils"] == ["lecteur"]
    _executer(atelier, "atelier_agent_modifier", {"agent": ident, "profils": []})
    assert "profils" not in _registre(atelier).lire(ident)


def test_le_lancement_porte_le_profil_et_le_tour_recoit_les_refus(
    atelier: Any, monde: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    ident = _creer(atelier, profils=["lecteur"]).charge["agent"]
    lanceur = atelier.app.state.lancements
    recu: dict[str, Any] = {}

    def envoyer(*args: Any, **kwargs: Any) -> Any:
        recu.update(kwargs)
        raise RuntimeError("arrêt de l'essai")

    monkeypatch.setattr(lanceur.store, "send", envoyer)
    lancement = asyncio.run(lancer_l_agent(atelier.app, ident, {}, acteur="personne"))
    lanceur._fils[lancement.id].join(20)
    assert lancement.profils == ["lecteur"]
    assert "mcp__atelier__gateway_call_tool" in recu["regles"]["deny"]
