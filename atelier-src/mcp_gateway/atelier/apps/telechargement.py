"""Donner une création à la personne : ses fichiers d'origine, sur son poste.

Une création d'un seul fichier est donnée telle quelle ; sinon, une archive
zip. Seules les créations autonomes se téléchargent : le code d'une
application serveur peut vivre ailleurs dans le projet (`repertoire`), son
dossier seul ne marcherait pas.
"""

from __future__ import annotations

import os
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Iterator

from mcp_gateway.atelier.apps.manifeste import FICHIER_MANIFESTE, charger_manifeste, dossier_artefact

# Ce qui se recalcule ou ne dit rien hors de l'Atelier. Plus étroit que ce que
# masque l'index (`artifacts.CACHES`) : un `server.js` manquant casserait, sans
# le dire, la page qui s'en sert.
ECARTES = {"node_modules", "__pycache__", FICHIER_MANIFESTE}

_BLOC = 256 * 1024


class RienADonner(ValueError):
    """La création ne se télécharge pas, et pourquoi (409)."""


@dataclass
class Telechargement:
    """Des octets à donner : un flux déjà ouvert, au début, et son nom."""

    nom: str
    type_mime: str
    taille: int
    flux: IO[bytes]

    def blocs(self) -> Iterator[bytes]:
        with self.flux:
            while bloc := self.flux.read(_BLOC):
                yield bloc


def _ecarte(nom: str) -> bool:
    return nom.startswith(".") or nom in ECARTES or nom.endswith(".en-cours")


def fichiers_a_donner(dossier: Path) -> list[Path]:
    """Les fichiers ordinaires du dossier, en chemins relatifs, triés.

    Aucun lien symbolique n'est suivi : il ferait sortir un fichier d'ailleurs.
    """
    trouves: list[Path] = []

    def echec(exc: OSError) -> None:
        # Un sous-dossier illisible ne manque pas en silence.
        raise exc

    for racine, dossiers, fichiers in os.walk(dossier, onerror=echec, followlinks=False):
        dossiers[:] = [d for d in dossiers if not _ecarte(d)]
        for nom in fichiers:
            chemin = Path(racine) / nom
            if not _ecarte(nom) and not chemin.is_symlink() and chemin.is_file():
                trouves.append(chemin.relative_to(dossier))
    return sorted(trouves)


def preparer(racine_projet: Path, nom: str) -> Telechargement:
    """Ce que la personne reçoit pour `artifacts/<nom>/`.

    Lève `ArtefactInconnu`, `ManifesteInvalide`, `RienADonner`, ou `OSError`
    si un fichier disparaît ou si la place manque.
    """
    manifeste = charger_manifeste(racine_projet, nom)
    if manifeste is not None and manifeste.service:
        raise RienADonner("une application serveur ne se télécharge pas : son code peut être ailleurs dans le projet")
    dossier = dossier_artefact(racine_projet, nom)
    fichiers = fichiers_a_donner(dossier)
    if not fichiers:
        raise RienADonner("aucun fichier à télécharger dans cette création")
    if len(fichiers) == 1:
        seul = dossier / fichiers[0]
        flux = seul.open("rb")
        # `octet-stream` et non le vrai type : ce contenu vient d'un agent, il
        # s'enregistre et ne s'ouvre jamais dans l'origine de l'Atelier.
        return Telechargement(nom + seul.suffix, "application/octet-stream", os.fstat(flux.fileno()).st_size, flux)
    # Un fichier sans nom : il disparaît avec le flux, même si le navigateur coupe.
    archive = tempfile.TemporaryFile()
    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as sortie:
            for rel in fichiers:
                sortie.write(dossier / rel, f"{nom}/{rel.as_posix()}")
        taille = archive.tell()
        archive.seek(0)
    except BaseException:
        archive.close()
        raise
    return Telechargement(f"{nom}.zip", "application/zip", taille, archive)


__all__ = ["RienADonner", "Telechargement", "fichiers_a_donner", "preparer"]
