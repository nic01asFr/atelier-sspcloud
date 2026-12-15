"""La fin d'un lancement garde ce que le CLI en dit : raison de fin et refus (lot 1, D-09).

Enregistrer sans interpréter : sans cela, « fini » ne dit que « le processus s'est
arrêté », et aucun indicateur ne peut séparer un travail livré d'un tour avorté.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from mcp_gateway.atelier.events import parse_stream_json_line
from mcp_gateway.atelier.lancements import Lancement, ecart_de_modele, fin_du_tour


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


def test_les_mesures_du_result_sont_gardees_quand_le_cli_les_donne() -> None:
    result = {
        "type": "result",
        "subtype": "success",
        "terminal_reason": "completed",
        "duration_ms": 3246,
        "duration_api_ms": 2697,
        "num_turns": 1,
        "total_cost_usd": 0.13857,
        "usage": {"input_tokens": 27514, "output_tokens": 40, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
        "modelUsage": {"qwen3-6-35b-moe": {"inputTokens": 27514}},
        "api_error_status": None,
    }
    fin = fin_du_tour(_resultat(result))
    assert fin["duree_ms"] == 3246 and fin["duree_api_ms"] == 2697 and fin["tours"] == 1
    assert fin["cout_usd"] == 0.13857
    assert fin["jetons"] == {"entree": 27514, "sortie": 40, "cache_lu": 0, "cache_cree": 0}
    assert fin["modeles"] == ["qwen3-6-35b-moe"]
    assert "erreur_api" not in fin


def test_un_cache_lu_a_zero_est_garde_comme_un_zero_pas_comme_une_absence() -> None:
    """Le défaut D-41 (préfixe jamais en cache) se lit « cache_lu: 0 » : une absence ne dirait rien."""
    fin = fin_du_tour(_resultat({"type": "result", "subtype": "success", "usage": {"cache_read_input_tokens": 0}}))
    assert fin["jetons"] == {"cache_lu": 0}


def test_des_mesures_mal_formees_ne_cassent_rien_et_ne_sont_pas_inventees() -> None:
    result = {
        "type": "result",
        "subtype": "success",
        "duration_ms": "long",
        "num_turns": True,
        "total_cost_usd": "gratuit",
        "usage": "beaucoup",
        "modelUsage": [],
    }
    fin = fin_du_tour(_resultat(result))
    assert fin == {"sous_type": "success", "code_sortie": 0}


def test_une_erreur_de_l_api_est_gardee_en_texte_court() -> None:
    fin = fin_du_tour(_resultat({"type": "result", "subtype": "error_during_execution", "is_error": True, "api_error_status": 529}))
    assert fin["erreur_api"] == "529"


def test_les_mesures_ne_gardent_aucun_contenu() -> None:
    """Ni le texte de la réponse ni les arguments d'outils : seulement des nombres et des noms de modèles."""
    result = {"type": "result", "subtype": "success", "result": "SECRET", "usage": {"input_tokens": 5}}
    assert "SECRET" not in json.dumps(fin_du_tour(_resultat(result)))


def test_un_modele_remplace_est_signale() -> None:
    """Mesuré le 15/12 : un lancement demandé sur qwen4-35b-moe a tourné entier
    sur qwen3-8-27b (repli silencieux du CLI), sans que rien ne le dise."""
    assert ecart_de_modele("qwen3-vl", {"modeles": ["qwen3-8-27b"]}) == "modèle demandé qwen3-vl, servi qwen3-8-27b"
    assert ecart_de_modele("qwen3-vl", {"modeles": ["qwen3-vl"]}) == ""
    assert ecart_de_modele("qwen3-vl", {"modeles": ["qwen3-vl", "qwen3-8-27b"]}) == ""
    assert ecart_de_modele("claude-ssp-qwen3-vl", {"modeles": ["qwen3-vl"]}) == ""
    assert ecart_de_modele("sonnet", {"modeles": ["qwen3-8-27b"]}) == ""
    assert ecart_de_modele("", {"modeles": ["qwen3-8-27b"]}) == ""
    assert ecart_de_modele("qwen3-vl", {}) == ""


def test_le_modele_demande_est_garde_dans_le_lancement() -> None:
    ancien = {"id": "lc-1", "origine": "personne", "acteur": "x", "projet": "p", "etat": "fini"}
    assert Lancement.depuis(ancien).modele == ""
    assert Lancement.depuis({**ancien, "modele": "qwen4-35b-moe"}).modele == "qwen4-35b-moe"
