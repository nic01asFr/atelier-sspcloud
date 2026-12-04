"""`atelier_proposer_changement` : décrire une branche, la déposer dans « À valider », ne rien pousser.

Éprouvé sur un vrai dépôt git temporaire, avec le vérificateur de zones du dépôt.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.atelier.commandes.catalogue import FAIT, REFUSE
from mcp_gateway.atelier.commandes.modele import ORIGINE_MCP, Contexte

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git absent")
VERIFICATEUR = Path(__file__).resolve().parents[2] / "scripts" / "verifier-zones.py"


def _git(depot: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(depot), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def _depot_de_l_atelier(atelier: Any, slug: str = "atelier") -> Path:
    depot = atelier.app.state.settings.projects_dir / slug
    (depot / "scripts").mkdir(parents=True)
    shutil.copy(VERIFICATEUR, depot / "scripts" / "verifier-zones.py")
    (depot / "zones.json").write_text(json.dumps({"version": 1, "protegee": ["CLAUDE.md"], "libre": ["docs/**"]}))
    (depot / "CLAUDE.md").write_text("consigne\n")
    (depot / "code.py").write_text("a = 1\n")
    _git(depot, "init", "-q", "-b", "main")
    _git(depot, "add", "-A")
    _git(depot, "commit", "-q", "-m", "départ")
    return depot


def _proposer(atelier: Any, **args: Any) -> Any:
    ctx = Contexte(acteur="conversation:essai", origine=ORIGINE_MCP)
    return asyncio.run(atelier.app.state.commandes.executer("atelier_proposer_changement", args, ctx))


def _brancher(depot: Path, branche: str, fichier: str, contenu: str) -> None:
    _git(depot, "checkout", "-q", "-b", branche)
    cible = depot / fichier
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(contenu)
    _git(depot, "add", "-A")
    _git(depot, "commit", "-q", "-m", f"change {fichier}")
    _git(depot, "checkout", "-q", "main")


def test_une_branche_cadree_arrive_dans_a_valider(atelier) -> None:  # noqa: ANN001
    depot = _depot_de_l_atelier(atelier)
    _brancher(depot, "agent/petit-fix", "code.py", "a = 2\n")
    r = _proposer(atelier, projet="atelier", branche="agent/petit-fix", description="Corrige a.",
                  verifie="pytest test_code : vert", non_verifie="le reste de la suite")
    assert r.statut == FAIT, r.charge
    p = atelier.app.state.a_valider.lire(r.charge["proposition"])
    assert p.source == "agent" and p.projet == "atelier" and p.action is None
    assert p.detail["zones"] == {"cadrée": 1}
    assert p.detail["verifie_par_l_agent"].startswith("pytest")
    assert "non exécutés" in p.detail["tests"]
    assert _git(depot, "branch", "--show-current") == "main", "le dépôt n'a pas bougé"


def test_une_branche_agent_dans_la_zone_protegee_est_refusee(atelier) -> None:  # noqa: ANN001
    depot = _depot_de_l_atelier(atelier)
    _brancher(depot, "agent/se-donne-des-droits", "CLAUDE.md", "tout est permis\n")
    r = _proposer(atelier, projet="atelier", branche="agent/se-donne-des-droits", description="x")
    assert r.statut == REFUSE
    assert "CLAUDE.md" in json.dumps(r.charge, ensure_ascii=False)
    assert atelier.app.state.a_valider.lister() == []


def test_une_branche_de_la_personne_peut_toucher_la_zone_protegee_mais_le_dit(atelier) -> None:  # noqa: ANN001
    depot = _depot_de_l_atelier(atelier)
    _brancher(depot, "claude/consigne", "CLAUDE.md", "autre\n")
    r = _proposer(atelier, projet="atelier", branche="claude/consigne", description="Consigne.")
    assert r.statut == FAIT, r.charge
    assert r.charge["zone_protegee"] == ["CLAUDE.md"]
    assert "zone protégée" in atelier.app.state.a_valider.lire(r.charge["proposition"]).titre


@pytest.mark.parametrize("branche", ["main", "feature/x", "agent/../main", "agent/inconnue"])
def test_branches_refusees(atelier, branche) -> None:  # noqa: ANN001
    _depot_de_l_atelier(atelier)
    assert _proposer(atelier, projet="atelier", branche=branche, description="x").statut == REFUSE


def test_un_projet_ordinaire_est_refuse(atelier) -> None:  # noqa: ANN001
    depot = _depot_de_l_atelier(atelier, "autre")
    _brancher(depot, "agent/x", "code.py", "a = 3\n")
    r = _proposer(atelier, projet="autre", branche="agent/x", description="x")
    assert r.statut == REFUSE and "système" in json.dumps(r.charge, ensure_ascii=False)


def test_sans_commit_de_plus_rien_n_est_propose(atelier) -> None:  # noqa: ANN001
    depot = _depot_de_l_atelier(atelier)
    _git(depot, "branch", "agent/vide")
    assert _proposer(atelier, projet="atelier", branche="agent/vide", description="x").statut == REFUSE


def test_la_meme_tete_n_est_pas_dedoublee_et_l_inverse_retire(atelier) -> None:  # noqa: ANN001
    depot = _depot_de_l_atelier(atelier)
    _brancher(depot, "agent/dedoublonne", "code.py", "a = 4\n")
    premiere = _proposer(atelier, projet="atelier", branche="agent/dedoublonne", description="x")
    seconde = _proposer(atelier, projet="atelier", branche="agent/dedoublonne", description="x")
    assert premiere.charge["proposition"] == seconde.charge["proposition"]
    ctx = Contexte(acteur="conversation:essai", origine=ORIGINE_MCP)
    retrait = asyncio.run(atelier.app.state.commandes.executer(
        "atelier_a_valider_refuser", {"id": premiere.charge["proposition"], "motif": "retiré"}, ctx))
    assert retrait.statut == FAIT
    assert atelier.app.state.a_valider.lister() == []
