"""Les interfaces des moteurs.

Partout ici, « PCM » veut dire des octets (`bytes`) : échantillons int16 petit-boutistes, mono.
Le son écouté est à 16 kHz (`contrat.CADENCE_ENTREE`), la voix rend du 24 kHz (`CADENCE_VOIX`).
Aucune interface ne passe de tableau numpy : un moteur qui en a besoin convertit chez lui.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

CADENCE_VOIX = 24000

# Ce que reçoit le détecteur de parole à chaque appel : 512 échantillons (32 ms), la taille que lit Silero à 16 kHz.
OCTETS_BLOC = 1024


class FluxTexte(Protocol):
    """La transcription d'une phrase, à mesure qu'elle se dit."""

    def ajouter(self, pcm: bytes) -> str:
        """Rend le texte provisoire depuis le début du flux, et non le seul ajout."""
        ...

    def finir(self) -> str: ...


class Transcripteur(Protocol):
    def flux(self) -> FluxTexte: ...


class Relecteur(Protocol):
    def relire(self, pcm: bytes) -> str:
        """Le texte de la phrase entière ; vide si rien n'est reconnu."""
        ...


class Detecteur(Protocol):
    def parole(self, bloc: bytes) -> float:
        """La probabilité, de 0 à 1, que ce bloc de `OCTETS_BLOC` octets soit de la parole."""
        ...


class FinDeTour(Protocol):
    def probabilite(self, pcm: bytes) -> float:
        """La probabilité, de 0 à 1, que la personne ait fini de parler."""
        ...


class Voix(Protocol):
    @property
    def en_panne(self) -> bool:
        """Vrai quand le moteur ne démarre plus, ou ne rend plus de son : les phrases ne seront plus dites."""
        ...

    def dire(self, texte: str) -> AsyncIterator[bytes]:
        """Le son du texte, en PCM à `CADENCE_VOIX`, par morceaux à mesure qu'il se fabrique."""
        ...


@dataclass(frozen=True)
class Moteurs:
    transcripteur: Transcripteur
    relecteur: Relecteur
    detecteur: Detecteur
    fin_de_tour: FinDeTour
    voix: Voix
