"""Harness — seul module qui construit une ligne de commande `claude`."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import select
import signal
import subprocess
import tempfile
import threading
import time
import uuid
import weakref
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from mcp_gateway.atelier.claude_home import (
    aligner_le_lien_claude,
    binaire_claude_le_plus_recent,
    preparer_claude_home,
    sync_claude_home,
)
from mcp_gateway.atelier.config import (
    EFFORT_SUR_LA_PASSERELLE,
    OBSOLETES,
    AtelierSettings,
    effort_accepte_partout,
    fenetre_du_modele,
)
from mcp_gateway.atelier.decisions import (
    MARQUE_DE_L_ATELIER,
    Demande,
    RegistreDesDecisions,
    reglages_cli,
    reponse_autorisee,
    reponse_refusee,
)
from mcp_gateway.atelier import abonnement
from mcp_gateway.atelier.events import AtelierEvent, parse_stream_json_line
from mcp_gateway.atelier.mcp_sync import materialize_mcp_config

log = logging.getLogger("atelier.harness")


# Le lecteur de l'interface ne se sert que de ces enregistrements. Le flux
# du CLI en contient bien d'autres — chaque fragment de texte arrive en
# `stream_event` — qui ne servent qu'a l'affichage en direct, deja assure
# par le canal SSE. Les garder gonflait le journal d'un facteur dix, que le
# navigateur retelechargeait et relisait a chaque ouverture.
TYPES_UTILES = frozenset({"assistant", "user", "result"})
_TYPE = re.compile(r'"type"\s*:\s*"([a-z_-]+)"')


def ligne_a_conserver(ligne: str) -> bool:
    trouve = _TYPE.search(ligne)
    return bool(trouve) and trouve.group(1) in TYPES_UTILES


# Les trois façons dont la même phrase nous arrive : en fragments pendant
# qu'elle s'écrit, en bloc quand elle est finie, et une dernière fois dans la
# ligne de résultat.
FRAGMENTS = ("content_block_delta", "text_delta")
REFLEXION = ("thinking", "thinking_delta")


def retenir_le_texte(retenus: list[str], ev: AtelierEvent) -> list[str]:
    """Ce que l'agent a dit, une fois — pas trois.

    Mesuré : « Le fichier a1.txt contient 120 lignes. » revenait trois fois
    dans le résultat d'un tour, parce qu'on additionnait les fragments, puis
    le bloc complet, puis la ligne de résultat. Ce texte-là est ce qu'un agent
    piloté rend à qui l'a lancé : le tripler, c'est tripler la réponse.

    On ne garde donc que les blocs complets. La ligne de résultat ne sert que
    si rien n'est venu avant elle — c'est le cas d'un CLI qui n'émet pas ses
    messages en cours de route.
    """
    if ev.kind != "texte" or not ev.text:
        return retenus
    if ev.raw_type in REFLEXION or ev.raw_type in FRAGMENTS:
        return retenus
    if ev.raw_type == "result_text" and retenus:
        return retenus
    retenus.append(ev.text)
    return retenus


def ligne_datee(ligne: str) -> str:
    """La ligne du CLI avec l'heure de son arrivée, sans la relire.

    Son flux ne date pas toujours ce qu'il dit : la réponse prenait alors
    l'heure de la question. Notre heure passe en premier ; si le CLI donne la
    sienne plus loin, c'est la dernière lue qui compte, donc la sienne.
    """
    if not ligne.startswith('{"'):
        return ligne
    return f'{{"timestamp":"{datetime.now(timezone.utc).isoformat()}",{ligne[1:]}'


def enregistrement_utilisateur(
    message: str, session_id: str, horodatage: str, identifiant: str = "", *, pendant_le_tour: bool = False
) -> str:
    """Ce que quelqu'un vient d'ecrire, tel que le journal doit le garder.

    Le CLI recoit la question en argument et ne la reemet pas dans son flux :
    sans cette ligne, une conversation relue ailleurs n'a plus que les
    reponses, et les messages de la personne restent dans le navigateur qui
    les a tapes.
    """
    ligne: dict[str, Any] = {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "text", "text": message}],
        },
        "session_id": session_id,
        "timestamp": horodatage,
        "parent_tool_use_id": None,
    }
    if identifiant:
        ligne["uuid"] = identifiant
    if pendant_le_tour:
        # Lu entre deux outils : la réponse en cours continue avec lui.
        ligne["pendantLeTour"] = True
    if message.startswith(MARQUE_DE_L_ATELIER):
        # Écrit par l'Atelier, pas par la personne : la mémoire et les
        # compteurs ne doivent pas le lui prêter (registre des défauts D-14).
        ligne["isSynthetic"] = True
    return json.dumps(ligne, ensure_ascii=False) + chr(10)


@dataclass
class TurnResult:
    session_id: str
    exit_code: int
    events: list[AtelierEvent] = field(default_factory=list)
    log_path: str = ""
    transcript_path: str = ""
    text: str = ""


class FileDesMessages:
    """Ce que la personne a écrit pendant qu'un tour travaille.

    Un message déposé est transmis aussitôt au CLI, qui l'intègre au tour en
    cours à la première occasion : entre deux outils, ou dès que la réponse
    est finie. C'est ce que fait Claude Code. L'Atelier attendait jusque-là la
    fin complète du tour, et un message écrit dans la seconde d'après restait
    dans une file que plus rien ne lisait.

    La file garde le message tant que le CLI n'a pas dit l'avoir pris (il le
    répète sur sa sortie, `--replay-user-messages`) : un tour qui tombe ne
    l'emporte donc pas, et il reste annulable jusque-là.
    """

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._files: dict[str, list[dict[str, Any]]] = {}
        self._noms: dict[str, str] = {}
        # Le tour en cours est, ou a été, en mode libre ; ou bien une phrase dite y est entrée. Jamais les deux.
        self._libres: set[str] = set()
        self._dits: set[str] = set()

    def deposer(
        self,
        session_id: str,
        texte: str,
        *,
        complet: str = "",
        autonome: bool = False,
        options: dict[str, Any] | None = None,
    ) -> str:
        """`complet` : ce que l'agent reçoit quand il diffère de ce qu'on montre (pièces jointes).

        `options` : comment jouer le tour que ce message ouvrirait. Avec `jamais_libre` (une phrase dite), il
        n'entre pas non plus dans un tour en mode libre : il attend le sien.
        """
        message = {
            # Un UUID entier : c'est sous ce nom que le CLI connaît le message.
            "id": str(uuid.uuid4()),
            "texte": texte,
            "depose_le": datetime.now(timezone.utc).isoformat(),
            "complet": complet or texte,
            "autonome": autonome,
            "options": options or {},
            "transmis": False,
        }
        with self._verrou:
            self._files.setdefault(session_id, []).append(message)
        return message["id"]

    def nommer(self, session_id: str, message_id: str) -> None:
        """L'identifiant du message qui va ouvrir un tour : le fil et le flux le portent tous deux."""
        with self._verrou:
            self._noms[session_id] = message_id

    def nom_du_message(self, session_id: str) -> str:
        with self._verrou:
            return self._noms.pop(session_id, "")

    def retirer(self, session_id: str) -> dict[str, Any] | None:
        """Le prochain message, s'il y en a un."""
        with self._verrou:
            file = self._files.get(session_id) or []
            if not file:
                self._files.pop(session_id, None)
                return None
            return file.pop(0)

    def retirer_par_id(self, session_id: str, message_id: str) -> dict[str, Any] | None:
        with self._verrou:
            file = self._files.get(session_id) or []
            for i, m in enumerate(file):
                if m["id"] == message_id:
                    return file.pop(i)
        return None

    def a_transmettre(self, session_id: str) -> list[dict[str, Any]]:
        """Les messages que le CLI n'a pas encore reçus, marqués transmis du même geste."""
        with self._verrou:
            neufs = [m for m in self._a_lire(session_id) if not m["transmis"]]
            for m in neufs:
                m["transmis"] = True
                if m["options"].get("jamais_libre"):
                    self._dits.add(session_id)
            return [dict(m) for m in neufs]

    def _a_lire(self, session_id: str) -> list[dict[str, Any]]:
        """Sous le verrou : la file, moins ce qui n'entre pas dans un tour libre."""
        libre = session_id in self._libres
        return [m for m in self._files.get(session_id) or [] if not (libre and m["options"].get("jamais_libre"))]

    def reste_a_lire(self, session_id: str) -> bool:
        """Un message attend-il que ce tour le lise ?"""
        with self._verrou:
            return bool(self._a_lire(session_id))

    def ouvrir_le_tour(self, session_id: str, *, libre: bool, dit: bool) -> None:
        with self._verrou:
            for ensemble, oui in ((self._libres, libre), (self._dits, dit)):
                (ensemble.add if oui else ensemble.discard)(session_id)

    def dit(self, session_id: str) -> bool:
        """Une phrase dite a-t-elle ouvert le tour en cours, ou y est-elle entrée ?"""
        with self._verrou:
            return session_id in self._dits

    def passer_en(self, session_id: str, mode: str) -> str:
        """Le mode du tour en cours change : rend celui à lui donner.

        Un tour où la voix est entrée ne devient pas libre. Et un tour qui l'a été ne prend plus de phrase dite,
        même repassé dans un autre mode : on ne sait pas quand le CLI l'applique.
        """
        with self._verrou:
            if mode == BYPASS and session_id in self._dits:
                return "default"
            if mode == BYPASS:
                self._libres.add(session_id)
            return mode

    def reprendre_les_transmis(self, session_id: str) -> None:
        """Le CLI s'est éteint sans les prendre : ils sont de nouveau à transmettre."""
        with self._verrou:
            for m in self._files.get(session_id) or []:
                m["transmis"] = False

    def transmis(self, session_id: str, message_id: str) -> bool:
        with self._verrou:
            return any(m["id"] == message_id and m["transmis"] for m in self._files.get(session_id) or [])

    def en_attente(self, session_id: str) -> list[dict[str, str]]:
        """Ce qui attend, tel qu'on le montre."""
        with self._verrou:
            return [
                {cle: m[cle] for cle in ("id", "texte", "depose_le")} for m in self._files.get(session_id) or []
            ]

    def annuler(self, session_id: str, message_id: str) -> bool:
        return self.retirer_par_id(session_id, message_id) is not None

    def vider(self, session_id: str) -> int:
        """La conversation s'arrête pour de bon : ce qui attendait n'a plus de porteur."""
        with self._verrou:
            return len(self._files.pop(session_id, []) or [])


