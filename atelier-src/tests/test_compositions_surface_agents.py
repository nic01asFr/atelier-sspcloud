"""La surface des compositions pour un assistant : déclarer, valider, lancer, suivre, reprendre, annuler, relancer.

Lot 3 du plan (`docs/vision/compositions-cible.md`, § 4.4) : un assistant mène
une composition de bout en bout sans l'écran. Chaque outil rend de quoi
décider du geste suivant, et les gestes qui engagent la personne (répondre à
une approbation) lui restent réservés.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.executor import DURABLE_STEP_TYPES
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect
from mcp_gateway.mcp.gateway import (
    _Appel,
    _gerer_cancel_composition,
    _gerer_composition_run_status,
    _gerer_composition_runs,
    _gerer_resume_composition,
    _gerer_retry_composition_run,
    _gerer_run_composition,
    _gerer_save_composition,
    _gerer_validate_composition,
)
from mcp_gateway.meta_tools_defs import META_TOOLS


class Outils:
    def __init__(self) -> None:
        self.appels: list[str] = []
        self.panne = False

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        if self.panne:
            return {"content": [{"type": "text", "text": "boum"}], "isError": True}
        return {"content": [{"type": "text", "text": json.dumps({"ok": nom})}]}


class Passerelle:
    def __init__(self, service: CompositionService) -> None:
        self.compositions = service


@pytest.fixture
def banc(tmp_path: Path):
    outils = Outils()
    service = CompositionService(connect(tmp_path / "g.db"), outils)
    return service, outils, Passerelle(service)


def appeler(gestionnaire, passerelle, nom: str, autorises: set[str] | None = None, **arguments: Any) -> tuple[dict[str, Any] | str, bool]:
    appel = _Appel(nom, arguments, None, False, None, autorises)
    reponse = asyncio.run(gestionnaire(passerelle, appel))
    texte = reponse["content"][0]["text"]
    try:
        corps: Any = json.loads(texte)
    except json.JSONDecodeError:
        corps = texte
    return corps, bool(reponse.get("isError"))


def avec_approbation(nom: str = "valider", **bloc: Any) -> dict[str, Any]:
    return {
        "name": nom,
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "avant", "type": "tool", "tool": "x__avant", "parameters": {}},
            {"step_id": "feu_vert", "type": "approval", "approval": {"message": "On y va ?", **bloc}},
            {"step_id": "apres", "type": "tool", "tool": "x__apres", "parameters": {}},
        ],
    }


# -- Déclarer ---------------------------------------------------------------------------


def test_enregistrer_accepte_tous_les_types_d_etapes_et_reste_un_brouillon(banc) -> None:
    service, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_save_composition,
        passerelle,
        "gateway_save_composition",
        name="Prudente",
        steps=[
            {"label": "Lire", "tool": "x__lire", "parameters": {}},
            {"label": "Feu vert", "type": "approval", "approval": {"message": "On y va ?"}},
            {"label": "Pause", "type": "wait_until", "wait_until": {"wait_seconds": 5}},
        ],
    )
    assert not erreur, corps
    assert corps["status"] == "temporary"
    enregistre = service.get_composition(corps["id"])
    types = [s["type"] for s in enregistre["definition"]["steps"]]
    assert types == ["tool", "approval", "wait_until"]
    assert enregistre["definition"]["steps"][1]["approval"]["message"] == "On y va ?"


def test_enregistrer_accepte_le_schema_d_entrees_ecrit_en_texte_json(banc) -> None:
    """Un client de modèle envoie souvent un objet sous forme de texte : on le lit."""
    service, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_save_composition,
        passerelle,
        "gateway_save_composition",
        name="Typee",
        input_schema='{"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}',
        steps=[{"label": "Lire", "tool": "x__lire", "parameters": {"n": "${input.n}"}}],
    )
    assert not erreur, corps
    schema = service.get_composition(corps["id"])["definition"]["input_schema"]
    assert schema["properties"]["n"] == {"type": "integer"}


def test_enregistrer_refuse_un_schema_d_entrees_illisible_sans_trace_python(banc) -> None:
    _, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_save_composition,
        passerelle,
        "gateway_save_composition",
        name="Cassee",
        input_schema="pas du json",
        steps=[{"label": "Lire", "tool": "x__lire", "parameters": {}}],
    )
    assert erreur
    assert "input_schema" in corps
    assert "dictionary update" not in corps


def test_une_entree_citee_seulement_par_un_when_est_deduite(banc) -> None:
    service, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_save_composition,
        passerelle,
        "gateway_save_composition",
        name="Conditionnelle",
        steps=[
            {"label": "Lire", "tool": "x__lire", "parameters": {}},
            {"label": "Alertes", "tool": "x__alertes", "parameters": {}, "when": {"path": "input.avec_alertes", "equals": True}},
        ],
    )
    assert not erreur, corps
    schema = service.get_composition(corps["id"])["definition"]["input_schema"]
    assert "avec_alertes" in schema["properties"]


def test_une_entree_qui_sert_de_liste_a_un_foreach_est_deduite_comme_liste(banc) -> None:
    """Sans cela, le moteur refuse la liste qu'on lui donne : « doit être de type string »."""
    service, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_save_composition,
        passerelle,
        "gateway_save_composition",
        name="Boucle",
        steps=[
            {
                "label": "Chacun",
                "type": "foreach",
                "foreach": {"items": "${input.classes}", "do": {"tool": "x__lire", "parameters": {"classe": "${_item}"}}},
            },
            {"label": "Fin", "tool": "x__lire", "parameters": {"titre": "${input.titre}"}},
        ],
    )
    assert not erreur, corps
    proprietes = service.get_composition(corps["id"])["definition"]["input_schema"]["properties"]
    assert proprietes["classes"]["type"] == "array"
    assert proprietes["titre"]["type"] == "string", "une entrée ordinaire reste du texte"


