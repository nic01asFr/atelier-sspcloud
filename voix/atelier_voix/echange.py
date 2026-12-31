"""L'échange, de la phrase dite à la réponse entendue : il relie l'oreille, l'agent et la bouche.

Tout ce qui décide est synchrone, donc sans entrelacement : ce qu'on entend (`_entendre`) et ce que fait l'agent
(`_suivre_l_agent`) changent l'état sur place. Ce qui attend a sa tâche : les messages au client, le flux de
l'agent, les envois à l'agent (un à la fois, dans l'ordre), les coupes et la minuterie qui meuble l'attente.

Se taire n'est pas s'arrêter : l'agent n'est interrompu que si de vrais mots ont été dits et qu'il ne faisait
qu'écrire sa réponse. Un « oui » dit est un message ; un accord ne se donne qu'à l'écran.

En dictée, il n'y a ni accès, ni agent, ni voix : le texte provisoire puis définitif, et rien d'autre.
"""

from __future__ import annotations

import asyncio
import logging
import statistics
import time
import traceback
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import aclosing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from . import consigne, contrat, ecoute, francais, liaisons
from .agent import TEXTE_MAX, AccesRetire, Agent, EnvoiRate, Evenement, LigneCoupee, lire_la_demande
from .bouche import Bouche, Genre
from .ecoute import (
    EcouteEnPanne,
    Oreille,
    PhraseFinie,
    PhraseIncomprise,
    PhraseReprise,
    Provisoire,
    VoixNette,
    VoixPerdue,
    VoixPresente,
)
from .moteurs.base import Moteurs
from .phrases import SUITE
from .reponse import Reponse
from .serveur import Sortie

journal = logging.getLogger("atelier_voix.echange")

LIAISON_S = 0.8  # depuis la fin de la parole, comme les deux suivantes
TARDE_S = 5.0
TARDE_ENCORE_S = 13.0
FIN_S = 2.0  # ce qu'on laisse au client pour recevoir l'erreur qui met fin à l'échange
# Les formes sous lesquelles arrive le texte d'une réponse ; son raisonnement n'en est pas.
_TEXTE_A_LIRE = ("content_block_delta", "assistant", "result_text")

ACCUEIL = "Bonjour, je suis l'assistant de l'Atelier, une intelligence artificielle."
FIN_PROCHE = "Il nous reste une minute."
NOTE = "C'est noté."
ACCORD_A_L_ECRAN = "Votre accord se donne à l'écran."
QUESTION = "J'ai une question pour vous, elle est à l'écran."
DEMANDE = "J'ai besoin de votre accord, il est à l'écran : {}."
A_L_ECRAN = "La réponse est à l'écran."
INCOMPRISE = "Pardon, je n'ai pas compris."
INCOMPRISES_DITES = 2  # d'affilée : au-delà, c'est la pièce qui fait du bruit
TARDE = "La réponse tarde un peu."
TARDE_ENCORE = "La réponse tarde encore. Elle s'affichera aussi à l'écran."
ERREUR = "La réponse s'est arrêtée sur une erreur, elle est à l'écran."
ENVOI_RATE = "Votre message n'est peut-être pas parti, vérifiez à l'écran."
LIGNE_COUPEE = "La ligne est coupée, votre message n'est pas parti. Redites-le dans un instant."


@dataclass(frozen=True)
class Reglages:
    atelier: str  # son adresse, sans chemin
    oreille: ecoute.Reglages = ecoute.Reglages()


