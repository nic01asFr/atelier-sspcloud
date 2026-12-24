"""Ajouter un connecteur qui se décrit : la proposition « À valider », jamais la pose d'office.

La clé `atelier` (vues relayées d'un service interne) ne se pose que par la
personne. Quand un connecteur publie son descripteur, l'ajout dépose donc une
proposition dont l'acceptation, qui est un geste de la personne, pose la clé.
On éprouve : le dépôt, le contenu dit à la personne (le secret à créer), le
silence quand le service ne se décrit pas ou se décrit mal, et l'acceptation.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from mcp_gateway.atelier.apps.bureaux import vues_du_pool
from mcp_gateway.atelier.commandes.a_valider import ACCEPTEE
from mcp_gateway.atelier.commandes.catalogue import APERCU, FAIT, contexte_interface
from mcp_gateway.atelier.commandes.creations import ServicesCreations
from mcp_gateway.atelier.commandes.modele import ORIGINE_MCP, Contexte
from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore
from mcp_gateway.db import connect

URL = "http://ue-desktop:8100/mcp"
BUREAU = {
    "version": 1,
    "vues": [
        {"nom": "bureau", "genre": "application", "titre": "Bureau Unreal", "port": 8080, "jeton": {"schema": "basic"}}
    ],
}


def _modele() -> Contexte:
    return Contexte(acteur="conversation:assistant-1", origine=ORIGINE_MCP)


def _executer(atelier: Any, nom: str, arguments: dict[str, Any], ctx: Contexte | None = None) -> Any:
    return asyncio.run(atelier.app.state.commandes.executer(nom, arguments, ctx or _modele()))


def _pool(atelier: Any) -> dict[str, dict[str, Any]]:
    conn = connect(atelier.app.state.settings.gateway_db_path)
    try:
        return IntegratedMcpStore(conn).list_servers(mask=False)
    finally:
        conn.close()


def _ajouter(atelier: Any, arguments: dict[str, Any], ctx: Contexte | None = None) -> Any:
    ctx = ctx or _modele()
    apercu = _executer(atelier, "atelier_connecteur_ajouter", arguments, ctx)
    assert apercu.statut == APERCU, apercu.charge
    return _executer(atelier, "atelier_connecteur_ajouter", {**arguments, "confirmation": apercu.charge["confirmation"]}, ctx)


@pytest.fixture()
def service(atelier: Any) -> dict[str, Any]:
    """Un service qui se décrit : `reponse` est ce que sa lecture rendra, `lus` les adresses lues."""
    etat: dict[str, Any] = {"reponse": BUREAU, "lus": []}

    async def sonder(nom: str) -> dict[str, Any]:
        return {"sonde": "ok", "online": True, "tools": 3}

    async def descripteur(url: str) -> Any:
        etat["lus"].append(url)
        if isinstance(etat["reponse"], Exception):
            raise etat["reponse"]
        return etat["reponse"]

    atelier.app.state.creations = ServicesCreations(sonder=sonder, descripteur=descripteur)
    return etat


def _propositions(atelier: Any) -> list[Any]:
    return atelier.app.state.a_valider.lister()


# ── Le dépôt ────────────────────────────────────────────────────────────────


def test_un_connecteur_qui_se_decrit_laisse_une_proposition_et_aucune_cle(atelier: Any, service: dict[str, Any]) -> None:
    fait = _ajouter(atelier, {"nom": "unreal", "url": URL})
    assert fait.statut == FAIT, fait.charge
    assert service["lus"] == [URL]
    assert "atelier" not in _pool(atelier)["unreal"]
    (p,) = _propositions(atelier)
    assert "Bureau Unreal" in p.titre
    assert p.action["commande"] == "atelier_connecteur_modifier"
    assert p.action["arguments"]["nom"] == "unreal"
    vue = p.action["arguments"]["atelier"]["vues"][0]
    assert vue["amont"] == "http://ue-desktop:8080"
    assert vue["jeton"]["depuis"] == "secret:unreal-bureau"


def test_la_proposition_dit_le_secret_a_creer_et_son_contenu(atelier: Any, service: dict[str, Any]) -> None:
    _ajouter(atelier, {"nom": "unreal", "url": URL})
    (p,) = _propositions(atelier)
    texte = f"{p.resume} {p.detail}"
    assert "unreal-bureau" in texte
    assert "utilisateur:motdepasse" in texte
    assert "http://ue-desktop:8080" in texte


def test_une_vue_au_meme_endroit_ne_demande_aucun_secret_de_plus(atelier: Any, service: dict[str, Any]) -> None:
    service["reponse"] = {"vues": [{"nom": "page", "genre": "application", "titre": "Dessin", "port": 8000, "jeton": {}}]}
    _ajouter(atelier, {"nom": "dessin", "url": "http://dessin:8000/mcp"})
    (p,) = _propositions(atelier)
    assert p.detail["secrets"] == []
    assert p.detail["jeton_du_connecteur"] == ["page"]
    assert "Accorder un secret" in p.resume
    assert "dessin-page" not in f"{p.resume} {p.detail}"


def test_la_reponse_de_l_ajout_dit_qu_une_proposition_attend(atelier: Any, service: dict[str, Any]) -> None:
    fait = _ajouter(atelier, {"nom": "unreal", "url": URL})
    assert fait.charge["proposition"] == _propositions(atelier)[0].id


# ── Le silence ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("reponse", [None, {"vues": []}, {"vues": [{"nom": "x", "genre": "pirate", "port": 80}]}, ValueError("boum")])
def test_un_service_muet_ou_mal_decrit_ne_gene_pas_l_ajout(atelier: Any, service: dict[str, Any], reponse: Any) -> None:
    service["reponse"] = reponse
    fait = _ajouter(atelier, {"nom": "unreal", "url": URL})
    assert fait.statut == FAIT, fait.charge
    assert "unreal" in _pool(atelier)
    assert _propositions(atelier) == []
    assert "proposition" not in fait.charge


def test_un_serveur_local_n_est_pas_interroge(atelier: Any, service: dict[str, Any]) -> None:
    fait = _ajouter(atelier, {"nom": "outil-local", "commande": "echo", "arguments": ["x"]})
    assert fait.statut == FAIT, fait.charge
    assert service["lus"] == []


def test_une_cle_posee_par_la_personne_n_appelle_pas_de_proposition(atelier: Any, service: dict[str, Any]) -> None:
    cle = {"vues": [{"nom": "bureau", "genre": "application", "amont": "http://ue-desktop:8080"}]}
    fait = _ajouter(atelier, {"nom": "unreal", "url": URL, "atelier": cle}, contexte_interface())
    assert fait.statut == FAIT, fait.charge
    assert service["lus"] == []
    assert _propositions(atelier) == []


# ── L'acceptation ───────────────────────────────────────────────────────────


def test_accepter_pose_la_cle_que_l_atelier_lit(atelier: Any, service: dict[str, Any]) -> None:
    _ajouter(atelier, {"nom": "unreal", "url": URL})
    (p,) = _propositions(atelier)
    accepte = _executer(atelier, "atelier_a_valider_accepter", {"id": p.id}, contexte_interface())
    assert accepte.statut == FAIT, accepte.charge
    assert atelier.app.state.a_valider.lire(p.id).statut == ACCEPTEE
    pool = _pool(atelier)
    vues, erreurs = vues_du_pool({"unreal": {**pool["unreal"], "enabled": True}})
    assert erreurs == []
    assert vues[("unreal", "bureau")].amont == "http://ue-desktop:8080"


def test_un_modele_ne_peut_pas_accepter_la_proposition(atelier: Any, service: dict[str, Any]) -> None:
    _ajouter(atelier, {"nom": "unreal", "url": URL})
    (p,) = _propositions(atelier)
    refus = _executer(atelier, "atelier_a_valider_accepter", {"id": p.id}, _modele())
    assert refus.statut != FAIT
    assert "atelier" not in _pool(atelier)["unreal"]