def test_enregistrer_dit_en_clair_ce_qui_manque(banc) -> None:
    _, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_save_composition,
        passerelle,
        "gateway_save_composition",
        name="Cassee",
        steps=[{"label": "Feu vert", "type": "approval", "approval": {"message": ""}}],
    )
    assert erreur
    assert "message" in corps and "Feu vert".lower().replace(" ", "_") in corps


def test_enregistrer_rend_ce_qui_empecherait_de_l_activer(banc) -> None:
    _, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_save_composition,
        passerelle,
        "gateway_save_composition",
        name="mon flux",
        steps=[{"label": "Lire", "tool": "x__lire", "parameters": {}}],
    )
    assert not erreur
    assert any("identifiant" in p for p in corps["avant_activation"])


# -- Valider ----------------------------------------------------------------------------


def test_valider_ne_change_rien_et_liste_les_ecarts(banc) -> None:
    service, _, passerelle = banc
    cree = service.create_composition(
        {
            "name": "mon flux",
            "input_schema": {"type": "object", "properties": {}, "required": ["manquante"]},
            "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
        }
    )
    avant = service.get_composition(cree["id"])["status"]
    corps, erreur = appeler(_gerer_validate_composition, passerelle, "gateway_validate_composition", composition_id=cree["id"])
    assert not erreur
    assert corps["ok"] is False
    assert any("manquante" in p for p in corps["errors"])
    assert any("identifiant" in p for p in corps["errors"])
    assert service.get_composition(cree["id"])["status"] == avant


def test_valider_signale_un_outil_hors_du_perimetre_du_lanceur(banc) -> None:
    service, _, passerelle = banc
    cree = service.create_composition(
        {
            "name": "perimetre",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [
                {"step_id": "a", "type": "tool", "tool": "x__permis", "parameters": {}},
                {"step_id": "b", "type": "tool", "tool": "x__interdit", "parameters": {}},
            ],
        }
    )
    corps, _ = appeler(
        _gerer_validate_composition,
        passerelle,
        "gateway_validate_composition",
        autorises={"gateway_validate_composition", "x__permis"},
        composition_id=cree["id"],
    )
    assert isinstance(corps, dict), corps
    assert corps["ok"] is False
    assert any("x__interdit" in p for p in corps["errors"])
    assert not any("x__permis" in p for p in corps["errors"])


def test_valider_une_definition_non_enregistree(banc) -> None:
    _, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_validate_composition,
        passerelle,
        "gateway_validate_composition",
        definition={
            "name": "brouillon",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
        },
    )
    assert not erreur
    assert corps["ok"] is True


