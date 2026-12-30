"""Une demande endormie se règle une seule fois, et le flux le dit comme pour une demande vive."""

from __future__ import annotations

import contextlib
import threading
from pathlib import Path
from typing import Any, Iterator

import pytest
from banc_acces import Banc, HarnaisTenu, attendre, demande, servir

from mcp_gateway.atelier.config import AtelierSettings


@pytest.fixture()
def banc(reglages: AtelierSettings, tmp_path: Path) -> Iterator[Banc]:
    yield from servir(reglages, HarnaisTenu(tmp_path / "decisions"))


def _endormir(banc: Banc, **champs: Any) -> None:
    """Une demande née d'une phrase dite, dans une conversation en mode libre."""
    banc.store.patch(banc.sid, permission_mode="bypassPermissions")
    banc.harnais.decisions.deposer_en_veille(demande(banc.sid, **champs))
    rec = banc.store.get(banc.sid)
    rec.en_attente_de = "demande-1"
    rec.demandes_dites = ["demande-1"]
    banc.store.save(rec)


def _repondre(banc: Banc, **corps: Any) -> Any:
    return banc.client.post("/v1/decisions/demande-1", headers=banc.cle, json=corps)


@pytest.mark.parametrize(
    ("corps", "cause"),
    [
        ({"decision": "allow"}, "allow"),
        ({"decision": "deny"}, "deny"),
        ({"decision": "deny", "reprendre": False}, "deny"),
    ],
)
def test_le_flux_dit_qu_une_demande_endormie_est_reglee(banc: Banc, corps: dict[str, Any], cause: str) -> None:
    _endormir(banc)
    flux = banc.suivre()
    assert _repondre(banc, **corps).status_code == 200
    attendre(lambda: flux.de("decision_rendue"))
    banc.libre()
    (rendue,) = flux.de("decision_rendue")
    assert (rendue["tool_id"], rendue["tool"], rendue["cause"]) == ("demande-1", "Bash", cause)


def test_le_flux_dit_ce_qui_a_ete_repondu_a_une_question(banc: Banc) -> None:
    question = {"questions": [{"question": "Quel bois ?", "options": [{"label": "Chêne"}]}]}
    _endormir(banc, outil="AskUserQuestion", genre="question", arguments=question)
    flux = banc.suivre()
    assert _repondre(banc, decision="allow", reponses=[["Chêne"]]).status_code == 200
    attendre(lambda: flux.de("decision_rendue"))
    assert "Chêne" in flux.de("decision_rendue")[0]["text"]


def test_le_flux_dit_qu_une_demande_endormie_est_retiree(banc: Banc) -> None:
    _endormir(banc)
    flux = banc.suivre()
    banc.client.post(f"/v1/sessions/{banc.sid}/interrupt", headers=banc.cle)
    attendre(lambda: flux.de("decision_rendue"))
    (rendue,) = flux.de("decision_rendue")
    assert (rendue["tool_id"], rendue["cause"]) == ("demande-1", "abandonnee")


def test_deux_reponses_a_la_fois_une_seule_compte(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    """L'écran et la notification répondent ensemble : la seconde relancerait le travail en mode libre."""
    _endormir(banc)
    croisement = threading.Barrier(2)
    lire, passes = banc.harnais.decisions.demande_tracee, set()

    def lire_ensemble(request_id: str) -> Any:
        rendu = lire(request_id)
        if threading.get_ident() not in passes:
            passes.add(threading.get_ident())
            # L'autre ne vient jamais si les réponses se suivent : la barrière cède.
            with contextlib.suppress(threading.BrokenBarrierError):
                croisement.wait(2)
        return rendu

    monkeypatch.setattr(banc.harnais.decisions, "demande_tracee", lire_ensemble)
    rendus: list[Any] = []
    choix = [{"decision": "deny"}, {"decision": "deny"}]
    fils = [threading.Thread(target=lambda c=c: rendus.append(_repondre(banc, **c))) for c in choix]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join(20)
    attendre(lambda: banc.harnais.appels)
    banc.libre()
    assert sorted(r.status_code for r in rendus) == [200, 404]
    assert [a["permission_mode"] for a in banc.harnais.appels] == ["default"]


def test_une_reponse_qui_suit_le_reglement_ne_relance_rien(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lue vive, la demande est close par son tour avant que la réponse n'arrive."""
    banc.harnais.decisions.poser(demande(banc.sid))
    lire = banc.harnais.decisions.demande

    def lire_puis_clore(request_id: str) -> Any:
        rendu = lire(request_id)
        banc.harnais.decisions.clore(request_id)
        return rendu

    monkeypatch.setattr(banc.harnais.decisions, "demande", lire_puis_clore)
    assert _repondre(banc, decision="allow").status_code == 404
    assert banc.store.attendre_la_fin_du_tour(banc.sid, 5) and banc.harnais.appels == []
