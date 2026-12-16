"""Exposer un agent comme outil `agent_<id>` (docs/vision/agents-parametres.md, §4.4 et §4.6).

Exposer est réservé à la personne ; masquer est permis à tous ; toute
modification par un modèle retire l'exposition, comme elle désactive l'agent.
"""

from __future__ import annotations

from typing import Any

import pytest
from test_commandes_agents import BUDGET, PARAMETRES, FauxPilote, _brancher, _executer, _journal, _registre

from mcp_gateway.atelier.agents_parametres import agents_exposes, nom_d_outil
from mcp_gateway.atelier.commandes.catalogue import FAIT, REFUSE, contexte_interface


@pytest.fixture()
def pilote(atelier: Any) -> FauxPilote:
    faux = FauxPilote()
    _brancher(atelier, faux)
    return faux


def _creer(atelier: Any, nom: str = "Bâti 3D", **plus: Any) -> str:
    arguments = {
        "nom": nom,
        "consigne": "Construire ${input.rnb}.",
        "description": "Modélise un bâtiment en 3D",
        "parametres": PARAMETRES,
        "budget": BUDGET,
        **plus,
    }
    reponse = _executer(atelier, "atelier_agent_creer", arguments)
    assert reponse.statut == FAIT, reponse.charge
    return reponse.charge["agent"]


def _exposer(atelier: Any, ident: str) -> Any:
    return _executer(atelier, "atelier_agent_exposer", {"agent": ident}, contexte_interface())


def _expose(atelier: Any, ident: str) -> bool:
    return bool(_registre(atelier).lire(ident).get("expose"))


def test_nom_d_outil() -> None:
    assert nom_d_outil("agent-bati-3d") == "agent_bati_3d"
    assert nom_d_outil("agent-agent-bati-3d") == "agent_agent_bati_3d"
    assert nom_d_outil("veille") == "agent_veille"


def test_les_deux_commandes_et_leurs_droits(atelier: Any) -> None:
    exposer = atelier.app.state.commandes.commande("atelier_agent_exposer")
    masquer = atelier.app.state.commandes.commande("atelier_agent_masquer")
    assert (exposer.classe, exposer.inverse, exposer.exposee_mcp) == ("reservee", "atelier_agent_masquer", False)
    assert (masquer.classe, masquer.inverse, masquer.exposee_mcp) == ("reversible", "atelier_agent_exposer", True)


