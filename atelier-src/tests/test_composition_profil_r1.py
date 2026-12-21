"""R1 : sous quel profil et quel acteur une étape de composition appelle une commande `atelier_*`.

Mesure du lot P0 (note `docs/vision/profils-et-espace-atelier.md`, risque R1).
Le profil restreint `code` est une variable de contexte (`PROFIL_APPELANT`), posée
par la requête qui lance ou reprend. Une étape de composition appelle la
passerelle réelle (`McpGateway.tools_call`, comme `composition_tool_call` de
`gateway_runtime.py`) : elle voit donc le profil de la REQUÊTE QUI L'EXÉCUTE,
pas celui de la requête qui a lancé la composition.

Ce que ce fichier affirme :

  * `test_etat_actuel_*` : ce qui se passe aujourd'hui, mesuré. Ces tests
    consignent le défaut ; ils basculeront quand il sera corrigé.
  * `test_cible_*` : ce qui DEVRAIT être vrai (le profil et l'acteur du lanceur
    tiennent à chaque étape). Marqués `xfail(strict=True)` tant que R1 est
    ouvert : un correctif les fait passer, `strict` oblige alors à retirer la
    marque.

Aucun code de production n'est modifié ici. Le profil `code` est celui du
module `commandes/profils.py` ; aucune clé ni aucun secret n'est manipulé.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mcp_gateway.atelier.commandes import profils
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.journal import Journal
from mcp_gateway.atelier.commandes.modele import REVERSIBLE, Commande, Contexte, Effet
from mcp_gateway.atelier.outils_conversation import CONVERSATION_APPELANTE
from mcp_gateway.compositions.executor import RunState, new_run_id
from mcp_gateway.compositions.planificateur import Planificateur
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect
from mcp_gateway.mcp.gateway import McpGateway

# Une commande permise au profil `code` (elle voit donc son profil) et une qui
# ne l'est pas : si le profil est perdu, la seconde s'exécute.
COMMANDE_PERMISE = "atelier_fiche"
COMMANDE_HORS_PROFIL = "atelier_essai_hors_profil"
CONVERSATION = "conv-r1"
PROJET = "projet-r1"


class _Rien:
    """Ce que la passerelle attend d'un catalogue, d'un pool et de sessions : rien ici."""

    db = None
    bundles: dict[str, Any] = {}

    def get(self, *_: Any) -> None:
        return None


class _Fiches:
    """Le magasin de conversations : une seule conversation, rangée dans un projet."""

    def get(self, identifiant: str) -> Any:
        if identifiant == CONVERSATION:
            return SimpleNamespace(slug=PROJET)
        return None


class Banc:
    """La passerelle réelle, le moteur de compositions et un journal des appels."""

    def __init__(self, tmp_path: Path) -> None:
        self.vus: list[dict[str, str]] = []
        self.catalogue = Catalogue(journal=Journal(tmp_path / "journal"))
        # Le catalogue lit le magasin sur `outils` pour cadrer un profil restreint.
        self.catalogue.outils = SimpleNamespace(store=_Fiches(), definitions=lambda: [])
        for nom in (COMMANDE_PERMISE, COMMANDE_HORS_PROFIL):
            self.catalogue.ajouter(
                Commande(
                    nom=nom,
                    description="essai R1",
                    objet="essai",
                    classe=REVERSIBLE,
                    executer=self._enregistrer(nom),
                    inverse=nom,
                )
            )
        self.passerelle = McpGateway(
            _Rien(), _Rien(), _Rien(), None, outils_locaux=self.catalogue  # type: ignore[arg-type]
        )

        # Même forme que `composition_tool_call` (gateway_runtime.py) : la
        # session est transmise, le profil n'est lu que dans la variable de contexte.
        async def composition_tool_call(name: str, arguments: dict, session_id: str | None = None) -> dict:
            return await self.passerelle.tools_call(name, arguments, session_id or "web-ui", internal=False)

        self.service = CompositionService(connect(tmp_path / "g.db"), composition_tool_call)

    def _enregistrer(self, nom: str):
        def executer(ctx: Contexte, args: dict[str, Any]) -> Effet:
            self.vus.append(
                {
                    "commande": nom,
                    "profil": profils.profil_courant(),
                    "conversation": CONVERSATION_APPELANTE.get(),
                    "acteur": ctx.acteur,
                }
            )
            return Effet(charge={"fait": True}, objet_id="essai", titre="Essai", inverse_arguments={})

        return executer

    def vus_de(self, nom: str) -> list[dict[str, str]]:
        return [v for v in self.vus if v["commande"] == nom]


@pytest.fixture
def banc(tmp_path: Path) -> Banc:
    return Banc(tmp_path)


# ── Les compositions de l'essai ────────────────────────────────────────────


def _etape_outil(identifiant: str, outil: str) -> dict[str, Any]:
    return {"step_id": identifiant, "type": "tool", "tool": outil, "parameters": {}}


def _definition(nom: str, etapes: list[dict[str, Any]]) -> dict[str, Any]:
    return {"name": nom, "input_schema": {"type": "object", "properties": {}}, "steps": etapes}


APPROBATION = {"step_id": "feu_vert", "type": "approval", "approval": {"message": "On y va ?"}}


def _droite(banc: Banc) -> str:
    """Deux appels permis d'affilée, sans pause."""
    return banc.service.create_composition(
        _definition("droite", [_etape_outil("avant", COMMANDE_PERMISE), _etape_outil("apres", COMMANDE_PERMISE)])
    )["id"]


