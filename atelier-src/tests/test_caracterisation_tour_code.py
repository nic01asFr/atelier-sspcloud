"""Ce qu'un tour de l'Atelier passe réellement au CLI, pour un agent code et pour l'Assistant (P0, R5 et R2).

Test de CARACTERISATION : il fige l'état du 21/12/2026, il ne dit pas que cet
état est bon. Un écart futur n'est pas forcément une régression ; c'est une
décision à relire (note `docs/vision/profils-et-espace-atelier.md`, § 6, R2 et
R5, et `docs/vision/profils-mesures-p0.md`).

Ce qu'il établit :

- R5 : la ligne de commande et les clés de `--settings` sont IDENTIQUES pour un
  tour `code` et un tour `assistant`. Ce qui les distingue n'est ni
  `permissions.allow`, ni `permissions.deny`, ni le mode, mais le seul fichier
  `--mcp-config` (et le CLAUDE.md du dossier). Aucun drapeau natif de
  restriction (`--tools`, `--disallowedTools`, `--allowedTools`, `--agents`,
  `--add-dir`, `--plugin-dir`, `--append-system-prompt`, `--setting-sources`)
  n'est employé.
- R2 : par NOM de variable seulement, jamais par valeur (les valeurs du test
  sont factices) : l'environnement d'un tour porte la clé propriétaire (sous
  son nom du service et sous `ATELIER_MCP_KEY`) et la clé du modèle ; il ne
  porte plus `ATELIER_GITHUB_TOKEN`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from mcp_gateway.atelier import harness as module
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.harness import ClaudeHarness
from mcp_gateway.atelier.mcp_sync import materialize_session_mcp
from mcp_gateway.atelier.navigateur import regles_de_lecture_du_navigateur

FAUX = Path(__file__).parent / "faux_claude.py"

# Les drapeaux natifs de restriction ou de livraison que l'Atelier n'emploie pas.
LEVIERS_NON_EMPLOYES = (
    "--tools",
    "--allowedTools",
    "--allowed-tools",
    "--disallowedTools",
    "--disallowed-tools",
    "--agents",
    "--add-dir",
    "--plugin-dir",
    "--append-system-prompt",
    "--system-prompt",
    "--setting-sources",
)

# Les valeurs ci-dessous sont factices : elles servent à reconnaître un NOM de
# variable, jamais à en afficher un.
FACTICE = "valeur-factice-du-test"


class Tour:
    """Ce que le harnais a lancé : la ligne de commande et les NOMS de l'environnement."""

    def __init__(self, cmd: list[str], env: dict[str, str]) -> None:
        self.cmd = cmd
        self.env = env

    @property
    def drapeaux(self) -> list[str]:
        return [a for a in self.cmd if a.startswith("--") or a == "-p"]

    def valeur(self, drapeau: str) -> str:
        return self.cmd[self.cmd.index(drapeau) + 1]

    @property
    def reglages(self) -> dict[str, Any]:
        return json.loads(self.valeur("--settings"))

    @property
    def mcp(self) -> dict[str, Any]:
        return json.loads(Path(self.valeur("--mcp-config")).read_text(encoding="utf-8"))


@pytest.fixture()
def fausses_valeurs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ce que le chart pose dans l'environnement du service (valeurs factices)."""
    monkeypatch.setenv("ATELIER_OWNER_KEY", FACTICE)
    monkeypatch.setenv("ATELIER_LLM_API_KEY", FACTICE)
    monkeypatch.setenv("ATELIER_GITHUB_TOKEN", FACTICE)


def _tour(
    reglages: AtelierSettings,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    *,
    regles_imposees: dict[str, list[str]] | None = None,
) -> Tour:
    """Un tour du harnais réel, le CLI étant le faux : on lit ce qu'il a reçu."""
    vues: list[Tour] = []
    vrai_popen = subprocess.Popen

    def popen(cmd: Any, **kw: Any) -> Any:
        # D'autres processus (git) peuvent passer par ici : seul le CLI nous intéresse.
        if isinstance(cmd, list) and cmd and str(cmd[0]) == str(FAUX):
            vues.append(Tour([str(c) for c in cmd], dict(kw.get("env") or {})))
            return vrai_popen([sys.executable, str(FAUX)], **kw)
        return vrai_popen(cmd, **kw)

    monkeypatch.setattr(module.subprocess, "Popen", popen)
    monkeypatch.setattr(ClaudeHarness, "_resolve_claude_bin", lambda self: FAUX)
    reglages.cli_processus_vivant = False
    base = reglages.work_dir
    cwd = base / "projets" / "bati-3d" if kind == "code" else reglages.assistant_root
    cwd.mkdir(parents=True, exist_ok=True)
    session = f"s-{kind}"
    mcp = materialize_session_mcp(reglages, session, kind=kind, cwd=cwd, agent_name=f"agent-{kind}")  # type: ignore[arg-type]
    ClaudeHarness(reglages).run_turn(
        session, "bonjour", cwd=cwd, model=None, resume=False,
        transcript_path=base / f"{kind}.jsonl", log_path=base / f"{kind}.log", timeout_s=30,
        mcp_config_path=mcp, permission_mode="acceptEdits", agent_name=f"agent-{kind}",
        **({"regles_imposees": regles_imposees} if regles_imposees else {}),
    )
    assert vues, "le faux CLI n'a pas été lancé"
    return vues[0]


