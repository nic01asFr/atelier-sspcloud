"""Lancer un agent avec des valeurs : contrôle, consigne remplie, durée, modèle, budget.

Le Pilote est le faux de `test_commandes_agents` ; le lanceur est un faux qui
retient la demande et rend un vrai `Lancement`. La liste des modèles servis est
remplacée, pour ne jamais appeler le réseau.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from mcp_gateway.atelier import agents_lancement
from mcp_gateway.atelier.agents_lancement import lancer_l_agent, modele_servi
from mcp_gateway.atelier.commandes.catalogue import APERCU, FAIT, REFUSE
from mcp_gateway.atelier.commandes.modele import Refus
from mcp_gateway.atelier.lancements import Lancement
from test_commandes_agents import BUDGET, FauxPilote, _brancher, _executer

PARAMETRES = {
    "type": "object",
    "properties": {
        "rnb": {"type": "string", "pattern": "^[A-Z0-9]{12}$"},
        "echantillons": {"type": "integer", "minimum": 4, "maximum": 64, "default": 16},
    },
    "required": ["rnb"],
}
CONSIGNE = "Rendre le bâtiment ${input.rnb} avec ${input.echantillons} échantillons."


class FauxLanceur:
    def __init__(self) -> None:
        self.demandes: list[dict[str, Any]] = []
        self.lancements: list[Lancement] = []

    def lancer(self, demande: dict[str, Any], *, acteur: str, origine: str, exiger_duree: bool, demandeur: str = "") -> Lancement:
        self.demandes.append({**demande, "_acteur": acteur, "_origine": origine, "_exiger_duree": exiger_duree})
        l = Lancement(
            id=f"lc-{len(self.lancements)}",
            origine=origine,
            acteur=acteur,
            projet=str(demande.get("projet") or ""),
            nom=str(demande.get("nom") or ""),
            plafonds=dict(demande.get("plafonds") or {}),
            cree_le=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        self.lancements.append(l)
        return l

    def lister(self, *, etat: str = "", origine: str = "", projet: str = "", limite: int = 100) -> list[Lancement]:
        return [l for l in self.lancements if l.origine.startswith(origine)]


@pytest.fixture()
def monde(atelier: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    faux = FauxPilote()
    _brancher(atelier, faux)
    lanceur = FauxLanceur()
    atelier.app.state.lancements = lanceur
    servis = {"api": ["qwen4-35b-moe", "qwen3-8-27b"]}
    monkeypatch.setattr(agents_lancement, "modeles_de_l_api", lambda s, en_direct: list(servis["api"]))
    monkeypatch.setattr(agents_lancement, "modeles_des_fournisseurs", lambda s, en_direct: [])
    (atelier.app.state.settings.projects_dir / "bati-3d").mkdir(parents=True)
    return {"pilote": faux, "lanceur": lanceur, "servis": servis}


def _agent(atelier: Any, **plus: Any) -> str:
    arguments = {
        "nom": "Agent bâti 3D",
        "consigne": CONSIGNE,
        "budget": {**BUDGET, "par_jour": 4, "pause_s": 60},
        "projet": "bati-3d",
        "parametres": PARAMETRES,
        **plus,
    }
    reponse = _executer(atelier, "atelier_agent_creer", arguments)
    assert reponse.statut == FAIT, reponse.charge
    return reponse.charge["agent"]


def _lancer(atelier: Any, ident: str, valeurs: dict[str, Any]) -> Lancement:
    return asyncio.run(lancer_l_agent(atelier.app, ident, valeurs, acteur="personne"))


def test_les_valeurs_remplissent_la_consigne(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    l = _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    demande = monde["lanceur"].demandes[0]
    assert "Rendre le bâtiment NBC3PCQMH64H avec 16 échantillons." in demande["message"]
    assert demande["nom"] == "agent-bati-3d"
    assert demande["_origine"] == "agent:agent-bati-3d"
    assert demande["projet"] == "bati-3d"
    assert "branche" not in demande
    assert l.id == "lc-0"


def test_une_valeur_fausse_ne_lance_rien(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, {"rnb": "court"})
    assert "rnb" in str(e.value)
    assert monde["lanceur"].demandes == []


def test_la_duree_de_l_agent_est_appliquee(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, duree_min=20)
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert monde["lanceur"].demandes[0]["plafonds"] == {"duree_s": 1200}


def test_sans_duree_aucun_plafond_n_est_envoye(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert "plafonds" not in monde["lanceur"].demandes[0]


def test_un_modele_non_servi_est_refuse(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, modele="qwen3-zz")
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert "qwen3-zz" in str(e.value)
    assert monde["lanceur"].demandes == []


def test_un_modele_servi_passe(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, modele="qwen4-35b-moe")
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert monde["lanceur"].demandes[0]["modele"] == "qwen4-35b-moe"


def test_une_liste_illisible_lance_avec_un_avertissement(atelier: Any, monde: dict[str, Any]) -> None:
    monde["servis"]["api"] = []
    ident = _agent(atelier, modele="qwen4-35b-moe")
    l = _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert any("non vérifié" in a for a in l.avertissements)


def test_modele_servi_admet_les_alias_et_le_vide(atelier: Any, monde: dict[str, Any]) -> None:
    settings = atelier.app.state.settings
    for m in ("", "sonnet", "opus", "haiku"):
        assert modele_servi(settings, m) == (True, "")
    assert modele_servi(settings, "qwen3-8-27b") == (True, "")
    assert modele_servi(settings, "qwen3-zz") == (False, "")


def test_le_budget_par_jour_et_la_pause_sont_tenus(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, budget={**BUDGET, "par_jour": 1, "pause_s": 60})
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert "par jour" in str(e.value)
    assert len(monde["lanceur"].demandes) == 1


def test_la_pause_entre_deux_lancements_est_tenue(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, budget={**BUDGET, "par_jour": 4, "pause_s": 600})
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert "pause" in str(e.value)
    # Un lancement plus ancien que la pause ne gêne plus.
    ancien = datetime.now(timezone.utc) - timedelta(seconds=700)
    monde["lanceur"].lancements[0].cree_le = ancien.isoformat(timespec="seconds")
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert len(monde["lanceur"].demandes) == 2


def test_le_budget_ne_compte_pas_un_autre_agent_au_nom_proche(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, budget={**BUDGET, "par_jour": 1, "pause_s": 60})
    monde["lanceur"].lancer({"projet": "bati-3d", "nom": "x"}, acteur="p", origine=f"agent:{ident}-2", exiger_duree=False)
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert len(monde["lanceur"].demandes) == 2


def test_un_agent_sans_parametres_refuse_toute_valeur(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, consigne="Ranger le projet.", parametres=None, nom="Rangeur")
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert "rnb" in str(e.value)
    assert monde["lanceur"].demandes == []
    _lancer(atelier, ident, {})
    assert len(monde["lanceur"].demandes) == 1


def test_un_lancement_concurrent_pendant_la_verification_du_modele_compte(
    atelier: Any, monde: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le budget se vérifie juste avant de lancer, sans attente entre les deux."""
    ident = _agent(atelier, budget={**BUDGET, "par_jour": 1, "pause_s": 60}, modele="qwen4-35b-moe")

    def pendant_la_verification(settings: Any, modele: str) -> tuple[bool, str]:
        monde["lanceur"].lancer({"projet": "bati-3d"}, acteur="autre", origine=f"agent:{ident}", exiger_duree=False)
        return True, ""

    monkeypatch.setattr(agents_lancement, "modele_servi", pendant_la_verification)
    with pytest.raises(Refus):
        _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert len(monde["lanceur"].demandes) == 1


