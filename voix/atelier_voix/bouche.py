"""La bouche : dire les phrases à mesure que leur son se fabrique, et savoir se taire.

Une seule tâche envoie, dans l'ordre ; la phrase suivante se fabrique pendant ce temps. Se taire, c'est annuler
ce qui se fabrique et, si du son est peut-être encore chez le client, ouvrir une nouvelle génération (« vider »).

Le meublage (« liaison », « etape ») se coupe sans taire le reste. Aucun son n'est gardé après sa phrase.
"""

from __future__ import annotations

import asyncio
import collections
import itertools
import logging
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .moteurs.base import Voix
from .serveur import Sortie

journal = logging.getLogger("atelier_voix.bouche")

Genre = Literal["reponse", "liaison", "etape", "annonce"]
MEUBLAGE = ("liaison", "etape")


@dataclass(eq=False)
class _Phrase:
    texte: str
    meublage: bool
    sons: asyncio.Queue[bytes | None] = field(default_factory=asyncio.Queue)  # None : le son est complet
    synthese: asyncio.Task[None] | None = None


class Bouche:
    """S'emploie dans la boucle asyncio. `dit` : les phrases, hors meublage, dont du son est parti."""

    def __init__(self, voix: Voix, envoyer: Sortie) -> None:
        self.dit: list[str] = []  # à vider par qui le lit, à chaque nouvelle réponse
        self._voix = voix
        self._sortie = envoyer
        self._generation = 0
        self._file: collections.deque[_Phrase] = collections.deque()  # la première est en cours d'envoi
        self._debit: asyncio.Task[None] | None = None
        self._joue = False  # ce que dit le client
        # Ce qui est parti et que le client n'a pas fini de jouer : du meublage (vrai), autre chose (faux).
        self._chez_le_client: set[bool] = set()
        self._vidages: set[asyncio.Task[None]] = set()  # les « vider » en route, que le son attend
        self._annulees: set[asyncio.Task[None]] = set()  # celles qui n'ont pas encore cédé
        self._fermee = False

    @property
    def parle(self) -> bool:
        """Une phrase attend ou se fabrique, ou du son est peut-être encore chez le client."""
        return bool(self._file) or bool(self._chez_le_client) or self._joue

    def dire(self, texte: str, genre: Genre) -> None:
        """Met la phrase en file et rend la main aussitôt."""
        if self._fermee:
            return
        self._file.append(_Phrase(texte, genre in MEUBLAGE))
        self._relancer()

    def joue(self, actif: bool, generation: int) -> None:
        if generation != self._generation:
            return  # en retard : il parle d'un son déjà jeté
        self._joue = actif
        if not actif:
            self._chez_le_client.clear()

    async def couper(self, quoi: Literal["tout", "meublage"]) -> None:
        """Se tait : tout, ou seulement le meublage, sans toucher à la réponse dite ou à venir."""
        if quoi == "tout":
            self._jeter(lambda phrase: True)
            vider = True
        else:
            self._jeter(lambda phrase: phrase.meublage)
            vider = self._chez_le_client == {True}  # sinon « vider » emporterait aussi la réponse
        vidage = None
        if vider:
            self._generation += 1
            self._joue = False
            self._chez_le_client.clear()
            # Une tâche à part : un appelant annulé n'annule pas « vider ». L'envoi l'attend avant tout son.
            envoi = self._sortie.message("vider", generation=self._generation)
            vidage = asyncio.get_running_loop().create_task(envoi)
            self._vidages.add(vidage)
            vidage.add_done_callback(self._vidages.discard)
            # Son échec est lu même si l'appelant n'est plus là pour le recevoir.
            vidage.add_done_callback(lambda tache: tache.cancelled() or tache.exception())
        self._relancer()
        if vidage is not None:
            await asyncio.wait([vidage])
        await self._attendre_les_annulees()
        if vidage is not None and not vidage.cancelled():
            vidage.result()  # son échec revient à l'appelant

    async def fermer(self) -> None:
        """Jette tout, sans rien envoyer ; les phrases dites ensuite sont ignorées."""
        self._fermee = True
        self._jeter(lambda phrase: True)
        self._joue = False
        self._chez_le_client.clear()
        self.dit.clear()
        for vidage in self._vidages:
            vidage.cancel()
        if self._vidages:
            await asyncio.wait(set(self._vidages))
        await self._attendre_les_annulees()

    # -- la file ------------------------------------------------------------------------------------------------------

    def _relancer(self) -> None:
        if not self._file:
            return
        self._preparer()
        if self._debit is None or self._debit.done():
            self._debit = asyncio.get_running_loop().create_task(self._debiter())

    def _preparer(self) -> None:
        """Fabrique la phrase en cours et la suivante, pas davantage."""
        for phrase in itertools.islice(self._file, 2):
            if phrase.synthese is None:
                phrase.synthese = asyncio.get_running_loop().create_task(self._fabriquer(phrase))

    def _jeter(self, visee: Callable[[_Phrase], bool]) -> None:
        """Ôte les phrases visées et annule leurs tâches."""
        annulees = []
        # L'envoi ne s'arrête que si sa phrase est visée : il reprendra sur la suivante.
        if self._debit is not None and self._file and visee(self._file[0]):
            annulees.append(self._debit)
            self._debit = None
        annulees += [phrase.synthese for phrase in self._file if visee(phrase) and phrase.synthese is not None]
        for tache in annulees:
            tache.cancel()
            self._annulees.add(tache)
            tache.add_done_callback(self._annulees.discard)
        self._file = collections.deque(phrase for phrase in self._file if not visee(phrase))

    async def _attendre_les_annulees(self) -> None:
        if self._annulees:
            await asyncio.wait(set(self._annulees))

    async def _debiter(self) -> None:
        while self._file:
            self._preparer()
            phrase = self._file[0]
            a_noter = not phrase.meublage
            while (son := await phrase.sons.get()) is not None:
                while self._vidages:
                    await asyncio.wait(set(self._vidages))  # « vider » part avant tout son de sa génération
                self._chez_le_client.add(phrase.meublage)
                await self._sortie.son(self._generation, son)
                if a_noter:
                    self.dit.append(phrase.texte)
                    a_noter = False
            self._file.popleft()

    async def _fabriquer(self, phrase: _Phrase) -> None:
        try:
            async for son in self._voix.dire(phrase.texte):
                phrase.sons.put_nowait(son)
        except Exception as erreur:
            # Le type et l'endroit, jamais le message : il peut reprendre la phrase.
            cadres = traceback.extract_tb(erreur.__traceback__)
            lieu = f"{Path(cadres[-1].filename).name}:{cadres[-1].lineno}" if cadres else "lieu inconnu"
            journal.error("Échec de la synthèse : %s (%s)", type(erreur).__name__, lieu)
        finally:
            phrase.sons.put_nowait(None)
