"""L'empreinte de l'interface servie : de quoi dire à une page ouverte « il y a une version plus récente ».

Calculée sur les fichiers de `web/` (chemin, taille, date de modification), jamais sur leur contenu :
rien à lire, rien de secret. Elle change quand un fichier change, pas avant. Les agents modifient une
copie de travail ; la personne choisit ce qui est servi : ce signal ne déclenche aucun rechargement.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

SOUS_DOSSIERS = ("js", "css")


def empreinte(web: Path) -> str:
    """Douze caractères, stables tant que rien ne change. Vide si le dossier est absent."""
    if not web.is_dir():
        return ""
    h = hashlib.sha256()
    fichiers = [web / "index.html"]
    for sous in SOUS_DOSSIERS:
        fichiers.extend(sorted((web / sous).rglob("*"))) if (web / sous).is_dir() else None
    for f in fichiers:
        try:
            if not f.is_file():
                continue
            st = f.stat()
        except OSError:
            continue
        h.update(f"{f.relative_to(web).as_posix()}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()[:12]
