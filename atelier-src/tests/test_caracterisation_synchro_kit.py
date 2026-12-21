"""Ce que l'Atelier synchronise de `~/.claude`, et ce qu'il n'en pose pas (P0, R4).

Test de CARACTERISATION du 21/12/2026 (note `docs/vision/profils-et-espace-atelier.md`,
§ 6, R4 ; `docs/vision/kit-atelier.md`). Il fige quatre faits :

1. `skills` et `commands` de `~/work/.claude` et de `~/.claude` se répondent
   dans les deux sens ; `agents` et `plugins` ne sont recopiés d'aucun côté :
   après un redémarrage du pod (le `HOME` repart de l'image), les sous-agents
   et les plugins posés dans `~/.claude` ne reviennent pas ;
2. `<projet>/.claude/` n'entre jamais dans cette synchronisation ;
3. l'Atelier ne livre lui-même aucune commande, aucun skill, aucun sous-agent,
   aucun plugin : le dossier source `atelier-src/kit/` du cadre `kit-atelier.md`
   n'existe pas ;
4. le vérificateur de cohérence, lui, copie les quatre familles dans la
   configuration d'un lancement d'essai : il verrait donc des sous-agents que
   le tour de l'Atelier n'aura pas retrouvés.

Si l'un d'eux change (le kit est livré, `agents` rejoint la synchronisation),
le test échoue : c'est une décision à relire, pas une régression.

Le « redémarrage » est simulé en pointant `home_claude_dir` sur un dossier
neuf : aucun fichier n'est supprimé.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mcp_gateway.atelier import claude_home
from mcp_gateway.atelier import coherence
from mcp_gateway.atelier.claude_home import durable_claude_dir, home_claude_dir, sync_claude_home
from mcp_gateway.atelier.config import AtelierSettings

RACINE = Path(__file__).resolve().parent.parent  # atelier-src


def _poser(dossier: Path, relatif: str, texte: str = "x") -> Path:
    chemin = dossier / relatif
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    return chemin


def test_les_dossiers_synchronises() -> None:
    assert claude_home._SYNC_DIRS == ("projects", "sessions", "session-env", "skills", "commands")
    assert "agents" not in claude_home._SYNC_DIRS
    assert "plugins" not in claude_home._SYNC_DIRS


def test_skills_et_commandes_passent_dans_les_deux_sens(reglages: AtelierSettings) -> None:
    durable, maison = durable_claude_dir(reglages), home_claude_dir()
    _poser(durable, "skills/verifier/SKILL.md")  # posé sur le volume (par wikichat, par exemple)
    _poser(maison, "commands/reprendre.md")  # créé dans le HOME par un outil
    sync_claude_home(reglages)
    assert (maison / "skills/verifier/SKILL.md").is_file(), "volume vers HOME"
    assert (durable / "commands/reprendre.md").is_file(), "HOME vers volume"


def test_agents_et_plugins_ne_sont_recopies_d_aucun_cote(reglages: AtelierSettings) -> None:
    durable, maison = durable_claude_dir(reglages), home_claude_dir()
    _poser(maison, "agents/relecteur.md")
    _poser(maison, "plugins/mon-kit/plugin.json", "{}")
    _poser(durable, "agents/ancien.md")
    sync_claude_home(reglages)
    assert not (durable / "agents/relecteur.md").exists(), "HOME vers volume : agents non recopiés"
    assert not (durable / "plugins").exists(), "HOME vers volume : plugins non recopiés"
    assert not (maison / "agents/ancien.md").exists(), "volume vers HOME : agents non restaurés"


def test_apres_un_redemarrage_les_agents_ne_reviennent_pas(
    reglages: AtelierSettings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le HOME du pod repart de l'image ; le volume garde ce qu'il a reçu."""
    avant = home_claude_dir()
    _poser(avant, "skills/verifier/SKILL.md")
    _poser(avant, "agents/relecteur.md")
    sync_claude_home(reglages)
    neuf = tmp_path / "home-apres-redemarrage" / ".claude"  # un HOME tout neuf
    monkeypatch.setattr(claude_home, "home_claude_dir", lambda: neuf)
    sync_claude_home(reglages)
    assert (neuf / "skills/verifier/SKILL.md").is_file(), "les skills reviennent"
    assert not (neuf / "agents/relecteur.md").exists(), "les sous-agents ne reviennent pas"


def test_le_dossier_claude_d_un_projet_n_entre_pas_dans_la_synchronisation(reglages: AtelierSettings) -> None:
    projet = reglages.projects_dir / "bati-3d"
    commande = _poser(projet, ".claude/commands/verifier.md")
    sync_claude_home(reglages)
    assert commande.read_text(encoding="utf-8") == "x"
    assert not (home_claude_dir() / "commands/verifier.md").exists()
    assert not (durable_claude_dir(reglages) / "commands/verifier.md").exists()


def test_l_atelier_ne_livre_aucun_kit() -> None:
    """Le cadre `kit-atelier.md` prévoit `atelier-src/kit/{commands,skills,agents,hooks}` : il n'est pas livré."""
    assert not (RACINE / "kit").exists()


def test_aucun_module_ne_pose_de_commande_de_skill_ni_de_sous_agent() -> None:
    """Aucun module de l'Atelier n'écrit dans `commands/`, `skills/`, `agents/` ou `plugins/` de `~/.claude`."""
    ecrivains = []
    for source in (RACINE / "mcp_gateway").rglob("*.py"):
        texte = source.read_text(encoding="utf-8")
        for cible in ('home_claude_dir() / "agents"', 'home_claude_dir() / "skills"', 'home_claude_dir() / "commands"', '.claude" / "agents"', '.claude" / "skills"'):
            if cible in texte and source.name != "claude_home.py":
                ecrivains.append((source.name, cible))
    assert ecrivains == []


def test_le_verificateur_de_coherence_copie_les_quatre_familles(
    reglages: AtelierSettings, tmp_path: Path
) -> None:
    """`coherence._config_temporaire` recopie commands, skills, plugins ET agents : plus que la synchronisation."""
    maison = home_claude_dir()
    for famille in ("commands", "skills", "plugins", "agents"):
        _poser(maison, f"{famille}/x/fichier.md")
    cible = coherence._config_temporaire(tmp_path / "essai")
    for famille in ("commands", "skills", "plugins", "agents"):
        assert (cible / famille / "x/fichier.md").is_file(), famille