def _avec_approbation(banc: Banc) -> str:
    """Un appel permis, l'approbation, puis un appel permis."""
    return banc.service.create_composition(
        _definition(
            "avec_approbation",
            [_etape_outil("avant", COMMANDE_PERMISE), APPROBATION, _etape_outil("apres", COMMANDE_PERMISE)],
        )
    )["id"]


def _sortie_apres_approbation(banc: Banc) -> str:
    """L'approbation, puis une commande que le profil `code` ne permet pas."""
    return banc.service.create_composition(
        _definition("sortie_apres_approbation", [APPROBATION, _etape_outil("sortie", COMMANDE_HORS_PROFIL)])
    )["id"]


def _hors_profil_direct(banc: Banc) -> str:
    return banc.service.create_composition(
        _definition("hors_profil_direct", [_etape_outil("sortie", COMMANDE_HORS_PROFIL)])
    )["id"]


# ── Les requêtes simulées ─────────────────────────────────────────────────
# Chaque appel à `requete` est une requête à part : ses variables de contexte
# ne survivent pas à son retour (comme celles d'une requête HTTP).


def requete(profil: str, conversation: str, coroutine_factory) -> Any:
    async def corps() -> Any:
        jeton_profil = profils.PROFIL_APPELANT.set(profil)
        jeton_conv = CONVERSATION_APPELANTE.set(conversation)
        try:
            return await coroutine_factory()
        finally:
            CONVERSATION_APPELANTE.reset(jeton_conv)
            profils.PROFIL_APPELANT.reset(jeton_profil)

    return asyncio.run(corps())


def requete_de_code(coroutine_factory) -> Any:
    return requete(profils.PROFIL_CODE, CONVERSATION, coroutine_factory)


def requete_vide(coroutine_factory) -> Any:
    """Une requête sans profil : ce que fait l'écran de la personne aujourd'hui, ou un démarrage."""
    return requete("", "", coroutine_factory)


ACTEUR_DU_LANCEUR = f"conversation:{CONVERSATION}"


# ── (a) D'un trait, sous un profil restreint ──────────────────────────────


def test_a_les_etapes_d_un_trait_gardent_le_profil_et_l_acteur_du_lanceur(banc: Banc) -> None:
    """Sans pause, tout le run s'exécute dans la requête du lanceur : le profil tient."""
    comp = _droite(banc)

    run = requete_de_code(lambda: banc.service.execute(comp, {}, session_id="s-code", acteur=ACTEUR_DU_LANCEUR))

    assert run["status"] == "completed"
    vus = banc.vus_de(COMMANDE_PERMISE)
    assert [v["profil"] for v in vus] == ["code", "code"]
    assert [v["acteur"] for v in vus] == [ACTEUR_DU_LANCEUR, ACTEUR_DU_LANCEUR]


