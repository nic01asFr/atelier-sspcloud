"""Le contrôle des valeurs d'entrée : partagé par les compositions et les agents paramétrés."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from mcp_gateway.compositions.entrees import EntreesInvalides, valider_les_entrees
from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect

SCHEMA = {
    "type": "object",
    "required": ["rnb"],
    "properties": {
        "rnb": {"type": "string", "pattern": "^[A-Z0-9]{12}$"},
        "echantillons": {"type": "integer", "minimum": 4, "maximum": 64, "default": 16},
        "jour": {"type": "string", "format": "date"},
        "vue": {"type": "string", "enum": ["face", "perspective"]},
    },
}


def test_des_valeurs_justes_recoivent_leurs_defauts() -> None:
    assert valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H"}) == {"rnb": "NBC3PCQMH64H", "echantillons": 16}


def test_tous_les_ecarts_sont_listes() -> None:
    with pytest.raises(EntreesInvalides) as e:
        valider_les_entrees(
            SCHEMA,
            {"rnb": "XNBC3PCQMH64H", "echantillons": 99, "vue": "dessus", "jour": "15/12/2026"},
        )
    assert len(e.value.ecarts) == 4


def test_un_obligatoire_absent_est_un_ecart() -> None:
    with pytest.raises(EntreesInvalides) as e:
        valider_les_entrees(SCHEMA, {})
    assert any("rnb" in x for x in e.value.ecarts)


def test_un_booleen_n_est_pas_un_entier() -> None:
    with pytest.raises(EntreesInvalides):
        valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H", "echantillons": True})


def test_une_chaine_de_chiffres_n_est_pas_un_entier_pour_un_agent() -> None:
    with pytest.raises(EntreesInvalides):
        valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H", "echantillons": "16"}, strict=True)


def test_une_composition_accepte_un_nombre_ecrit_en_texte() -> None:
    """Un modèle passait « 5 » pour un entier ; la composition l'acceptait."""
    assert valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H", "echantillons": "16"})["echantillons"] == 16
    with pytest.raises(EntreesInvalides):
        valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H", "echantillons": "seize"})


def test_un_motif_de_composition_se_cherche_sans_ancrage() -> None:
    """En JSON Schema, `pattern` cherche ; seul un agent exige la forme entière."""
    schema = {"type": "object", "properties": {"n": {"type": "string", "pattern": "[0-9]+"}}}
    assert valider_les_entrees(schema, {"n": "abc123"}) == {"n": "abc123"}
    with pytest.raises(EntreesInvalides):
        valider_les_entrees(schema, {"n": "abc123"}, strict=True)


def test_sans_proprietes_un_inconnu_est_refuse_si_demande() -> None:
    with pytest.raises(EntreesInvalides) as e:
        valider_les_entrees({}, {"rnb": "x"}, inconnus_refuses=True)
    assert any("rnb" in x for x in e.value.ecarts)


def test_une_date_impossible_est_refusee() -> None:
    with pytest.raises(EntreesInvalides):
        valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H", "jour": "2026-02-30"})


def test_un_champ_inconnu_est_refuse_si_demande() -> None:
    with pytest.raises(EntreesInvalides):
        valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H", "autre": 1}, inconnus_refuses=True)
    assert "autre" in valider_les_entrees(SCHEMA, {"rnb": "NBC3PCQMH64H", "autre": 1})


def test_des_valeurs_qui_ne_sont_pas_un_objet_sont_refusees() -> None:
    with pytest.raises(EntreesInvalides):
        valider_les_entrees(SCHEMA, ["NBC3PCQMH64H"])


def test_un_schema_sans_proprietes_accepte_tout() -> None:
    assert valider_les_entrees({"type": "object", "properties": {}}, {"x": 1}) == {"x": 1}
    assert valider_les_entrees({}, {"x": 1}) == {"x": 1}


def test_une_composition_aux_entrees_fausses_ne_joue_aucune_etape(tmp_path) -> None:
    db = connect(tmp_path / "g.db")
    appels: list[str] = []

    async def faux_appel(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        appels.append(nom)
        return {"text": "ok"}

    service = CompositionService(db, faux_appel)
    comp = service.create_composition(
        {"name": "c", "input_schema": SCHEMA, "steps": [{"step_id": "a", "tool": "x"}]}
    )
    with pytest.raises(EntreesInvalides):
        asyncio.run(service.execute(comp["id"], {"rnb": "court"}))
    assert appels == []
    assert db.execute("SELECT COUNT(*) FROM composition_runs").fetchone()[0] == 0


def test_la_route_rend_400_sur_des_entrees_fausses(atelier, cle_du_proprietaire, tmp_path) -> None:
    async def faux_appel(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"text": "ok"}

    service = CompositionService(connect(tmp_path / "g.db"), faux_appel)
    atelier.app.state.compositions = service
    comp = service.create_composition(
        {"name": "c", "input_schema": SCHEMA, "steps": [{"step_id": "a", "tool": "x"}]}
    )
    r = atelier.post(
        f"/v1/compositions/{comp['id']}/execute",
        headers={"Authorization": f"Bearer {cle_du_proprietaire}"},
        json={"inputs": {"rnb": "court"}},
    )
    assert r.status_code == 400, r.text
    assert "rnb" in r.text
