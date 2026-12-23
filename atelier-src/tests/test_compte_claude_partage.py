"""Changer de modèle garde la conversation et ses outils.

Le compte Claude a son dossier de configuration à part, pour ses identifiants.
Tant qu'il était seul avec eux, une conversation commencée sur un autre modèle
répondait « No conversation found », et le tour perdait permissions, hooks de
garde, CLAUDE.md et skills.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

from mcp_gateway.atelier.abonnement import dossier_de_configuration
from mcp_gateway.atelier.claude_home import sync_claude_home
from mcp_gateway.atelier.config import AtelierSettings


def _liens_possibles() -> bool:
    with tempfile.TemporaryDirectory() as racine:
        try:
            os.symlink(racine, Path(racine) / "lien", target_is_directory=True)
        except OSError:
            return False
    return True


pytestmark = pytest.mark.skipif(not _liens_possibles(), reason="liens symboliques refusés sur ce poste")


def _ecrire(chemin: Path, texte: str) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    return chemin


def _compte(reglages: AtelierSettings) -> Path:
    dossier = dossier_de_configuration(reglages)
    _ecrire(dossier / ".credentials.json", "{}")
    return dossier


def test_une_conversation_commencee_ailleurs_se_reprend_avec_claude(reglages: AtelierSettings) -> None:
    compte = _compte(reglages)
    _ecrire(Path.home() / ".claude" / "projects" / "p" / "c1.jsonl", "tour un\n")

    sync_claude_home(reglages)

    assert (compte / "projects" / "p" / "c1.jsonl").read_text(encoding="utf-8") == "tour un\n"


def test_ce_que_claude_ecrit_revient_aux_autres_modeles_et_sur_le_volume(reglages: AtelierSettings) -> None:
    compte = _compte(reglages)
    sync_claude_home(reglages)
    _ecrire(compte / "projects" / "p" / "c2.jsonl", "tour claude\n")

    sync_claude_home(reglages)

    assert (Path.home() / ".claude" / "projects" / "p" / "c2.jsonl").is_file()
    assert (reglages.work_dir / ".claude" / "projects" / "p" / "c2.jsonl").is_file()


def test_les_conversations_deja_faites_avec_claude_sont_gardees(reglages: AtelierSettings) -> None:
    compte = _compte(reglages)
    _ecrire(compte / "projects" / "q" / "c3.jsonl", "ancien\n")

    sync_claude_home(reglages)
    sync_claude_home(reglages)

    assert (Path.home() / ".claude" / "projects" / "q" / "c3.jsonl").read_text(encoding="utf-8") == "ancien\n"
    assert (compte / "projects").is_symlink()
    assert (compte / "projects.avant-partage" / "q" / "c3.jsonl").is_file()
    assert [p.name for p in compte.glob("*.avant-partage*")] == ["projects.avant-partage"]


def test_les_permissions_et_les_hooks_valent_aussi_pour_claude(reglages: AtelierSettings) -> None:
    compte = _compte(reglages)
    garde = {"PreToolUse": [{"hooks": [{"type": "command", "command": "garde"}]}]}
    _ecrire(
        Path.home() / ".claude" / "settings.json",
        json.dumps(
            {
                "apiKeyHelper": "cle-de-la-passerelle",
                "model": "qwen4-35b-moe",
                "env": {"ANTHROPIC_BASE_URL": "http://relais", "CLAUDE_CODE_EFFORT_LEVEL": "low", "GARDE": "1"},
                "permissions": {"allow": ["Read"], "deny": ["Bash(rm:*)"]},
                "hooks": garde,
            }
        ),
    )
    _ecrire(compte / "settings.json", json.dumps({"theme": "dark", "permissions": {"allow": ["perime"]}}))

    sync_claude_home(reglages)

    lu = json.loads((compte / "settings.json").read_text(encoding="utf-8"))
    partage = json.loads((Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert lu["permissions"] == partage["permissions"]
    assert "Bash(rm:*)" in lu["permissions"]["deny"]
    assert lu["hooks"] == partage["hooks"]
    assert lu["env"] == {"GARDE": "1"}
    assert lu["theme"] == "dark"
    assert "apiKeyHelper" not in lu and "model" not in lu


def test_memoire_et_skills_sont_communs(reglages: AtelierSettings) -> None:
    compte = _compte(reglages)
    maison = Path.home() / ".claude"
    _ecrire(maison / "CLAUDE.md", "consignes\n")
    _ecrire(maison / "skills" / "commun" / "SKILL.md", "savoir\n")
    _ecrire(maison / "commands" / "faire.md", "geste\n")
    _ecrire(compte / "skills" / "synced" / "compte.md", "du compte\n")

    sync_claude_home(reglages)

    assert (compte / "CLAUDE.md").read_text(encoding="utf-8") == "consignes\n"
    assert (compte / "skills" / "commun" / "SKILL.md").is_file()
    assert (compte / "commands" / "faire.md").is_file()
    assert (compte / "skills" / "synced" / "compte.md").is_file()


def test_sans_compte_claude_rien_n_est_cree(reglages: AtelierSettings) -> None:
    sync_claude_home(reglages)

    assert not dossier_de_configuration(reglages).exists()


def test_les_identifiants_restent_a_part(reglages: AtelierSettings) -> None:
    compte = _compte(reglages)

    sync_claude_home(reglages)

    assert not (Path.home() / ".claude" / ".credentials.json").exists()
    assert not (reglages.work_dir / ".claude" / ".credentials.json").exists()
    assert not (compte / ".credentials.json").is_symlink()
