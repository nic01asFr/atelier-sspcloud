"""`atelier_suivi_atelier` : lecture seule, défauts triés, gestes écrits mais jamais passés."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.atelier.commandes.catalogue import FAIT, REFUSE
from mcp_gateway.atelier.commandes.modele import ORIGINE_MCP, Contexte
from mcp_gateway.atelier.commandes.suivi_atelier import lire_les_defauts

REGISTRE = """# Registre

### Permissions
- **D-01 (C) — Permission sans réponse.** *Corrigé par la veille.*
  Preuves : x.
- **D-02 (m) — Un détail.** Statut : à faire.
- **D-03 (G) — Un défaut grave sans correction.** Zone : `a.py`.

## 5. Déjà corrigés
- **D-99 (C) — Ancien.** Corrigé.
"""


def _suivre(atelier: Any, **args: Any) -> Any:
    ctx = Contexte(acteur="conversation:essai", origine=ORIGINE_MCP)
    return asyncio.run(atelier.app.state.commandes.executer("atelier_suivi_atelier", args, ctx))


def test_les_defauts_sont_lus_et_tries(tmp_path: Path) -> None:
    (tmp_path / "docs" / "vision").mkdir(parents=True)
    (tmp_path / "docs" / "vision" / "registre-des-defauts.md").write_text(REGISTRE, encoding="utf-8")
    defauts = lire_les_defauts(tmp_path)
    assert [d["id"] for d in defauts] == ["D-01", "D-99", "D-03", "D-02"]
    par_id = {d["id"]: d for d in defauts}
    assert par_id["D-01"]["corrige_annonce"] and not par_id["D-03"]["corrige_annonce"]
    assert lire_les_defauts(tmp_path / "absent") == []


def test_sans_projet_systeme_le_suivi_refuse(atelier) -> None:  # noqa: ANN001
    assert _suivre(atelier).statut == REFUSE


@pytest.mark.skipif(shutil.which("git") is None, reason="git absent")
def test_le_suivi_donne_les_gestes_sans_rien_lancer(atelier) -> None:  # noqa: ANN001
    depot = atelier.app.state.settings.projects_dir / "atelier"
    (depot / "docs" / "vision").mkdir(parents=True)
    (depot / "docs" / "vision" / "registre-des-defauts.md").write_text(REGISTRE, encoding="utf-8")
    git = lambda *a: subprocess.run(["git", "-C", str(depot), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                                    check=True, capture_output=True)
    git("init", "-q", "-b", "main"); git("add", "-A"); git("commit", "-q", "-m", "départ")
    git("checkout", "-q", "-b", "agent/en-cours")
    (depot / "x.txt").write_text("x"); git("add", "-A"); git("commit", "-q", "-m", "x")
    git("checkout", "-q", "main")

    r = _suivre(atelier)
    assert r.statut == FAIT, r.charge
    c = r.charge
    assert c["projet"] == "atelier"
    assert c["branches_a_proposer"] == [{"branche": "agent/en-cours", "commits": 1}]
    assert c["defauts"]["sans_correction_annoncee"] == 2
    gestes = {d["id"]: d["gestes"][0] for d in c["defauts"]["liste"]}
    assert gestes["D-03"]["geste"] == "corriger" and gestes["D-03"]["arguments"]["branche"] == "agent/d-03"
    assert gestes["D-01"]["geste"] == "rouvrir" and gestes["D-01"]["arguments"]["mode"] == "plan"
    assert atelier.app.state.lancements.lister(projet="atelier") == [], "rien n'a été lancé"


def test_les_mesures_ne_comptent_que_ce_qui_est_enregistre() -> None:
    from types import SimpleNamespace as L

    from mcp_gateway.atelier.commandes.suivi_atelier import mesures_des_lancements

    liste = [
        L(fin={"sous_type": "success", "duree_ms": 4000, "cout_usd": 0.1, "refus": {"Bash": 2}}),
        L(fin={"sous_type": "error_max_turns", "duree_ms": 8000}),
        L(fin={}),
    ]
    m = mesures_des_lancements(liste)
    assert m == {"lancements_avec_fin": 2, "sur": 3, "par_fin": {"success": 1, "error_max_turns": 1},
                 "duree_moyenne_s": 6.0, "cout_usd_total": 0.1, "refus_par_outil": {"Bash": 2}}
    assert mesures_des_lancements([L(fin={})]) == {"lancements_avec_fin": 0, "sur": 1, "par_fin": {}}


def test_le_suivi_montre_les_signalements_nouveaux(atelier) -> None:  # noqa: ANN001
    (atelier.app.state.settings.projects_dir / "atelier").mkdir(parents=True)
    assert _suivre(atelier).charge["signalements"] == {"nouvelles": 0, "liste": []}
    registre = atelier.app.state.signalements
    for i in range(14):
        fiche, _ = registre.signaler(
            genre="bug", resume=f"Problème {'abcdefghijklmn'[i] * 6}", attendu="a", obtenu="b", outil=f"outil-{i}"
        )
    registre.ecarter(fiche.id, "voulu")
    vus = _suivre(atelier).charge["signalements"]
    assert vus["nouvelles"] == 13 and len(vus["liste"]) == 12
    assert fiche.id not in [s["id"] for s in vus["liste"]]
    assert set(vus["liste"][0]) >= {"id", "genre", "resume", "outil", "bloquant", "total", "creee_le"}
    assert "occurrences" not in vus["liste"][0]
