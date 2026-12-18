"""Une seule validation, appelée par chaque chemin qui écrit une composition.

Jusqu'ici le contrôle des références n'avait lieu qu'à la promotion : une
composition enregistrée avec une référence fausse n'échouait qu'au moment de la
lancer, ou de l'activer. Désormais création, modification et enregistrement par
un agent passent par le même contrôle que la promotion, et la refusent avec tous
les écarts d'un coup.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.compositions.validate import DefinitionRefusee
from mcp_gateway.db import connect


async def _aucun_outil(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": "{}"}]}


@pytest.fixture
def service(tmp_path: Path) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), _aucun_outil)


def tool(step_id: str, **parametres: Any) -> dict[str, Any]:
    return {"step_id": step_id, "type": "tool", "tool": "x__y", "parameters": parametres}


def definition(*steps: dict[str, Any], entrees: tuple[str, ...] = (), nom: str = "essai") -> dict[str, Any]:
    return {
        "name": nom,
        "description": "",
        "input_schema": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in entrees},
            "required": [],
        },
        "steps": list(steps),
    }


# ── Création ───────────────────────────────────────────────────────────────


def test_une_reference_vers_une_entree_non_declaree_est_refusee(service) -> None:
    with pytest.raises(DefinitionRefusee, match="entrée « commune » non déclarée"):
        service.create_composition(definition(tool("a", q="${input.commune}")))


def test_une_reference_vers_une_entree_declaree_est_acceptee(service) -> None:
    cree = service.create_composition(definition(tool("a", q="${input.commune}"), entrees=("commune",)))
    assert cree["name"] == "essai"


def test_un_chemin_imbrique_s_appuie_sur_l_entree_declaree(service) -> None:
    service.create_composition(definition(tool("a", q="${input.zone.nom}"), entrees=("zone",)))


def test_une_reference_vers_une_etape_posterieure_est_refusee(service) -> None:
    with pytest.raises(DefinitionRefusee, match="ordre invalide"):
        service.create_composition(definition(tool("a", q="${b.text}"), tool("b")))


def test_une_reference_vers_une_etape_inconnue_est_refusee(service) -> None:
    with pytest.raises(DefinitionRefusee, match="« fantome »"):
        service.create_composition(definition(tool("a", q="${fantome.text}")))


def test_une_reference_vers_une_etape_anterieure_est_acceptee(service) -> None:
    service.create_composition(definition(tool("a"), tool("b", q="${a.structured.id}")))


def test_le_prefixe_step_reste_accepte(service) -> None:
    service.create_composition(definition(tool("a"), tool("b", q="${step_a.text}")))


def test_une_reference_mal_ecrite_est_refusee(service) -> None:
    with pytest.raises(DefinitionRefusee, match="mal écrite"):
        service.create_composition(definition(tool("a", q="${input..x}"), entrees=("x",)))


def test_un_repli_ne_dispense_pas_de_declarer_l_entree(service) -> None:
    with pytest.raises(DefinitionRefusee, match="non déclarée"):
        service.create_composition(definition(tool("a", n="${input.n ?? 5}")))


def test_les_references_echappees_ne_sont_pas_controlees(service) -> None:
    service.create_composition(definition(tool("a", texte="prix $${input.x}")))


def test_une_variable_de_boucle_est_refusee_hors_d_une_boucle(service) -> None:
    with pytest.raises(DefinitionRefusee, match="boucle"):
        service.create_composition(definition(tool("a", q="${_item}")))


def test_now_est_accepte_partout(service) -> None:
    service.create_composition(definition(tool("a", quand="${_now}")))


def test_un_type_d_etape_inconnu_est_refuse(service) -> None:
    with pytest.raises(DefinitionRefusee, match="non supporté"):
        service.create_composition(definition({"step_id": "a", "type": "inconnu"}))


def test_tous_les_ecarts_sont_listes_d_un_coup(service) -> None:
    with pytest.raises(DefinitionRefusee) as exc:
        service.create_composition(
            definition(tool("a", q="${input.x}", r="${fantome.text}"), tool("b", s="${c.text}"), tool("c"))
        )
    assert len(exc.value.problemes) == 3


def test_le_refus_n_ecrit_rien(service) -> None:
    with pytest.raises(DefinitionRefusee):
        service.create_composition(definition(tool("a", q="${input.x}")))
    assert service.list_compositions() == []


def test_un_refus_est_une_valeur_error_pour_les_routes(service) -> None:
    """Les routes répondent 400 sur `ValueError` : le refus en est un."""
    assert issubclass(DefinitionRefusee, ValueError)


# ── Modification ───────────────────────────────────────────────────────────


def test_la_modification_applique_le_meme_controle(service) -> None:
    cree = service.create_composition(definition(tool("a")))
    with pytest.raises(DefinitionRefusee, match="non déclarée"):
        service.update_composition(cree["id"], definition(tool("a", q="${input.zzz}")))


def test_une_modification_refusee_laisse_la_definition_telle_quelle(service) -> None:
    cree = service.create_composition(definition(tool("a", q="fixe")))
    with pytest.raises(DefinitionRefusee):
        service.update_composition(cree["id"], definition(tool("a", q="${input.zzz}")))
    relue = service.get_composition(cree["id"])
    assert json.dumps(relue["definition"]).count("fixe") == 1


# ── Enregistrement par un agent ────────────────────────────────────────────


def test_un_agent_qui_cite_une_etape_inexistante_est_refuse(service) -> None:
    with pytest.raises(DefinitionRefusee, match="« absente »"):
        service.create_from_steps(
            nom="Cadrage", etapes=[{"tool": "x__y", "parameters": {"q": "${absente.text}"}}]
        )


def test_un_agent_n_a_pas_a_declarer_ses_entrees(service) -> None:
    cree = service.create_from_steps(
        nom="Cadrage", etapes=[{"tool": "x__y", "parameters": {"q": "${input.commune}"}}]
    )
    assert "commune" in cree["input_schema"]["properties"]


def test_un_agent_peut_citer_une_entree_imbriquee(service) -> None:
    cree = service.create_from_steps(
        nom="Cadrage", etapes=[{"tool": "x__y", "parameters": {"q": "${input.zone.nom}"}}]
    )
    assert "zone" in cree["input_schema"]["properties"]


# ── Promotion ──────────────────────────────────────────────────────────────


def test_un_nom_lisible_est_accepte_en_brouillon_mais_refuse_a_la_promotion(service) -> None:
    cree = service.create_from_steps(nom="Cadrage d'étude", etapes=[{"tool": "x__y"}])
    with pytest.raises(ValueError, match="Nom"):
        service.promote(cree["id"])


def test_la_promotion_controle_aussi_les_definitions_deja_enregistrees(service) -> None:
    """Une définition écrite avant ce contrôle reste refusée à l'activation."""
    ancienne = definition(tool("a", q="${input.zzz}"))
    service.db.execute(
        "INSERT INTO compositions (id, name, status, definition_json) VALUES (?, ?, ?, ?)",
        ("ancienne", "ancienne", "temporary", json.dumps({**ancienne, "status": "temporary"})),
    )
    service.db.commit()
    with pytest.raises(ValueError, match="non déclarée"):
        service.promote("ancienne")