# -- R5 : la ligne de commande ------------------------------------------------


def test_la_ligne_de_commande_est_la_meme_pour_le_code_et_l_assistant(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = _tour(reglages, monkeypatch, "code")
    assistant = _tour(reglages, monkeypatch, "assistant")
    assert code.drapeaux == assistant.drapeaux
    assert code.drapeaux == [
        "-p",
        "--input-format",
        "--output-format",
        "--include-partial-messages",
        "--replay-user-messages",
        "--verbose",
        "--permission-prompt-tool",
        "--permission-mode",
        "--settings",
        "--session-id",
        "--mcp-config",
        "--strict-mcp-config",
    ]
    assert code.valeur("--permission-mode") == "acceptEdits"
    assert code.valeur("--permission-prompt-tool") == "stdio"


def test_aucun_levier_natif_de_restriction_n_est_employe(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Les outils natifs du CLI ne sont ni listés (`--tools`) ni retirés (`--disallowedTools`)."""
    for kind in ("code", "assistant"):
        tour = _tour(reglages, monkeypatch, kind)
        assert [d for d in LEVIERS_NON_EMPLOYES if d in tour.cmd] == []


# -- R5 : --settings ----------------------------------------------------------


def test_les_reglages_d_un_tour_sans_regle_imposee(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`permissions.deny` (WebSearch simulé, dossier des secrets), `permissions.allow` (les NEUF lectures du
    navigateur, rien d'autre) et `env`. Ni `hooks`, ni `defaultMode`, ni `additionalDirectories`."""
    for kind in ("code", "assistant"):
        r = _tour(reglages, monkeypatch, kind).reglages
        assert sorted(r) == ["env", "permissions"], kind
        assert sorted(r["permissions"]) == ["allow", "deny"], kind
        assert r["permissions"]["deny"][0] == "WebSearch"
        assert r["permissions"]["deny"][-1].startswith("Read(//") and r["permissions"]["deny"][-1].endswith("/.secrets/**)")
        assert len(r["permissions"]["deny"]) == 2, kind
        assert r["permissions"]["allow"] == regles_de_lecture_du_navigateur(), kind
        assert len(r["permissions"]["allow"]) == 9
        assert all(a.startswith("mcp__") for a in r["permissions"]["allow"])


def test_les_reglages_sont_les_memes_pour_le_code_et_l_assistant(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rien dans `--settings` ne dépend de la nature de la session : le plafond n'y est pas."""
    code = _tour(reglages, monkeypatch, "code").reglages
    assistant = _tour(reglages, monkeypatch, "assistant").reglages
    assert code == assistant


def test_les_cles_de_env_dans_les_reglages(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`env` de `--settings` : l'adresse du relais, les fenêtres. Aucune clé, aucun jeton."""
    env = _tour(reglages, monkeypatch, "code").reglages["env"]
    assert set(env) <= {
        "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_MAX_CONTEXT_TOKENS",
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
        "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY",
    }
    assert "ANTHROPIC_BASE_URL" in env and "CLAUDE_CODE_MAX_CONTEXT_TOKENS" in env


def test_les_regles_imposees_a_un_agent_lance_rejoignent_allow_et_deny(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La seule voie d'un `allow` : les règles d'un agent lancé (`lancements`). Un `deny` y l'emporte sur tout mode."""
    imposees = {"allow": ["Read", "Grep"], "deny": ["Bash(git push:*)"]}
    r = _tour(reglages, monkeypatch, "code", regles_imposees=imposees).reglages
    assert r["permissions"]["allow"] == regles_de_lecture_du_navigateur() + ["Read", "Grep"]
    assert "Bash(git push:*)" in r["permissions"]["deny"]
    assert r["permissions"]["deny"][0] == "WebSearch"


# -- R5 : ce qui distingue vraiment les deux natures --------------------------


def test_seul_le_fichier_mcp_distingue_le_code_de_l_assistant(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le profil d'accès voyage par l'en-tête `X-Atelier-Profil` du serveur `atelier`, déclaré dans `--mcp-config`."""
    code = _tour(reglages, monkeypatch, "code").mcp["mcpServers"]["atelier"]["headers"]
    assistant = _tour(reglages, monkeypatch, "assistant").mcp["mcpServers"]["atelier"]["headers"]
    assert code["X-Atelier-Profil"] == "code"
    assert assistant["X-Atelier-Profil"] == "assistant"
    # Ce qui porte la clé propriétaire : une RÉFÉRENCE, jamais la valeur.
    assert code["Authorization"] == "Bearer ${ATELIER_MCP_KEY}"
    assert assistant["Authorization"] == "Bearer ${ATELIER_MCP_KEY}"


# -- R2 : l'environnement d'un tour (noms seulement) --------------------------


def test_l_environnement_d_un_tour_porte_la_cle_proprietaire_et_la_cle_du_modele(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch, fausses_valeurs: None
) -> None:
    """A1 reste PARTIEL : le jeton GitHub est retiré, la clé propriétaire et la clé du modèle restent lisibles de l'agent."""
    reglages.secrets_dir.mkdir(parents=True, exist_ok=True)
    reglages.owner_key_path.write_text(FACTICE, encoding="utf-8")
    for kind in ("code", "assistant"):
        env = _tour(reglages, monkeypatch, kind).env
        assert "ATELIER_GITHUB_TOKEN" not in env, "le jeton GitHub n'est plus dans l'environnement du tour"
        assert "ATELIER_OWNER_KEY" in env, "A1 : la clé propriétaire du service passe encore à l'agent"
        assert "ATELIER_LLM_API_KEY" in env, "A1 : la clé du modèle du service passe encore à l'agent"
        assert "ATELIER_MCP_KEY" in env, "A2 : la clé propriétaire sert de clé d'agent (référence du fichier MCP)"


def test_la_cle_du_serveur_atelier_est_celle_du_service(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch, fausses_valeurs: None
) -> None:
    """A2 : `ATELIER_MCP_KEY` EST la clé propriétaire (même valeur), pas un jeton propre à la conversation."""
    reglages.secrets_dir.mkdir(parents=True, exist_ok=True)
    reglages.owner_key_path.write_text(FACTICE, encoding="utf-8")
    env = _tour(reglages, monkeypatch, "code").env
    assert env["ATELIER_MCP_KEY"] == env["ATELIER_OWNER_KEY"]


def test_le_fichier_d_environnement_des_secrets_est_protege_en_0600(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch, fausses_valeurs: None
) -> None:
    """Le fichier `claude-env.sh` est en 0600 : protégé des AUTRES utilisateurs, pas de l'agent, qui est le même."""
    from mcp_gateway.atelier.env_secrets import chemin_du_fichier

    reglages.secrets_dir.mkdir(parents=True, exist_ok=True)
    reglages.owner_key_path.write_text(FACTICE, encoding="utf-8")
    _tour(reglages, monkeypatch, "code")
    fichier = chemin_du_fichier(reglages)
    assert fichier.is_file()
    if sys.platform != "win32":
        assert fichier.stat().st_mode & 0o777 == 0o600


# -- R2 : ce que les gardes ferment, et ce qu'elles ne ferment pas -------------

RACINE = Path(__file__).resolve().parent.parent  # atelier-src


def test_le_hook_du_socle_refuse_le_dossier_des_secrets_mais_pas_l_environnement() -> None:
    """A1 : `garde_bash` refuse `.secrets`, pas `printenv` ni `$ATELIER_OWNER_KEY` : la clé de l'environnement reste lisible."""
    from mcp_gateway.gardiens.garde_bash import raison_de_refus

    assert raison_de_refus("cat ~/work/.secrets/claude-env.sh") is not None
    assert raison_de_refus("ls $HOME/work/.secrets") is not None
    for commande in ("printenv", "env", 'echo "$ATELIER_OWNER_KEY" | wc -c', "cat /proc/self/environ | wc -c"):
        assert raison_de_refus(commande) is None, commande


def test_le_refus_du_dossier_des_secrets_ne_porte_que_sur_l_outil_read(
    reglages: AtelierSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dans `--settings`, la seule règle sur le dossier des secrets est `Read(...)` : ni `Bash(...)`, ni `Grep`, ni `Edit`."""
    deny = _tour(reglages, monkeypatch, "code").reglages["permissions"]["deny"]
    sur_les_secrets = [r for r in deny if ".secrets" in r]
    assert len(sur_les_secrets) == 1 and sur_les_secrets[0].startswith("Read(")


def test_il_n_y_a_que_deux_gardes_a_ecrire_hors_de_bash_et_de_la_navigation() -> None:
    """A8 : aucun hook `PreToolUse` sur `Write`/`Edit` ; `chemins_proteges` n'est lu que par son schéma."""
    gardes = sorted(p.stem for p in (RACINE / "mcp_gateway" / "gardiens").glob("garde_*.py"))
    assert gardes == ["garde_bash", "garde_navigation"]
    lecteurs = sorted(
        str(p.relative_to(RACINE / "mcp_gateway"))
        for p in (RACINE / "mcp_gateway").rglob("*.py")
        if "chemins_proteges" in p.read_text(encoding="utf-8")
    )
    assert [Path(x).name for x in lecteurs] == ["structure.py"]


def test_le_chart_pose_encore_les_trois_secrets_dans_l_environnement_du_service() -> None:
    """A1 à la source : le Secret du chart est monté en variables d'environnement du service (le tour en hérite, sauf le jeton GitHub)."""
    texte = (RACINE.parent / "charts" / "atelier" / "templates" / "statefulset.yaml").read_text(encoding="utf-8")
    for nom in ("ATELIER_OWNER_KEY", "ATELIER_LLM_API_KEY", "ATELIER_GITHUB_TOKEN"):
        assert f"- name: {nom}" in texte, nom