def test_une_attente_par_interrogation_se_valide_pour_l_activation(banc) -> None:
    """La promotion exigeait une durée à toute attente : elle refusait `poll`, qui n'en a pas."""
    service, _, passerelle = banc
    definition = {
        "name": "attend_un_job",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {
                "step_id": "attente",
                "type": "wait_until",
                "wait_until": {"poll": {"tool": "x__job", "parameters": {}, "done_when": {"path": "structured.etat", "equals": "fini"}}},
            }
        ],
    }
    cree = service.create_composition(definition)
    corps, _ = appeler(_gerer_validate_composition, passerelle, "gateway_validate_composition", composition_id=cree["id"])
    assert corps["ok"] is True, corps


# -- Lancer, suivre ---------------------------------------------------------------------


def lancer(service, passerelle, definition: dict[str, Any]) -> tuple[dict[str, Any], str]:
    cree = service.create_composition(definition)
    corps, erreur = appeler(_gerer_run_composition, passerelle, "gateway_run_composition", composition_id=cree["id"], inputs={})
    assert not erreur, corps
    return corps, cree["id"]


def test_le_lancement_dit_quoi_faire_ensuite(banc) -> None:
    service, _, passerelle = banc
    corps, _ = lancer(service, passerelle, avec_approbation())
    assert corps["status"] == "suspended"
    assert corps["suivi"].startswith("gateway_composition_run_status")
    assert corps["run_id"] in corps["suivi"]
    assert "approbation" in corps["attend"].lower()
    assert "personne" in corps["attend"].lower()


def test_une_execution_terminee_se_lit_sans_instruction_d_attente(banc) -> None:
    service, _, passerelle = banc
    corps, _ = lancer(
        service,
        passerelle,
        {
            "name": "simple",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
        },
    )
    assert corps["status"] == "completed"
    assert "attend" not in corps


def test_le_statut_donne_la_progression(banc) -> None:
    service, _, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation())
    corps, erreur = appeler(_gerer_composition_run_status, passerelle, "gateway_composition_run_status", run_id=lance["run_id"])
    assert not erreur
    progression = corps["progression"]
    assert progression["etape_courante"] == "feu_vert"
    assert progression["etapes_faites"] == 1
    assert progression["etapes_total"] == 3
    assert progression["ecoule_s"] >= 0
    assert "approbation" in progression["attend"].lower()


# -- Lister -----------------------------------------------------------------------------


def test_lister_les_executions_filtre_par_composition_et_par_statut(banc) -> None:
    service, _, passerelle = banc
    attente, id_attente = lancer(service, passerelle, avec_approbation("attente"))
    fini, id_fini = lancer(
        service,
        passerelle,
        {
            "name": "fini",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
        },
    )
    tous, _ = appeler(_gerer_composition_runs, passerelle, "gateway_composition_runs")
    assert {r["run_id"] for r in tous["executions"]} == {attente["run_id"], fini["run_id"]}
    en_attente, _ = appeler(_gerer_composition_runs, passerelle, "gateway_composition_runs", status="suspended")
    assert [r["run_id"] for r in en_attente["executions"]] == [attente["run_id"]]
    de_fini, _ = appeler(_gerer_composition_runs, passerelle, "gateway_composition_runs", composition_id=id_fini)
    assert [r["run_id"] for r in de_fini["executions"]] == [fini["run_id"]]
    assert id_attente != id_fini


def test_lister_depuis_une_date_ecarte_les_plus_anciennes(banc) -> None:
    service, _, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation())
    corps, _ = appeler(_gerer_composition_runs, passerelle, "gateway_composition_runs", since="2999-01-01T00:00:00")
    assert corps["executions"] == []
    corps, _ = appeler(_gerer_composition_runs, passerelle, "gateway_composition_runs", since="2000-01-01T00:00:00")
    assert [r["run_id"] for r in corps["executions"]] == [lance["run_id"]]


# -- Reprendre : une approbation est un geste de la personne ----------------------------


def test_l_approbation_exige_la_personne_par_defaut_et_le_dit(banc) -> None:
    service, _, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation())
    suspension = service.get_run(lance["run_id"])["state"]["suspension"]
    assert suspension["reponse_par"] == "personne"


