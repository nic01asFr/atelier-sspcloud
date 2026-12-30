"""La place : un seul échange à la fois, et pour un temps borné."""

from __future__ import annotations

import time
from collections.abc import Callable


class Place:
    """Ne se rend jamais d'elle-même : à la fin de la durée, qui la tient ferme d'abord la séance."""

    def __init__(self, duree_max_s: float = 7200, horloge: Callable[[], float] = time.monotonic) -> None:
        self.duree_max_s = duree_max_s
        self.horloge = horloge
        self._prise_a: float | None = None

    @property
    def occupee(self) -> bool:
        return self._prise_a is not None

    def prendre(self) -> bool:
        if self.occupee:
            return False
        self._prise_a = self.horloge()
        return True

    def rendre(self) -> None:
        self._prise_a = None

    def reste_s(self) -> float:
        """Ce qu'il reste à l'échange en cours ; toute la durée si la place est libre."""
        if self._prise_a is None:
            return self.duree_max_s
        return max(0, self.duree_max_s - (self.horloge() - self._prise_a))