class Harness(ABC):
    # Les questions qu'un tour attend. Déclaré sur le contrat parce que
    # les routes s'y adressent sans savoir lequel des deux harnais tourne.
    decisions: RegistreDesDecisions
    # Les messages écrits pendant qu'un tour travaille, en attente de leur départ.
    messages: FileDesMessages

    @abstractmethod
    def run_turn(
        self,
        session_id: str,
        message: str,
        *,
        cwd: Path,
        model: str | None,
        resume: bool,
        transcript_path: Path,
        log_path: Path,
        timeout_s: int,
        claude_session_id: str | None = None,
        mcp_config_path: Path | None = None,
        permission_mode: str = "",
        effort: str = "",
        peut_attendre: bool = False,
        agent_name: str = "",
        poids_initial: int = 0,
        on_event: Callable[[AtelierEvent], None] | None = None,
        regles_imposees: dict[str, list[str]] | None = None,
        env_en_plus: dict[str, str] | None = None,
    ) -> TurnResult: ...

    @abstractmethod
    def interrupt(self, session_id: str) -> bool: ...

    def interrompre_doucement(self, session_id: str) -> bool:
        """Arrête ce que fait l'agent sans éteindre son processus. Faux : à arrêter de force."""
        return False

    def glisser(self, session_id: str) -> bool:
        """Transmet au tour en cours les messages déposés. Faux : aucun tour ne peut les prendre."""
        return False

    def annuler_un_message(self, session_id: str, message_id: str) -> bool:
        """Retire un message que l'agent n'a pas encore lu. Faux s'il est trop tard."""
        return self.messages.annuler(session_id, message_id)

    def reveiller(self, session_id: str, **configuration: Any) -> bool:
        """Tient l'agent prêt pour son prochain message. Faux : il travaille, ou n'a pas pu l'être."""
        return False

    def changer_de_mode(self, session_id: str, mode: str) -> str:
        """Le mode de la conversation a changé : que son processus ne garde pas l'ancien.

        Rend ce qui a été fait : `aucun` (pas de processus gardé), `eteint`
        (un processus au repos, éteint : le tour suivant repart avec le bon
        mode) ou `envoye` (un tour travaille : le nouveau mode lui est
        transmis). Par défaut, rien à faire.
        """
        return "aucun"

    @abstractmethod
    def tour_en_cours(self, session_id: str) -> bool:
        """Un tour tourne-t-il vraiment pour cette conversation ?

        La fiche dit « en cours » ; ce n'est pas la même chose. Un service
        redémarré, un processus tué, et la fiche garde son état alors que plus
        rien ne travaille. Seul le harnais sait, parce que c'est lui qui tient
        les processus.
        """


class FakeHarness(Harness):
    """Harness factice — flux fixe, sans appeler claude (test modularité)."""

    def __init__(self, decisions_dir: Path | None = None) -> None:
        self._memory: dict[str, str] = {}
        self._running: dict[str, bool] = {}
        # Le harnais factice ne pose jamais de question, mais le registre doit
        # exister : les routes s'y adressent sans savoir lequel des deux tourne.
        # Le dossier n'est créé qu'à la première écriture, donc jamais ici.
        self.decisions = RegistreDesDecisions(
            decisions_dir or Path(tempfile.gettempdir()) / "atelier-decisions-fictives"
        )
        self.messages = FileDesMessages()
        # Ce que chaque tour a reçu (les derniers seulement) : les tests des
        # lancements y lisent le mode, la durée, les règles et l'environnement.
        self.appels: list[dict[str, Any]] = []
        # Rappel facultatif, joué pendant le tour dans le dossier et avec
        # l'environnement que recevrait l'agent : un test y fait ce qu'un agent
        # ferait (commiter, tenter de pousser).
        self.pendant_le_tour: Callable[..., None] | None = None
        self.modes_changes: list[tuple[str, str]] = []

    def run_turn(
        self,
        session_id: str,
        message: str,
        *,
        cwd: Path,
        model: str | None,
        resume: bool,
        transcript_path: Path,
        log_path: Path,
        timeout_s: int,
        claude_session_id: str | None = None,
        mcp_config_path: Path | None = None,
        permission_mode: str = "",
        effort: str = "",
        peut_attendre: bool = False,
        agent_name: str = "",
        poids_initial: int = 0,
        on_event: Callable[[AtelierEvent], None] | None = None,
        regles_imposees: dict[str, list[str]] | None = None,
        env_en_plus: dict[str, str] | None = None,
    ) -> TurnResult:
        self._running[session_id] = True
        self.appels.append(
            {
                "session_id": session_id,
                "message": message,
                "cwd": str(cwd),
                "permission_mode": permission_mode,
                "timeout_s": timeout_s,
                "peut_attendre": peut_attendre,
                "agent_name": agent_name,
                "model": model,
                "regles_imposees": regles_imposees or {},
                "env_en_plus": dict(env_en_plus or {}),
            }
        )
        del self.appels[:-50]
        log_path.parent.mkdir(parents=True, exist_ok=True)
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        if self.pendant_le_tour is not None:
            self.pendant_le_tour(
                session_id=session_id, message=message, cwd=cwd, env=dict(env_en_plus or {})
            )
        lower = message.lower()
        if "retiens" in lower or "retenir" in lower:
            import re

            nums = re.findall(r"\d+", message)
            if nums:
                self._memory[session_id] = nums[-1]
            text = "mémorisé."
        elif "quel nombre" in lower or "quel" in lower and "nombre" in lower:
            text = self._memory.get(session_id, "?")
        else:
            text = f"echo:{message}"

        events = [
            AtelierEvent(kind="texte", session_id=session_id, text=text, raw_type="fake"),
            AtelierEvent(kind="fin", session_id=session_id, cause="fake", raw_type="fake"),
        ]
        for ev in events:
            if on_event is not None:
                on_event(ev)
        line = (
            '{"type":"assistant","message":{"content":[{"type":"text","text":%s}]}}\n'
            % __import__("json").dumps(text)
        )
        with transcript_path.open("a", encoding="utf-8") as tf:
            tf.write(
                enregistrement_utilisateur(
                    message, session_id, datetime.now(timezone.utc).isoformat()
                )
            )
            tf.write(line)
            tf.write(
                '{"type":"result","subtype":"success","result":%s}\n'
                % __import__("json").dumps(text)
            )
        log_path.write_text(f"fake turn ok model={model}\n", encoding="utf-8")
        self._running[session_id] = False
        return TurnResult(
            session_id=session_id,
            exit_code=0,
            events=events,
            log_path=str(log_path),
            transcript_path=str(transcript_path),
            text=text,
        )

    def interrupt(self, session_id: str) -> bool:
        self._running[session_id] = False
        return True

    def changer_de_mode(self, session_id: str, mode: str) -> str:
        self.modes_changes.append((session_id, mode))
        return "aucun"

    def tour_en_cours(self, session_id: str) -> bool:
        return bool(self._running.get(session_id))


# Les modes : une seule liste pour l'app, VS Code et le terminal
# (`docs/vision/profils-acces.md`, et `modes_permission` pour où ils vivent).
#
#   mode                edition   commande   hors projet
#   plan                non       non        —
#   default             demande   demande    demande
#   acceptEdits         oui       oui        demande
#   bypassPermissions   oui       oui        oui
#
# « demande » se lit à la lettre depuis que le harnais tient le canal : le CLI
# ne refuse plus, il pose la question et attend. La mémoire des décisions rend
# `default` tenable : on accorde une fois, on ne repose plus.
#
# Les anciens noms se lisent encore : `manual` est l'autre nom de `default`
# (l'extension et le CLI le disent tous deux) ; `auto` repose sur un
# classifieur que la passerelle LLM du pod ne sert pas, et demandait avant
# d'écrire là où `acceptEdits` écrit : il devient `default`, qui n'accorde rien
# de plus. `dontAsk` refuse tout : il n'est pas proposé.
from mcp_gateway.atelier.modes_permission import (  # noqa: E402
    BYPASS,
    MODE_DU_SERVICE as MODE_PERMISSION_DEFAUT,
    MODES as MODES_PERMISSION,
    normaliser as _normaliser_le_mode,
)

# Gardé pour les appelants d'avant : un tour sans interlocuteur ne reçoit plus
# de bypass implicite. Il suit la même règle que les autres surfaces
# (conversation, puis projet, puis service).
MODE_SANS_INTERLOCUTEUR = MODE_PERMISSION_DEFAUT
NIVEAUX_EFFORT = ("low", "medium", "high", "xhigh", "max")
# Les niveaux acceptés partout, et celui par défaut : voir `config.py`.


# Un verrou par processus : la réponse à une autorisation, un message glissé dans le
# tour et une commande partent de fils différents, et deux lignes JSON ne se mêlent pas.
_VERROUS_D_ENTREE: weakref.WeakKeyDictionary[Any, threading.Lock] = weakref.WeakKeyDictionary()
_VERROU_DES_VERROUS = threading.Lock()


def ecrire_a_l_entree(proc: subprocess.Popen[Any], objet: dict[str, Any]) -> bool:
    """Écrit une ligne sur l'entrée du CLI. Faux si plus personne ne la lit."""
    if proc.poll() is not None or proc.stdin is None or proc.stdin.closed:
        return False
    with _VERROU_DES_VERROUS:
        verrou = _VERROUS_D_ENTREE.setdefault(proc, threading.Lock())
    try:
        with verrou:
            proc.stdin.write(json.dumps(objet, ensure_ascii=False) + chr(10))
            proc.stdin.flush()
        return True
    except (OSError, ValueError):
        return False