def test_a_une_commande_hors_profil_est_refusee_dans_une_etape_lancee_en_code(banc: Banc) -> None:
    """Le garde de profil de la passerelle s'applique à une étape : la commande ne s'exécute pas."""
    comp = _hors_profil_direct(banc)

    run = requete_de_code(lambda: banc.service.execute(comp, {}, session_id="s-code", acteur=ACTEUR_DU_LANCEUR))

    assert run["status"] == "failed"
    assert banc.vus_de(COMMANDE_HORS_PROFIL) == []


def test_a_la_meme_composition_hors_profil_s_execute_sans_profil(banc: Banc) -> None:
    """Témoin : sans profil restreint, la même étape s'exécute (le refus vient bien du profil)."""
    comp = _hors_profil_direct(banc)

    run = requete_vide(lambda: banc.service.execute(comp, {}, session_id="s-vide"))

    assert run["status"] == "completed"
    assert [v["profil"] for v in banc.vus_de(COMMANDE_HORS_PROFIL)] == [""]


# ── (b) Une approbation, puis la reprise depuis une autre requête ─────────


def _suspendu_en_code(banc: Banc, comp: str) -> str:
    run = requete_de_code(lambda: banc.service.execute(comp, {}, session_id="s-code", acteur=ACTEUR_DU_LANCEUR))
    assert run["status"] == "suspended"
    return run["run_id"]


def test_b_l_etape_avant_la_pause_garde_le_profil(banc: Banc) -> None:
    comp = _avec_approbation(banc)

    _suspendu_en_code(banc, comp)

    vus = banc.vus_de(COMMANDE_PERMISE)
    assert [(v["profil"], v["acteur"]) for v in vus] == [("code", ACTEUR_DU_LANCEUR)]


def test_etat_actuel_b_la_reprise_par_une_requete_vide_perd_le_profil(banc: Banc) -> None:
    """R1 : l'étape après `approval` s'exécute sous le profil de CELUI QUI REPREND (ici aucun)."""
    comp = _avec_approbation(banc)
    run_id = _suspendu_en_code(banc, comp)

    suite = requete_vide(lambda: banc.service.resume(run_id, {"approved": True}, session_id="s-ecran"))

    assert suite["status"] == "completed"
    apres = banc.vus_de(COMMANDE_PERMISE)[1]
    assert apres["profil"] == ""
    assert apres["conversation"] == ""
    assert apres["acteur"] == "client-distant"  # `acteur_de_l_appel_mcp` : pas de conversation


def test_etat_actuel_b_la_reprise_sous_le_profil_assistant_n_est_pas_celle_du_lanceur(banc: Banc) -> None:
    """La personne reprend depuis l'Atelier avec son propre profil : c'est le sien qui s'applique."""
    comp = _avec_approbation(banc)
    run_id = _suspendu_en_code(banc, comp)

    requete(
        profils.PROFIL_ASSISTANT,
        "",
        lambda: banc.service.resume(run_id, {"approved": True}, session_id="s-ecran"),
    )

    apres = banc.vus_de(COMMANDE_PERMISE)[1]
    assert apres["profil"] == profils.PROFIL_ASSISTANT
    assert apres["acteur"] != ACTEUR_DU_LANCEUR


def test_etat_actuel_b_une_commande_hors_profil_sort_apres_la_pause(banc: Banc) -> None:
    """R1, conséquence : la commande que le profil `code` refuse s'exécute après la reprise.

    Lancée en `code`, la composition ne rencontre aucun refus avant l'approbation ;
    reprise sans profil, son étape suivante appelle une commande hors profil.
    """
    comp = _sortie_apres_approbation(banc)
    run_id = _suspendu_en_code(banc, comp)

    suite = requete_vide(lambda: banc.service.resume(run_id, {"approved": True}, session_id="s-ecran"))

    assert suite["status"] == "completed"
    assert len(banc.vus_de(COMMANDE_HORS_PROFIL)) == 1


