"""La chronologie d'un run : ce qui s'est passé, dans l'ordre, étape par étape.

Jusqu'ici un run ne laissait que son dernier état : on savait où il en était,
pas ce qu'il avait fait, ni combien de temps chaque étape avait pris.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.compositions.service import CompositionService
from mcp_gateway.db import connect


class Outils:
    def __init__(self, reponses: dict[str, Any] | None = None, echecs: set[str] | None = None) -> None:
        self.reponses = reponses or {}
        self.echecs = echecs or set()
        self.appels: list[str] = []

    async def __call__(self, nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.appels.append(nom)
        await asyncio.sleep(0.01)
        if nom in self.echecs:
            return {"isError": True, "content": [{"type": "text", "text": "panne simulée"}]}
        corps = self.reponses.get(nom, {"ok": True})
        return {"content": [{"type": "text", "text": json.dumps(corps)}]}


@pytest.fixture
def service(tmp_path: Path) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), Outils())


def faire(tmp_path: Path, outils: Outils) -> CompositionService:
    return CompositionService(connect(tmp_path / "g.db"), outils)


def deux_outils() -> dict[str, Any]:
    return {
        "name": "deux",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}},
            {"step_id": "b", "type": "tool", "tool": "x__b", "parameters": {}},
        ],
    }


def avec_pause() -> dict[str, Any]:
    return {
        "name": "pause",
        "input_schema": {"type": "object", "properties": {}},
        "steps": [
            {"step_id": "a", "type": "tool", "tool": "x__a", "parameters": {}},
            {
                "step_id": "q",
                "type": "elicit",
                "elicit": {"message": "Ok ?", "schema": {"type": "object", "properties": {}}},
            },
            {"step_id": "b", "type": "tool", "tool": "x__b", "parameters": {}},
        ],
    }


def genres(service: CompositionService, run_id: str) -> list[tuple[str | None, str]]:
    return [(e["step_id"], e["kind"]) for e in service.evenements(run_id)]


# ── Schéma ─────────────────────────────────────────────────────────────────


def test_la_base_a_la_table_des_evenements_et_les_colonnes_de_suivi(service) -> None:
    colonnes = {c[1] for c in service.db.execute("PRAGMA table_info(composition_runs)")}
    assert {"parent_run_id", "launched_by", "finished_at"} <= colonnes
    evenements = {c[1] for c in service.db.execute("PRAGMA table_info(composition_run_events)")}
    assert {"run_id", "seq", "step_id", "kind", "at", "duration_ms", "detail_json"} <= evenements


# ── Déroulé ────────────────────────────────────────────────────────────────


def test_un_run_reussi_laisse_sa_chronologie(service) -> None:
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))

    assert genres(service, run["run_id"]) == [
        (None, "run_started"),
        ("a", "step_started"),
        ("a", "step_succeeded"),
        ("b", "step_started"),
        ("b", "step_succeeded"),
        (None, "run_completed"),
    ]


def test_les_evenements_sont_numerotes_dans_l_ordre(service) -> None:
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))

    assert [e["seq"] for e in service.evenements(run["run_id"])] == [1, 2, 3, 4, 5, 6]


def test_une_etape_terminee_porte_sa_duree(service) -> None:
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))

    fin_de_a = next(e for e in service.evenements(run["run_id"]) if e["kind"] == "step_succeeded")
    assert isinstance(fin_de_a["duration_ms"], int) and fin_de_a["duration_ms"] >= 0


def test_une_etape_en_echec_dit_pourquoi(tmp_path) -> None:
    service = faire(tmp_path, Outils(echecs={"x__a"}))
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))

    assert genres(service, run["run_id"]) == [
        (None, "run_started"),
        ("a", "step_started"),
        ("a", "step_failed"),
        (None, "run_failed"),
    ]
    echec = next(e for e in service.evenements(run["run_id"]) if e["kind"] == "step_failed")
    assert "panne simulée" in echec["detail"]["erreur"]


def test_une_pause_puis_sa_reprise_s_enchainent(service) -> None:
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))
    asyncio.run(service.resume(run["run_id"], {}))

    assert genres(service, run["run_id"]) == [
        (None, "run_started"),
        ("a", "step_started"),
        ("a", "step_succeeded"),
        ("q", "step_started"),
        ("q", "step_suspended"),
        (None, "run_suspended"),
        ("q", "step_resumed"),
        ("b", "step_started"),
        ("b", "step_succeeded"),
        (None, "run_completed"),
    ]


def test_l_abandon_est_consigne(service) -> None:
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))
    service.abandon_run(run["run_id"], "plus utile")

    dernier = service.evenements(run["run_id"])[-1]
    assert dernier["kind"] == "run_abandoned"
    assert dernier["detail"]["raison"] == "plus utile"


def test_un_run_termine_a_une_date_de_fin(service) -> None:
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))
    ligne = service.get_run(run["run_id"])
    assert ligne["finished_at"]


def test_un_run_en_attente_n_a_pas_de_date_de_fin(service) -> None:
    cree = service.create_composition(avec_pause())
    run = asyncio.run(service.execute(cree["id"], {}))
    assert service.get_run(run["run_id"])["finished_at"] is None


def test_un_essai_sans_enregistrement_ne_laisse_aucun_evenement(service) -> None:
    cree = service.create_composition(deux_outils())
    asyncio.run(service.execute(cree["id"], {}, persist=False))
    assert service.db.execute("SELECT COUNT(*) FROM composition_run_events").fetchone()[0] == 0


# ── Contenu ────────────────────────────────────────────────────────────────


def test_le_resultat_d_une_etape_est_consigne(tmp_path) -> None:
    service = faire(tmp_path, Outils(reponses={"x__a": {"commune": "Lille"}}))
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))

    fin = next(e for e in service.evenements(run["run_id"]) if e["kind"] == "step_succeeded")
    assert fin["detail"]["tool"] == "x__a"
    assert fin["detail"]["resultat"]["structured"] == {"commune": "Lille"}


def test_les_secrets_d_un_resultat_ne_sont_pas_consignes(tmp_path) -> None:
    service = faire(
        tmp_path,
        Outils(reponses={"x__a": {"api_key": "sk-tres-secret", "imbrique": {"Authorization": "Bearer zzz"}, "ok": 1}}),
    )
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))

    brut = json.dumps(service.evenements(run["run_id"]))
    assert "sk-tres-secret" not in brut and "Bearer zzz" not in brut
    assert '"ok": 1' in brut


def test_un_resultat_volumineux_est_tronque(tmp_path) -> None:
    service = faire(tmp_path, Outils(reponses={"x__a": {"texte": "x" * 200_000}}))
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))

    ligne = service.db.execute(
        "SELECT LENGTH(detail_json) AS n FROM composition_run_events WHERE kind = 'step_succeeded' ORDER BY seq LIMIT 1"
    ).fetchone()
    assert ligne["n"] <= 70_000
    fin = next(e for e in service.evenements(run["run_id"]) if e["kind"] == "step_succeeded")
    assert fin["detail"]["resultat"]["tronque"] is True


def test_les_parametres_envoyes_ne_sont_pas_consignes(tmp_path) -> None:
    """Ils peuvent porter un secret résolu ; seules les clés servent à comprendre l'appel."""
    service = faire(tmp_path, Outils())
    definition = deux_outils()
    definition["steps"][0]["parameters"] = {"mot_de_passe": "hunter2", "commune": "Lille"}
    cree = service.create_composition(definition)
    run = asyncio.run(service.execute(cree["id"], {}))

    debut = next(e for e in service.evenements(run["run_id"]) if e["kind"] == "step_started")
    assert debut["detail"]["parametres"] == ["commune", "mot_de_passe"]
    assert "hunter2" not in json.dumps(service.evenements(run["run_id"]))


# ── Lecture ────────────────────────────────────────────────────────────────


def test_un_run_inconnu_n_a_pas_d_evenements(service) -> None:
    assert service.evenements("inconnu") == []


def test_supprimer_la_composition_supprime_la_chronologie(service) -> None:
    cree = service.create_composition(deux_outils())
    run = asyncio.run(service.execute(cree["id"], {}))
    service.delete_composition(cree["id"])
    assert service.evenements(run["run_id"]) == []