class Echange:
    """Une séance (`serveur.Seance`). À créer dans la boucle asyncio."""

    def __init__(
        self,
        ouverture: contrat.Ouvrir,
        acces: str,
        sortie: Sortie,
        moteurs: Moteurs,
        reglages: Reglages,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        horloge: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
        si_sourd: Callable[[], None] = lambda: None,  # appelée quand l'écoute tombe en panne
    ) -> None:
        self._sortie = sortie
        self._si_sourd = si_sourd
        self._horloge = horloge
        self._dormir = dormir
        self._oreille = Oreille(moteurs, reglages.oreille, self._entendre, horloge=horloge)
        self._bouche = Bouche(moteurs.voix, sortie, horloge=horloge, si_en_panne=self._voix_en_panne)
        self._dosage = liaisons.Dosage(horloge)
        self._agent: Agent | None = None
        if ouverture.mode == "conversation":
            self._agent = Agent(reglages.atelier, acces, transport=transport, dormir=dormir)

        self._au_telephone = ouverture.canal == "telephone"
        self._accueil_a_redire = False  # un « allô » vaut encore pour l'accueil, et non pour un message

        self._debut = horloge()
        self._prises = 0
        self._delais: list[float] = []  # de la fin d'une phrase à la première phrase de sa réponse
        self._fini = False
        self._taches: set[asyncio.Task[None]] = set()
        self._messages: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()  # None : mettre fin
        self._a_envoyer: asyncio.Queue[PhraseFinie | PhraseReprise] = asyncio.Queue()

        # La personne.
        self._parole = False  # elle parle peut-être
        self._nette = False  # elle parle sûrement
        self._provisoire = False  # un texte provisoire est affiché
        self._retenues: list[tuple[str, Genre]] = []  # ce qu'on ne dit pas pendant qu'elle parle
        self._incomprises = 0  # dites depuis sa dernière phrase comprise

        # L'agent.
        self._pret = self._agent is None  # son flux est ouvert
        self._reponse = Reponse()
        self._tour = False  # un tour est ouvert, ou va l'être
        self._outils: set[str] = set()  # ceux de ce tour, chacun étant annoncé deux fois
        self._accords: set[str] = set()  # les demandes qui tiennent ce tour, posées à l'écran
        # Celles d'un tour arrêté, posées jusqu'à leur réponse : ce qu'en montre la page.
        self._endormies: dict[str, dict[str, str]] = {}
        self._demandes: dict[str, str] = {}  # par demande posée, la phrase qui l'annonce
        self._en_file: set[str] = set()  # les messages, de nous ou de l'écran, qui attendent qu'il les lise
        self._en_suspens: list[Evenement] | None = None  # ce qu'il fait tant qu'on ne sait pas s'il s'arrête

        # Notre dernier message.
        self._envoye = ""
        self._perdu = ("", 0.0)  # il n'est pas parti, ligne coupée, et on l'a dit à cet instant
        self._sans_reponse = False  # il a ouvert un tour, et l'agent n'a encore ni écrit ni agi
        self._a_nous = False  # le tour en cours est le sien
        self._mesure: float | None = None  # la fin de sa parole, tant que la réponse se fait attendre
        self._patience: asyncio.Task[None] | None = None

        # Ce qu'on dit.
        self._neuve = True  # la réponse en cours n'a encore rien dit
        self._a_lire = False  # l'agent a écrit du texte dans ce tour
        self._coupee = False  # la personne a fait taire la voix pendant ce tour
        self._entendu: str | None = None  # jusqu'où, si on l'a coupée : pour la prochaine note
        self._debut_seul: str | None = None  # la suite annoncée : la dernière phrase qui l'a précédée, pour la note
        self._debut_envoye: str | None = None  # celui du dernier message, qu'une reprise remplace
        self._non_dite: str | None = None  # la phrase jetée avant d'être dite, si le message qui l'a jetée a raté
        self._non_dite_envoyee: str | None = None  # celle du dernier message, qu'une reprise remplace
        self._derniere_dite = ""  # la dernière phrase de réponse remise à la bouche
        self._reponse_neuve = False  # sa première phrase dite fera oublier la suite d'avant
        self._baisse = False
        self._etat = ""

        self._diffusion = self._lancer(self._diffuser())
        if self._agent is not None:
            self._lancer(self._suivre(self._agent))
            self._lancer(self._transmettre(self._agent))
        self._actualiser()

    # -- la séance ----------------------------------------------------------------------------------------------------

    async def recevoir_son(self, pcm: bytes) -> None:
        if self._fini:
            return
        await self._oreille.ajouter(pcm)
        self._actualiser()  # le son qui arrive bat la mesure : un client muet a peut-être fini de jouer

    async def recevoir(self, message: contrat.Message) -> None:
        if self._fini:
            return
        match message:
            case contrat.Couper():
                self._couper_la_parole(bouton=True)
            case contrat.FinDeParole():
                await self._oreille.conclure()
                if self._agent is None:
                    self._lancer(self._dire_la_phrase_finie())
            case contrat.Joue(actif, generation):
                self._bouche.joue(actif, generation)
        self._actualiser()

    def accueillir(self) -> None:
        if self._fini:
            return
        self._accueil_a_redire = self._prises == 0  # rien n'est encore parti à l'agent
        self._dire(ACCUEIL, "annonce")
        self._actualiser()

    def prevenir_de_la_fin(self) -> None:
        if self._fini:
            return
        self._dire(FIN_PROCHE, "annonce")
        self._actualiser()

    async def fermer(self) -> None:
        self._fini = True
        self._noter_la_fin()
        taches = set(self._taches)
        for tache in taches:
            tache.cancel()
        if taches:
            await asyncio.wait(taches)
        fermetures = [self._oreille.fermer(), self._bouche.fermer()]
        if self._agent is not None:
            fermetures.append(self._agent.fermer())
        for rendu in await asyncio.gather(*fermetures, return_exceptions=True):
            if isinstance(rendu, BaseException):
                raise rendu

    # -- ce qu'on entend ----------------------------------------------------------------------------------------------

    async def _entendre(self, ev: ecoute.Evenement) -> None:
        if self._fini:
            return
        match ev:
            case Provisoire(texte):
                self._provisoire = bool(texte)
                self._montrer("texte", qui="vous", texte=texte, definitif=False)
            case VoixPresente():
                self._parole = True
                self._baisser(self._bouche.parle)
            case VoixNette():
                self._parole = self._nette = True
                self._couper_la_parole()
            case VoixPerdue():
                self._parole_sans_suite()
            case PhraseIncomprise():
                self._parole_sans_suite()
                self._dire_l_incomprise()
            case PhraseFinie() | PhraseReprise():
                self._entendre_une_phrase(ev)
            case EcouteEnPanne():
                self._si_sourd()
                self._mettre_fin("ecoute_en_panne", "Je n'entends plus : continuez par écrit.")
                return
        self._actualiser()

    def _entendre_une_phrase(self, phrase: PhraseFinie | PhraseReprise) -> None:
        texte = _dernier_morceau(phrase)
        if francais.est_une_hesitation(texte):
            self._parole_sans_suite()
            return
        if self._accueil_a_redire and francais.est_un_allo(texte):
            self._redire_l_accueil()
            return
        self._accueil_a_redire = False
        self._incomprises = 0
        self._prises += 1
        self._couper_la_parole()  # un mot très court n'a pas donné de voix nette
        self._parole_finie()
        if self._agent is None:
            self._montrer_la_phrase(texte)
        else:
            self._a_envoyer.put_nowait(phrase)  # ce qui est retenu attend de savoir si l'on interrompt

    def _dire_l_incomprise(self) -> None:
        """Rien si une réponse va venir : un bruit ne doit pas la retarder."""
        attendue = self._tour and not self._accords and (not self._coupee or bool(self._en_file))
        if self._agent is None or attendue or self._incomprises >= INCOMPRISES_DITES:
            return
        self._incomprises += 1
        self._dire(INCOMPRISE, "annonce")

    def _redire_l_accueil(self) -> None:
        """Une seule fois, et pas s'il était retenu ou se dit encore."""
        self._parole_sans_suite()
        if ACCUEIL in self._bouche.annonces_a_finir():
            return
        self._accueil_a_redire = False
        if self._bouche.parle:
            self._bouche.trancher("tout")  # sans attendre : l'accueil se dit aussitôt
        self._dire(ACCUEIL, "annonce")

    async def _dire_la_phrase_finie(self) -> None:
        """Le client attend ce signal pour fermer ou envoyer : il part même si rien n'a été dit."""
        await self._oreille.attendre()
        self._montrer_la_phrase("")

    def _parole_sans_suite(self) -> None:
        """Un bruit, une hésitation : tout reprend comme avant."""
        if self._provisoire:
            self._provisoire = False
            self._montrer("texte", qui="vous", texte="", definitif=False)
        self._parole_finie()
        self._rendre_les_retenues()

    def _parole_finie(self) -> None:
        self._parole = self._nette = False
        self._baisser(False)

    def _montrer_la_phrase(self, texte: str) -> None:
        self._provisoire = False
        self._montrer("texte", qui="vous", texte=texte, definitif=True)

    def _baisser(self, actif: bool) -> None:
        if actif != self._baisse:
            self._baisse = actif
            self._montrer("baisser", actif=actif)

    def _couper_la_parole(self, *, bouton: bool = False) -> None:
        """Se taire, sans rien interrompre. Si rien de la réponse ne se disait, elle viendra."""
        if self._bouche.repond or (bouton and self._reponse.ecrit and not self._bouche.parle):
            self._entendu = self._jusqu_ou()
            self._coupee = True
            self._reponse.taire()
            self._jeter_les_reponses_retenues()
            demandes = self._demandes_pas_entendues()
            if bouton:
                self._bouche.trancher("tout")  # sans attendre : les demandes se disent aussitôt
                for phrase in demandes:
                    self._dire(phrase, "annonce")
            else:
                self._retenues = [(phrase, "annonce") for phrase in demandes] + self._retenues
                self._lancer(self._bouche.couper("tout"))
        elif self._bouche.parle:
            self._lancer(self._bouche.couper("tout" if self._bouche.annonce else "meublage"))

    def _demandes_pas_entendues(self) -> list[str]:
        """Celles qui suivaient la réponse qu'on coupe : au téléphone, rien d'autre ne les dira."""
        posees = self._demandes_posees()
        return [phrase for phrase in self._bouche.annonces_a_finir() if phrase in posees]

    def _demandes_posees(self) -> set[str]:
        return {phrase for cle, phrase in self._demandes.items() if cle in self._accords or cle in self._endormies}

    # -- ce qu'on envoie ----------------------------------------------------------------------------------------------

    async def _transmettre(self, agent: Agent) -> None:
        while True:
            phrase = await self._a_envoyer.get()
            texte = _dernier_morceau(phrase)
            (perdu, annonce), self._perdu = self._perdu, ("", 0.0)
            reunir = False
            if isinstance(phrase, PhraseReprise):
                # La parole a repris avant le premier mot de l'agent : les deux morceaux font un seul message.
                reunir = self._sans_reponse and len(phrase.texte_reuni) <= TEXTE_MAX
                if reunir:
                    texte = phrase.texte_reuni
                elif phrase.fin < annonce and len(entier := ecoute.reunir(perdu, texte)) <= TEXTE_MAX:
                    texte = entier  # dit avant l'annonce, c'est bien la suite ; après, la personne le redit
            interrompre = reunir or self._reponse.ecrit
            en_plus = self._tour and not interrompre  # l'agent travaille : le message attendra son tour
            # Avant de jeter ou de rendre les retenues : elle a parlé sans les avoir entendues.
            retenues = [dite for dite, genre in self._retenues if genre == "reponse"]
            if interrompre and self._entendu is None:
                self._entendu = self._jusqu_ou()
            if retenues and self._entendu is None and self._debut_seul is None:
                self._entendu = self._jusqu_ou() or ""
            non_dite = next((dite for dite in reversed(retenues) if dite != SUITE), self._non_dite)
            if reunir:
                non_dite = non_dite or self._non_dite_envoyee
            self._non_dite, self._non_dite_envoyee = None, non_dite
            if interrompre:
                self._jeter_les_reponses_retenues()
            # Avant de rendre les retenues : ce qu'elles diront, ce message n'y répond pas.
            debut_seul, self._debut_seul = self._debut_seul, None
            if reunir:
                debut_seul = debut_seul or self._debut_envoye
            self._debut_envoye = debut_seul
            redite = self._rendre_les_retenues()
            self._montrer_la_phrase(texte)
            self._envoye, self._a_nous = texte, False
            self._mesure = phrase.fin
            endormi = not self._tour and bool(self._endormies)
            if not en_plus:
                # Avant l'envoi : les événements du tour peuvent arriver avant sa réponse.
                self._tour = self._sans_reponse = True
                self._patienter(phrase.fin, liaison=not endormi)
                if endormi and not redite:  # la personne croit peut-être avoir donné son accord
                    self._dire(ACCORD_A_L_ECRAN, "annonce")
            entendu, self._entendu = self._entendu, None
            self._actualiser()

            try:
                if interrompre:
                    en_plus = not await self._interrompre(agent)
                # Coupée avant ou pendant l'annonce, la note de coupure dit jusqu'où ; après, c'est encore le début seul.
                debut = debut_seul if entendu in (None, SUITE) else None
                note = consigne.note(
                    datetime.now(UTC),
                    entendu,
                    en_cours=en_plus,
                    debut=debut,
                    non_dite=non_dite,
                    au_telephone=self._au_telephone,
                )
                etat = await agent.envoyer(texte, note)
            except EnvoiRate as echec:
                self._debut_seul = self._debut_seul or debut_seul  # pas confirmé : la personne va le redire
                if interrompre:  # jetée, elle ne sera pas dite entre-temps
                    self._non_dite = non_dite
                self._calmer()
                self._tour = self._tour and en_plus
                self._sans_reponse = False
                if isinstance(echec, LigneCoupee):
                    self._perdu = (texte, self._horloge())
                    self._dire(LIGNE_COUPEE, "annonce")
                else:
                    self._dire(ENVOI_RATE, "annonce")
            else:
                lu = self._a_nous  # l'agent a pu lire le message, et même y répondre, avant que l'envoi n'aboutisse
                if etat == "parti" and en_plus:  # le tour s'est fini entre-temps
                    if self._sans_reponse or not lu:
                        self._patienter(phrase.fin)
                elif etat == "en_file" and (en_plus or not interrompre):
                    self._calmer()
                    self._sans_reponse = False
                    self._mesure = None
                    if not lu and not (self._accords or self._endormies):
                        self._dire(NOTE, "annonce")
                    elif not lu and not redite:
                        self._dire(ACCORD_A_L_ECRAN, "annonce")
            self._actualiser()

    async def _interrompre(self, agent: Agent) -> bool:
        """Vrai si l'agent est libre pour le message qui va partir.

        Faux si l'arrêt a raté : le message attendra la fin de la réponse, qui reste tue. Faux aussi si un autre
        message attendait : l'agent, arrêté, enchaîne sur lui, et on peut l'apprendre avant ou après la réponse.

        Ce que l'agent fait pendant la demande est en suspens : arrêté, c'est du passé ; sinon, un accord qu'il
        demande compte encore.
        """
        self._reponse.abandonner()
        self._en_suspens = []
        echec: EnvoiRate | None = None
        try:
            await agent.interrompre()
        except EnvoiRate as erreur:
            echec = erreur
            self._reponse.reprendre()
        suspens, self._en_suspens = self._en_suspens, None
        for ev in suspens:
            self._suivre_l_agent(ev)
        if isinstance(echec, LigneCoupee):
            raise echec
        return self._reponse.depassee and not self._en_file  # un message déjà pris a mis fin à « dépassée »

    # -- ce que fait l'agent ------------------------------------------------------------------------------------------

    async def _suivre(self, agent: Agent) -> None:
        async with aclosing(agent.suivre()) as flux:
            async for ev in flux:
                if self._en_suspens is not None:
                    self._en_suspens.append(ev)
                    continue
                self._suivre_l_agent(ev)
                self._actualiser()

    def _suivre_l_agent(self, ev: Evenement) -> None:
        self._suivre_la_file(ev)
        if ev.kind == "decision_rendue":  # à l'écran, même quand l'agent vient d'être arrêté
            self._accords.discard(ev.tool_id)
            self._endormies.pop(ev.tool_id, None)
            self._demandes.pop(ev.tool_id, None)
        for phrase in self._reponse.lire(ev):
            self._repondre(phrase)
        if self._reponse.depassee:
            return
        if ev.cause == "interrompu":
            self._taire_le_travail()
        if ev.kind == "texte" and ev.raw_type in _TEXTE_A_LIRE and ev.text.strip():
            self._a_lire = True
        match ev.kind:
            case "texte" if ev.raw_type == "content_block_delta":
                self._tour = True
                self._sans_reponse = False
            case "outil_debut" if ev.tool_id and ev.tool_id not in self._outils:
                self._outils.add(ev.tool_id)
                self._tour = True
                self._sans_reponse = False
                self._dire_l_etape(ev.tool)
            case "decision_attendue":
                self._demander_l_accord(ev)
            case "fin":
                fait = ev.cause not in ("interrompu", "veille")
                if fait and self._a_nous and self._neuve and self._a_lire and not self._coupee:
                    self._dire(A_L_ECRAN, "annonce")  # rien n'en a été dit : se taire laisserait attendre
                self._finir_le_tour(fait=fait)
            case "erreur":
                if self._tour:
                    self._dire(ERREUR, "annonce")
                self._finir_le_tour()
            case "systeme":
                self._lire_un_signe(ev)

    def _suivre_la_file(self, ev: Evenement) -> None:
        match ev.cause:
            case "message_en_file":
                self._en_file.add(ev.tool_id)
            case "message_suivant" | "message_parti" | "message_retire":
                self._en_file.discard(ev.tool_id)
            # Un arrêt a vidé la file.
            case "messages_abandonnes":
                self._en_file.clear()
            # Ces fins disent que rien n'attend, à peu près : un « message_en_file » publié juste avant un « success »
            # est oublié jusqu'à son « message_parti ».
            case "success" | "interrompu" if ev.kind == "fin":
                self._en_file.clear()

    def _lire_un_signe(self, ev: Evenement) -> None:
        match ev.cause:
            case "abonne":
                self._pret = True
            case "relire":  # on ne sait plus ce que fait l'agent : la suite du flux le dira, demandes comprises
                self._endormies.clear()
                self._finir_le_tour()
            case "message_parti" | "message_suivant":
                self._outils.clear()
                self._accords.clear()
                self._tour = self._neuve = True
                self._a_lire = self._coupee = False
                self._a_nous = ev.text.strip() == self._envoye.strip()
                if self._a_nous and ev.cause == "message_parti":
                    self._sans_reponse = True
            case "veille":  # la demande s'endort avec son tour, et reste posée
                self._demander_l_accord(ev)
                self._accords.discard(ev.tool_id)
                self._endormies[ev.tool_id] = {"outil": ev.tool, "objet": lire_la_demande(ev)[1]}
                self._tour = False

    def _finir_le_tour(self, *, fait: bool = False) -> None:
        self._tour = self._sans_reponse = self._a_lire = False
        if not fait:
            self._entendu = None  # la prochaine note dirait fait un travail qui ne l'est pas
        self._outils.clear()
        self._accords.clear()
        self._calmer()

    def _taire_le_travail(self) -> None:
        """Arrêté à l'écran ou d'ailleurs : plus rien n'en est dit, ni la phrase en cours, ni ce qui attendait."""
        self._reponse.taire()
        self._retenues.clear()
        if self._bouche.parle:
            self._bouche.trancher("tout")  # sans attendre : la réponse suivante est peut-être déjà reçue

    def _demander_l_accord(self, ev: Evenement) -> None:
        if ev.tool_id in self._accords or ev.tool_id in self._endormies:
            return
        self._accords.add(ev.tool_id)
        self._sans_reponse = False
        self._calmer()
        question, objet = lire_la_demande(ev)
        self._montrer("accord_attendu", outil=ev.tool, objet=objet)
        phrase = QUESTION if question else DEMANDE.format(liaisons.action(ev.tool))
        self._demandes[ev.tool_id] = phrase
        self._dire(phrase, "annonce")

    # -- ce qu'on dit -------------------------------------------------------------------------------------------------

    def _repondre(self, phrase: str) -> None:
        if self._neuve:
            self._neuve = False
            self._reponse_neuve = True
            self._bouche.dit.clear()
        self._entendu = None  # l'agent parle de nouveau : ce qu'on avait coupé est loin
        self._calmer()
        self._dosage.reponse_dite()
        if self._a_nous and self._mesure is not None:
            self._delais.append(self._horloge() - self._mesure)
            self._mesure = None
        self._dire(phrase, "reponse")

    def _dire(self, phrase: str, genre: Genre) -> None:
        if self._nette or self._retenues:
            self._retenues.append((phrase, genre))
            return
        self._montrer("texte", qui="assistant", texte=phrase, definitif=True)
        if genre == "reponse":
            self._suivre_la_suite(phrase)
        self._bouche.dire(phrase, genre)
        self._baisser(self._parole)

    def _suivre_la_suite(self, phrase: str) -> None:
        """Retient que « Je continue ? » a été demandé, jusqu'au prochain message ou à une autre réponse."""
        if phrase == SUITE:
            self._debut_seul = self._derniere_dite
        else:
            if self._reponse_neuve:
                self._debut_seul = None
            self._derniere_dite = phrase
        self._reponse_neuve = False

    def _rendre_les_retenues(self) -> bool:
        """Vrai si une demande d'accord en était : elle dit déjà où répondre. Réglée entre-temps, elle se tait."""
        retenues, self._retenues = self._retenues, []
        posees = self._demandes_posees()
        demande = False
        for phrase, genre in retenues:
            est_une_demande = genre == "annonce" and _est_une_demande(phrase)
            if est_une_demande and phrase not in posees:
                continue
            demande = demande or est_une_demande
            self._dire(phrase, genre)
        return demande

    def _jeter_les_reponses_retenues(self) -> None:
        self._retenues = [(phrase, genre) for phrase, genre in self._retenues if genre != "reponse"]

    def _jusqu_ou(self) -> str | None:
        return None if self._neuve else self._bouche.entendu()

    def _dire_l_etape(self, outil: str) -> None:
        self._calmer()
        self._montrer("etape", texte=liaisons.etape(outil))
        if self._parole or self._bouche.repond or self._bouche.annonce:
            return
        if phrase := self._dosage.etape(outil):
            self._bouche.dire(phrase, "etape")

    def _patienter(self, fin: float, *, liaison: bool = True) -> None:
        self._calmer()
        self._patience = self._lancer(self._meubler(fin, liaison))

    def _calmer(self) -> None:
        if self._patience is not None:
            self._patience.cancel()
            self._patience = None

    async def _meubler(self, fin: float, liaison: bool) -> None:
        """Une liaison, puis la vérité si la réponse tarde, puis plus rien."""
        for delai, retard in ((LIAISON_S, None), (TARDE_S, TARDE), (TARDE_ENCORE_S, TARDE_ENCORE)):
            await self._dormir(max(0.0, fin + delai - self._horloge()))
            if self._parole:
                continue
            if phrase := retard or (liaison and self._dosage.liaison()):
                self._bouche.dire(phrase, "liaison")
                self._actualiser()

    # -- le client ----------------------------------------------------------------------------------------------------

    def _montrer(self, type: str, **champs: Any) -> None:
        self._messages.put_nowait((type, champs))

    def _actualiser(self) -> None:
        if self._bouche.parle:
            etat = "parle"
        elif not self._pret:
            etat = "prepare"
        elif self._tour and not self._accords:  # un accord posé attend la personne
            etat = "reflechit"
        else:
            etat = "ecoute"
        if etat != self._etat:
            self._etat = etat
            self._montrer("etat", etat=etat)
            if etat == "reflechit":  # la page y oublie la demande : celle qui dort attend toujours
                for demande in self._endormies.values():
                    self._montrer("accord_attendu", **demande)

    async def _diffuser(self) -> None:
        while (message := await self._messages.get()) is not None:
            type, champs = message
            await self._sortie.message(type, **champs)
        await self._sortie.terminer()

    # -- les tâches et la fin -----------------------------------------------------------------------------------------

    def _lancer(self, travail: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        tache = asyncio.get_running_loop().create_task(travail)
        self._taches.add(tache)
        tache.add_done_callback(self._constater)
        return tache

    def _constater(self, tache: asyncio.Task[None]) -> None:
        """Une tâche qui échoue met fin à l'échange : à demi mort, il laisserait la personne parler dans le vide."""
        self._taches.discard(tache)
        if tache.cancelled() or (erreur := tache.exception()) is None:
            return
        if isinstance(erreur, AccesRetire):
            self._mettre_fin("acces_retire", "La conversation n'est plus accessible")
            return
        # Le type et l'endroit, jamais le message : il peut reprendre ce qui a été dit.
        cadre = traceback.extract_tb(erreur.__traceback__)[-1]
        journal.error("Échec de l'échange : %s (%s:%d)", type(erreur).__name__, Path(cadre.filename).name, cadre.lineno)
        self._mettre_fin("interne", "La voix a rencontré une erreur.")

    def _mettre_fin(self, code: str, phrase: str) -> None:
        if self._fini:
            return
        self._fini = True
        for tache in self._taches - {self._diffusion}:
            tache.cancel()
        self._montrer("erreur", code=code, phrase=phrase)
        self._messages.put_nowait(None)
        self._lancer(self._finir_sans_attendre())

    def _voix_en_panne(self) -> None:
        self._mettre_fin("voix_en_panne", "La voix ne répond plus : la réponse est à l'écran.")

    async def _finir_sans_attendre(self) -> None:
        """Un client qui ne lit plus retiendrait l'erreur, et la fin avec elle."""
        await self._dormir(FIN_S)
        await self._sortie.terminer()

    def _noter_la_fin(self) -> None:
        delais = "aucun délai"
        if self._delais:
            delais = f"délai médian {statistics.median(self._delais):.1f} s, le plus long {max(self._delais):.1f} s"
        duree = self._horloge() - self._debut
        journal.info("Échange fini : durée %.0f s, prises de parole : %d, %s", duree, self._prises, delais)


def _est_une_demande(phrase: str) -> bool:
    return phrase == QUESTION or phrase.startswith(DEMANDE.partition("{")[0])


def _dernier_morceau(phrase: PhraseFinie | PhraseReprise) -> str:
    return phrase.suite if isinstance(phrase, PhraseReprise) else phrase.texte
