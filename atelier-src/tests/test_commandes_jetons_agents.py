"""Émettre et révoquer un jeton d'agent (docs/vision/agents-parametres.md, §4.5 et §4.6).

Deux commandes réservées à la personne. La valeur n'est rendue qu'une fois, à
l'émission ; le journal, que relit un modèle, ne la garde pas. Aucune valeur
n'est affichée ici.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from test_agents_exposition import _creer, _exposer
from test_commandes_agents import FauxPilote, _brancher, _executer, _journal

from mcp_gateway import jetons_agents as J
from mcp_gateway.atelier.commandes.catalogue import ERREUR, FAIT, REFUSE, contexte_interface
from mcp_gateway.atelier.commandes.modele import ORIGINE_CLE, ORIGINE_MCP, Contexte

EMETTRE = "atelier_agent_jeton_emettre"
REVOQUER = "atelier_agent_jeton_revoquer"


@pytest.fixture()
def pilote(atelier: Any) -> FauxPilote:
    faux = FauxPilote()
    _brancher(atelier, faux)
    return faux


def _emettre(atelier: Any, ident: str, **plus: Any) -> Any:
    return _executer(atelier, EMETTRE, {"agent": ident, "libelle": "Script RNB", **plus}, contexte_interface())


def test_les_deux_commandes_et_leurs_droits(atelier: Any) -> None:
    emettre = atelier.app.state.commandes.commande(EMETTRE)
    revoquer = atelier.app.state.commandes.commande(REVOQUER)
    assert (emettre.classe, emettre.inverse, emettre.exposee_mcp) == ("reservee", REVOQUER, False)
    assert (revoquer.classe, revoquer.inverse, revoquer.exposee_mcp) == ("reservee", None, False)


@pytest.mark.parametrize("origine", [ORIGINE_MCP, ORIGINE_CLE])
def test_emettre_est_reserve_a_la_personne(atelier: Any, pilote: FauxPilote, origine: str) -> None:
    ident = _creer(atelier)
    ctx = Contexte(acteur="conversation:assistant-1", origine=origine)
    reponse = _executer(atelier, EMETTRE, {"agent": ident, "libelle": "x"}, ctx)
    assert reponse.statut == REFUSE
    assert J.lister(atelier.app.state.db, ident) == []


def test_emettre_rend_la_valeur_une_fois_et_le_journal_ne_la_garde_pas(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    _exposer(atelier, ident)
    reponse = _emettre(atelier, ident, duree_jours=7)
    assert reponse.statut == FAIT, reponse.charge
    valeur = reponse.charge["jeton"]
    porteur = J.porteur(atelier.app.state.db, valeur)
    assert porteur is not None and porteur.agent == ident and porteur.libelle == "Script RNB"
    assert reponse.charge["ident"] == porteur.ident
    assert reponse.charge["outil"] and reponse.charge["expose"] is True
    journal = json.dumps(_journal(atelier, EMETTRE), ensure_ascii=False, default=str)
    assert porteur.ident in journal
    assert valeur not in journal
    assert valeur not in json.dumps(reponse.charge["carte"], ensure_ascii=False, default=str)


def test_emettre_pour_un_agent_non_expose_le_dit(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    reponse = _emettre(atelier, ident)
    assert reponse.statut == FAIT, reponse.charge
    assert reponse.charge["expose"] is False
    assert "expos" in reponse.charge["note"]


@pytest.mark.parametrize("plus", [{"libelle": ""}, {"duree_jours": 91}, {"duree_jours": 0}])
def test_emettre_refuse_les_bornes(atelier: Any, pilote: FauxPilote, plus: dict[str, Any]) -> None:
    ident = _creer(atelier)
    reponse = _emettre(atelier, ident, **plus)
    assert reponse.statut == REFUSE
    assert J.lister(atelier.app.state.db, ident) == []


def test_agent_inconnu_refuse(atelier: Any, pilote: FauxPilote) -> None:
    assert _emettre(atelier, "agent-inconnu").statut == REFUSE


def test_revoquer_par_l_identifiant(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    premier = _emettre(atelier, ident).charge
    second = _emettre(atelier, ident, libelle="Autre").charge
    reponse = _executer(atelier, REVOQUER, {"agent": ident, "ident": premier["ident"]}, contexte_interface())
    assert reponse.statut == FAIT, reponse.charge
    assert J.porteur(atelier.app.state.db, premier["jeton"]) is None
    assert J.porteur(atelier.app.state.db, second["jeton"]) is not None
    encore = _executer(atelier, REVOQUER, {"agent": ident, "ident": premier["ident"]}, contexte_interface())
    assert encore.statut in (REFUSE, ERREUR)


def test_revoquer_est_reserve_a_la_personne(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    emis = _emettre(atelier, ident).charge
    assert _executer(atelier, REVOQUER, {"agent": ident, "ident": emis["ident"]}).statut == REFUSE
    assert J.porteur(atelier.app.state.db, emis["jeton"]) is not None


def test_annuler_l_emission_revoque(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    reponse = _emettre(atelier, ident)
    annule = _executer(atelier, "atelier_annuler", {"action": reponse.action}, contexte_interface())
    assert annule.statut == FAIT, annule.charge
    assert J.porteur(atelier.app.state.db, reponse.charge["jeton"]) is None


def test_supprimer_l_agent_revoque_ses_jetons(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    valeur = _emettre(atelier, ident).charge["jeton"]
    reponse = _executer(atelier, "atelier_agent_supprimer", {"agent": ident}, contexte_interface())
    assert reponse.statut == FAIT, reponse.charge
    assert J.porteur(atelier.app.state.db, valeur) is None


def test_une_modification_par_un_modele_ne_revoque_pas(atelier: Any, pilote: FauxPilote) -> None:
    ident = _creer(atelier)
    _exposer(atelier, ident)
    valeur = _emettre(atelier, ident).charge["jeton"]
    modifie = _executer(atelier, "atelier_agent_modifier", {"agent": ident, "consigne": "Construire ${input.rnb} vite."})
    assert modifie.statut == FAIT, modifie.charge
    assert J.porteur(atelier.app.state.db, valeur) is not None


def test_supprimer_depuis_la_vue_agents_revoque_ses_jetons(
    atelier: Any, pilote: FauxPilote, cle_du_proprietaire: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp_gateway.atelier import pilote_client

    ident = _creer(atelier)
    valeur = _emettre(atelier, ident).charge["jeton"]

    async def supprimer(settings: Any, chemin: str) -> dict[str, Any]:
        return {"ok": True}

    monkeypatch.setattr(pilote_client, "pilote_delete", supprimer)
    monkeypatch.setattr(atelier.app.state, "use_fake", False)
    r = atelier.delete(f"/v1/agent/{ident}", headers={"Authorization": f"Bearer {cle_du_proprietaire}"})
    assert r.status_code == 200, r.text
    assert J.porteur(atelier.app.state.db, valeur) is None


def test_un_modele_ne_supprime_pas_un_agent_qui_a_des_jetons(atelier: Any, pilote: FauxPilote) -> None:
    """Supprimer révoque les jetons pour de bon : c'est révoquer, réservé à la personne (§4.6)."""
    ident = _creer(atelier)
    valeur = _emettre(atelier, ident).charge["jeton"]
    reponse = _executer(atelier, "atelier_agent_supprimer", {"agent": ident})
    assert reponse.statut == REFUSE
    assert "jeton" in str(reponse.charge)
    assert J.porteur(atelier.app.state.db, valeur) is not None
    assert ident in pilote.triggers


def test_emettre_par_une_proposition_acceptee_est_refuse(atelier: Any, pilote: FauxPilote) -> None:
    """La valeur n'est montrée qu'à l'émission depuis la vue Agents : par « À valider », elle serait perdue."""
    ident = _creer(atelier)
    p = atelier.app.state.a_valider.deposer(
        "agent", "Un jeton pour le script", action={"commande": EMETTRE, "arguments": {"agent": ident, "libelle": "x"}}
    )
    reponse = _executer(atelier, "atelier_a_valider_accepter", {"id": p.id}, contexte_interface())
    assert reponse.statut != FAIT
    assert J.lister(atelier.app.state.db, ident) == []
