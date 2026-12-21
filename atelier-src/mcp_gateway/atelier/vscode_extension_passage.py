"""L'extension de passage de code-server : posee, et declaree au registre.

Le lien « VS Code » depose une consigne (`.atelier/session.json`) que l'extension
`atelier-ouvre-claude` lit pour ouvrir Claude Code sur la conversation courante.

Poser son dossier ne suffit pas. Des qu'une extension a ete installee par
`code-server --install-extension` (c'est le cas de Claude Code), le dossier des
extensions porte un registre `extensions.json`, et VS Code ne charge que celles qui y
figurent. Une extension recopiee a cote reste sur le disque sans jamais s'eveiller :
la consigne n'est lue par personne, et code-server s'ouvre sans la conversation.

On pose donc l'extension et on la declare, a chaque passage de main. Le registre est
reecrit par chaque installation, y compris celle du demarrage : le declarer une fois
pour toutes ne tiendrait pas.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger("atelier.vscode_extension_passage")

NOM = "atelier-ouvre-claude"
FICHIERS = ("package.json", "extension.js")
REGISTRE = "extensions.json"


def dossier_des_extensions() -> Path:
    """Celui que lit code-server : le meme que le script de demarrage."""
    choisi = os.environ.get("ATELIER_EXTENSIONS", "").strip()
    if choisi:
        return Path(choisi)
    return Path.home() / ".local" / "share" / "code-server" / "extensions"


def source_de_l_extension() -> Path:
    """L'extension que le code de l'Atelier embarque (`atelier-src/vscode-extension`)."""
    return Path(__file__).resolve().parents[2] / "vscode-extension" / NOM


def _poser(source: Path, destination: Path) -> bool:
    """Recopie les fichiers de l'extension. Vrai si l'un d'eux a change."""
    destination.mkdir(parents=True, exist_ok=True)
    change = False
    for nom in FICHIERS:
        voulu = (source / nom).read_bytes()
        cible = destination / nom
        if cible.is_file() and cible.read_bytes() == voulu:
            continue
        cible.write_bytes(voulu)
        change = True
    return change


def _entree(identifiant: str, version: str, destination: Path) -> dict:
    return {
        "identifier": {"id": identifiant},
        "version": version,
        "location": {"$mid": 1, "fsPath": str(destination), "path": destination.as_posix(), "scheme": "file"},
        "relativeLocation": destination.name,
        "metadata": {"installedTimestamp": int(time.time() * 1000), "source": "resource"},
    }


def _declaree(entrees: list[dict], identifiant: str, version: str, relatif: str) -> bool:
    for entree in entrees:
        if str((entree.get("identifier") or {}).get("id", "")).lower() == identifiant:
            return entree.get("version") == version and entree.get("relativeLocation") == relatif
    return False


def _ecrire_le_registre(chemin: Path, entrees: list[dict]) -> None:
    temporaire = chemin.with_name(chemin.name + ".atelier-tmp")
    temporaire.write_text(json.dumps(entrees, separators=(",", ":")), encoding="utf-8")
    os.replace(temporaire, chemin)


def assurer_l_extension(extensions: Path | None = None, source: Path | None = None) -> bool:
    """Pose l'extension de passage et la declare. Vrai si quelque chose a change.

    Un registre illisible n'est jamais reecrit : il porte les autres extensions, et on
    ne sait pas ce qu'on y perdrait. On le dit, et l'ouverture continue sans.
    """
    extensions = extensions or dossier_des_extensions()
    source = source or source_de_l_extension()
    if not all((source / nom).is_file() for nom in FICHIERS):
        log.warning("extension de passage introuvable : %s", source)
        return False
    manifeste = json.loads((source / "package.json").read_text(encoding="utf-8"))
    identifiant = f"{manifeste['publisher']}.{manifeste['name']}".lower()
    version = str(manifeste["version"])

    destination = extensions / NOM
    change = _poser(source, destination)

    chemin = extensions / REGISTRE
    if chemin.is_file():
        try:
            entrees = json.loads(chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("registre des extensions illisible, l'extension de passage n'y est pas declaree : %s", chemin)
            return change
        if not isinstance(entrees, list):
            log.warning("registre des extensions de forme inattendue : %s", chemin)
            return change
    else:
        entrees = []
    if _declaree(entrees, identifiant, version, NOM):
        return change
    entrees = [e for e in entrees if str((e.get("identifier") or {}).get("id", "")).lower() != identifiant]
    entrees.append(_entree(identifiant, version, destination))
    _ecrire_le_registre(chemin, entrees)
    return True
