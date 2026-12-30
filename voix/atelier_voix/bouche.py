"""La bouche : dire les phrases à mesure que leur son se fabrique, et savoir se taire.

Une seule tâche envoie, dans l'ordre ; la phrase suivante se fabrique pendant ce temps. Se taire, c'est annuler
ce qui se fabrique et, si du son est peut-être encore chez le client, ouvrir une nouvelle génération (« vider »).

Le meublage (« liaison », « etape ») se coupe sans taire le reste. Aucun son n'est gardé après sa phrase.

Le client dit seulement quand il commence et finit de jouer. La durée du son parti dit le reste : un son ne finit
pas avant sa durée, ce qui écarte un « fini » en retard, et un client muet ne laisse pas la bouche parler sans fin.
"""

from __future__ import annotations

import asyncio
import collections
import itertools
import logging
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .moteurs.base import CADENCE_VOIX, Voix
from .serveur import Sortie

journal = logging.getLogger("atelier_voix.bouche")

Genre = Literal["reponse", "liaison", "etape", "annonce"]
MEUBLAGE = ("liaison", "etape")

SANS_NOUVELLES_S = 2.0  # après la fin du son parti : au-delà, un client qui n'a rien dit est tenu pour silencieux
TOLERANCE_S = 0.1  # l'horloge du client et la nôtre n'avancent pas tout à fait du même pas


@dataclass(eq=False)
class _Phrase:
    texte: str
    genre: Genre
    sons: asyncio.Queue[bytes | None] = field(default_factory=asyncio.Queue)  # None : le son est complet
    synthese: asyncio.Task[None] | None = None


@dataclass(eq=False)
class Dite:
    """Une phrase dont du son est parti. `debut` et `fin` : au plus tôt chez le client."""

    texte: str
    genre: Genre
    debut: float
    fin: float
    entiere: bool = False  # tout son son est parti
    jouee: bool = False  # le client a fini de la jouer