@dataclass
class ProcessusVivant:
    """Un `claude` gardé entre deux tours d'une même conversation.

    Sa sortie d'erreur est lue par un fil à part dès sa naissance : lue à la
    fin du tour, comme avant, elle attendrait un processus qui ne finit plus
    — et un tube jamais lu finit par bloquer celui qui y écrit.

    Sa sortie standard aussi, ligne à ligne, dans une file. Surveiller le
    tube avec `select` puis lire par `readline` perdait des lignes de vue :
    `readline` avale tout ce qui est arrivé d'un bloc, en rend une ligne et
    garde le reste dans sa mémoire tampon, que `select` ne voit pas. Quand le
    CLI écrivait sa réponse et son `result` d'un même trait, le `result`
    restait en mémoire et le tour attendait l'échéance, marqué
    `timeout_mural`. Constaté sous Linux, en CI ; Windows y échappait parce
    que `select` n'y écoute pas un tube.
    """

    proc: subprocess.Popen[Any]
    cli_id: str
    empreinte: str
    log_path: Path
    dernier_usage: float = field(default_factory=time.monotonic)
    erreurs: list[str] = field(default_factory=list)
    lecteur: threading.Thread | None = None
    sortie: queue.Queue[str] = field(default_factory=queue.Queue)
    lecteur_sortie: threading.Thread | None = None
    # Les commandes envoyées au CLI (`control_request`) qui attendent leur réponse.
    commandes: dict[str, queue.Queue[dict[str, Any]]] = field(default_factory=dict)

    def commander(self, requete: dict[str, Any], delai_s: float) -> dict[str, Any] | None:
        """Envoie une commande au CLI et rend sa réponse ; `None` s'il ne répond pas à temps.

        La réponse est lue par le fil de la sortie, pas par le tour : celui-ci
        peut être arrêté sur une demande d'autorisation.
        """
        ident = f"atelier-{uuid.uuid4().hex[:12]}"
        boite: queue.Queue[dict[str, Any]] = queue.Queue()
        self.commandes[ident] = boite
        try:
            if not ecrire_a_l_entree(
                self.proc, {"type": "control_request", "request_id": ident, "request": requete}
            ):
                return None
            return boite.get(timeout=delai_s)
        except queue.Empty:
            return None
        finally:
            self.commandes.pop(ident, None)

    def _est_une_reponse(self, ligne: str) -> bool:
        """Vrai si la ligne répond à une de nos commandes : elle n'est pas pour le tour."""
        if '"control_response"' not in ligne:
            return False
        try:
            objet = json.loads(ligne)
        except ValueError:
            return False
        if not isinstance(objet, dict) or objet.get("type") != "control_response":
            return False
        reponse = objet.get("response") or {}
        boite = self.commandes.get(str(reponse.get("request_id") or ""))
        if boite is not None:
            boite.put(reponse)
        return True

    def lire_la_sortie(self) -> None:
        flux = self.proc.stdout
        if flux is None:
            return

        def lire() -> None:
            try:
                for ligne in flux:
                    if not self._est_une_reponse(ligne):
                        self.sortie.put(ligne)
            except (OSError, ValueError):
                pass

        self.lecteur_sortie = threading.Thread(target=lire, name="atelier-stdout", daemon=True)
        self.lecteur_sortie.start()

    def sortie_epuisee(self, delai: float = 0.5) -> bool:
        """Vrai quand plus aucune ligne ne viendra : tube fermé, file vide.

        Un processus mort peut laisser des lignes dans le tube que le fil n'a
        pas encore rangées ; on lui laisse `delai` pour finir. Au-delà — un
        petit-enfant qui garde le tube ouvert —, on ne l'attend pas.
        """
        if self.lecteur_sortie is not None:
            self.lecteur_sortie.join(timeout=delai)
        return self.sortie.empty()

    def purger_la_sortie(self) -> None:
        """Jette ce que le processus a pu écrire entre deux tours.

        Rien n'est attendu là — le CLI se tait quand on ne lui parle pas —
        mais une ligne oubliée serait lue comme le début du tour suivant.
        """
        while True:
            try:
                self.sortie.get_nowait()
            except queue.Empty:
                return

    def lire_les_erreurs(self) -> None:
        flux = self.proc.stderr
        if flux is None:
            return

        def lire() -> None:
            try:
                for ligne in flux:
                    self.erreurs.append(ligne)
            except (OSError, ValueError):
                pass

        self.lecteur = threading.Thread(target=lire, name="atelier-stderr", daemon=True)
        self.lecteur.start()

    def laisser_arriver_les_erreurs(self, pas: float = 0.02, maximum: float = 0.5) -> None:
        """Laisse le fil de lecture livrer ce que le CLI vient d'écrire sur stderr.

        Un tour qui finit sans que le processus meure ne peut pas attendre la
        fin du fil (il ne finit pas). Mais l'erreur écrite juste avant la ligne
        de résultat voyage par un autre tube, lu par un autre fil : lue aussitôt
        après le résultat, elle pouvait ne pas encore être là, et se perdait.
        On attend donc que le fil se tienne tranquille — deux lectures
        identiques de suite —, au plus `maximum` secondes.
        """
        fin = time.monotonic() + maximum
        avant = -1
        while time.monotonic() < fin:
            n = len(self.erreurs)
            if n == avant:
                return
            avant = n
            time.sleep(pas)

    def attendre_les_erreurs(self, delai: float = 2.0) -> None:
        if self.lecteur is not None:
            self.lecteur.join(timeout=delai)


def ligne_disponible(flux: Any, delai: float) -> str:
    """Lit une ligne, ou rend la main au bout de `delai` secondes.

    `flux` est d'ordinaire la file où un fil range la sortie du CLI (voir
    `ProcessusVivant`) ; un flux ouvert est encore accepté.

    `readline` seul bloque tant que le CLI n'écrit rien. L'échéance du tour se
    trouvait alors hors d'atteinte : elle n'est vérifiée qu'entre deux lignes,
    et un CLI silencieux — le temps d'un appel réseau, ou d'une série de refus
    automatiques — ne produit pas de ligne. Un tour pouvait ainsi dépasser
    largement son échéance sans que rien ne le rappelle. Constaté sur le pod :
    douze minutes pour une échéance de dix.

    Là où `select` ne sait pas écouter un tube — Windows —, on retombe sur la
    lecture bloquante, qui reste correcte : c'est le pod qui fait tourner des
    tours, et il est POSIX.
    """
    if isinstance(flux, queue.Queue):
        try:
            return flux.get(timeout=delai)
        except queue.Empty:
            return ""
    try:
        prets, _, _ = select.select([flux], [], [], delai)
    except (OSError, ValueError, TypeError):
        return flux.readline()
    return flux.readline() if prets else ""


def est_un_resultat(ligne: str) -> bool:
    """La ligne qui clôt un message du CLI.

    Reconnue en la lisant, pas à la lettre : `"type":"result"` collé est la
    forme du vrai CLI, mais un test qui l'écrit avec une espace laissait le
    tour attendre une fin déjà passée.
    """
    if '"result"' not in ligne:
        return False
    try:
        objet = json.loads(ligne)
    except ValueError:
        return False
    return isinstance(objet, dict) and objet.get("type") == "result"


def message_pris(ligne: str) -> str:
    """L'identifiant du message que le CLI vient de prendre, vide pour toute autre ligne.

    Avec `--replay-user-messages`, le CLI répète un message à l'instant où il
    l'intègre : c'est là, et pas à l'envoi, qu'il a sa place dans le fil.
    """
    if '"isReplay"' not in ligne:
        return ""
    try:
        objet = json.loads(ligne)
    except ValueError:
        return ""
    if not isinstance(objet, dict) or objet.get("type") != "user" or objet.get("isReplay") is not True:
        return ""
    return str(objet.get("uuid") or "")


# Au-delà, un CLI qui devait enchaîner sur un message et se tait est tranché.
SILENCE_APRES_REPONSE_S = 20.0
# Le temps laissé au CLI pour rendre la fin d'un tour qu'on arrête, avant de l'éteindre.
ARRET_DOUX_MAX_S = 8.0


def fin_telle_qu_elle_est(dits: list[AtelierEvent], *, interrompu: bool, encore: bool) -> list[AtelierEvent]:
    """Ce que la fin d'une réponse veut dire pour qui regarde.

    Un arrêt demandé n'est pas une erreur, même si le CLI le rend ainsi. Et
    tant qu'un message attend, le tour continue : annoncer « fin » ferait
    croire la conversation libre.
    """
    rendus: list[AtelierEvent] = []
    for ev in dits:
        if ev.kind not in ("fin", "erreur"):
            rendus.append(ev)
        elif interrompu and encore:
            rendus.append(AtelierEvent(kind="systeme", session_id=ev.session_id, cause="interrompu", uuid=ev.uuid))
        elif interrompu:
            ev.kind, ev.cause = "fin", "interrompu"
            rendus.append(ev)
        elif not encore:
            rendus.append(ev)
        elif ev.kind == "erreur":
            rendus.append(
                AtelierEvent(kind="systeme", session_id=ev.session_id, cause="message_systeme", text=ev.cause, uuid=ev.uuid)
            )
    return rendus


def demande_de_decision(session_id: str, ligne: str) -> Demande | None:
    """Reconnaît, dans le flux, une question posée à l'hôte.

    Le CLI mêle ses `control_request` au reste de sa sortie. Seul le sous-type
    `can_use_tool` nous concerne : c'est la demande d'autorisation, celle qui
    bloque le tour tant qu'on n'a pas répondu.
    """
    if '"control_request"' not in ligne:
        return None
    try:
        objet = json.loads(ligne)
    except ValueError:
        return None
    if not isinstance(objet, dict) or objet.get("type") != "control_request":
        return None
    requete = objet.get("request")
    if not isinstance(requete, dict) or requete.get("subtype") != "can_use_tool":
        return None
    return Demande.depuis_control_request(
        str(objet.get("request_id") or ""), session_id, requete
    )


def mode_permission_valide(mode: str | None) -> str:
    """Le mode demandé, dans la liste des quatre ; celui par défaut sinon."""
    return _normaliser_le_mode(mode) or MODE_PERMISSION_DEFAUT


def effort_valide(niveau: str | None) -> str:
    """Le niveau demandé s'il est connu, rien sinon — le CLI décidera."""
    choix = (niveau or "").strip().lower()
    return choix if choix in NIVEAUX_EFFORT else ""


