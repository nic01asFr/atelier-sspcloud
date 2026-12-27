"""La personne vient d'écrire dans une conversation : l'heure, et qui doit l'entendre.

Une commande engageante rend un aperçu et un jeton ; le jeton ne vaut qu'une
fois que la personne a répondu. Un modèle qui repassait son propre jeton dans
le même tour se confirmait seul (registre D-02, revu en direct le 12/10 :
même agent lancé deux fois). Depuis le 27/12, « répondu » veut dire un « oui »
clair : chaque message est remis au catalogue (`a_la_reponse`), qui le juge à
son arrivée. Le texte n'est ni gardé ni journalisé ici.

Seul compte un message arrivé par la session de l'interface : la clé du
propriétaire est lue par les agents du pod, elle ne prouve pas une personne.
Le repère est un fichier par conversation, à part de la fiche : la fiche est
relue et réécrite à chaque tour, une sauvegarde concurrente effacerait le champ.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("atelier.messages_humains")

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,199}$")


class MessagesHumains:
    def __init__(self, dossier: Path) -> None:
        self.dossier = Path(dossier)
        # (conversation, texte) : posé par le catalogue des commandes au démarrage.
        self.a_la_reponse: Callable[[str, str], None] | None = None

    def _chemin(self, session_id: str) -> Path | None:
        return self.dossier / session_id if _ID.match(session_id or "") else None

    def noter(self, session_id: str, texte: str = "", quand: float | None = None) -> None:
        """À appeler avant de remettre le message à l'agent : il ne doit pas agir avant le verdict."""
        self._noter_l_heure(session_id, quand)
        self._faire_entendre(session_id, texte)

    def reprendre(self, session_id: str) -> None:
        """La personne retire son message, arrête l'agent, ou l'envoi a échoué : un « oui » tombe avec."""
        self._faire_entendre(session_id, "")

    def _faire_entendre(self, session_id: str, texte: str) -> None:
        if self.a_la_reponse is None:
            return
        try:
            self.a_la_reponse(session_id, texte)
        except Exception as exc:  # noqa: BLE001 — sans verdict, l'aperçu attend toujours : on n'empêche pas d'écrire
            log.error("réponse de la personne non entendue (%s) : %s", session_id, type(exc).__name__)

    def _noter_l_heure(self, session_id: str, quand: float | None) -> None:
        chemin = self._chemin(session_id)
        if chemin is None:
            return
        try:
            self.dossier.mkdir(parents=True, exist_ok=True)
            provisoire = chemin.with_name(f"{chemin.name}.{secrets.token_hex(3)}.tmp")
            provisoire.write_text(repr(quand if quand is not None else time.time()), encoding="utf-8")
            os.replace(provisoire, chemin)
        except OSError:
            # Ne pas noter ne donne rien de plus au modèle : la confirmation sera refusée.
            pass

    def dernier(self, session_id: str) -> float:
        """L'instant du dernier message de la personne, 0 si aucun."""
        chemin = self._chemin(session_id)
        if chemin is None:
            return 0.0
        try:
            return float(chemin.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return 0.0