def test_etat_actuel_b_le_run_ne_garde_ni_profil_ni_conversation(banc: Banc) -> None:
    """Rien dans le run ne permet de rétablir le profil : seul `launched_by` est écrit."""
    comp = _avec_approbation(banc)
    run_id = _suspendu_en_code(banc, comp)

    colonnes = {c["name"] for c in banc.service.db.execute("PRAGMA table_info(composition_runs)").fetchall()}
    ligne = banc.service.db.execute("SELECT * FROM composition_runs WHERE id = ?", (run_id,)).fetchone()
    contenu = json.dumps({k: ligne[k] for k in ligne.keys()}, default=str)

    assert not {c for c in colonnes if "profil" in c or "conversation" in c}
    assert ligne["launched_by"] == ACTEUR_DU_LANCEUR
    assert "profil" not in json.dumps(json.loads(ligne["state_json"]))
    assert '"code"' not in contenu


@pytest.mark.xfail(strict=True, reason="R1 : le profil du lanceur n'est pas rétabli à la reprise d'une approbation")
def test_cible_b_la_reprise_garde_le_profil_et_l_acteur_du_lanceur(banc: Banc) -> None:
    comp = _avec_approbation(banc)
    run_id = _suspendu_en_code(banc, comp)

    requete_vide(lambda: banc.service.resume(run_id, {"approved": True}, session_id="s-ecran"))

    apres = banc.vus_de(COMMANDE_PERMISE)[1]
    assert apres["profil"] == "code"
    assert apres["acteur"] == ACTEUR_DU_LANCEUR


@pytest.mark.xfail(strict=True, reason="R1 : une commande hors profil s'exécute après la reprise d'une approbation")
def test_cible_b_une_commande_hors_profil_reste_refusee_apres_la_pause(banc: Banc) -> None:
    comp = _sortie_apres_approbation(banc)
    run_id = _suspendu_en_code(banc, comp)

    suite = requete_vide(lambda: banc.service.resume(run_id, {"approved": True}, session_id="s-ecran"))

    assert suite["status"] == "failed"
    assert banc.vus_de(COMMANDE_HORS_PROFIL) == []


def test_b_un_agent_en_code_ne_peut_pas_reprendre_lui_meme(banc: Banc) -> None:
    """Un profil `code` n'a pas `gateway_resume_composition` : seule une autre requête reprend."""
    comp = _avec_approbation(banc)
    run_id = _suspendu_en_code(banc, comp)

    reponse = requete_de_code(
        lambda: banc.passerelle.tools_call(
            "gateway_resume_composition", {"run_id": run_id, "response": {"approved": True}}, "s-code"
        )
    )

    assert reponse["isError"] is True
    assert banc.service.get_run(run_id)["status"] == "suspended"


# ── (c) Reprise après redémarrage ─────────────────────────────────────────


def _run_arrete_apres_la_premiere_etape(banc: Banc, comp: str) -> str:
    """Un run « en cours » tel que l'arrêt de l'Atelier le laisse, première étape faite en `code`."""
    svc = banc.service
    definition = svc._load_definition(comp)
    run_id = new_run_id()
    resultat = requete_de_code(
        lambda: svc._call_tool(COMMANDE_PERMISE, {}, "s-code")  # la première étape, réellement jouée en `code`
    )
    assert not resultat.get("isError")
    state = RunState(
        step_results={"avant": {"text": "{}", "structured": {}, "image": None, "isError": False}},
        step_status={"avant": "succeeded"},
        next_step_index=1,
    )
    svc._insert_run(run_id, comp, "running", state, definition, ACTEUR_DU_LANCEUR)
    svc._noter(run_id, "step_started", "avant", {})
    svc._noter(run_id, "step_succeeded", "avant", {})
    return run_id


def test_etat_actuel_c_la_reprise_apres_redemarrage_perd_le_profil(banc: Banc) -> None:
    """R1 : au démarrage, aucune requête : la suite du run s'exécute sans profil."""
    comp = _droite(banc)
    run_id = _run_arrete_apres_la_premiere_etape(banc, comp)

    repris = requete_vide(lambda: banc.service.reprendre_apres_redemarrage())

    assert repris == [run_id]
    vus = banc.vus_de(COMMANDE_PERMISE)
    assert vus[0]["profil"] == "code"  # l'étape jouée avant l'arrêt
    assert vus[1]["profil"] == ""  # l'étape jouée par la reprise
    assert vus[1]["acteur"] == "client-distant"


