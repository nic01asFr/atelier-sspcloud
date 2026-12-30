"""L'oreille : détecter la parole, décider que la phrase est finie, fixer son texte.

Le temps se compte en son reçu, par blocs de 32 ms, et non à l'horloge : un à-coup du réseau ne coupe
pas une phrase. L'horloge ne date que la dernière parole (`fin`), pour mesurer les délais.

Une seule tâche traite les blocs dans l'ordre et émet les événements ; les moteurs, synchrones et lourds, tournent
dans un fil à part. La relecture en a un second : elle se fait en même temps que la question de la fin de tour, et chaque
moteur n'est appelé qu'une fois à la fois.
Aucun son n'est gardé après la phrase.

Un détecteur ou une transcription qui échoue une seconde de suite rend l'oreille sourde : elle le dit, une fois. La
fin de tour et la relecture en panne ne comptent pas : le silence long et le texte au fil de la parole les remplacent.
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import logging
import math
import re
import time
import traceback
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from . import francais
from .contrat import CADENCE_ENTREE
from .moteurs.base import OCTETS_BLOC, FluxTexte, Moteurs

journal = logging.getLogger("atelier_voix.ecoute")

DUREE_BLOC_S = OCTETS_BLOC / 2 / CADENCE_ENTREE
FILE_MAX_S = 10.0  # son en attente de traitement ; au-delà, le plus ancien est jeté
PHRASE_MAX_S = 30.0  # au-delà, la phrase est conclue et l'écoute enchaîne
PERDUE_S = 0.9  # silence après lequel, sans voix nette, on annonce la voix perdue
COURTE_S = 1.2  # en dessous de cette durée de parole, une relecture ratée est retentée
SILENCES_AUTOUR_S = (0.5, 1.0)  # silence ajouté de part et d'autre pour ces nouvelles relectures
SILENCE_VIDAGE_S = 0.6  # silence qui pousse hors du flux les derniers mots, quand la relecture ne suffit pas
PANNE_S = 1.0  # son reçu perdu d'affilée, faute d'un moteur, avant de se dire en panne

T = TypeVar("T")


@dataclass(frozen=True)
class Reglages:
    debut_blocs: int = 3
    avant_s: float = 0.6
    silence_s: float = 0.3
    silence_max_s: float = 1.2
    seuil_debut: float = 0.5
    seuil_suite: float = 0.35
    seuil_tour: float = 0.5
    reprise_s: float = 1.0
    coupe_s: float = 0.3


@dataclass(frozen=True)
class Provisoire:
    texte: str


@dataclass(frozen=True)
class VoixPresente:
    """Premier indice de voix."""


@dataclass(frozen=True)
class VoixNette:
    """Couper la parole maintenant."""


@dataclass(frozen=True)
class VoixPerdue:
    """Fausse alerte : remonter le son. Jamais après la phrase du segment.

    Dite à la conclusion d'un segment sans aucun mot, ou dès 0,9 s de silence sans voix nette ; dans ce second
    cas, la phrase peut encore suivre, ou la voix devenir nette et se perdre à son tour.
    """


@dataclass(frozen=True)
class PhraseFinie:
    texte: str
    fin: float  # horloge au dernier bloc de parole


@dataclass(frozen=True)
class PhraseReprise:
    """La parole a repris aussitôt : ce texte remplace celui de la phrase précédente."""

    texte_reuni: str
    fin: float
    suite: str  # le texte du dernier morceau seul


@dataclass(frozen=True)
class PhraseIncomprise:
    pass


@dataclass(frozen=True)
class EcouteEnPanne:
    """Le détecteur ou la transcription échoue sans relâche : plus rien ne sera entendu. Dite une fois."""


Evenement = (
    Provisoire | VoixPresente | VoixNette | VoixPerdue | PhraseFinie | PhraseReprise | PhraseIncomprise | EcouteEnPanne
)


@dataclass
class _Phrase:
    blocs: list[bytes]  # le son de la phrase, précédé de ce qui l'annonçait
    voix: int  # blocs de parole
    dernier: int  # numéro du dernier bloc de parole
    fin: float  # horloge à ce bloc
    reprend: str | None  # texte de la phrase que celle-ci prolonge
    flux: FluxTexte | None = None
    silence: int = 0  # blocs de silence depuis la dernière parole
    nette: bool = False
    perdue: bool = False  # `VoixPerdue` a été dite, et la voix n'est pas devenue nette depuis
    provisoire: str = ""
    relu: str | None = None  # ce que la relecture a lu
    relu_a: int = 0  # `dernier` quand elle l'a lu : mêmes mots, pas de nouvelle relecture
    repechee: bool = False  # les relectures d'un mot court raté sont faites, ou le moteur est en panne


class Oreille:
    """`sortie` reçoit les événements dans l'ordre ; elle ne doit attendre ni `attendre()` ni `fermer()`."""

    def __init__(
        self,
        moteurs: Moteurs,
        reglages: Reglages,
        sortie: Callable[[Evenement], Awaitable[None]],
        *,
        horloge: Callable[[], float] = time.monotonic,
    ) -> None:
        self._moteurs = moteurs
        self._reglages = reglages
        self._sortie = sortie
        self._horloge = horloge

        self._reste = bytearray()  # octets reçus qui ne font pas encore un bloc
        self._numero = 0  # blocs reçus : la mesure du temps
        self._instant = 0.0  # horloge au dernier son reçu
        # Des blocs (numéro, son, instant), et `None` là où l'on a demandé de conclure.
        self._file: collections.deque[tuple[int, bytes, float] | None] = collections.deque()
        self._blocs_en_file = 0
        self._retard_signale = False
        self._pannes: set[tuple[str, str]] = set()  # celles déjà journalisées : type et lieu
        self._perdus: collections.Counter[str] = collections.Counter()  # blocs perdus d'affilée, par moteur
        self._sourde = False
        self._travail = asyncio.Event()
        self._repos = asyncio.Event()
        self._repos.set()
        self._tache: asyncio.Task[None] | None = None
        self._fil = ThreadPoolExecutor(max_workers=1, thread_name_prefix="oreille")
        self._fil_relecture = ThreadPoolExecutor(max_workers=1, thread_name_prefix="oreille-relecture")
        self._fermee = False

        self._avant: collections.deque[bytes] = collections.deque(
            maxlen=_blocs(reglages.avant_s) + reglages.debut_blocs
        )
        self._suite = 0  # blocs de parole d'affilée, hors phrase
        self._phrase: _Phrase | None = None
        self._precedente: tuple[str, int] | None = None  # texte et dernier bloc de parole

    async def ajouter(self, pcm: bytes) -> None:
        """Met le son en file et rend la main sans attendre qu'il soit traité."""
        if self._fermee:
            return
        self._reste += pcm
        self._instant = self._horloge()
        while len(self._reste) >= OCTETS_BLOC:
            self._mettre_un_bloc(bytes(self._reste[:OCTETS_BLOC]))
            del self._reste[:OCTETS_BLOC]

    async def conclure(self) -> None:
        """Finit la phrase sans attendre le silence (« appuyer pour parler »), après le son déjà en file."""
        if self._fermee:
            return
        if self._reste:  # la fin de la phrase, complétée par du silence
            self._mettre_un_bloc(bytes(self._reste).ljust(OCTETS_BLOC, b"\x00"))
            self._reste.clear()
        self._mettre(None)

    async def attendre(self) -> None:
        """Rend la main quand tout ce qui était en file est traité."""
        await self._repos.wait()

    async def fermer(self) -> None:
        """Arrête l'écoute et jette tout le son, y compris celui qu'un moteur tient encore."""
        self._fermee = True
        self._file.clear()
        self._blocs_en_file = 0
        self._reste.clear()
        if self._tache is not None:
            self._tache.cancel()
        self._oublier_le_son()  # avant toute attente : cette fermeture peut être annulée à son tour
        if self._tache is not None:
            await asyncio.wait([self._tache])
            self._tache = None
        await asyncio.to_thread(self._arreter_les_fils)
        self._repos.set()

    def _arreter_les_fils(self) -> None:
        for fil in (self._fil, self._fil_relecture):
            fil.shutdown(wait=True, cancel_futures=True)

    # -- la file ------------------------------------------------------------------------------------------------------

    def _mettre_un_bloc(self, bloc: bytes) -> None:
        self._numero += 1
        self._mettre((self._numero, bloc, self._instant))

    def _mettre(self, element: tuple[int, bytes, float] | None) -> None:
        self._file.append(element)
        if element is not None:
            self._blocs_en_file += 1
            if self._blocs_en_file > int(FILE_MAX_S / DUREE_BLOC_S):
                self._jeter_le_plus_ancien()
        self._repos.clear()
        self._travail.set()
        # Morte d'une annulation venue de la sortie, elle laisserait l'oreille sourde sans le dire.
        if self._tache is None or self._tache.done():
            self._tache = asyncio.get_running_loop().create_task(self._traiter())

    def _jeter_le_plus_ancien(self) -> None:
        for rang, element in enumerate(self._file):
            if element is not None:
                del self._file[rang]
                break
        self._blocs_en_file -= 1
        if not self._retard_signale:
            self._retard_signale = True
            journal.warning("Écoute en retard : plus de %g s de son en attente, le plus ancien est jeté", FILE_MAX_S)

    async def _traiter(self) -> None:
        while True:
            await self._travail.wait()
            self._travail.clear()
            while self._file:
                element = self._file.popleft()
                try:
                    if element is None:
                        await self._conclure_a_la_demande()
                    else:
                        self._blocs_en_file -= 1
                        await self._entendre(*element)
                except Exception as erreur:
                    self._noter_echec("l'écoute", erreur)
                    await self._abandonner()
                    await self._se_dire_sourde_s_il_le_faut()
                element = None
            self._repos.set()

    # -- la phrase ----------------------------------------------------------------------------------------------------

    async def _entendre(self, numero: int, bloc: bytes, instant: float) -> None:
        with self._compter("détecteur", 1):
            probabilite = await self._dans_le_fil(self._moteurs.detecteur.parole, bloc)
        self._perdus["détecteur"] = 0
        if self._phrase is not None:
            await self._poursuivre(self._phrase, numero, bloc, instant, probabilite > self._reglages.seuil_suite)
            return
        self._avant.append(bloc)
        self._suite = self._suite + 1 if probabilite > self._reglages.seuil_debut else 0
        if self._suite >= self._reglages.debut_blocs:
            await self._commencer(numero, instant)

    async def _commencer(self, numero: int, instant: float) -> None:
        reprend = None
        if self._precedente is not None:
            texte, dernier = self._precedente
            premier = numero - self._reglages.debut_blocs + 1
            if (premier - dernier - 1) * DUREE_BLOC_S < self._reglages.reprise_s:
                reprend = texte
        phrase = self._phrase = _Phrase(list(self._avant), self._reglages.debut_blocs, numero, instant, reprend)
        await self._emettre(VoixPresente())
        # Un flux ouvert ne prouve rien encore : seul un texte rendu remet le compte à zéro.
        perdus = self._reglages.debut_blocs  # la parole que cette tentative emporte si elle échoue
        with self._compter("transcription", perdus):
            phrase.flux = await self._dans_le_fil(self._moteurs.transcripteur.flux)
        await self._transcrire(phrase, b"".join(phrase.blocs), perdus)

    async def _poursuivre(self, phrase: _Phrase, numero: int, bloc: bytes, instant: float, parle: bool) -> None:
        phrase.blocs.append(bloc)
        if parle:
            phrase.voix += 1
            phrase.silence = 0
            phrase.dernier, phrase.fin = numero, instant
        else:
            phrase.silence += 1
        if not phrase.nette and phrase.voix >= _blocs(self._reglages.coupe_s):
            phrase.nette = True
            phrase.perdue = False  # une voix nette a toujours une fin, même si la voix s'était perdue avant
            await self._emettre(VoixNette())
        await self._transcrire(phrase, bloc)

        silence_s = phrase.silence * DUREE_BLOC_S
        if not phrase.nette and silence_s >= PERDUE_S:
            await self._dire_perdue(phrase)
        if len(phrase.blocs) >= _blocs(PHRASE_MAX_S):
            await self._conclure(phrase)
        elif silence_s >= self._reglages.silence_max_s:
            await self._conclure(phrase)
        elif phrase.silence and phrase.silence % _blocs(self._reglages.silence_s) == 0:
            if await self._tour_fini(phrase):
                await self._conclure(phrase)

    async def _transcrire(self, phrase: _Phrase, pcm: bytes, perdus: int = 1) -> None:
        with self._compter("transcription", perdus):
            texte = await self._dans_le_fil(phrase.flux.ajouter, pcm)
        self._perdus["transcription"] = 0
        if texte != phrase.provisoire:
            phrase.provisoire = texte
            await self._emettre(Provisoire(texte))

    async def _tour_fini(self, phrase: _Phrase) -> bool:
        """Smart Turn et la relecture en même temps : la phrase est finie s'il le dit et que son texte ne pend pas."""
        probabilite, _ = await asyncio.gather(self._juger_le_tour(b"".join(phrase.blocs)), self._relire(phrase))
        if probabilite <= self._reglages.seuil_tour:
            return False  # la relecture ne sert pas : la personne continue
        if _a_repecher(phrase):
            # Le flux a du retard sur la parole : sans ce silence, ses derniers mots pourraient manquer.
            await self._transcrire(phrase, _silence(SILENCE_VIDAGE_S))
        return not francais.reste_en_suspens(await self._texte(phrase))

    async def _juger_le_tour(self, son: bytes) -> float:
        try:
            return await self._dans_le_fil(self._moteurs.fin_de_tour.probabilite, son)
        except Exception as erreur:
            self._noter_echec("la fin de tour", erreur)
            return 0.0  # le silence long conclura

    async def _relire(self, phrase: _Phrase) -> None:
        """La relecture de la phrase, une seule fois pour les mêmes mots."""
        if phrase.relu is not None and phrase.relu_a == phrase.dernier:
            return
        dernier, repechee = phrase.dernier, False
        try:
            relu = await self._lire(b"".join(phrase.blocs))
        except Exception as erreur:
            self._noter_echec("la relecture", erreur)
            relu, repechee = "", True  # le texte au fil de la parole suffira
        phrase.relu, phrase.relu_a, phrase.repechee = relu, dernier, repechee

    async def _repecher(self, phrase: _Phrase) -> None:
        """Un mot court raté se relit entouré de silence."""
        phrase.repechee = True
        son = b"".join(phrase.blocs)
        try:
            for duree in SILENCES_AUTOUR_S:
                if phrase.relu and francais.est_plausible(phrase.relu):
                    break
                bord = _silence(duree)
                essai = await self._lire(bord + son + bord)
                if essai and (not phrase.relu or francais.est_plausible(essai)):
                    phrase.relu = essai
        except Exception as erreur:
            self._noter_echec("la relecture", erreur)

    async def _texte(self, phrase: _Phrase) -> str:
        """Le texte de la relecture, à défaut le provisoire ; vide si personne n'a rien reconnu.

        Pour un mot court, un provisoire français vaut aussi mieux qu'une relecture étrangère.
        """
        if _a_repecher(phrase) and _courte(phrase) and not phrase.repechee:
            await self._repecher(phrase)
        texte, provisoire = phrase.relu or "", _mots(phrase.provisoire)
        if _courte(phrase) and provisoire and francais.est_plausible(provisoire) and not francais.est_plausible(texte):
            texte = provisoire
        return texte or provisoire

    async def _conclure_a_la_demande(self) -> None:
        if self._phrase is not None:
            await self._conclure(self._phrase)
        self._oublier_le_son()  # sans phrase non plus, rien de cet appui ne passe au suivant
        # Le bouton relâché, plus aucun son n'arrive : le temps du son ne dirait rien de la pause qui suit.
        self._precedente = None

    async def _conclure(self, phrase: _Phrase) -> None:
        await self._relire(phrase)
        if _a_repecher(phrase):
            # La relecture ne suffit pas : le flux, clos, rend peut-être ses derniers mots.
            with self._compter("transcription", 1):
                phrase.provisoire = _mots(await self._dans_le_fil(phrase.flux.finir)) or phrase.provisoire
        texte = await self._texte(phrase)
        reprend, dernier, fin = phrase.reprend, phrase.dernier, phrase.fin
        self._oublier_le_son()
        if not texte:
            await self._dire_perdue(phrase)
        elif not francais.est_plausible(texte):
            self._precedente = None
            await self._emettre(PhraseIncomprise())
        elif reprend is None:
            texte = francais.mot_seul(texte)
            self._precedente = (texte, dernier)
            await self._emettre(PhraseFinie(texte, fin))
        else:
            reuni = reunir(reprend, texte)
            self._precedente = (reuni, dernier)
            # Réuni, c'est une phrase de plusieurs mots ; le dernier morceau seul peut être un mot mal lu.
            await self._emettre(PhraseReprise(reuni, fin, suite=francais.mot_seul(texte)))

    async def _abandonner(self) -> None:
        phrase = self._phrase
        self._oublier_le_son()
        if phrase is not None:
            await self._dire_perdue(phrase)

    async def _dire_perdue(self, phrase: _Phrase) -> None:
        if not phrase.perdue:
            phrase.perdue = True
            await self._emettre(VoixPerdue())

    def _oublier_le_son(self) -> None:
        if self._phrase is not None:
            # Vidée, et non seulement lâchée : ceux qui la traitaient la tiennent encore.
            self._phrase.blocs.clear()
            self._phrase.flux = None
            self._phrase = None
        self._avant.clear()
        self._suite = 0

    @contextlib.contextmanager
    def _compter(self, moteur: str, blocs: int) -> Iterator[None]:
        """Compte en son reçu ce qu'un échec de ce moteur fait perdre."""
        try:
            yield
        except Exception:
            self._perdus[moteur] += blocs
            raise

    async def _se_dire_sourde_s_il_le_faut(self) -> None:
        if not self._sourde and max(self._perdus.values(), default=0) >= _blocs(PANNE_S):
            self._sourde = True
            await self._emettre(EcouteEnPanne())

    def _noter_echec(self, quoi: str, erreur: BaseException) -> None:
        """Le type et l'endroit, jamais le message : il peut reprendre ce qui a été dit. Une fois par panne."""
        cadres = traceback.extract_tb(erreur.__traceback__)
        lieu = f"{Path(cadres[-1].filename).name}:{cadres[-1].lineno}" if cadres else "lieu inconnu"
        panne = (type(erreur).__name__, lieu)
        if panne not in self._pannes:
            self._pannes.add(panne)
            journal.error("Échec de %s : %s (%s)", quoi, *panne)

    # -- les voisins --------------------------------------------------------------------------------------------------

    async def _dans_le_fil(self, fonction: Callable[..., T], *arguments: Any) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._fil, fonction, *arguments)

    async def _lire(self, son: bytes) -> str:
        boucle = asyncio.get_running_loop()
        return _mots(await boucle.run_in_executor(self._fil_relecture, self._moteurs.relecteur.relire, son))

    async def _emettre(self, evenement: Evenement) -> None:
        try:
            await self._sortie(evenement)
        except Exception as erreur:
            self._noter_echec("la sortie de l'écoute", erreur)


def reunir(debut: str, suite: str) -> str:
    """Deux morceaux d'une même phrase : la ponctuation qui les séparait n'était qu'une pause."""
    return f"{debut.rstrip(' .…,;:')} {suite}"


def _courte(phrase: _Phrase) -> bool:
    return phrase.voix * DUREE_BLOC_S < COURTE_S


def _a_repecher(phrase: _Phrase) -> bool:
    """La relecture est vide, ou le mot est court et elle l'a lu dans une autre langue."""
    return not phrase.relu or (_courte(phrase) and not francais.est_plausible(phrase.relu))


def _blocs(duree_s: float) -> int:
    """Le nombre de blocs qu'il faut pour atteindre cette durée."""
    return math.ceil(duree_s / DUREE_BLOC_S - 1e-9)


def _silence(duree_s: float) -> bytes:
    return bytes(2 * round(duree_s * CADENCE_ENTREE))


def _mots(texte: str) -> str:
    """Le texte sans ses bords, ou rien s'il ne porte ni lettre ni chiffre."""
    return texte.strip() if re.search(r"\w", texte) else ""