class Bouche:
    """S'emploie dans la boucle asyncio. `dit` : les phrases, hors meublage, dont du son est parti."""

    def __init__(
        self,
        voix: Voix,
        envoyer: Sortie,
        *,
        horloge: Callable[[], float] = time.monotonic,
        si_en_panne: Callable[[], None] = lambda: None,
    ) -> None:
        self.dit: list[Dite] = []  # à vider par qui le lit, à chaque nouvelle réponse
        self._voix = voix
        self._sortie = envoyer
        self._horloge = horloge
        self._si_en_panne = si_en_panne  # appelée quand une synthèse échoue sur un moteur qui ne démarre plus
        self._generation = 0
        self._file: collections.deque[_Phrase] = collections.deque()  # la première est en cours d'envoi
        self._debit: asyncio.Task[None] | None = None
        self._joue = False  # ce que dit le client
        self._chez_le_client: list[Dite] = []  # ce qui est parti et qu'il n'a pas fini de jouer
        self._fin = 0.0  # au plus tôt, la fin de tout le son parti
        self._retard = 0.0  # ce que le client a mis à commencer, réseau compris
        self._vidages: set[asyncio.Task[None]] = set()  # les « vider » en route, que le son attend
        self._annulees: set[asyncio.Task[None]] = set()  # celles qui n'ont pas encore cédé
        self._fermee = False

    @property
    def parle(self) -> bool:
        """Une phrase attend ou se fabrique, ou du son est peut-être encore chez le client."""
        return bool(self._file) or self._joue_encore()

    @property
    def repond(self) -> bool:
        """Une phrase de la réponse attend, ou n'est peut-être pas finie."""
        return self._reste("reponse")

    @property
    def annonce(self) -> bool:
        """Une annonce attend, ou n'est peut-être pas finie."""
        return self._reste("annonce")

    def annonces_a_finir(self) -> list[str]:
        """Les annonces qui attendent, ou ne sont peut-être pas finies, dans l'ordre."""
        restent = (*self._a_finir(), *self._file)
        return list(dict.fromkeys(phrase.texte for phrase in restent if phrase.genre == "annonce"))

    def entendu(self) -> str | None:
        """La dernière phrase de la réponse sûrement entendue en entier : vide s'il n'y en a pas, None sans réponse."""
        reponses = [dite for dite in self.dit if dite.genre == "reponse"]
        if not reponses and all(phrase.genre != "reponse" for phrase in self._file):
            return None
        finies = [dite.texte for dite in reponses if self._finie(dite)]
        return finies[-1] if finies else ""

    def dire(self, texte: str, genre: Genre) -> None:
        """Met la phrase en file et rend la main aussitôt."""
        if self._fermee:
            return
        self._file.append(_Phrase(texte, genre))
        self._relancer()

    def joue(self, actif: bool, generation: int) -> None:
        if generation != self._generation:
            return  # en retard : il parle d'un son déjà jeté
        maintenant = self._horloge()
        if actif:
            if not self._joue and self._chez_le_client:
                self._retard = maintenant - self._chez_le_client[0].debut
            self._fin = max(self._fin, maintenant)
        else:
            # Ce qui n'a pas pu finir est parti après : ce « fini » n'en parle pas.
            restent = [dite for dite in self._chez_le_client if dite.fin > maintenant + TOLERANCE_S]
            for dite in self._chez_le_client:
                dite.jouee = dite.entiere and dite not in restent
            self._chez_le_client = restent
        self._joue = actif

    async def couper(self, quoi: Literal["tout", "meublage"]) -> None:
        """Se tait : tout, ou seulement le meublage, sans toucher à la réponse dite ou à venir."""
        vidage = self.trancher(quoi)
        if vidage is not None:
            await asyncio.wait([vidage])
        await self._attendre_les_annulees()
        if vidage is not None and not vidage.cancelled():
            vidage.result()  # son échec revient à l'appelant

    def trancher(self, quoi: Literal["tout", "meublage"]) -> asyncio.Task[None] | None:
        """`couper` sans attendre : ce qui se dit ensuite n'est pas touché. Rend l'envoi de « vider », s'il part."""
        if quoi == "tout":
            self._jeter(lambda phrase: True)
            vider = True
        else:
            self._jeter(lambda phrase: phrase.genre in MEUBLAGE)
            # Avec autre chose que du meublage à finir chez le client, « vider » emporterait aussi la réponse.
            meuble = self._joue_encore() and any(dite.genre in MEUBLAGE for dite in self._chez_le_client)
            vider = meuble and all(dite.genre in MEUBLAGE for dite in self._a_finir())
        vidage = None
        if vider:
            self._generation += 1
            self._oublier_le_client()
            # Une tâche à part : un appelant annulé n'annule pas « vider ». L'envoi l'attend avant tout son.
            envoi = self._sortie.message("vider", generation=self._generation)
            vidage = asyncio.get_running_loop().create_task(envoi)
            self._vidages.add(vidage)
            vidage.add_done_callback(self._vidages.discard)
            # Son échec est lu même si l'appelant n'est plus là pour le recevoir.
            vidage.add_done_callback(lambda tache: tache.cancelled() or tache.exception())
        self._relancer()
        return vidage

    async def fermer(self) -> None:
        """Jette tout, sans rien envoyer ; les phrases dites ensuite sont ignorées."""
        self._fermee = True
        self._jeter(lambda phrase: True)
        self._oublier_le_client()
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
            dite: Dite | None = None
            while (son := await phrase.sons.get()) is not None:
                while self._vidages:
                    await asyncio.wait(set(self._vidages))  # « vider » part avant tout son de sa génération
                premier = dite is None
                dite = self._compter(phrase, dite, len(son) / 2 / CADENCE_VOIX)
                await self._sortie.son(self._generation, son)
                if premier and phrase.genre not in MEUBLAGE:
                    self.dit.append(dite)
            if dite is not None:
                dite.entiere = True
            self._file.popleft()

    # -- chez le client -----------------------------------------------------------------------------------------------

    def _joue_encore(self) -> bool:
        attendu = self._joue or bool(self._chez_le_client)
        return attendu and self._horloge() < self._fin + self._retard + SANS_NOUVELLES_S

    def _finie(self, dite: Dite) -> bool:
        """Le client l'a sûrement jouée en entier : ce qu'on a vidé chez lui ne le sera jamais."""
        ecoulee = dite.entiere and dite.fin + self._retard <= self._horloge()
        return dite.jouee or (ecoulee and self._joue and dite in self._chez_le_client)

    def _a_finir(self) -> list[Dite]:
        """Ce que le client n'a peut-être pas fini de jouer."""
        return [dite for dite in self._chez_le_client if not self._finie(dite)] if self._joue_encore() else []

    def _reste(self, genre: Genre) -> bool:
        return any(phrase.genre == genre for phrase in (*self._file, *self._a_finir()))

    def _compter(self, phrase: _Phrase, dite: Dite | None, duree: float) -> Dite:
        """Note ce morceau de son, qui part, comme étant chez le client."""
        if not self._joue_encore():
            self._oublier_le_client()  # il n'a jamais dit avoir fini ce qui précédait
        debut = max(self._fin, self._horloge())
        self._fin = debut + duree
        if dite is None:
            dite = Dite(phrase.texte, phrase.genre, debut, self._fin)
        dite.fin = self._fin
        if dite not in self._chez_le_client:
            self._chez_le_client.append(dite)
        return dite

    def _oublier_le_client(self) -> None:
        for dite in self._chez_le_client:
            dite.jouee = self._finie(dite)  # `entendu` s'en souvient
        self._joue = False
        self._chez_le_client.clear()
        self._fin = self._retard = 0.0

    async def _fabriquer(self, phrase: _Phrase) -> None:
        try:
            async for son in self._voix.dire(phrase.texte):
                phrase.sons.put_nowait(son)
        except Exception as erreur:
            # Le type et l'endroit, jamais le message : il peut reprendre la phrase.
            cadres = traceback.extract_tb(erreur.__traceback__)
            lieu = f"{Path(cadres[-1].filename).name}:{cadres[-1].lineno}" if cadres else "lieu inconnu"
            journal.error("Échec de la synthèse : %s (%s)", type(erreur).__name__, lieu)
            if self._voix.en_panne:
                self._si_en_panne()
        finally:
            phrase.sons.put_nowait(None)