def test_un_assistant_ne_repond_pas_a_une_approbation_qui_exige_la_personne(banc) -> None:
    service, outils, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation())
    corps, erreur = appeler(
        _gerer_resume_composition, passerelle, "gateway_resume_composition", run_id=lance["run_id"], response={"approved": True}
    )
    assert erreur
    assert "personne" in corps
    run = service.get_run(lance["run_id"])
    assert run["status"] == "suspended"
    assert "x__apres" not in outils.appels


def test_la_personne_repond_par_l_ecran(banc) -> None:
    service, outils, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation())
    resultat = asyncio.run(service.resume(lance["run_id"], {"approved": True}))
    assert resultat["status"] == "completed"
    assert "x__apres" in outils.appels


def test_un_assistant_repond_quand_la_composition_l_autorise(banc) -> None:
    service, outils, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation(reponse_par="personne_ou_agent"))
    corps, erreur = appeler(
        _gerer_resume_composition, passerelle, "gateway_resume_composition", run_id=lance["run_id"], response={"approved": True}
    )
    assert not erreur, corps
    assert corps["status"] == "completed"


def test_reponse_par_inconnu_est_refuse_a_l_ecriture(banc) -> None:
    service, _, _ = banc
    with pytest.raises(ValueError, match="reponse_par"):
        service.create_composition(avec_approbation(reponse_par="tout_le_monde"))


def test_allowed_roles_est_refuse_a_l_ecriture_avec_le_nom_qui_le_remplace(banc) -> None:
    service, _, _ = banc
    with pytest.raises(ValueError, match="reponse_par"):
        service.create_composition(avec_approbation(allowed_roles=["admin"]))


# -- Annuler, relancer ------------------------------------------------------------------


def test_annuler_une_execution_en_attente(banc) -> None:
    service, outils, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation())
    corps, erreur = appeler(
        _gerer_cancel_composition, passerelle, "gateway_cancel_composition", run_id=lance["run_id"], reason="inutile"
    )
    assert not erreur, corps
    assert corps["status"] == "abandoned"
    assert "x__apres" not in outils.appels


def test_annuler_une_execution_inconnue_ou_finie_est_une_erreur_lisible(banc) -> None:
    service, _, passerelle = banc
    corps, erreur = appeler(_gerer_cancel_composition, passerelle, "gateway_cancel_composition", run_id="inconnu")
    assert erreur and "inconnu" in corps
    fini, _ = lancer(
        service,
        passerelle,
        {
            "name": "fini",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
        },
    )
    corps, erreur = appeler(_gerer_cancel_composition, passerelle, "gateway_cancel_composition", run_id=fini["run_id"])
    assert erreur and "annul" in corps.lower()


def test_relancer_une_execution_en_echec_reprend_a_l_etape_en_echec(banc) -> None:
    service, outils, passerelle = banc
    outils.panne = True
    lance, _ = lancer(
        service,
        passerelle,
        {
            "name": "fragile",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [
                {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}},
                {"step_id": "b", "type": "tool", "tool": "x__b", "parameters": {}},
            ],
        },
    )
    assert lance["status"] == "failed"
    outils.panne = False
    outils.appels.clear()
    corps, erreur = appeler(_gerer_retry_composition_run, passerelle, "gateway_retry_composition_run", run_id=lance["run_id"])
    assert not erreur, corps
    assert corps["status"] == "completed"
    assert outils.appels == ["x__a", "x__b"] or outils.appels == ["x__b"]


def test_relancer_depuis_le_debut_ouvre_une_nouvelle_execution(banc) -> None:
    service, outils, passerelle = banc
    outils.panne = True
    lance, _ = lancer(
        service,
        passerelle,
        {
            "name": "fragile2",
            "input_schema": {"type": "object", "properties": {}},
            "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
        },
    )
    outils.panne = False
    corps, erreur = appeler(
        _gerer_retry_composition_run, passerelle, "gateway_retry_composition_run", run_id=lance["run_id"], depuis="debut"
    )
    assert not erreur, corps
    assert corps["run_id"] != lance["run_id"]


def test_relancer_une_execution_en_cours_est_une_erreur_lisible(banc) -> None:
    service, _, passerelle = banc
    lance, _ = lancer(service, passerelle, avec_approbation())
    corps, erreur = appeler(_gerer_retry_composition_run, passerelle, "gateway_retry_composition_run", run_id=lance["run_id"])
    assert erreur and "relanc" in corps.lower()