class ClaudeHarness(Harness):
    """Spawn `claude -p` avec stream-json. Seul endroit autorisé à citer claude."""

    def __init__(self, settings: AtelierSettings) -> None:
        self.settings = settings
        self._procs: dict[str, subprocess.Popen[Any]] = {}
        # Les processus gardés entre deux tours, et les conversations dont un
        # tour travaille vraiment. Un processus vivant n'est pas un tour en
        # cours : c'est la seconde qui dit si l'agent travaille.
        self._vivants: dict[str, ProcessusVivant] = {}
        self._en_tour: set[str] = set()
        # Les tours dont le processus n'est pas encore parti, et ceux qu'on a
        # arrêtés dans cet intervalle : l'arrêt ne trouvait rien à arrêter, et
        # le tour partait quand même.
        self._en_demarrage: set[str] = set()
        self._arretes_au_depart: set[str] = set()
        # Les tours arrêtés en douceur, dont le CLI n'a pas encore rendu la fin.
        self._interrompus: set[str] = set()
        # Un résumé de la conversation (`/compact`) se joue sans garde-fou et sans
        # outils : aucun message de la personne ne s'y glisse, il attend le vrai tour.
        self._seuls: set[str] = set()
        # Un départ à la fois par conversation : un réveil et un tour n'en lancent pas chacun un.
        self._departs: dict[str, threading.Lock] = {}
        self._verrou = threading.Lock()
        self._veilleur: threading.Thread | None = None
        self._menage: threading.Thread | None = None
        self._menage_demande = False
        # Les questions qu'un tour attend. Portées par le harnais parce que
        # c'est lui qui les pose et se bloque dessus ; la route HTTP y dépose
        # la réponse depuis un autre fil.
        self.decisions = RegistreDesDecisions(settings.decisions_dir)
        self.messages = FileDesMessages()
        # Les conversations dont le tour doit s'arrêter parce qu'il a été mis
        # en veille (conversation → question), et ce que l'Atelier fait savoir
        # quand une question se pose ou s'endort (notifications, journal) : une
        # fonction qui ne lève jamais.
        self._veilles_demandees: dict[str, str] = {}
        self.avis: Callable[[str, Demande], None] | None = None
        # Les questions laissées par le service précédent restent
        # répondables, et leur réponse relance le travail.
        try:
            self.decisions.reveiller_les_traces()
        except OSError:
            pass

    def _variables_du_projet(self, cwd: Path | None) -> dict[str, str]:
        """Ce que le projet demande par `.atelier/env.json` (voir `env_projet`)."""
        from mcp_gateway.atelier.env_projet import variables_du_projet

        return variables_du_projet(self.settings.secrets_dir, Path(cwd) if cwd else None)

    def _env_impose(self, model: str | None = None) -> dict[str, str]:
        """Ce que le tour impose au CLI, au-dessus de tout fichier de réglages.

        Passé deux fois : dans l'environnement du processus, et par
        `--settings` — mesuré sur le pod (2.1.281), l'`env` de
        `~/.claude/settings.json` l'emporte sur l'environnement du processus,
        mais pas sur `--settings`. Sans cela, un repli vers la passerelle
        quand le relais manque serait annulé par le fichier global.

        La fenêtre est celle du modèle du tour : le CLI compacte de lui-même
        quand le décompte que lui rend le relais en approche.
        """
        from mcp_gateway.atelier.relais_llm import base_url_des_tours

        if abonnement.est_abonnement(model):
            return {}  # le CLI parle lui-même à Anthropic : rien à lui imposer
        impose = {
            "ANTHROPIC_BASE_URL": base_url_des_tours(self.settings),
            "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(fenetre_du_modele(model)),
        }
        if self.settings.max_output_tokens > 0:
            impose["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(self.settings.max_output_tokens)
        if self.settings.relais_llm:
            # `/model` liste les modèles du relais (SSPCloud, fournisseurs).
            impose["CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"] = "1"
        return impose

    def _env(
        self,
        agent_name: str = "",
        cwd: Path | None = None,
        session_id: str = "",
        model: str | None = None,
    ) -> dict[str, str]:
        env = os.environ.copy()
        # Le jeton GitHub vit dans un fichier que git lit à chaque usage (voir `git_repos.poser_credential_helper`). La variable du chart n'a servi qu'à le poser
        # au premier démarrage : elle vieillit sans qu'on la renouvelle, et un agent qui la lit pousse avec un jeton périmé.
        env.pop("ATELIER_GITHUB_TOKEN", None)
        # Un agent partage par les commandes `atelier_diffusion_*`, qui attendent l'accord de la personne ; pas avec ce jeton.
        env.pop("ATELIER_DIFFUSION_JETON", None)
        # Celui du service voix : l'Atelier seul l'appelle, pour la personne.
        env.pop("ATELIER_VOIX_JETON", None)
        try:
            from mcp_gateway.atelier import git_repos

            git_repos.poser_credential_helper(self.settings)
        except (OSError, ValueError):
            pass  # sans cela l'agent n'a pas git authentifié, mais le tour peut avoir lieu
        # Les réglages d'avant le relais, hérités d'un shell ou d'un pod
        # ancien : une fenêtre de compaction à 30 000 ferait compacter à tort,
        # et la levée du contrôle de fenêtre n'a plus d'objet.
        for ancien in OBSOLETES:
            env.pop(ancien, None)
        if abonnement.est_abonnement(model):
            # Le compte Claude : ni relais, ni clé de SSPCloud, ni réglages de
            # l'autre source. Le CLI lit sa connexion dans son dossier à part.
            for nom in abonnement.VARIABLES_A_RETIRER:
                env.pop(nom, None)
            dossier = abonnement.dossier_de_configuration(self.settings)
            dossier.mkdir(parents=True, exist_ok=True)
            env["CLAUDE_CONFIG_DIR"] = str(dossier)
        else:
            env.update(self._env_impose(model))
            key_path = self.settings.llm_key_path
            if key_path.is_file() and not env.get("ANTHROPIC_API_KEY"):
                env["ANTHROPIC_API_KEY"] = key_path.read_text(encoding="utf-8").strip()
        try:
            preparer_claude_home(self.settings)
        except OSError:
            pass
        env["PATH"] = str(self.settings.work_dir / "bin") + os.pathsep + env.get("PATH", "")
        # L'effort par défaut du CLI est `high`, et le modèle de repli de la
        # passerelle — celui du créneau haiku, qui sert aussi les sous-agents —
        # le refuse : « Unexpected reasoning effort high. Supported types are
        # xhigh, medium, and low ». Trois conversations en sont mortes en
        # plein travail, dont un lot entier non commité. On fixe un effort que
        # tous les modèles servis acceptent ; une conversation qui en demande
        # un autre le dit par `--effort`, qui prime.
        env["CLAUDE_CODE_EFFORT_LEVEL"] = effort_accepte_partout(self.settings.effort)
        # Les valeurs des références `${ATELIER_MCP_…}` (clé de l'Atelier,
        # secrets des connecteurs, variables des projets) : celles du fichier
        # d'environnement unique, `~/work/.secrets/claude-env.sh`, que VS Code,
        # le shell et wikichat chargent aussi. Relu à la source et régénéré à
        # chaque lancement, pour qu'un jeton renouvelé serve au tour suivant.
        from mcp_gateway.atelier.env_secrets import ecrire_le_fichier

        env.update(ecrire_le_fichier(self.settings))
        # Puis celles de ce projet-ci, qui priment sur la réunion de tous :
        # deux projets peuvent donner au même nom deux secrets différents.
        env.update(self._variables_du_projet(cwd))
        # Identité de la session auprès du coordinateur. Le `.mcp.json` la
        # relaie dans l'adresse SSE (`?agent=`). Sans elle, la session se
        # présente sans nom : sa mémoire s'écrit dans un sac anonyme et son
        # courrier n'a pas de destinataire.
        #
        # Une identité par conversation, pas par projet : deux fils ouverts
        # sur le même dossier doivent pouvoir se parler et recevoir chacun
        # leur réponse. Ce qu'ils partagent — la mémoire du projet — passe
        # par leur canal-projet commun, que le coordinateur retrouve depuis
        # leur dossier de travail.
        if agent_name:
            env["WIKICHAT_AGENT"] = agent_name
        # La conversation, pour les références `${ATELIER_SESSION}` que le
        # fichier effectif n'a pas résolues lui-même : un `.mcp.json` qu'un
        # outil lancé par l'agent relirait, un sous-processus `claude`. Le
        # processus n'est gardé d'un tour à l'autre que pour la même
        # conversation (`_vivants[session_id]`) : la valeur ne peut pas vieillir.
        # Hérité du poste, `ATELIER_SESSION` serait celui d'une autre : on
        # l'efface plutôt que de le laisser mentir.
        if session_id:
            env["ATELIER_SESSION"] = session_id
        else:
            env.pop("ATELIER_SESSION", None)
        return env

    def _resolve_claude_bin(self) -> Path:
        """Le binaire de nos tours : celui de VS Code d'abord.

        Une même conversation passe d'une surface à l'autre ; elle doit y
        trouver les mêmes outils, les mêmes agents, le même comportement. Le
        lien `~/work/bin/claude` ne vient qu'ensuite, pour un poste sans
        extension.

        Et le lien est réaligné ici, à chaque tour : le terminal et wikichat
        passent par lui. Aligné au seul démarrage, il était resté en 2.1.281
        quand l'extension, mise à jour après, lançait 2.1.282 (audit M2).
        """
        recent = binaire_claude_le_plus_recent()
        if recent is not None:
            try:
                aligner_le_lien_claude(self.settings)
            except OSError as exc:
                log.warning("lien claude non réaligné : %s", exc)
            return recent
        claude = self.settings.claude_bin
        if claude.is_symlink():
            target = claude.resolve()
            if target.is_file():
                return target
        elif claude.is_file():
            return claude
        from shutil import which

        found = which("claude")
        if found:
            return Path(found)
        raise FileNotFoundError(f"claude binary not found at {claude}")

    # Un battement pendant l'attente, pour que le flux vers le navigateur ne
    # s'endorme pas. Sans lui, une question laissée en suspens une heure
    # couperait la connexion, et l'écran n'apprendrait la réponse qu'au
    # rechargement.
    BATTEMENT_ATTENTE = 20.0

    @staticmethod
    def _ecrire_message(proc: subprocess.Popen[Any], texte: str, message_id: str = "") -> bool:
        """Dépose un message utilisateur sur l'entrée du CLI."""
        ligne: dict[str, Any] = {
            "type": "user",
            "message": {"role": "user", "content": [{"type": "text", "text": texte}]},
        }
        if message_id:
            ligne["uuid"] = message_id
        return ecrire_a_l_entree(proc, ligne)

    @staticmethod
    def _fermer_entree(proc: subprocess.Popen[Any]) -> None:
        """Dit au CLI qu'il n'y aura plus rien à lire, donc qu'il peut sortir."""
        if proc.stdin is None or proc.stdin.closed:
            return
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass

    def _repondre_au_cli(
        self,
        proc: subprocess.Popen[Any],
        request_id: str,
        reponse: dict[str, Any],
    ) -> None:
        """Rend la décision au CLI, qui attend sur son entrée."""
        ecrire_a_l_entree(
            proc,
            {
                "type": "control_response",
                "response": {"subtype": "success", "request_id": request_id, "response": reponse},
            },
        )

    def _arguments_des_regles(self, session_id: str) -> list[str]:
        """Ce qu'on a accordé dans ce fil, rendu au CLI par `--settings`.

        Un processus par tour : ce que le CLI a retenu pendant un tour meurt
        avec lui. À chaque tour on lui repasse donc les règles du fil, dans sa
        syntaxe, et c'est lui qui les applique — découpage des commandes,
        redirections, liste des commandes sûres : sa sémantique, pas la nôtre.
        Rien quand rien n'a été accordé.
        """
        reglages = reglages_cli(self.decisions.regles(session_id))
        if not reglages:
            return []
        return ["--settings", json.dumps(reglages, ensure_ascii=False)]

    def _arguments_de_reglages(
        self,
        session_id: str,
        model: str | None,
        regles_imposees: dict[str, list[str]] | None = None,
    ) -> list[str]:
        """Un seul `--settings` : les règles du fil, l'environnement imposé, et
        le refus des outils que la passerelle LLM simule (WebSearch).

        `regles_imposees` : celles d'un agent lancé (`lancements`), ajoutées à
        `permissions.allow` et `permissions.deny`. Un refus l'emporte sur tout
        mode, bypass compris : c'est par là qu'un réparateur ne pousse pas."""
        from mcp_gateway.atelier.navigateur import refuser_les_outils_simules

        reglages = refuser_les_outils_simules(
            dict(reglages_cli(self.decisions.regles(session_id)) or {}), self.settings
        )
        reglages = fondre_les_regles(reglages, regles_imposees)
        env = dict(reglages.get("env") or {})
        env.update(self._env_impose(model))
        reglages["env"] = env
        return ["--settings", json.dumps(reglages, ensure_ascii=False)]

    def _attendre_la_decision(
        self,
        demande: Demande,
        proc: subprocess.Popen[Any],
        emettre: Callable[[AtelierEvent], AtelierEvent],
        peut_attendre: bool,
    ) -> float:
        """Pose la question, attend aussi longtemps qu'il faut, rend la réponse.

        Le CLI n'arbitre pas : éprouvé sur ce pod, il attend une demi-heure
        sans broncher, mémoire plate. Rien ici ne vient donc périmer une
        question — c'est l'exigence. Ce qui peut finir, c'est le tour : si le
        processus meurt, ou si l'utilisateur interrompt, on cesse d'attendre.

        Rend le temps passé, que l'appelant ajoute à son échéance.
        """
        # Une décision déjà prise dans ce fil ne se repose pas. C'est ce
        # palier, et lui seul, qui rend `manual` vivable : sans lui, dix-sept
        # questions pour un seul tour. La règle vaut aussi pour un tour
        # automatique — ce que l'utilisateur a accordé, il l'a accordé.
        regle = self.decisions.regle_qui_couvre(demande)
        if regle is not None:
            if regle.portee == "une_fois":
                # « Pour cette fois » : elle vient de servir.
                self.decisions.consommer(regle)
            self._repondre_au_cli(
                proc, demande.request_id, reponse_autorisee(demande.arguments)
            )
            emettre(
                AtelierEvent(
                    kind="decision_rendue",
                    session_id=demande.session_id,
                    tool=demande.outil,
                    tool_id=demande.request_id,
                    cause=f"regle:{regle.portee}",
                )
            )
            return 0.0

        if not peut_attendre:
            # Personne ne regarde ce tour : ni écran, ni flux. Le refuser
            # ferait conclure à l'agent que l'outil est en panne ; l'attendre
            # figerait un processus pour rien. On pose la question, on prévient
            # la personne, et le tour s'endort — sa réponse le relancera.
            self.decisions.deposer_en_veille(demande)
            self._endormir(demande, emettre)
            return 0.0

        signal_recu = self.decisions.poser(demande)
        emettre(
            AtelierEvent(
                kind="decision_attendue",
                session_id=demande.session_id,
                text=json.dumps(demande.to_dict(), ensure_ascii=False),
                tool=demande.outil,
                tool_id=demande.request_id,
            )
        )
        self._avertir("attendue", demande)
        debut = time.monotonic()
        limite = max(1, int(self.settings.veille_apres_s))
        endormie = False
        while not signal_recu.wait(timeout=self.BATTEMENT_ATTENTE):
            if proc.poll() is not None:
                break
            if time.monotonic() - debut > limite:
                # Personne n'a répondu à temps. On ne répond **pas** à la place
                # de la personne : le processus garé est rendu (il coûte ~130 Mo
                # qu'aucun échange ne récupère), la question reste posée, et le
                # tour s'endort. La réponse, quand elle viendra, le relancera.
                endormie = True
                break
            emettre(AtelierEvent(kind="heartbeat", session_id=demande.session_id))

        if endormie:
            en_veille = self.decisions.mettre_en_veille(demande.request_id)
            self._endormir(en_veille or demande, emettre)
            return time.monotonic() - debut

        reponse = self.decisions.reponse(demande.request_id)
        if reponse is None:
            # Le processus est mort pendant l'attente : rien ne lit plus la
            # réponse. On referme la question sans bruit.
            reponse = reponse_refusee("Le tour s'est arrêté avant qu'on réponde.")
        self.decisions.clore(demande.request_id)

        self._repondre_au_cli(proc, demande.request_id, reponse)

        emettre(
            AtelierEvent(
                kind="decision_rendue",
                session_id=demande.session_id,
                tool=demande.outil,
                tool_id=demande.request_id,
                # Pour une question, on renvoie ce qui a été répondu : le
                # navigateur, lui, reconstruit ses blocs depuis ce flux et
                # perdrait ce qu'il avait noté de son côté. Le serveur est le
                # seul à savoir, de source sûre, ce qui est parti au modèle.
                text=(
                    str(reponse.get("message") or "")
                    if demande.genre == "question"
                    else ""
                ),
                cause=str(reponse.get("behavior") or ""),
            )
        )
        return time.monotonic() - debut

    def _endormir(
        self,
        demande: Demande,
        emettre: Callable[[AtelierEvent], AtelierEvent],
    ) -> None:
        """Le tour va s'arrêter ici, sans réponse : on le dit, et on prévient.

        La boucle de lecture voit la demande de veille et éteint le processus.
        Rien n'est rendu au CLI : l'agent ne saura jamais qu'on a attendu, il
        trouvera à la reprise un message de l'Atelier.
        """
        with self._verrou:
            self._veilles_demandees[demande.session_id] = demande.request_id
        emettre(
            AtelierEvent(
                kind="systeme",
                session_id=demande.session_id,
                cause="veille",
                tool=demande.outil,
                tool_id=demande.request_id,
                text=json.dumps(demande.to_dict(), ensure_ascii=False),
            )
        )
        self._avertir("veille", demande)

    def _avertir(self, quoi: str, demande: Demande) -> None:
        """Fait savoir qu'une question se pose ou s'endort. Ne lève jamais."""
        if self.avis is None:
            return
        try:
            self.avis(quoi, demande)
        except Exception:  # noqa: BLE001 — prévenir ne doit jamais faire échouer le tour
            log.exception("avis « %s » non rendu", quoi)

    def _prendre_la_veille(self, session_id: str) -> str:
        """La question qui a mis ce tour en veille, une seule fois."""
        with self._verrou:
            return self._veilles_demandees.pop(session_id, "")


    def run_turn(self, session_id: str, message: str, **options: Any) -> TurnResult:
        """Joue un tour (`_jouer_le_tour`), en sachant qu'il démarre dès la première ligne."""
        with self._verrou:
            self._en_demarrage.add(session_id)
            self._arretes_au_depart.discard(session_id)
            self._interrompus.discard(session_id)
            if message.strip().split(" ")[0] == "/compact":
                self._seuls.add(session_id)
        try:
            return self._jouer_le_tour(session_id, message, **options)
        finally:
            with self._verrou:
                for ensemble in (self._en_demarrage, self._arretes_au_depart, self._interrompus, self._seuls):
                    ensemble.discard(session_id)

    def _le_processus(
        self,
        session_id: str,
        *,
        cwd: Path,
        model: str | None,
        resume: bool,
        log_path: Path,
        claude_session_id: str | None = None,
        mcp_config_path: Path | None = None,
        permission_mode: str = "",
        effort: str = "",
        agent_name: str = "",
        regles_imposees: dict[str, list[str]] | None = None,
        env_en_plus: dict[str, str] | None = None,
        quoi: str = "turn",
    ) -> ProcessusVivant:
        """Le processus gardé s'il convient encore, sinon un neuf. À appeler avec le verrou de `_depart`."""
        claude = self._resolve_claude_bin()
        cli_id = (claude_session_id or session_id).strip()

        # Le message ne part plus en argument : il descend par l'entrée
        # standard, qui reste ouverte tout le tour. C'est ce que réclame
        # `--permission-prompt-tool stdio`, par lequel le CLI nous demande
        # l'autorisation au lieu de refuser — et c'est exactement ainsi que
        # l'extension VS Code lance le CLI sur ce pod.
        cmd: list[str] = [
            str(claude),
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--include-partial-messages",
            "--replay-user-messages",
            "--verbose",
            "--permission-prompt-tool",
            "stdio",
            "--permission-mode",
            mode_permission_valide(permission_mode),
        ]
        # Une conversation qui demande `high` le garde en fiche, mais part avec
        # un niveau que le repli accepte : sinon elle meurt au premier repli.
        niveau = effort_valide(effort)
        if niveau:
            cmd.extend(["--effort", effort_accepte_partout(niveau)])
        cmd.extend(self._arguments_de_reglages(session_id, model, regles_imposees))
        if resume:
            cmd.extend(["--resume", cli_id])
        else:
            cmd.extend(["--session-id", cli_id])
        if model:
            cmd.extend(["--model", abonnement.alias_du_modele(model)])
        # Pas de --append-system-prompt : mesuré sur ce pod, le drapeau est
        # accepté sans erreur mais la consigne n'atteint pas le modèle servi
        # par la passerelle LLM. Le contexte du projet passe par le CLAUDE.md
        # du dossier, que Claude Code lit de lui-même (project_context).

        log_path.parent.mkdir(parents=True, exist_ok=True)
        cwd.mkdir(parents=True, exist_ok=True)

        try:
            mcp_cfg = mcp_config_path
            if mcp_cfg is None:
                mcp_cfg = materialize_mcp_config(self.settings)
            cmd.extend(["--mcp-config", str(mcp_cfg), "--strict-mcp-config"])
        except OSError as exc:
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(f"mcp materialize failed: {exc}\n")

        stamp = datetime.now(timezone.utc).isoformat()
        with log_path.open("a", encoding="utf-8") as lf:
            lf.write(
                f"\n--- {quoi} {stamp} resume={resume} cli_id={cli_id} atelier_id={session_id} "
                f"mcp={mcp_config_path or 'bridge'} ---\n"
            )
            # Quatre mots ne disaient rien de ce qui compte pour comprendre
            # un tour après coup : sous quel mode il a tourné, avec quel
            # effort, quel modèle. On les nomme.
            lf.write(
                "mode: %s | effort: %s | modele: %s" % (
                    mode_permission_valide(permission_mode),
                    effort_accepte_partout(effort_valide(effort)) if effort_valide(effort) else "(defaut)",
                    model or "(defaut)",
                )
                + chr(10)
            )

        # Le même processus sert les tours qui se suivent, tant que rien de ce
        # qui le configure n'a changé : dossier, modèle, mode, effort, agent,
        # connecteurs. Sinon on l'éteint et on repart — un mode de permission
        # se donne à la ligne de commande, il ne se change pas en vol.
        from mcp_gateway.atelier.env_projet import empreinte as empreinte_env

        empreinte = self._empreinte(
            cwd,
            model,
            permission_mode,
            effort,
            agent_name,
            mcp_cfg,
            empreinte_env(self._variables_du_projet(cwd)) + empreinte_du_lancement(regles_imposees, env_en_plus),
        )
        vivant = self._reprendre(session_id, empreinte)
        if vivant is None:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                env={**self._env(agent_name, cwd, session_id, model), **(env_en_plus or {})},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            vivant = ProcessusVivant(proc=proc, cli_id=cli_id, empreinte=empreinte, log_path=log_path)
            vivant.lire_les_erreurs()
            vivant.lire_la_sortie()
            with self._verrou:
                self._vivants[session_id] = vivant
        else:
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write("processus repris (pid %s)" % vivant.proc.pid + chr(10))
            vivant.purger_la_sortie()
        return vivant

    def _jouer_le_tour(
        self,
        session_id: str,
        message: str,
        *,
        cwd: Path,
        model: str | None,
        resume: bool,
        transcript_path: Path,
        log_path: Path,
        timeout_s: int,
        claude_session_id: str | None = None,
        mcp_config_path: Path | None = None,
        permission_mode: str = "",
        effort: str = "",
        peut_attendre: bool = False,
        agent_name: str = "",
        poids_initial: int = 0,
        on_event: Callable[[AtelierEvent], None] | None = None,
        regles_imposees: dict[str, list[str]] | None = None,
        env_en_plus: dict[str, str] | None = None,
    ) -> TurnResult:
        cli_id = (claude_session_id or session_id).strip()
        stamp = datetime.now(timezone.utc).isoformat()
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        with self._depart(session_id):
            vivant = self._le_processus(
                session_id,
                cwd=cwd,
                model=model,
                resume=resume,
                log_path=log_path,
                claude_session_id=claude_session_id,
                mcp_config_path=mcp_config_path,
                permission_mode=permission_mode,
                effort=effort,
                agent_name=agent_name,
                regles_imposees=regles_imposees,
                env_en_plus=env_en_plus,
            )
        proc = vivant.proc
        self._procs[session_id] = proc
        with self._verrou:
            self._en_demarrage.discard(session_id)
            arrete_au_depart = session_id in self._arretes_au_depart
            if not arrete_au_depart:
                self._en_tour.add(session_id)
        depuis = len(vivant.erreurs)
        termine = False
        en_veille = False
        # Après une réponse, le CLI enchaîne de lui-même sur ce qu'il a reçu. S'il
        # se taisait, on ne l'attendrait pas indéfiniment (`_trancher_le_silence`).
        reponse_finie = False
        attend_la_suite = 0.0
        # Le même identifiant dans notre fil, dans celui du CLI et dans le flux.
        nom = "" if session_id in self._seuls else self.messages.nom_du_message(session_id)
        if not arrete_au_depart:
            # L'entrée reste ouverte après l'envoi : c'est par elle que remontent
            # les réponses aux demandes d'autorisation, et que partent les messages
            # écrits pendant que le tour travaille.
            self._ecrire_message(proc, message, nom)
            self.glisser(session_id)

        events: list[AtelierEvent] = []

        def emettre(ev: AtelierEvent) -> AtelierEvent:
            """Retient l'événement, et le donne aussitôt à qui écoute.

            Sans ce rappel, l'appelant ne voyait rien avant la fin du tour :
            la liste ne lui revenait qu'une fois le processus terminé, si bien
            que toute la réponse — texte, appels d'outils, résultats —
            apparaissait d'un bloc après une attente muette.
            """
            events.append(ev)
            if on_event is not None:
                on_event(ev)
            return ev

        def integrer(pris: dict[str, Any], journal: Any, *, pendant_le_tour: bool = False) -> None:
            """Un message glissé dans le tour y entre : ici, et pas là où il a été écrit."""
            journal.write(
                enregistrement_utilisateur(
                    pris["complet"], cli_id, datetime.now(timezone.utc).isoformat(), pris["id"],
                    pendant_le_tour=pendant_le_tour,
                )
            )
            journal.flush()
            emettre(
                AtelierEvent(
                    kind="systeme",
                    session_id=session_id,
                    cause="message_suivant",
                    text=pris["texte"],
                    tool_id=pris["id"],
                    uuid=pris["id"],
                    raw_type="pendant_le_tour" if pendant_le_tour else "",
                )
            )

        texts: list[str] = []
        # Ce que pèse la conversation, mis à jour à mesure qu'elle s'écrit.
        # Même compte que `poids_de_la_conversation` : des caractères divisés
        # par trois. Il ne s'agit pas de facturer, mais de savoir quand
        # s'arrêter.
        poids = poids_initial
        # Le plafond de l'Atelier n'est qu'un repli : avec le relais, le CLI
        # voit son vrai décompte et compacte de lui-même, en plein tour s'il
        # le faut. L'arrêter ici couperait un travail que le CLI sait sauver.
        from mcp_gateway.atelier.relais_llm import relais_en_service

        plafond = 0 if relais_en_service(self.settings) else self.settings.contexte_plafond_jetons
        deadline = time.monotonic() + timeout_s
        assert proc.stdout is not None
        assert proc.stderr is not None

        try:
            with transcript_path.open("a", encoding="utf-8") as tf, log_path.open(
                "a", encoding="utf-8"
            ) as lf:
                tf.write(enregistrement_utilisateur(message, cli_id, stamp, nom))
                tf.flush()
                if arrete_au_depart:
                    # Arrêté avant d'avoir commencé : le processus reste, prêt
                    # pour la suite, et rien ne lui est demandé.
                    termine = True
                    emettre(AtelierEvent(kind="fin", session_id=session_id, cause="interrompu"))
                while not termine:
                    if time.monotonic() > deadline:
                        proc.send_signal(signal.SIGTERM)
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                        emettre(
                            AtelierEvent(
                                kind="erreur",
                                session_id=session_id,
                                cause="timeout_mural",
                            )
                        )
                        break
                    line = ligne_disponible(vivant.sortie, 1.0)
                    if line:
                        attend_la_suite = 0.0
                        ident_pris = message_pris(line)
                        if ident_pris:
                            pris = self.messages.retirer_par_id(session_id, ident_pris)
                            if pris is not None:
                                # L'échéance repart : ce message n'a pas à
                                # payer le temps qu'a pris le précédent.
                                deadline = time.monotonic() + timeout_s
                                integrer(pris, tf, pendant_le_tour=not reponse_finie)
                                reponse_finie = False
                            continue
                        demande = demande_de_decision(session_id, line)
                        if demande is not None:
                            # L'horloge du tour s'arrête pendant qu'on attend
                            # quelqu'un : sans cela, `timeout_mural` tuerait un
                            # tour parce qu'un humain déjeune. Deux horloges,
                            # pas une — « l'agent est bloqué » n'est pas « on
                            # attend une réponse ».
                            deadline += self._attendre_la_decision(
                                demande, proc, emettre, peut_attendre
                            )
                            if self._prendre_la_veille(session_id):
                                # Le tour s'endort ici : on éteint le processus
                                # sans rien lui répondre. La réponse de la
                                # personne relancera le travail (`--resume`).
                                en_veille = True
                                self._eteindre(session_id, de_force=True)
                                break
                            continue
                        if ligne_a_conserver(line):
                            tf.write(ligne_datee(line))
                            tf.flush()
                            poids += len(line) // 3
                            if plafond > 0 and poids > plafond:
                                # Le tour a grossi au-delà de ce que le modèle
                                # pourra relire. Le laisser continuer, c'est le
                                # perdre : mesuré, il se met à inventer ce
                                # qu'on ne lui a pas dit, puis la compaction
                                # elle-même ne passe plus. On l'arrête ici ;
                                # l'Atelier compactera et le fera reprendre.
                                self._eteindre(session_id, de_force=True)
                                emettre(
                                    AtelierEvent(
                                        kind="erreur",
                                        session_id=session_id,
                                        cause="contexte_plafond",
                                        text=str(poids),
                                    )
                                )
                                break
                        dits = parse_stream_json_line(session_id, line)
                        if est_un_resultat(line):
                            # Une réponse est finie. Si un message attend, le CLI
                            # enchaîne dessus dans le même tour. Sinon le tour est
                            # clos **du même geste** que ce constat, sous le verrou
                            # que prend aussi `glisser` : un message arrivé une
                            # microseconde plus tard sait qu'aucun tour ne le lira,
                            # et la conversation en ouvre un autre pour lui.
                            with self._verrou:
                                interrompu = session_id in self._interrompus
                                self._interrompus.discard(session_id)
                                encore = session_id not in self._seuls and self.messages.reste_a_lire(session_id)
                                if not encore:
                                    self._en_tour.discard(session_id)
                                    vivant.dernier_usage = time.monotonic()
                            dits = fin_telle_qu_elle_est(dits, interrompu=interrompu, encore=encore)
                            if encore:
                                self.glisser(session_id)
                                attend_la_suite = time.monotonic()
                                reponse_finie = True
                            elif self.settings.cli_processus_vivant:
                                # Le processus reste : ses connecteurs sont
                                # branchés, son contexte est chaud, le prochain
                                # message n'aura pas à repayer tout cela.
                                termine = True
                            else:
                                # L'ancien comportement, un processus par tour :
                                # tant que l'entrée reste ouverte, le CLI attend
                                # d'autres messages au lieu de sortir.
                                self._fermer_entree(proc)
                        for ev in dits:
                            emettre(ev)
                            retenir_le_texte(texts, ev)
                        continue
                    if attend_la_suite and time.monotonic() - attend_la_suite > SILENCE_APRES_REPONSE_S:
                        for pris in self._trancher_le_silence(session_id, vivant):
                            integrer(pris, tf)
                        with self._verrou:
                            self._en_tour.discard(session_id)
                        termine = True
                        emettre(AtelierEvent(kind="fin", session_id=session_id, cause="success"))
                        continue
                    if proc.poll() is not None and vivant.sortie_epuisee():
                        break
                if termine:
                    code = None
                    vivant.laisser_arriver_les_erreurs()
                elif en_veille:
                    # Éteint exprès : son code de sortie et ses derniers mots ne
                    # sont pas une erreur du tour.
                    code = 0
                else:
                    code = proc.wait(timeout=5)
                    vivant.attendre_les_erreurs()
                # La sortie d'erreur est lue par un fil à part : `read()` ici
                # attendrait la fin du processus, qui ne vient plus.
                err = "" if en_veille else "".join(vivant.erreurs[depuis:])
                if err:
                    lf.write(err)
                    if "[claude-code:unrecognized_model]" not in err and "Error:" in err:
                        emettre(
                            AtelierEvent(kind="erreur", session_id=session_id, cause=err[-500:])
                        )
        finally:
            garder = termine and proc.poll() is None
            with self._verrou:
                self._en_tour.discard(session_id)
            if garder:
                vivant.dernier_usage = time.monotonic()
            else:
                # Un tour abandonné en cours de route — l'appelant qui
                # raccroche, une exception dans la boucle — laissait le
                # `claude` vivre seul, sans personne pour lire sa sortie ni
                # faire jouer l'échéance. Quinze processus s'étaient ainsi
                # accumulés. Ce qui n'est pas un processus gardé à dessein
                # s'éteint ici.
                self._eteindre(session_id, de_force=True)
            # Le tour s'arrête : plus personne n'attend ses questions. Les
            # messages encore en file, eux, restent : la conversation les
            # reprend dès que ce tour a rendu la main (`SessionStore`).
            self.decisions.abandonner(session_id)
            self.messages.reprendre_les_transmis(session_id)
            self._faire_le_menage()

        if en_veille:
            # Le tour s'arrête ici, sans erreur : les écrans qui suivent ce
            # tour peuvent le refermer. Ce n'est pas une fin de travail.
            emettre(AtelierEvent(kind="fin", session_id=session_id, cause="veille"))
        elif not any(e.kind == "fin" for e in events) and code == 0:
            emettre(AtelierEvent(kind="fin", session_id=session_id, cause="exit_0"))
        if code not in (0, None) and not any(e.kind == "erreur" for e in events):
            emettre(
                AtelierEvent(kind="erreur", session_id=session_id, cause=f"exit_{code}")
            )

        return TurnResult(
            session_id=session_id,
            # Un tour fini dans un processus qui vit encore n'a pas de code de
            # sortie ; il s'est bien terminé, c'est ce que l'appelant lit.
            exit_code=0 if termine else int(code if code is not None else -1),
            events=events,
            log_path=str(log_path),
            transcript_path=str(transcript_path),
            text="".join(texts),
        )

    # -- écrire et arrêter pendant un tour ----------------------------------

    def glisser(self, session_id: str) -> bool:
        with self._verrou:
            ouvert = session_id in self._en_tour and session_id not in self._seuls
            vivant = self._vivants.get(session_id) if ouvert else None
        if vivant is None or vivant.proc.poll() is not None:
            return False
        for m in self.messages.a_transmettre(session_id):
            if not self._ecrire_message(vivant.proc, m["complet"], m["id"]):
                self.messages.reprendre_les_transmis(session_id)
                return False
        return True

    def annuler_un_message(self, session_id: str, message_id: str) -> bool:
        """Le CLI dit lui-même s'il a déjà pris le message : c'est lui qui tranche."""
        if not self.messages.transmis(session_id, message_id):
            return self.messages.annuler(session_id, message_id)
        with self._verrou:
            vivant = self._vivants.get(session_id)
        if vivant is not None and vivant.proc.poll() is None and not self._annuler_chez_le_cli(vivant, message_id):
            return False
        return self.messages.annuler(session_id, message_id)

    @staticmethod
    def _annuler_chez_le_cli(vivant: ProcessusVivant, message_id: str) -> bool:
        rendu = vivant.commander({"subtype": "cancel_async_message", "message_uuid": message_id}, 3.0)
        return bool(((rendu or {}).get("response") or {}).get("cancelled"))

    def _trancher_le_silence(self, session_id: str, vivant: ProcessusVivant) -> list[dict[str, Any]]:
        """Le CLI devait enchaîner et se tait : ce qu'il a déjà pris, et ce qu'il n'a pas pris.

        Rend ce qu'il a pris sans le dire (à écrire au fil). Le reste revient
        dans la file, et la conversation le rejouera.
        """
        avales: list[dict[str, Any]] = []
        for m in self.messages.en_attente(session_id):
            if self.messages.transmis(session_id, m["id"]) and not self._annuler_chez_le_cli(vivant, m["id"]):
                pris = self.messages.retirer_par_id(session_id, m["id"])
                if pris is not None:
                    avales.append(pris)
        return avales

    def interrompre_doucement(self, session_id: str) -> bool:
        """L'arrêt de Claude Code : l'agent lâche ce qu'il fait, son processus reste.

        Le CLI répond aussitôt et rend la fin du tour un instant après. S'il ne
        répond pas, ou si la fin tarde, on l'éteint : un arrêt ne se négocie pas.
        """
        with self._verrou:
            if session_id in self._en_demarrage:
                self._arretes_au_depart.add(session_id)
                return True
            vivant = self._vivants.get(session_id) if session_id in self._en_tour else None
            if vivant is None:
                return False
            deja = session_id in self._interrompus
            self._interrompus.add(session_id)
        if deja or vivant.commander({"subtype": "interrupt"}, 3.0) is None:
            # Un second clic sur « Arrêter », ou un CLI sourd.
            return False
        # Après la commande, pour que l'agent ne prenne pas le refus de la
        # question pour une réponse et n'essaie pas autre chose.
        self.decisions.abandonner(session_id)

        def insister() -> None:
            with self._verrou:
                encore = session_id in self._interrompus and self._vivants.get(session_id) is vivant
            if encore:
                self.interrupt(session_id)

        minuterie = threading.Timer(ARRET_DOUX_MAX_S, insister)
        minuterie.daemon = True
        minuterie.start()
        return True

    # -- le ménage d'après le tour ------------------------------------------

    def _faire_le_menage(self) -> None:
        """Copie du dossier de Claude Code et processus à éteindre, hors du tour.

        Fait dans le tour, ce ménage gardait la conversation « en réponse »
        après sa dernière phrase : 61 secondes mesurées sur le pod le
        26 décembre. Un seul fil à la fois ; une demande arrivée pendant qu'il
        travaille le fait repasser une fois.
        """

        def boucle() -> None:
            while True:
                with self._verrou:
                    if not self._menage_demande:
                        self._menage = None
                        return
                    self._menage_demande = False
                debut = time.monotonic()
                try:
                    self._veiller()
                    sync_claude_home(self.settings)
                except Exception:  # noqa: BLE001 — le ménage ne doit rien faire échouer
                    log.warning("ménage d'après tour incomplet", exc_info=True)
                duree = time.monotonic() - debut
                if duree > 5:
                    log.warning("ménage d'après tour : %.1f s", duree)

        with self._verrou:
            self._menage_demande = True
            if self._menage is not None:
                return
            fil = self._menage = threading.Thread(target=boucle, name="atelier-menage", daemon=True)
        fil.start()

    def attendre_le_menage(self, delai_s: float = 10.0) -> None:
        with self._verrou:
            fil = self._menage
        if fil is not None:
            fil.join(delai_s)

    # -- les processus gardés ---------------------------------------------

    def _depart(self, session_id: str) -> threading.Lock:
        with self._verrou:
            return self._departs.setdefault(session_id, threading.Lock())

    def reveiller(self, session_id: str, **configuration: Any) -> bool:
        """Démarre le processus du prochain tour sans rien lui dire : il se prépare pendant que la personne parle.

        `configuration` : celle de ce tour, telle que `_le_processus` la reçoit ; autrement il en relancerait un.
        Faux, et rien ne bouge, si un tour travaille ici ou si des tours tiennent toutes les places.
        """
        if not self.settings.cli_processus_vivant:
            return False
        with self._depart(session_id):
            with self._verrou:
                au_travail = self._en_tour | self._en_demarrage
                connu = session_id in self._vivants
            complet = len(au_travail) >= max(1, int(self.settings.cli_processus_max))
            if session_id in au_travail or (complet and not connu):
                return False
            if not connu:
                self._nettoyer_les_processus(a_venir=1)
            try:
                self._le_processus(session_id, quoi="réveil", **configuration).dernier_usage = time.monotonic()
            except OSError as exc:
                log.warning("réveil de %s impossible : %s", session_id[:8], type(exc).__name__)
                return False
        self._assurer_le_veilleur()
        return True

    @staticmethod
    def _empreinte(
        cwd: Path,
        model: str | None,
        permission_mode: str,
        effort: str,
        agent_name: str,
        mcp_cfg: Path | None,
        env_projet: str = "",
    ) -> str:
        """Ce qui, en changeant, oblige à relancer le processus.

        Les connecteurs comptent par leur contenu, pas par le chemin du
        fichier : celui-ci est le même à chaque tour, seul ce qu'il porte
        change quand on branche ou débranche un connecteur. Les règles
        accordées n'y sont pas : un processus vivant les a reçues avec
        l'autorisation, un neuf les reçoit par `--settings`.
        """
        contenu = b""
        if mcp_cfg is not None:
            try:
                contenu = Path(mcp_cfg).read_bytes()
            except OSError:
                contenu = b""
        clef = "|".join(
            [
                str(cwd),
                model or "",
                mode_permission_valide(permission_mode),
                effort_valide(effort),
                agent_name,
                hashlib.sha256(contenu).hexdigest(),
                # Un secret de `.atelier/env.json` qui change : le processus
                # vivant a l'ancien dans son environnement, on le relance.
                env_projet,
            ]
        )
        return clef

    def _reprendre(self, session_id: str, empreinte: str) -> ProcessusVivant | None:
        """Le processus gardé pour cette conversation, s'il peut encore servir."""
        with self._verrou:
            vivant = self._vivants.get(session_id)
        if vivant is None:
            return None
        if (
            self.settings.cli_processus_vivant
            and vivant.proc.poll() is None
            and vivant.empreinte == empreinte
        ):
            return vivant
        self._eteindre(session_id, de_force=vivant.proc.poll() is None)
        return None

    def _eteindre(self, session_id: str, *, de_force: bool = False, au_repos: bool = False) -> None:
        """Referme un processus gardé : l'entrée d'abord, la force ensuite.

        Fermer l'entrée suffit d'ordinaire — le CLI sort quand il n'a plus
        rien à lire. `de_force` est pour ce qui ne doit pas attendre : une
        interruption, un tour abandonné. `au_repos` : sauf si un tour vient de
        le reprendre.
        """
        with self._verrou:
            if au_repos and session_id in self._en_tour | self._en_demarrage:
                return
            vivant = self._vivants.pop(session_id, None)
        self._procs.pop(session_id, None)
        if vivant is None:
            return
        proc = vivant.proc
        if proc.poll() is None and not de_force:
            self._fermer_entree(proc)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        vivant.attendre_les_erreurs()

    def _nettoyer_les_processus(self, a_venir: int = 0) -> None:
        """Éteint ce qui a trop attendu, ce qui est mort, et ce qui dépasse le plafond.

        Jamais un processus dont un tour travaille. Le plafond retire les moins
        récents d'abord ; `a_venir` : les places à laisser libres.
        """
        maintenant = time.monotonic()
        with self._verrou:
            garés = [
                (sid, v)
                for sid, v in self._vivants.items()
                if sid not in self._en_tour
            ]
        trop_vieux = [
            sid
            for sid, v in garés
            if maintenant - v.dernier_usage >= self.settings.cli_inactivite_s
            or v.proc.poll() is not None
        ]
        for sid in trop_vieux:
            self._eteindre(sid, au_repos=True)
        restants = sorted(
            ((sid, v) for sid, v in garés if sid not in trop_vieux),
            key=lambda item: item[1].dernier_usage,
        )
        with self._verrou:
            total = len(self._vivants)
        excedent = total + a_venir - max(1, int(self.settings.cli_processus_max))
        for sid, _ in restants[: max(0, excedent)]:
            self._eteindre(sid, au_repos=True)

    def _veiller(self) -> None:
        """Nettoie maintenant, et s'assure qu'un fil repassera.

        Appelée à la fin de chaque tour : sans le fil, un dernier processus
        resterait garé tant que personne n'écrit.
        """
        self._nettoyer_les_processus()
        self._assurer_le_veilleur()

    def _assurer_le_veilleur(self) -> None:
        """Un seul fil de veille, jamais deux.

        Le premier essai en lançait un depuis le fil de veille lui-même, à
        chaque passage : sur le pod, 91 139 fils et 2,6 Go en une matinée, et un
        service qui n'écoutait plus. Le fil ne relance donc rien ; il nettoie et
        s'arrête quand il n'y a plus rien à garder, et c'est la fin d'un tour
        qui en repose un au besoin, sous verrou.
        """
        if not self.settings.cli_processus_vivant:
            return

        def boucle() -> None:
            # On dort par tranches d'une seconde plutôt que d'un trait : le
            # dernier processus éteint, le fil doit pouvoir sortir tout de
            # suite au lieu de tenir jusqu'à son prochain réveil.
            pause = max(5, min(30, self.settings.cli_inactivite_s or 30))
            try:
                while True:
                    for _ in range(pause):
                        time.sleep(1)
                        with self._verrou:
                            if not self._vivants:
                                return
                    try:
                        self._nettoyer_les_processus()
                    except Exception:  # noqa: BLE001 — la veille ne doit pas mourir
                        pass
            finally:
                with self._verrou:
                    if self._veilleur is threading.current_thread():
                        self._veilleur = None

        with self._verrou:
            if self._veilleur is not None and self._veilleur.is_alive():
                return
            self._veilleur = threading.Thread(
                target=boucle, name="atelier-veilleur", daemon=True
            )
            fil = self._veilleur
        fil.start()

    def changer_de_mode(self, session_id: str, mode: str) -> str:
        """Un processus gardé ne doit pas garder l'ancien mode (constaté le 26/09).

        Un mode se donne au CLI à son lancement (`--permission-mode`) ; un
        processus gardé entre deux tours le garde tant qu'il vit. Constaté sur
        le pod : une conversation repassée au défaut du projet dans l'app
        tournait encore en bypass une heure et demie plus tard.

        - Au repos : on l'éteint. Le tour suivant reprend la conversation
          (`--resume`) avec le bon mode ; rien n'est perdu.
        - En plein tour : on lui envoie `set_permission_mode`, que le CLI
          accepte sur son entrée stream-json (relevé dans le binaire 2.1.282 :
          `control_request` de sous-type `set_permission_mode`, `{mode}`). Son
          empreinte ne dit plus son mode : elle ne vaut plus, et le tour
          suivant repart d'un processus neuf, que le CLI ait appliqué le
          changement ou non.
        """
        with self._verrou:
            vivant = self._vivants.get(session_id)
            en_tour = session_id in self._en_tour
            if vivant is not None and en_tour:
                vivant.empreinte = ""  # avant l'envoi : le tour suivant peut partir entre les deux
        if vivant is None or vivant.proc.poll() is not None:
            return "aucun"
        if not en_tour:
            self._eteindre(session_id)
            return "eteint"
        mode = self.messages.passer_en(session_id, mode_permission_valide(mode))
        demande = {
            "type": "control_request",
            "request_id": f"atelier-mode-{uuid.uuid4().hex[:12]}",
            "request": {"subtype": "set_permission_mode", "mode": mode},
        }
        if not ecrire_a_l_entree(vivant.proc, demande):
            return "aucun"
        try:
            with vivant.log_path.open("a", encoding="utf-8") as lf:
                lf.write(f"mode changé en cours de tour : {mode}" + chr(10))
        except OSError:
            pass
        return "envoye"

    def processus_vivants(self) -> list[str]:
        """Les conversations dont un processus est gardé — pour l'état et les tests."""
        with self._verrou:
            return [sid for sid, v in self._vivants.items() if v.proc.poll() is None]

    def tour_en_cours(self, session_id: str) -> bool:
        with self._verrou:
            en_tour = session_id in self._en_tour
        proc = self._procs.get(session_id)
        return en_tour and proc is not None and proc.poll() is None

    def interrupt(self, session_id: str) -> bool:
        # Interrompre, c'est aussi renoncer aux questions du tour : le fil qui
        # attendait va voir le processus mort et cesser d'attendre, mais la
        # trace, elle, resterait sur le disque.
        self.decisions.abandonner(session_id)
        with self._verrou:
            if session_id in self._en_demarrage:
                self._arretes_au_depart.add(session_id)
            connu = session_id in self._vivants or session_id in self._procs
        if not connu:
            return False
        proc = self._procs.get(session_id)
        self._eteindre(session_id, de_force=True)
        if proc is not None and proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        return True


def fondre_les_regles(
    reglages: dict[str, Any], regles_imposees: dict[str, list[str]] | None
) -> dict[str, Any]:
    """Ajoute à `permissions.allow`, `.ask` et `.deny` les règles imposées à un agent lancé."""
    if not regles_imposees:
        return reglages
    sortie = dict(reglages)
    permissions = dict(sortie.get("permissions") or {})
    for cle in ("allow", "ask", "deny"):
        ajout = [str(r) for r in (regles_imposees.get(cle) or []) if str(r).strip()]
        if not ajout:
            continue
        deja = [str(r) for r in (permissions.get(cle) or [])]
        permissions[cle] = deja + [r for r in ajout if r not in deja]
    sortie["permissions"] = permissions
    return sortie


def empreinte_du_lancement(
    regles_imposees: dict[str, list[str]] | None, env_en_plus: dict[str, str] | None
) -> str:
    """Ce qui distingue le processus d'un agent lancé : ses règles et son environnement.

    Un processus gardé d'un tour à l'autre sert tant que rien de ce qui le
    configure ne change ; des règles imposées différentes obligent à repartir.
    """
    if not regles_imposees and not env_en_plus:
        return ""
    charge = json.dumps([regles_imposees or {}, env_en_plus or {}], sort_keys=True, ensure_ascii=False)
    return "|lancement:" + hashlib.sha256(charge.encode("utf-8")).hexdigest()[:16]


def new_session_id() -> str:
    return str(uuid.uuid4())
