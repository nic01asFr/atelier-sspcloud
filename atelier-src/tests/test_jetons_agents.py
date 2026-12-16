"""Les jetons de portée `agent:<id>` (docs/vision/agents-parametres.md, §4.5).

Un jeton n'ouvre qu'un agent ; sa valeur n'est rendue qu'à l'émission. Aucune
valeur n'est affichée ici : les assertions la comparent, elles ne l'impriment pas.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from mcp_gateway import jetons_agents as J
from mcp_gateway.auth import issue_token, validate_credential
from mcp_gateway.db import connect

AGENT = "agent-bati-3d"


@pytest.fixture
def conn(tmp_path: Any) -> Any:
    base = connect(tmp_path / "g.db")
    yield base
    base.close()


def test_un_jeton_emis_designe_son_agent(conn: Any) -> None:
    valeur, fiche = J.emettre(conn, AGENT, "Script RNB")
    trouve = J.porteur(conn, valeur)
    assert trouve == J.JetonDAgent(agent=AGENT, ident=fiche["ident"], libelle="Script RNB")


def test_la_liste_ne_montre_jamais_la_valeur(conn: Any) -> None:
    valeur, fiche = J.emettre(conn, AGENT, "Script RNB")
    liste = J.lister(conn, AGENT)
    assert [j["ident"] for j in liste] == [fiche["ident"]]
    assert valeur not in repr(liste)
    assert valeur not in repr(fiche)
    assert J.lister(conn, "agent-autre") == []


def test_duree_par_defaut_trente_jours(conn: Any) -> None:
    _, fiche = J.emettre(conn, AGENT, "x")
    ligne = conn.execute("SELECT expires_at FROM oauth_tokens WHERE scope = ?", (f"agent:{AGENT}",)).fetchone()
    assert abs(ligne["expires_at"] - (time.time() + 30 * 86400)) < 60
    assert fiche["expire_le"]


@pytest.mark.parametrize("duree", [0, -1, 91, "trente"])
def test_duree_hors_bornes_refusee(conn: Any, duree: Any) -> None:
    with pytest.raises(ValueError):
        J.emettre(conn, AGENT, "x", duree)
    assert J.lister(conn, AGENT) == []


@pytest.mark.parametrize("libelle", ["", "   ", "x" * 61, "a\nb"])
def test_libelle_requis_et_borne(conn: Any, libelle: str) -> None:
    with pytest.raises(ValueError):
        J.emettre(conn, AGENT, libelle)


def test_plafond_de_jetons_vivants_par_agent(conn: Any) -> None:
    for i in range(J.PLAFOND_PAR_AGENT):
        J.emettre(conn, AGENT, f"j{i}")
    with pytest.raises(ValueError):
        J.emettre(conn, AGENT, "un de trop")
    J.emettre(conn, "agent-autre", "ailleurs")


def test_revoquer_un_par_un(conn: Any) -> None:
    v1, f1 = J.emettre(conn, AGENT, "un")
    v2, _ = J.emettre(conn, AGENT, "deux")
    assert J.revoquer(conn, AGENT, f1["ident"]) is True
    assert J.porteur(conn, v1) is None
    assert J.porteur(conn, v2) is not None
    assert J.revoquer(conn, AGENT, f1["ident"]) is False
    # L'identifiant d'un jeton ne révoque pas celui d'un autre agent.
    v3, f3 = J.emettre(conn, "agent-autre", "trois")
    assert J.revoquer(conn, AGENT, f3["ident"]) is False
    assert J.porteur(conn, v3) is not None


def test_revoquer_tout(conn: Any) -> None:
    J.emettre(conn, AGENT, "un")
    J.emettre(conn, AGENT, "deux")
    autre, _ = J.emettre(conn, "agent-autre", "trois")
    assert J.revoquer_tout(conn, AGENT) == 2
    assert J.lister(conn, AGENT) == []
    assert J.porteur(conn, autre) is not None


def test_un_jeton_expire_n_est_plus_reconnu(conn: Any) -> None:
    valeur, _ = J.emettre(conn, AGENT, "x")
    conn.execute("UPDATE oauth_tokens SET expires_at = ? WHERE scope = ?", (time.time() - 1, f"agent:{AGENT}"))
    conn.commit()
    assert J.porteur(conn, valeur) is None
    assert J.lister(conn, AGENT) == []


def test_un_jeton_d_une_autre_portee_n_est_pas_un_porteur_d_agent(conn: Any) -> None:
    assert J.porteur(conn, issue_token(conn, label="claude.ai")) is None
    assert J.porteur(conn, "") is None
    assert J.porteur(conn, "inconnu") is None


def test_un_jeton_d_agent_n_ouvre_pas_validate_credential(conn: Any) -> None:
    valeur, _ = J.emettre(conn, AGENT, "x")
    assert validate_credential(conn, valeur, "cle-maitre") is False
    assert validate_credential(conn, "cle-maitre", "cle-maitre") is True
    assert validate_credential(conn, issue_token(conn, label="claude.ai"), "cle-maitre") is True


def test_l_execution_appartient_a_son_jeton(conn: Any) -> None:
    _, fiche = J.emettre(conn, AGENT, "x")
    for run, statut in (("r1", "suspended"), ("r2", "completed"), ("r3", "running")):
        conn.execute(
            "INSERT INTO composition_runs (id, composition_id, status, state_json) VALUES (?, ?, ?, '{}')",
            (run, f"agent:{AGENT}", statut),
        )
        J.noter_l_execution(conn, run, fiche["ident"])
    conn.commit()
    assert J.a_lance(conn, fiche["ident"], "r1") is True
    assert J.a_lance(conn, "autre", "r1") is False
    assert J.a_lance(conn, fiche["ident"], "r9") is False
    assert J.en_cours(conn, fiche["ident"]) == 2
    assert J.en_cours(conn, "autre") == 0


def test_jetons_par_agent(conn: Any) -> None:
    _, un = J.emettre(conn, AGENT, "un")
    _, deux = J.emettre(conn, "agent-autre", "deux")
    issue_token(conn, label="claude.ai")
    tous = J.jetons_par_agent(conn)
    assert {k: [j["ident"] for j in v] for k, v in tous.items()} == {
        AGENT: [un["ident"]], "agent-autre": [deux["ident"]]
    }


def test_une_execution_bloquee_depuis_un_jour_ne_compte_plus(conn: Any) -> None:
    """Une exécution restée en attente (reprise perdue) ne bloque pas le jeton pour toujours."""
    _, fiche = J.emettre(conn, AGENT, "x")
    conn.execute(
        "INSERT INTO composition_runs (id, composition_id, status, state_json, created_at)"
        " VALUES ('vieux', ?, 'suspended', '{}', datetime('now', '-2 days'))",
        (f"agent:{AGENT}",),
    )
    conn.commit()
    J.noter_l_execution(conn, "vieux", fiche["ident"])
    assert J.en_cours(conn, fiche["ident"]) == 0
