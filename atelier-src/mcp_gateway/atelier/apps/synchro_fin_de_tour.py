"""Rapatrier en fin de tour ce que les services de bureau ont produit pour le projet.

Hors du fil du tour, une seule synchro à la fois par (projet, connecteur), et
jamais d'exception qui remonte : un service en panne laisse une ligne de
journal, et le tour se termine comme si de rien n'était.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

from mcp_gateway.atelier.apps.echange import ClientEchange, rapatrier

log = logging.getLogger("atelier.apps")


def _fil_demon(travail: Callable[[], None]) -> None:
    threading.Thread(target=travail, name="atelier-apps-synchro", daemon=True).start()


class SynchroFinDeTour:
    def __init__(
        self,
        fabrique_client: Callable[[str], ClientEchange],
        connecteurs: Callable[[], set[str]],
        *,
        lancer: Callable[[Callable[[], None]], None] = _fil_demon,
    ) -> None:
        self._fabrique = fabrique_client
        self._connecteurs = connecteurs
        self._lancer = lancer
        self._verrou = threading.Lock()
        self._en_cours: set[tuple[str, str]] = set()

    def apres_le_tour(self, slug: str, dossier_projet: Path, connecteurs_du_projet: set[str] | None) -> None:
        """Pour chaque connecteur déclarant du projet (tous si `None`), un rapatriement sans demandes."""
        if not slug or not Path(dossier_projet).is_dir():
            return
        try:
            declarants = set(self._connecteurs())
        except Exception as exc:  # noqa: BLE001 — la fin du tour ne casse jamais
            log.warning("synchro des apps : liste des connecteurs illisible (%s)", type(exc).__name__)
            return
        if connecteurs_du_projet is not None:
            declarants &= set(connecteurs_du_projet)
        for connecteur in sorted(declarants):
            cle = (slug, connecteur)
            with self._verrou:
                if cle in self._en_cours:
                    continue
                self._en_cours.add(cle)
            try:
                self._lancer(lambda c=connecteur, k=cle: self._un(slug, Path(dossier_projet), c, k))
            except Exception as exc:  # noqa: BLE001
                with self._verrou:
                    self._en_cours.discard(cle)
                log.warning("synchro des apps : %s non lancée (%s)", connecteur, type(exc).__name__)

    def _un(self, slug: str, dossier: Path, connecteur: str, cle: tuple[str, str]) -> None:
        try:
            client = self._fabrique(connecteur)
            try:
                bilan = rapatrier(client, slug, dossier, connecteur)
            finally:
                client.fermer()
            if bilan.erreur:
                log.warning("synchro des apps %s/%s : %s", slug, connecteur, bilan.erreur[:300])
            elif bilan.copies or bilan.refuses or bilan.laisses:
                log.info(
                    "synchro des apps %s/%s : %d copié(s), %d laissé(s), %d refusé(s)",
                    slug, connecteur, len(bilan.copies), len(bilan.laisses), len(bilan.refuses),
                )
        except Exception as exc:  # noqa: BLE001 — jamais propagée, jamais le message (il peut porter une URL)
            log.warning("synchro des apps %s/%s : échec (%s)", slug, connecteur, type(exc).__name__)
        finally:
            with self._verrou:
                self._en_cours.discard(cle)


__all__ = ["SynchroFinDeTour"]