def test_exposer_est_reserve_a_la_personne(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    refus = _executer(atelier, "atelier_agent_exposer", {"agent": ident})
    assert refus.statut == REFUSE and "réservée" in refus.charge["erreur"]
    assert not _expose(atelier, ident)

    fait = _exposer(atelier, ident)
    assert fait.statut == FAIT, fait.charge
    lu = _registre(atelier).lire(ident)
    assert lu["expose"] is True and lu["description"] == "Modélise un bâtiment en 3D"
    assert lu["parametres"]["required"] == ["rnb"]  # le reste est gardé
    assert fait.charge["outil"] == nom_d_outil(ident)
    assert _journal(atelier, "atelier_agent_exposer")[0]["acteur"] == "personne"


def test_agents_exposes_ne_liste_que_les_exposes(atelier: Any, pilote: FauxPilote) -> None:
    a = _creer(atelier)
    _creer(atelier, nom="Autre")
    _exposer(atelier, a)
    liste = agents_exposes(atelier.app.state.settings)
    assert [e["agent"] for e in liste] == [a]
    assert liste[0]["outil"] == nom_d_outil(a)
    assert liste[0]["description"] == "Modélise un bâtiment en 3D"
    assert liste[0]["schema"]["required"] == ["rnb"]


def test_masquer_est_permis_a_un_modele_et_s_annule_par_la_personne(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    _exposer(atelier, ident)
    masque = _executer(atelier, "atelier_agent_masquer", {"agent": ident})
    assert masque.statut == FAIT, masque.charge
    assert not _expose(atelier, ident)
    # Annuler le masquage, c'est exposer : réservé à la personne.
    refus = _executer(atelier, "atelier_annuler", {"action": masque.action})
    assert refus.statut == REFUSE and not _expose(atelier, ident)
    remis = _executer(atelier, "atelier_annuler", {"action": masque.action}, contexte_interface())
    assert remis.statut == FAIT, remis.charge
    assert _expose(atelier, ident)


@pytest.mark.parametrize(
    "changement",
    [{"consigne": "Construire vite ${input.rnb}."}, {"duree_min": 12}, {"description": "Autre chose"}],
)
def test_une_modification_par_un_modele_retire_l_exposition(
    atelier: Any, pilote: FauxPilote, changement: dict[str, Any]
) -> None:
    ident = _creer(atelier)
    _exposer(atelier, ident)
    reponse = _executer(atelier, "atelier_agent_modifier", {"agent": ident, **changement})
    assert reponse.statut == FAIT, reponse.charge
    assert not _expose(atelier, ident)
    assert reponse.charge["masque"] is True
    assert agents_exposes(atelier.app.state.settings) == []


def test_la_personne_modifie_sans_retirer_et_la_description_suit(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    _exposer(atelier, ident)
    reponse = _executer(
        atelier, "atelier_agent_modifier", {"agent": ident, "description": "Rend un bâtiment"}, contexte_interface()
    )
    assert reponse.statut == FAIT, reponse.charge
    lu = _registre(atelier).lire(ident)
    assert lu["expose"] is True and lu["description"] == "Rend un bâtiment"


def test_supprimer_retire_l_exposition_et_l_annulation_ne_la_rend_pas(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    _exposer(atelier, ident)
    reponse = _executer(atelier, "atelier_agent_supprimer", {"agent": ident})
    assert reponse.statut == FAIT, reponse.charge
    assert agents_exposes(atelier.app.state.settings) == []
    annule = _executer(atelier, "atelier_annuler", {"action": reponse.action})
    assert annule.statut == FAIT, annule.charge
    assert not _expose(atelier, ident)


def test_deux_agents_au_meme_nom_d_outil_sont_refuses(atelier: Any, pilote: FauxPilote) -> None:
    premier = _creer(atelier, nom="veille")  # agent-veille → agent_veille
    assert _exposer(atelier, premier).statut == FAIT
    # Un agent du Pilote créé hors des commandes, sans le préfixe : même nom d'outil.
    pilote.triggers["veille"] = {**pilote.triggers[premier], "id": "veille"}
    refus = _exposer(atelier, "veille")
    assert refus.statut == REFUSE and "agent_veille" in refus.charge["erreur"]


def test_exposer_un_agent_inconnu_est_refuse(atelier: Any, pilote: FauxPilote) -> None:
    refus = _exposer(atelier, "agent-absent")
    assert refus.statut == REFUSE


# ── Corrections de la relecture ──────────────────────────────────────────


@pytest.mark.parametrize("ident", ["agent--x", "agent-"])
def test_un_nom_d_outil_qui_imiterait_un_outil_amont_est_refuse(atelier: Any, pilote: FauxPilote, ident: str) -> None:
    premier = _creer(atelier)
    pilote.triggers[ident] = {**pilote.triggers[premier], "id": ident}
    refus = _exposer(atelier, ident)
    assert refus.statut == REFUSE, refus.charge
    assert not _expose(atelier, ident)


def test_une_exposition_orpheline_se_masque(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    _exposer(atelier, ident)
    del pilote.triggers[ident]  # supprimé hors des commandes
    masque = _executer(atelier, "atelier_agent_masquer", {"agent": ident})
    assert masque.statut == FAIT, masque.charge
    assert agents_exposes(atelier.app.state.settings) == []


def test_supprimer_depuis_la_vue_agents_efface_l_exposition(
    atelier: Any, pilote: FauxPilote, cle_du_proprietaire: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp_gateway.atelier import pilote_client

    ident = _creer(atelier)
    _exposer(atelier, ident)

    async def supprimer(settings: Any, chemin: str) -> dict[str, Any]:
        return {"ok": True}

    monkeypatch.setattr(pilote_client, "pilote_delete", supprimer)
    monkeypatch.setattr(atelier.app.state, "use_fake", False)
    r = atelier.delete(f"/v1/agent/{ident}", headers={"Authorization": f"Bearer {cle_du_proprietaire}"})
    assert r.status_code == 200, r.text
    assert _registre(atelier).lire(ident) == {}
