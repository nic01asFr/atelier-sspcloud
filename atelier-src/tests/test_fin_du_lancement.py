"""La fin d'un lancement garde ce que le CLI en dit : raison de fin et refus (lot 1, D-09).

Enregistrer sans interpréter : sans cela, « fini » ne dit que « le processus s'est
arrêté », et aucun indicateur ne peut séparer un travail livré d'un tour avorté.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from mcp_gateway.atelier.events import parse_stream_json_line
from mcp_gateway.atelier.lancements import Lancement, fin_du_tour


def _resultat(*lignes: dict, code: int = 0) -> SimpleNamespace:
    events = [e for ligne in lignes for e in parse_stream_json_line("s1", json.dumps(ligne))]
    return SimpleNamespace(events=events, exit_code=code)


def test_la_raison_de_fin_du_cli_est_gardee_telle_quelle() -> None:
    fin = fin_du_tour(_resultat({"type": "result", "subtype": "success", "terminal_reason": "completed", "result": "ok"}))
    assert fin == {"sous_type": "success", "terminal_reason": "completed", "code_sortie": 0}


def test_sans_raison_du_cli_le_champ_est_absent_pas_invente() -> None:
    fin = fin_du_tour(_resultat({"type": "result", "subtype": "success", "result": "ok"}))
    assert "terminal_reason" not in fin and fin["sous_type"] == "success"


def test_une_fin_en_erreur_garde_aussi_sa_raison() -> None:
    fin = fin_du_tour(
        _resultat({"type": "result", "subtype": "error_max_turns", "terminal_reason": "max_turns"}, code=1)
    )
    assert fin["sous_type"] == "error_max_turns" and fin["terminal_reason"] == "max_turns" and fin["code_sortie"] == 1


def test_les_refus_gardent_le_nom_de_l_outil_jamais_ses_arguments() -> None:
    refus = [
        {"tool_name": "Bash", "tool_input": {"command": "curl -H 'Authorization: Bearer SECRET' x"}},
        {"tool_name": "Bash", "tool_input": {"command": "ls"}},
        {"tool_name": "Write", "tool_input": {"file_path": "/x"}},
    ]
    fin = fin_du_tour(_resultat({"type": "result", "subtype": "success", "permission_denials": refus}))
    assert fin["refus"] == [{"outil": "Bash", "n": 2}, {"outil": "Write", "n": 1}]
    assert "SECRET" not in json.dumps(fin) and "curl" not in json.dumps(fin)


def test_un_tour_sans_result_ne_donne_que_son_code() -> None:
    assert fin_du_tour(SimpleNamespace(events=[], exit_code=137)) == {"code_sortie": 137}
    assert fin_du_tour(SimpleNamespace(events=[])) == {}


def test_un_lancement_d_avant_se_relit_sans_ce_champ() -> None:
    ancien = {"id": "lc-1", "origine": "personne", "acteur": "x", "projet": "p", "etat": "fini"}
    assert Lancement.depuis(ancien).fin == {}
    assert Lancement.depuis({**ancien, "fin": {"terminal_reason": "completed"}}).fin == {"terminal_reason": "completed"}