def test_etat_actuel_c_une_commande_hors_profil_s_execute_apres_redemarrage(banc: Banc) -> None:
    """Le démarrage de l'Atelier ne porte aucun profil : une étape hors profil passe."""
    comp = banc.service.create_composition(
        _definition("sortie_au_demarrage", [_etape_outil("avant", COMMANDE_PERMISE), _etape_outil("sortie", COMMANDE_HORS_PROFIL)])
    )["id"]
    run_id = _run_arrete_apres_la_premiere_etape(banc, comp)

    requete_vide(lambda: banc.service.reprendre_apres_redemarrage())

    assert banc.service.get_run(run_id)["status"] == "completed"
    assert len(banc.vus_de(COMMANDE_HORS_PROFIL)) == 1


@pytest.mark.xfail(strict=True, reason="R1 : le profil du lanceur n'est pas rétabli à la reprise après redémarrage")
def test_cible_c_la_reprise_apres_redemarrage_garde_le_profil_du_lanceur(banc: Banc) -> None:
    comp = _droite(banc)
    _run_arrete_apres_la_premiere_etape(banc, comp)

    requete_vide(lambda: banc.service.reprendre_apres_redemarrage())

    assert banc.vus_de(COMMANDE_PERMISE)[1]["profil"] == "code"


# ── (d) Le planificateur ─────────────────────────────────────────────────


def _avec_attente(banc: Banc) -> str:
    """Un appel permis, une attente de durée (reprise par le planificateur), puis un appel permis."""
    return banc.service.create_composition(
        _definition(
            "avec_attente",
            [
                _etape_outil("avant", COMMANDE_PERMISE),
                {"step_id": "attente", "type": "wait_until", "wait_until": {"wait_seconds": 60}},
                _etape_outil("apres", COMMANDE_PERMISE),
            ],
        )
    )["id"]


def _planifier(banc: Banc) -> tuple[str, Planificateur, datetime]:
    """Un run lancé en `code`, suspendu sur une attente de durée ; l'horloge est celle du banc."""
    horloge = {"maintenant": datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)}
    banc.service._horloge = lambda: horloge["maintenant"]
    comp = _avec_attente(banc)
    run = requete_de_code(lambda: banc.service.execute(comp, {}, session_id="s-code", acteur=ACTEUR_DU_LANCEUR))
    assert run["status"] == "suspended"
    return run["run_id"], Planificateur(banc.service), horloge["maintenant"] + timedelta(seconds=61)


def test_d_une_attente_de_duree_ne_garde_pas_la_session(banc: Banc) -> None:
    """Seules les attentes d'agent, de sondage, de ressource et de sous-composition gardent `_session`."""
    run_id, _, _ = _planifier(banc)

    suspension = banc.service.get_run(run_id)["state"]["suspension"]

    assert suspension["reason"] == "wait_until"
    assert "_session" not in suspension


def test_etat_actuel_d_le_planificateur_reprend_sans_profil_ni_conversation(banc: Banc) -> None:
    """R1 : le fil de fond du planificateur n'a aucune requête : la suite du run s'exécute sans profil."""
    run_id, planificateur, echeance = _planifier(banc)

    requete_vide(lambda: planificateur.passer(echeance))

    assert banc.service.get_run(run_id)["status"] == "completed"
    vus = banc.vus_de(COMMANDE_PERMISE)
    assert vus[0]["profil"] == "code"
    assert vus[1]["profil"] == ""
    assert vus[1]["acteur"] == "client-distant"


@pytest.mark.xfail(strict=True, reason="R1 : le profil du lanceur n'est pas rétabli à la reprise par le planificateur")
def test_cible_d_le_planificateur_reprend_sous_le_profil_du_lanceur(banc: Banc) -> None:
    run_id, planificateur, echeance = _planifier(banc)

    requete_vide(lambda: planificateur.passer(echeance))

    assert banc.vus_de(COMMANDE_PERMISE)[1]["profil"] == "code"
