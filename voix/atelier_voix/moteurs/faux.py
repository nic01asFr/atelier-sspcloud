"""De faux moteurs, pilotés par l'essai : ils rendent son scénario et gardent ce qu'ils ont reçu.

Les scénarios sont des listes publiques : un essai peut les compléter en cours de route.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable, Sequence


class FauxFlux:
    """Un texte provisoire de plus à chaque ajout, puis le dernier rendu tant qu'il n'y en a plus."""

    def __init__(self, provisoires: Sequence[str] = (), final: str = "") -> None:
        self.provisoires = list(provisoires)
        self.final = final
        self.texte = ""
        self.recu = bytearray()

    def ajouter(self, pcm: bytes) -> str:
        self.recu += pcm
        if self.provisoires:
            self.texte = self.provisoires.pop(0)
        return self.texte

    def finir(self) -> str:
        return self.final


class FauxTranscripteur:
    """Un scénario `(provisoires, final)` par flux ouvert ; épuisés, les flux sont muets."""

    def __init__(self, *scenarios: tuple[Sequence[str], str]) -> None:
        self.scenarios = list(scenarios)
        self.ouverts: list[FauxFlux] = []

    def flux(self) -> FauxFlux:
        flux = FauxFlux(*self.scenarios.pop(0)) if self.scenarios else FauxFlux()
        self.ouverts.append(flux)
        return flux


class FauxRelecteur:
    def __init__(self, *textes: str) -> None:
        self.textes = list(textes)
        self.recus: list[bytes] = []

    def relire(self, pcm: bytes) -> str:
        self.recus.append(pcm)
        return self.textes.pop(0) if self.textes else ""


class FauxDetecteur:
    """Une probabilité de parole par bloc, puis `defaut`."""

    def __init__(self, *probabilites: float, defaut: float = 0.0) -> None:
        self.probabilites = list(probabilites)
        self.defaut = defaut
        self.blocs: list[bytes] = []

    def parole(self, bloc: bytes) -> float:
        self.blocs.append(bloc)
        return self.probabilites.pop(0) if self.probabilites else self.defaut


class FauxFinDeTour:
    """Une probabilité de fin de tour par demande, puis `defaut`."""

    def __init__(self, *probabilites: float, defaut: float = 1.0) -> None:
        self.probabilites = list(probabilites)
        self.defaut = defaut
        self.recus: list[bytes] = []

    def probabilite(self, pcm: bytes) -> float:
        self.recus.append(pcm)
        return self.probabilites.pop(0) if self.probabilites else self.defaut


class FauxVoix:
    """Rend les mêmes morceaux pour chaque texte, espacés de `delai_s`.

    `demandees` : les textes reçus. `finies` : ceux dont tout le son est sorti (une synthèse annulée n'y est pas).
    """

    def __init__(self, *morceaux: bytes, echecs: Iterable[str] = (), delai_s: float = 0.0) -> None:
        self.morceaux = list(morceaux) or [b"\x01\x00" * 480]
        self.en_panne = False
        self.echecs = set(echecs)
        self.delai_s = delai_s
        self.demandees: list[str] = []
        self.finies: list[str] = []

    async def dire(self, texte: str) -> AsyncIterator[bytes]:
        self.demandees.append(texte)
        if texte in self.echecs:
            raise RuntimeError("synthèse impossible")
        for morceau in self.morceaux:
            await asyncio.sleep(self.delai_s)
            yield morceau
        self.finies.append(texte)