def test_un_agent_sans_projet_ne_se_lance_pas_par_cette_voie(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier, projet=None, nom="Libre")
    with pytest.raises(Refus) as e:
        _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    assert "sans projet" in str(e.value)


def test_la_commande_montre_la_consigne_remplie_en_apercu(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    reponse = _executer(atelier, "atelier_agent_lancer", {"agent": ident, "valeurs": {"rnb": "NBC3PCQMH64H"}})
    assert reponse.statut == APERCU, reponse.charge
    assert "NBC3PCQMH64H" in str(reponse.charge)
    assert monde["lanceur"].demandes == []


def test_la_commande_refuse_des_valeurs_fausses(atelier: Any, monde: dict[str, Any]) -> None:
    from mcp_gateway.atelier.commandes.catalogue import contexte_interface

    ident = _agent(atelier)
    reponse = _executer(atelier, "atelier_agent_lancer", {"agent": ident, "valeurs": {"rnb": "x"}}, contexte_interface())
    assert reponse.statut == REFUSE
    assert monde["lanceur"].demandes == []


# ── Une conversation avec un agent déclaré : sa consigne, puis la demande ────


def test_la_demande_suit_la_consigne_et_donne_le_titre(atelier: Any, monde: dict[str, Any]) -> None:
    from mcp_gateway.atelier.commandes.catalogue import contexte_interface

    ident = _agent(atelier)
    arguments = {
        "agent": ident,
        "valeurs": {"rnb": "NBC3PCQMH64H"},
        "demande": "Refais seulement la façade nord.\nGarde ${input.rnb} tel quel.",
        "supervise": True,
    }
    apercu = _executer(atelier, "atelier_agent_lancer", arguments, contexte_interface())
    assert apercu.statut == APERCU, apercu.charge
    assert "façade nord" in str(apercu.charge)
    assert monde["lanceur"].demandes == []

    asyncio.run(
        lancer_l_agent(
            atelier.app, ident, arguments["valeurs"], acteur="personne", precision=arguments["demande"], supervise=True
        )
    )
    demande = monde["lanceur"].demandes[0]
    consigne, precision = demande["message"].split("--- Demande pour cette conversation ---")
    assert "Rendre le bâtiment NBC3PCQMH64H" in consigne
    assert precision.strip() == arguments["demande"]  # ses `${…}` ne se remplissent pas
    assert demande["titre"] == "Refais seulement la façade nord."
    assert demande["supervise"] is True


def test_sans_demande_le_lancement_reste_celui_d_avant(atelier: Any, monde: dict[str, Any]) -> None:
    ident = _agent(atelier)
    _lancer(atelier, ident, {"rnb": "NBC3PCQMH64H"})
    demande = monde["lanceur"].demandes[0]
    assert "titre" not in demande and "supervise" not in demande
    assert "Demande pour cette conversation" not in demande["message"]


def test_les_agents_declares_disent_leur_projet(atelier: Any, monde: dict[str, Any], cle_du_proprietaire: str) -> None:
    ident = _agent(atelier, description="Reconstruit un bâtiment.")
    _agent(atelier, projet=None, nom="Libre")
    entetes = {"Authorization": f"Bearer {cle_du_proprietaire}"}
    r = atelier.get("/v1/agent/declares", headers=entetes)
    assert r.status_code == 200, r.text
    (agent,) = r.json()["agents"]  # sans projet, il n'a pas de place dans la liste
    assert (agent["id"], agent["nom"], agent["projet"]) == (ident, "Agent bâti 3D", "bati-3d")
    assert (agent["description"], agent["actif"], agent["horaire"]) == ("Reconstruit un bâtiment.", False, None)
    assert agent["parametres"]["required"] == ["rnb"]
    assert "consigne" not in agent
    assert atelier.get("/v1/agent/declares").status_code == 401


def test_un_pilote_muet_se_dit(atelier: Any, monde: dict[str, Any], cle_du_proprietaire: str) -> None:
    async def muet() -> dict[str, Any]:
        raise OSError("arrêté")

    monde["pilote"].lire = muet
    _brancher(atelier, monde["pilote"])
    r = atelier.get("/v1/agent/declares", headers={"Authorization": f"Bearer {cle_du_proprietaire}"})
    assert r.status_code == 503
