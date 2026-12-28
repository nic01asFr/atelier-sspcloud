"""L'Atelier de la personne, versionné : un historique de sa configuration, pour revenir en arrière.

`docs/vision/projet-atelier.md` § 3 distingue le **noyau** (le dépôt de l'Atelier),
la **personnalisation d'instance** (ce que la personne a réglé) et l'**état**
(journal, lancements). Ce module versionne la deuxième, et elle seule :

    ~/work/instance/            un dépôt git local, sans remote
      reglages/ui.json          l'affichage
      projets/index.json        les projets : rangé, système, connecteurs choisis
      connecteurs/pool.json     les connecteurs du pool : nom, transport, jamais un réglage
      fournisseurs/fournisseurs.json   les fournisseurs de modèles : déclarations, jamais une clé

Ce qui n'y entre jamais : une clé, un jeton, un en-tête, la valeur d'une variable
d'environnement (un export par **liste blanche** de champs, puis un contrôle des
motifs de jeton avant chaque commit : s'il y en a un, rien n'est écrit), le
contenu des conversations, le journal, les lancements.

Un commit par changement, le motif en sujet (la commande, la route, ou « démarrage »).
Rien ne pousse : le dépôt reste sur le volume. Les gestes de lecture et de retour
sont dans `commandes/instance.py`.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.config import AtelierSettings

log = logging.getLogger("atelier.instance_git")

DOSSIER = "instance"
UI = "reglages/ui.json"
PROJETS = "projets/index.json"
POOL = "connecteurs/pool.json"
FOURNISSEURS = "fournisseurs/fournisseurs.json"
# Ce que `restaurer` sait remettre lui-même ; le reste se relit dans l'historique et se rejoue
# par sa commande (un connecteur se remet par `atelier_connecteur_ajouter`, pas en écrasant un fichier).
RESTAURABLES = (UI, PROJETS)

_CHAMPS_FOURNISSEUR = ("nom", "base_url", "outils_natifs")
_verrou = threading.Lock()


def actif() -> bool:
    return os.environ.get("ATELIER_INSTANCE_GIT", "1").strip().lower() not in {"0", "non", "false", "off"}


def dossier(settings: AtelierSettings) -> Path:
    return settings.work_dir / DOSSIER


def _json(valeur: Any) -> str:
    return json.dumps(valeur, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


# ── Ce qu'on exporte : une liste blanche, jamais une copie ─────────────────


def _ui(settings: AtelierSettings) -> str | None:
    from mcp_gateway.atelier.ui_settings import load_ui_settings, ui_settings_path

    if not ui_settings_path(settings).is_file():
        return None
    return _json(load_ui_settings(settings))


def _projets(settings: AtelierSettings) -> str:
    from mcp_gateway.atelier.carte import lire_projets
    from mcp_gateway.atelier.projects import ProjectStore

    sortie = []
    for p in lire_projets(ProjectStore(settings)):
        choix = p.get("connecteurs") or {}
        sortie.append(
            {
                "slug": p["slug"],
                "titre": p.get("titre") or p["slug"],
                "kind": p.get("kind"),
                "range": bool(p.get("range")),
                "systeme": bool(p.get("systeme")),
                "herite_du_pool": bool(choix.get("herite_du_pool", True)),
                "connecteurs": sorted(choix.get("choisis") or []),
            }
        )
    sortie.sort(key=lambda p: p["slug"])
    return _json({"projets": sortie})


def _pool(settings: AtelierSettings) -> str:
    from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore
    from mcp_gateway.atelier.mcp_sync import SERVICE_ATELIER, _pool_enabled
    from mcp_gateway.atelier.reserve_assistant import A_L_ASSISTANT
    from mcp_gateway.db import connect

    sortie = []
    for nom, config in sorted(_pool_enabled(settings).items()):
        if nom == SERVICE_ATELIER:
            continue
        if not isinstance(config, dict):
            config = {}
        transport = str(config.get("type") or ("stdio" if config.get("command") else "http"))
        sortie.append({"nom": nom, "transport": transport, "actif": True})
    conn = connect(settings.gateway_db_path)
    try:
        reserves = IntegratedMcpStore(conn).connecteurs_reserves()
    finally:
        conn.close()
    sortie += [{"nom": n, "transport": t, "actif": True, "reserve": A_L_ASSISTANT} for n, t in reserves.items()]
    sortie.sort(key=lambda c: c["nom"])
    return _json({"connecteurs": sortie})


def _fournisseurs(settings: AtelierSettings) -> str | None:
    chemin = settings.secrets_dir / "fournisseurs.json"
    try:
        lu = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(lu, dict):
        return None
    sortie = {}
    for ident, valeur in sorted(lu.items()):
        if isinstance(valeur, dict):
            sortie[str(ident)] = {c: valeur[c] for c in _CHAMPS_FOURNISSEUR if c in valeur}
    return _json(sortie)


def instantane(settings: AtelierSettings) -> dict[str, str]:
    """Chemin relatif → contenu, pour ce qui existe. Une source illisible est laissée de côté, pas inventée."""
    sources = {UI: _ui, PROJETS: _projets, POOL: _pool, FOURNISSEURS: _fournisseurs}
    sortie: dict[str, str] = {}
    for chemin, lire in sources.items():
        try:
            contenu = lire(settings)
        except Exception as exc:  # noqa: BLE001 — une source en panne ne doit pas bloquer les autres
            log.warning("instantané : %s non lu (%s)", chemin, type(exc).__name__)
            continue
        if contenu is not None:
            sortie[chemin] = contenu
    return sortie


def motifs_de_jeton(contenus: dict[str, str]) -> list[str]:
    """Les chemins où un motif de jeton apparaît malgré la liste blanche. Jamais la valeur."""
    from mcp_gateway.atelier.coherence import MOTIFS_DE_JETONS

    return sorted({chemin for chemin, texte in contenus.items() for m in MOTIFS_DE_JETONS if m.search(texte)})


# ── Git ────────────────────────────────────────────────────────────────────


def _git(depot: Path, *args: str, verifier: bool = True) -> str:
    fini = subprocess.run(  # noqa: S603 — arguments fixés ici, pas de shell
        ["git", "-C", str(depot), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if verifier and fini.returncode != 0:
        raise RuntimeError(f"git {args[0]} : {(fini.stderr or fini.stdout).strip()[-300:]}")
    return (fini.stdout or "").strip()


def _ouvrir(settings: AtelierSettings) -> Path:
    depot = dossier(settings)
    if not (depot / ".git").is_dir():
        depot.mkdir(parents=True, exist_ok=True)
        _git(depot, "init", "-q", "-b", "main")
        _git(depot, "config", "user.name", "Atelier")
        _git(depot, "config", "user.email", "atelier@localhost")
        _git(depot, "config", "commit.gpgsign", "false")
    return depot


def noter(settings: AtelierSettings, motif: str, *, acteur: str = "") -> str:
    """Enregistre l'état de l'instance s'il a changé. Rend l'empreinte du commit, ou « ».

    Ne lève jamais : le geste de la personne a réussi, l'historique est un plus. Un échec est
    journalisé, sans contenu.
    """
    if not actif():
        return ""
    try:
        with _verrou:
            contenus = instantane(settings)
            suspects = motifs_de_jeton(contenus)
            if suspects:
                log.error("instance non enregistrée : motif de jeton dans %s", ", ".join(suspects))
                return ""
            depot = _ouvrir(settings)
            a_ajouter = []
            for chemin, texte in contenus.items():
                cible = depot / chemin
                cible.parent.mkdir(parents=True, exist_ok=True)
                if not cible.is_file() or cible.read_text(encoding="utf-8") != texte:
                    cible.write_text(texte, encoding="utf-8")
                a_ajouter.append(chemin)
            # Une source qui n'existe plus disparaît du dépôt : l'historique garde son dernier état.
            for existant in _git(depot, "ls-files", verifier=False).splitlines():
                if existant not in contenus:
                    (depot / existant).unlink(missing_ok=True)
                    a_ajouter.append(existant)
            if not a_ajouter:
                return ""
            _git(depot, "add", "-A", "--", *a_ajouter)
            if not _git(depot, "diff", "--cached", "--name-only", verifier=False):
                return ""
            sujet = " ".join(str(motif or "changement").split())[:120]
            corps = f"{sujet}\n\nActeur : {acteur}" if acteur else sujet
            _git(depot, "commit", "-q", "-m", corps, "--no-verify")
            return _git(depot, "rev-parse", "HEAD", verifier=False)
    except Exception as exc:  # noqa: BLE001 — voir la docstring
        log.warning("instance non enregistrée : %s", type(exc).__name__)
        return ""


def historique(settings: AtelierSettings, limite: int = 30) -> list[dict[str, Any]]:
    """Les commits, du plus récent au plus ancien : empreinte, date, motif, acteur, fichiers touchés."""
    depot = dossier(settings)
    if not (depot / ".git").is_dir():
        return []
    sep, fin = "<~champ~>", "<~fin~>"  # pas de caractère de contrôle : `strip()` les prend pour des blancs
    brut = _git(
        depot, "log", f"--max-count={max(1, min(int(limite), 200))}",
        f"--pretty=format:%H{sep}%aI{sep}%s{sep}%b{fin}", verifier=False,
    )
    sortie = []
    for bloc in brut.split(fin):
        morceaux = bloc.strip("\n").split(sep)
        if len(morceaux) < 4:
            continue
        empreinte, date, motif, corps = morceaux[0], morceaux[1], morceaux[2], morceaux[3]
        acteur = next((l.split(":", 1)[1].strip() for l in corps.splitlines() if l.startswith("Acteur :")), "")
        fichiers = _git(depot, "show", "--name-only", "--pretty=format:", empreinte, verifier=False).splitlines()
        sortie.append({"commit": empreinte, "date": date, "motif": motif, "acteur": acteur,
                       "fichiers": [f for f in fichiers if f.strip()]})
    return sortie


def contenu_a(settings: AtelierSettings, commit: str, chemin: str) -> str | None:
    depot = dossier(settings)
    if not (depot / ".git").is_dir() or not commit.replace("-", "").isalnum():
        return None
    try:
        return _git(depot, "show", f"{commit}:{chemin}")
    except RuntimeError:
        return None


def difference(settings: AtelierSettings, commit: str) -> str:
    """Ce que reviendrait à changer de revenir à ce commit : les lignes « + » sont celles qui reviennent.

    Pour les seuls fichiers restaurables, sans l'en-tête technique de git : un fichier, ce qui part, ce qui revient.
    """
    depot = dossier(settings)
    if not (depot / ".git").is_dir() or not commit.replace("-", "").isalnum():
        return ""
    try:
        brut = _git(depot, "diff", "--no-color", "-R", commit, "--", *RESTAURABLES, verifier=False)[:6000]
    except RuntimeError:
        return ""
    sortie: list[str] = []
    for ligne in brut.splitlines():
        if ligne.startswith("diff --git "):
            sortie.append(f"Fichier : {ligne.rsplit(' b/', 1)[-1]}")
        elif ligne.startswith(("index ", "--- ", "+++ ", "new file", "deleted file")):
            continue
        else:
            sortie.append(ligne)
    return "\n".join(sortie)
