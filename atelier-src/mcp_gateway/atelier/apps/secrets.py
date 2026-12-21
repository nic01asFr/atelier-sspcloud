"""Lire un secret désigné par référence : un nom de fichier, jamais une valeur.

Partagé par les applications (`secrets` d'un manifeste, sous
`~/work/.secrets/apps/`) et par l'environnement des projets
(`.atelier/env.json`, sous `~/work/.secrets/`). Les mêmes murs dans les deux
cas : la référence est un nom sans séparateur ni `..`, le fichier est
ordinaire (pas un lien, qui mènerait ailleurs) et fermé aux autres (0600).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

# Une référence est un nom de fichier du dossier des secrets, rien de plus.
FORME_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


# Ce que l'Atelier garde pour lui : ni un projet ni une application ne peut s'en
# faire donner la valeur (sinon `{"X": "atelier_owner_key"}` remet la clé du
# propriétaire à l'agent). Tout ce qu'il range sous son préfixe est à lui aussi.
NOMS_DE_L_ATELIER = frozenset(
    {
        "atelier_owner_key",
        "atelier_internal_secret",
        "atelier_lanceur_key",
        "llm_api_key",
        "claude-env.sh",
        "atelier-git-askpass.sh",
    }
)
PREFIXES_DE_L_ATELIER = (".", "atelier_", "atelier-")


def reserve_a_l_atelier(ref: str) -> bool:
    return ref in NOMS_DE_L_ATELIER or ref.startswith(PREFIXES_DE_L_ATELIER)


class SecretIllisible(ValueError):
    """Le secret n'existe pas, ou pas sous une forme qu'on accepte de lire."""


def reference_valide(ref: str) -> bool:
    return bool(FORME_REFERENCE.match(ref or "")) and ".." not in ref


def _acces_refuse(ref: str, dossier: Path) -> str:
    """Le refus du système, dit en clair : le service n'a pas le droit de lire ce fichier (ou de traverser son dossier)."""
    return f"secret {ref} : accès refusé dans {dossier} (le service doit pouvoir traverser le dossier et lire le fichier)"


def lire_secret(dossier: Path, ref: str) -> str:
    """La valeur du secret `ref` rangé dans `dossier`, fin de ligne retirée."""
    if not reference_valide(ref):
        raise SecretIllisible(f"référence de secret invalide : {ref!r}")
    if reserve_a_l_atelier(ref):
        raise SecretIllisible(f"secret {ref} : réservé à l'Atelier, un projet ne peut pas le demander")
    chemin = dossier / ref
    try:
        infos = chemin.lstat()
    except FileNotFoundError:
        raise SecretIllisible(f"secret manquant : {ref} (attendu dans {dossier})") from None
    except PermissionError:
        raise SecretIllisible(_acces_refuse(ref, dossier)) from None
    if chemin.is_symlink() or not chemin.is_file():
        raise SecretIllisible(f"secret {ref} : pas un fichier ordinaire")
    if os.name == "posix" and infos.st_mode & 0o077:
        raise SecretIllisible(f"secret {ref} lisible par d'autres : chmod 600 attendu")
    try:
        return chemin.read_text(encoding="utf-8").rstrip("\r\n")
    except PermissionError:
        raise SecretIllisible(_acces_refuse(ref, dossier)) from None
