"""Le dosage de ce qui meuble l'attente : des liaisons et des étapes toutes faites, sans modèle.

Jamais deux liaisons de suite, jamais la même deux fois d'affilée, une étape toutes les 15 s au plus.
"""

from __future__ import annotations

import time
from collections.abc import Callable

LIAISONS = ("D'accord.", "Voyons ça.")
ENTRE_ETAPES_S = 15.0

# Ce que fait un outil, à la première personne et à l'infinitif. Jamais son nom : il ne se lit pas toujours.
_GESTES = {
    ("Je lis un fichier.", "lire un fichier"): ("Read",),
    ("Je cherche dans les fichiers.", "chercher dans les fichiers"): ("Grep", "Glob"),
    ("Je modifie un fichier.", "modifier un fichier"): ("Edit", "Write", "NotebookEdit"),
    ("Je lance une commande.", "lancer une commande"): ("Bash", "PowerShell"),
    ("Je cherche sur le web.", "chercher sur le web"): ("WebSearch", "WebFetch"),
    ("Je confie une partie du travail.", "confier une partie du travail"): ("Agent", "Task"),
}
_PAR_OUTIL = {outil: gestes for gestes, outils in _GESTES.items() for outil in outils}
_AUTRE = ("J'utilise un outil.", "utiliser un outil")


def etape(outil: str) -> str:
    """« Je cherche sur le web. »"""
    return _PAR_OUTIL.get(outil, _AUTRE)[0]


def action(outil: str) -> str:
    """« chercher sur le web », pour demander un accord."""
    return _PAR_OUTIL.get(outil, _AUTRE)[1]


class Dosage:
    """Rend la phrase à dire, ou None pour se taire. Un objet par échange."""

    def __init__(self, horloge: Callable[[], float] = time.monotonic) -> None:
        self._horloge = horloge
        self._liaisons = 0  # dites jusqu'ici : la suivante est la suivante de la liste
        self._liaison_permise = True
        self._derniere_etape: float | None = None

    def liaison(self) -> str | None:
        if not self._liaison_permise:
            return None
        self._liaison_permise = False
        self._liaisons += 1
        return LIAISONS[(self._liaisons - 1) % len(LIAISONS)]

    def etape(self, outil: str) -> str | None:
        maintenant = self._horloge()
        if self._derniere_etape is not None and maintenant - self._derniere_etape < ENTRE_ETAPES_S:
            return None
        self._derniere_etape = maintenant
        self._liaison_permise = True
        return etape(outil)

    def reponse_dite(self) -> None:
        """Une phrase de la vraie réponse a été dite : une liaison redevient possible."""
        self._liaison_permise = True
