"""Le compte Claude (abonnement) comme source de modèles, à côté de SSPCloud et d'Albert.

Les deux autres sources passent par le relais et une clé. L'abonnement n'a ni
l'un ni l'autre : le CLI parle lui-même à Anthropic, avec la connexion OAuth
faite par `claude login`. Pour qu'aucun réglage de SSPCloud (adresse du relais,
`apiKeyHelper` du fichier global) ne prenne le pas sur cette connexion, le CLI
reçoit un dossier de configuration à part, `~/work/.claude-abonnement`, qui ne
porte en propre que ses identifiants. Le reste (conversations, permissions,
hooks, CLAUDE.md, skills) est celui de `~/.claude`
(`claude_home.partager_avec_le_compte_claude`) : on change de modèle sans
changer de conversation ni de garde-fous.

Un modèle de cette source s'écrit `claude-abonnement-<alias>` (`opus`,
`sonnet`, `haiku`) : « claude » dans l'identifiant, parce que c'est ce que le
sélecteur du CLI exige des identifiants qu'on lui annonce ; l'alias est ce que
le CLI comprend, et ce qu'on lui passe à `--model`.
"""

from __future__ import annotations

from pathlib import Path

from mcp_gateway.atelier.config import AtelierSettings

SOURCE_ABONNEMENT = "abonnement"
PREFIXE = f"claude-{SOURCE_ABONNEMENT}-"
# Les alias que le CLI résout lui-même vers le modèle courant de chaque famille :
# aucun identifiant daté à tenir à jour ici.
ALIAS = (("sonnet", "Sonnet · équilibré"), ("opus", "Opus · plus capable"), ("haiku", "Haiku · plus rapide"))
# Variables du CLI qui l'orienteraient ailleurs que vers le compte connecté.
VARIABLES_A_RETIRER = (
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_DEFAULT_MODEL",
    "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_OPUS_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL",
    "CLAUDE_CODE_MAX_CONTEXT_TOKENS",
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS",
    "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY",
)


def est_abonnement(modele: str | None) -> bool:
    m = (modele or "").strip()
    return m.startswith(PREFIXE) and len(m) > len(PREFIXE)


def alias_du_modele(modele: str) -> str:
    """`claude-abonnement-opus` donne `opus` ; inchangé pour tout autre modèle."""
    return modele[len(PREFIXE) :] if est_abonnement(modele) else modele


def identifiant_public(alias: str) -> str:
    return f"{PREFIXE}{alias}"


def dossier_de_configuration(settings: AtelierSettings) -> Path:
    return settings.work_dir / ".claude-abonnement"


def est_connecte(settings: AtelierSettings) -> bool:
    """Vrai si `claude login` a laissé ses identifiants dans le dossier de l'abonnement."""
    return (dossier_de_configuration(settings) / ".credentials.json").is_file()


def modeles(settings: AtelierSettings) -> list[tuple[str, str]]:
    """(identifiant, libellé) proposés au sélecteur ; rien tant que le compte n'est pas connecté."""
    if not est_connecte(settings):
        return []
    return [(identifiant_public(a), libelle) for a, libelle in ALIAS]


def commande_de_connexion(settings: AtelierSettings) -> str:
    return f"CLAUDE_CONFIG_DIR={dossier_de_configuration(settings)} claude login"