# -- Ce que l'outil annonce -------------------------------------------------------------


HUIT_OUTILS = (
    "gateway_save_composition",
    "gateway_validate_composition",
    "gateway_run_composition",
    "gateway_composition_run_status",
    "gateway_composition_runs",
    "gateway_resume_composition",
    "gateway_cancel_composition",
    "gateway_retry_composition_run",
)


def test_les_huit_outils_sont_declares_avec_un_schema() -> None:
    par_nom = {t["name"]: t for t in META_TOOLS}
    for nom in HUIT_OUTILS:
        assert nom in par_nom, nom
        assert par_nom[nom]["inputSchema"]["type"] == "object"


def test_la_description_de_l_enregistrement_nomme_tous_les_types_d_etapes() -> None:
    description = next(t for t in META_TOOLS if t["name"] == "gateway_save_composition")["description"]
    for genre in DURABLE_STEP_TYPES:
        assert genre in description, f"« {genre} » n'est pas expliqué à qui déclare une composition"


def test_chaque_outil_dit_quand_s_en_servir_et_ce_qu_il_rend() -> None:
    for t in META_TOOLS:
        if t["name"] not in HUIT_OUTILS:
            continue
        assert len(t["description"]) > 120, t["name"]
        assert "rend" in t["description"].lower(), f"{t['name']} : ne dit pas ce qu'il rend"


def test_la_description_de_la_reprise_dit_que_la_personne_garde_les_approbations() -> None:
    description = next(t for t in META_TOOLS if t["name"] == "gateway_resume_composition")["description"]
    assert "personne" in description


# -- Activer : un nom, un seul outil ------------------------------------------------------


def composition_simple(nom: str) -> dict[str, Any]:
    return {
        "name": nom,
        "input_schema": {"type": "object", "properties": {}},
        "steps": [{"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}}],
    }


def test_deux_compositions_ne_prennent_pas_le_meme_nom_d_outil(banc) -> None:
    service, _, _ = banc
    premiere = service.create_composition(composition_simple("rapport"))
    deuxieme = service.create_composition(composition_simple("Rapport"))
    service.promote(premiere["id"])
    with pytest.raises(ValueError, match="composition_rapport"):
        service.promote(deuxieme["id"])


def test_reactiver_la_meme_composition_n_est_pas_une_collision(banc) -> None:
    service, _, _ = banc
    cree = service.create_composition(composition_simple("rapport"))
    service.promote(cree["id"])
    service.promote(cree["id"])


def test_activer_et_retirer_previennent_les_clients_que_la_liste_a_change(banc) -> None:
    service, _, _ = banc
    reveils: list[str] = []
    service.a_la_liste_des_outils_changee = lambda: reveils.append("x")
    cree = service.create_composition(composition_simple("annoncee"))
    service.promote(cree["id"])
    assert reveils == ["x"]
    service.demote(cree["id"])
    assert reveils == ["x", "x"]


def test_valider_une_definition_ecrite_comme_a_l_enregistrement_derive_les_identifiants(banc) -> None:
    """Essai réel du 19/12 : « step_id requis », alors que `save` n'en demande pas."""
    _, _, passerelle = banc
    definition = {
        "name": "sans identifiants",
        "steps": [
            {"label": "a", "tool": "x__permis", "parameters": {}},
            {"label": "b", "tool": "x__absent", "parameters": {"v": "${step_a.structured}"}},
        ],
    }
    corps, erreur = appeler(
        _gerer_validate_composition, passerelle, "gateway_validate_composition",
        autorises={"gateway_validate_composition", "x__permis"}, definition=definition,
    )
    assert not erreur
    assert not any("step_id" in p for p in corps["errors"]), corps
    assert any("x__absent" in p for p in corps["errors"]), corps


def test_valider_une_definition_dont_les_etapes_ne_sont_pas_une_liste_dit_la_forme_attendue(banc) -> None:
    _, _, passerelle = banc
    corps, erreur = appeler(
        _gerer_validate_composition, passerelle, "gateway_validate_composition",
        definition={"name": "x", "steps": {"a": 1}},
    )
    assert not erreur
    assert corps["ok"] is False
    assert any("steps" in p and "liste" in p for p in corps["errors"]), corps
