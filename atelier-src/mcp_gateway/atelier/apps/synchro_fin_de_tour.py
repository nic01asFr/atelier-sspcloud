"""Rapatrier ce que les services de bureau ont produit pour le projet.

En fin de tour : hors du fil du tour. Pendant le tour, après chaque outil du
service (`apres_outil`) : l'appelant attend, pour que l'agent lise la copie du
jour. Une seule synchro à la fois par (projet, connecteur), et jamais
d'exception qui remonte : un service en panne laisse une ligne de journal, et
le tour continue comme si de rien n'était.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

from mcp_gateway.atelier.apps.echange import BilanSynchro, ClientEchange, rapatrier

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
        self._copies: dict[tuple[str, str], threading.Lock] = {}
        # Appelé en fin de tour avec les connecteurs déclarants du moment.
        self.au_releve: Callable[[set[str]], None] | None = None

    def declarants(self) -> set[str]:
        """Les connecteurs qui travaillent par projet ; vide si la liste est illisible."""
        try:
            return set(self._connecteurs())
        except Exception as exc:  # noqa: BLE001 — ni la fin du tour ni un outil ne cassent pour cela
            log.warning("synchro des apps : liste des connecteurs illisible (%s)", type(exc).__name__)
            return set()

    def apres_le_tour(self, slug: str, dossier_projet: Path, connecteurs_du_projet: set[str] | None) -> None:
        """Pour chaque connecteur déclarant du projet (tous si `None`), un rapatriement sans demandes."""
        if not slug or not Path(dossier_projet).is_dir():
            return
        declarants = self.declarants()
        if not declarants:
            return
        if self.au_releve is not None:
            self.au_releve(set(declarants))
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

    def pendant_le_tour(self, slug: str, dossier_projet: Path, connecteur: str) -> BilanSynchro | None:
        """Recopie tout de suite les fichiers légers et les images ; `None` si rien n'a pu être fait."""
        if connecteur not in self.declarants():
            return None
        return self._copier(slug, Path(dossier_projet), connecteur, pendant_le_tour=True)

    def _un(self, slug: str, dossier: Path, connecteur: str, cle: tuple[str, str]) -> None:
        try:
            self._copier(slug, dossier, connecteur)
        finally:
            with self._verrou:
                self._en_cours.discard(cle)

    def _copier(
        self, slug: str, dossier: Path, connecteur: str, *, pendant_le_tour: bool = False
    ) -> BilanSynchro | None:
        with self._verrou:
            copie = self._copies.setdefault((slug, connecteur), threading.Lock())
        try:
            client = self._fabrique(connecteur)
            try:
                with copie:
                    bilan = rapatrier(client, slug, dossier, connecteur, pendant_le_tour=pendant_le_tour)
            finally:
                client.fermer()
            if bilan.erreur:
                log.warning("synchro des apps %s/%s : %s", slug, connecteur, bilan.erreur[:300])
            elif bilan.copies or bilan.refuses or bilan.laisses:
                log.info(
                    "synchro des apps %s/%s : %d copié(s), %d laissé(s), %d refusé(s)",
                    slug, connecteur, len(bilan.copies), len(bilan.laisses), len(bilan.refuses),
                )
            return bilan
        except Exception as exc:  # noqa: BLE001 — jamais propagée, jamais le message (il peut porter une URL)
            log.warning("synchro des apps %s/%s : échec (%s)", slug, connecteur, type(exc).__name__)
            return None


__all__ = ["SynchroFinDeTour"]
