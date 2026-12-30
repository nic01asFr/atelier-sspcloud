"""L'accès qu'on remet au service voix : une conversation, pour le temps d'un échange.

Il vit en mémoire : un redémarrage de l'Atelier les ferme tous. On n'en garde que l'empreinte ; le jeton n'est rendu
qu'à l'ouverture. Ce qu'il ouvre est dans `acces_routes`, et nulle part ailleurs.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

DUREE_MAX_S = 7200
MESSAGES_PAR_MINUTE = 20


@dataclass
class _Acces:
    empreinte: bytes
    session_id: str
    echeance: float
    messages: deque[float] = field(default_factory=deque)  # l'instant des derniers messages


def _empreinte(jeton: str) -> bytes:
    return hashlib.sha256(jeton.encode("utf-8", "surrogateescape")).digest()


class AccesConversation:
    """Plusieurs accès à une même conversation vivent ensemble : deux onglets, deux échanges."""

    def __init__(self, horloge: Callable[[], float] = time.monotonic) -> None:
        self._horloge = horloge
        self._verrou = threading.Lock()
        self._acces: list[_Acces] = []

    def ouvrir(self, session_id: str, duree_s: float = DUREE_MAX_S) -> str:
        jeton = secrets.token_urlsafe(32)
        with self._verrou:
            echeance = self._horloge() + min(duree_s, DUREE_MAX_S)
            self._acces.append(_Acces(_empreinte(jeton), session_id, echeance))
        return jeton

    def conversation(self, jeton: str | None) -> str | None:
        with self._verrou:
            acces = self._trouver(jeton)
            return acces.session_id if acces else None

    def compter_un_message(self, jeton: str | None) -> bool:
        """Faux si cet accès a déjà envoyé son compte de messages dans la minute."""
        with self._verrou:
            acces = self._trouver(jeton)
            if acces is None:
                return False
            maintenant = self._horloge()
            while acces.messages and maintenant - acces.messages[0] >= 60:
                acces.messages.popleft()
            if len(acces.messages) >= MESSAGES_PAR_MINUTE:
                return False
            acces.messages.append(maintenant)
            return True

    def fermer(self, jeton: str | None) -> None:
        with self._verrou:
            acces = self._trouver(jeton)
            if acces is not None:
                self._acces.remove(acces)

    def fermer_la_conversation(self, session_id: str) -> None:
        with self._verrou:
            self._acces = [a for a in self._acces if a.session_id != session_id]

    def fermer_tout(self) -> None:
        """La clé du propriétaire est renouvelée : rien de ce qui était ouvert ne le reste."""
        with self._verrou:
            self._acces = []

    def _trouver(self, jeton: str | None) -> _Acces | None:
        """Sous le verrou. Les accès périmés s'en vont ici ; tous les autres sont comparés, sans s'arrêter au bon."""
        maintenant = self._horloge()
        self._acces = [a for a in self._acces if a.echeance > maintenant]
        presentee = _empreinte(jeton or "")
        trouve = None
        for acces in self._acces:
            if hmac.compare_digest(acces.empreinte, presentee):
                trouve = acces
        return trouve


__all__ = ["DUREE_MAX_S", "MESSAGES_PAR_MINUTE", "AccesConversation"]
