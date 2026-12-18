"""Les conditions d'une composition : `done_when`, `failed_when`, et plus tard `when`.

Une condition lit un chemin dans une valeur et la compare. Une valeur absente
n'est jamais une erreur : elle rend « faux » (sauf pour `exists`), car on
interroge souvent un statut avant qu'il porte le champ attendu.
"""

from __future__ import annotations

import pytest

from mcp_gateway.compositions.conditions import ConditionInvalide, evaluer, problemes_de


RACINE = {
    "structured": {"state": "running", "progress": 0.4, "files": ["a.png", "b.png"], "meta": {"gpu": True}},
    "text": "ok",
}


@pytest.mark.parametrize(
    "condition, attendu",
    [
        ({"path": "structured.state", "equals": "running"}, True),
        ({"path": "structured.state", "equals": "done"}, False),
        ({"path": "structured.state", "in": ["running", "queued"]}, True),
        ({"path": "structured.state", "in": ["done"]}, False),
        ({"path": "structured.progress", "lt": 0.5}, True),
        ({"path": "structured.progress", "lt": 0.4}, False),
        ({"path": "structured.progress", "lte": 0.4}, True),
        ({"path": "structured.progress", "gt": 0.3}, True),
        ({"path": "structured.progress", "gte": 0.5}, False),
        ({"path": "structured.files[1]", "equals": "b.png"}, True),
        ({"path": "structured.meta.gpu", "equals": True}, True),
        ({"path": "structured.meta.gpu", "exists": True}, True),
        ({"path": "structured.meta.cpu", "exists": True}, False),
        ({"path": "structured.meta.cpu", "exists": False}, True),
        ({"not": {"path": "structured.state", "equals": "done"}}, True),
        ({"not": {"path": "structured.state", "equals": "running"}}, False),
    ],
)
def test_les_operateurs(condition, attendu):
    assert evaluer(condition, RACINE) is attendu


def test_un_chemin_absent_rend_faux_sans_lever():
    assert evaluer({"path": "structured.absent", "equals": 1}, RACINE) is False
    assert evaluer({"path": "structured.files[9]", "equals": "x"}, RACINE) is False
    assert evaluer({"path": "structured.absent", "lt": 1}, RACINE) is False


def test_comparer_un_texte_a_un_nombre_rend_faux():
    assert evaluer({"path": "structured.state", "lt": 3}, RACINE) is False


def test_un_booleen_n_est_pas_un_nombre():
    assert evaluer({"path": "structured.meta.gpu", "gt": 0}, RACINE) is False


def test_une_racine_non_structuree_rend_faux():
    assert evaluer({"path": "structured.state", "equals": "x"}, {"text": "ok"}) is False
    assert evaluer({"path": "structured.state", "equals": "x"}, None) is False


@pytest.mark.parametrize(
    "condition, extrait",
    [
        ("done", "objet"),
        ({}, "chemin"),
        ({"path": "a"}, "opérateur"),
        ({"path": "a", "equals": 1, "lt": 2}, "un seul opérateur"),
        ({"path": "a", "voisin_de": 1}, "voisin_de"),
        ({"path": "a", "in": "pas une liste"}, "liste"),
        ({"path": "a", "lt": "texte"}, "nombre"),
        ({"path": "a", "exists": "oui"}, "booléen"),
        ({"not": "x"}, "condition"),
        ({"path": "", "equals": 1}, "chemin"),
    ],
)
def test_une_condition_mal_formee_est_decrite(condition, extrait):
    problemes = problemes_de(condition)
    assert problemes and any(extrait in p for p in problemes), problemes


def test_une_condition_correcte_n_a_aucun_probleme():
    assert problemes_de({"path": "structured.state", "in": ["done"]}) == []
    assert problemes_de({"not": {"path": "x", "exists": True}}) == []


def test_evaluer_refuse_une_condition_mal_formee():
    with pytest.raises(ConditionInvalide):
        evaluer({"path": "a"}, RACINE)
