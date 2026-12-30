"""API HTTP/SSE Atelier — façade sans logique métier."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import re
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from mcp_gateway.compositions.entrees import EntreesInvalides
from mcp_gateway.atelier import __version__, assistant_projet, git_repos
from mcp_gateway.atelier.diagnostic import diagnostic as diagnostic_du_service
from mcp_gateway.atelier.acces_du_telephone import vaut_une_fois
from mcp_gateway.atelier.drain import attendre_les_tours
from mcp_gateway.atelier.commandes.modele import Refus
from mcp_gateway.atelier.outils_d_agent import poser_les_profils_du_projet, profils_du_projet
from mcp_gateway.atelier.version_interface import empreinte as empreinte_interface
from mcp_gateway.atelier.apps.cadrage import politique_interface
from mcp_gateway.atelier import autorisations
from mcp_gateway.atelier.auth import (
    ENTETE_INTERFACE,
    GardeDesCookies,
    OwnerAuth,
    bearer_from_header,
)
from mcp_gateway.auth import (
    lister_clients,
    migrate_auth_schema,
    deleguer_client,
    revoquer_client,
)
from mcp_gateway.db import connect
from mcp_gateway.oauth import adresse_publique, router as oauth_router
from mcp_gateway.atelier.config import AtelierSettings, get_settings
from mcp_gateway.atelier.events import AtelierEvent
from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore
from mcp_gateway.atelier.gateway_overview import build_mcp_overview
from mcp_gateway.atelier.gateway_runtime import gateway_shutdown, gateway_startup
from mcp_gateway.atelier.mcp_endpoint import register_mcp_endpoint
from mcp_gateway.atelier.decisions import (
    message_de_reprise,
    permissions_a_retenir,
    regles_suggerees,
    reponse_aux_questions,
    reponse_autorisee,
    reponse_refusee,
)
from mcp_gateway.atelier.harness import ClaudeHarness, FakeHarness, Harness
from mcp_gateway.atelier.mcp_registry import mask_server_entry
from mcp_gateway.atelier.mcp_sync import sync_summary
from mcp_gateway.atelier.projects import ProjectStore
from mcp_gateway.atelier.sessions import SessionStore
from mcp_gateway.atelier.veille_boucle import avec_surveillance_de_la_boucle
from mcp_gateway.atelier.ui_settings import (
    LANGUES,
    langue as langue_atelier,
    load_ui_settings,
    resolve_vscode_url,
    save_ui_settings,
)
from mcp_gateway.atelier.voix_routes import enregistrer_la_voix
from mcp_gateway.atelier.vscode_bridge import (
    COOKIE_ANCIEN,
    COOKIE_NAME,
    folder_abs,
    load_vscode_password,
    save_vscode_password,
)
from mcp_gateway.atelier.claude_home import aligner_le_lien_claude, restaurer_au_demarrage
from mcp_gateway.atelier.commandes import enregistrer as enregistrer_les_commandes
from mcp_gateway.atelier.equipe import Equipe
from mcp_gateway.atelier.lancements import enregistrer_les_lancements
from mcp_gateway.atelier.sessions import enregistrer_les_routes_des_processus
from mcp_gateway.atelier.automates import enregistrer_les_automates
from mcp_gateway.atelier.accords import enregistrer_les_accords
from mcp_gateway.atelier.assistant import enregistrer_l_assistant
from mcp_gateway.atelier.acces_routes import enregistrer_l_acces
from mcp_gateway.atelier.ligne_routes import enregistrer_la_ligne
from mcp_gateway.atelier.vscode_handoff import (
    ecrire_mode_machine,
    prepare_vscode_handoff,
    write_claude_settings_env,
)
from mcp_gateway.atelier.vscode_proxy import (
    is_internal_request,
    register_vscode_proxy,
    resolve_vscode_password,
    VscodeUpstream,
)
from mcp_gateway.atelier.modes_routes import register_modes_routes
from mcp_gateway.atelier.navigateur_routes import register_navigateur_routes
from mcp_gateway.atelier.wikichat_pilote_proxy import proxy_wikichat_pilote

log = logging.getLogger("atelier.api")

WEB_DIR = Path(__file__).resolve().parent / "web"
# Le temps laissé à un tour qui s'endort pour rendre la main, avant de le relancer.
DELAI_D_ENDORMISSEMENT_S = 15.0


class FournisseurBody(BaseModel):
    nom: str = ""
    base_url: str = ""
    cle: str = ""
    outils_natifs: list[str] | None = None


class AbonnementCodeBody(BaseModel):
    code: str = ""


class ProfilsDuProjetBody(BaseModel):
    profils: list[str] = []


class AutorisationBody(BaseModel):
    outil: str = ""
    valeur: str = ""


class DelegueBody(BaseModel):
    oui: bool


class GithubBody(BaseModel):
    jeton: str = ""


class FournisseurTestBody(BaseModel):
    base_url: str
    cle: str = ""
    identifiant: str = ""


class CreateSessionBody(BaseModel):
    slug: str | None = None
    model: str | None = None
    title: str | None = None
    kind: str | None = None


class OuvrirAssistantBody(BaseModel):
    # Vrai : une conversation neuve, l'actuelle est rangée. Faux : reprendre l'actuelle.
    neuve: bool = False


class PatchSessionBody(BaseModel):
    title: str | None = None
    archived: bool | None = None
    # Comment la conversation travaille. Une chaîne vide la rend au réglage du
    # service ; un mode inconnu est ramené au réglage plutôt que refusé.
    permission_mode: str | None = None
    effort: str | None = None
    # Le modèle de la conversation, pour les tours à venir (`/model` de Claude
    # Code). Vide = celui du service.
    model: str | None = None


class ForkBody(BaseModel):
    """Où reprendre une conversation.

    `rang` désigne le n-ième message de l'utilisateur, compté comme le
    serveur compte les tours — c'est ce que l'interface sait dire d'un
    message qu'on veut corriger.
    """

    rang: int = Field(..., ge=0)
    titre: str = ""


class PatchSessionMcpBody(BaseModel):
    overlay: dict[str, bool] = Field(default_factory=dict)


class CreateProjectBody(BaseModel):
    slug: str = Field(min_length=1)
    kind: str | None = None
    title: str | None = None


class VeilleDesJournaux:
    """Prévient les onglets quand une conversation bouge ailleurs qu'ici.

    Une conversation s'écrit à deux endroits : notre journal, et le transcript
    du CLI qu'alimente VS Code. La lecture les fond désormais, mais rien ne
    disait à l'onglet ouvert qu'il y avait du neuf — il fallait actualiser à la
    main pour voir ce qu'on venait de taper dans l'autre fenêtre.

    On ne rejoue pas le flux de l'autre côté événement par événement : on ne
    l'a pas, et le reconstituer serait deviner. On dit seulement que le journal
    a changé, et l'onglet relit — la lecture fondue fait le reste, et c'est le
    même chemin que celui déjà éprouvé au rattrapage d'un fil.

    La veille ne tourne que tant que quelqu'un regarde, et une conversation
    n'est surveillée qu'une fois quel que soit le nombre d'onglets.
    """

    INTERVALLE_S = 2.0

    def __init__(
        self,
        diffusion: "DiffusionDesTours",
        registres: Any,
        absorber: Any = None,
    ) -> None:
        self._diffusion = diffusion
        self._registres = registres
        self._absorber = absorber
        self._verrou = threading.Lock()
        self._compte: dict[str, int] = {}
        self._fils: dict[str, threading.Thread] = {}
        self._arret: dict[str, threading.Event] = {}

    def surveiller(self, session_id: str) -> None:
        # L'état de départ se relève ici, avant de rendre la main, et non dans
        # le fil : un fil lent à démarrer (vu en CI Linux) le relevait après
        # une écriture faite juste après `surveiller`, et ne la voyait jamais.
        connue = self._empreinte(session_id)
        with self._verrou:
            self._compte[session_id] = self._compte.get(session_id, 0) + 1
            if self._compte[session_id] > 1:
                return
            arret = threading.Event()
            self._arret[session_id] = arret
            fil = threading.Thread(
                target=self._boucle, args=(session_id, arret, connue), daemon=True
            )
            self._fils[session_id] = fil
        fil.start()

    def relacher(self, session_id: str) -> None:
        with self._verrou:
            reste = self._compte.get(session_id, 0) - 1
            if reste > 0:
                self._compte[session_id] = reste
                return
            self._compte.pop(session_id, None)
            self._fils.pop(session_id, None)
            arret = self._arret.pop(session_id, None)
        if arret is not None:
            arret.set()

    def _empreinte(self, session_id: str) -> tuple:
        """Ce qui change quand un registre grossit, sans le relire."""
        marques = []
        for chemin in self._registres(session_id):
            try:
                st = chemin.stat()
                marques.append((st.st_size, st.st_mtime_ns))
            except OSError:
                marques.append(None)
        return tuple(marques)

    def _boucle(self, session_id: str, arret: threading.Event, connue: tuple | None = None) -> None:
        if connue is None:
            connue = self._empreinte(session_id)
        while not arret.wait(self.INTERVALLE_S):
            actuelle = self._empreinte(session_id)
            if actuelle == connue:
                continue
            connue = actuelle
            if self._absorber is not None:
                self._absorber(session_id)
                # Absorber fait grossir notre journal : sans reprendre
                # l'empreinte, on se réveillerait aussitôt sur notre propre
                # écriture, en boucle.
                connue = self._empreinte(session_id)
            self._diffusion.publier(
                session_id,
                AtelierEvent(
                    kind="systeme", session_id=session_id, cause="journal_change"
                ),
            )


class DiffusionDesTours:
    """Rediffuse les événements d'un tour à qui regarde, sans le déclencher.

    Le flux d'un tour était attaché à la requête qui l'avait lancé : son
    adresse porte le message, elle démarre le tour et en reçoit les
    événements dans une file qui n'appartient qu'à elle. Un second onglet
    ouvert sur la même conversation n'avait donc rien à écouter, et une
    conversation reprise dans VS Code ne se voyait pas du tout.

    Ici, chaque événement part aussi vers les abonnés. Une file pleine est
    abandonnée plutôt que de retenir le tour : un spectateur lent ne doit pas
    ralentir le travail.
    """

    # Un fragment de texte n'a plus d'intérêt une fois le bloc entier publié.
    FRAGMENTS = ("content_block_start", "content_block_delta", "text_delta", "thinking_delta", "input_json_delta")
    GARDES = 3000
    CONVERSATIONS = 40

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._abonnes: dict[str, list[queue.Queue]] = {}
        # Les derniers événements de chaque conversation, numérotés. Un écran qui
        # revient — autre conversation, réseau coupé, page rechargée — reprend au
        # numéro où il s'était arrêté, sans trou ni doublon.
        self._journaux: OrderedDict[str, deque[AtelierEvent]] = OrderedDict()
        self._perdus: dict[str, int] = {}
        # Les numéros partent de l'heure : ceux d'avant un redémarrage sont tous
        # plus petits, et se reconnaissent.
        self._depart = self._rang = int(time.time() * 1000) * 1000
        # Le message qui a ouvert le tour en cours, par conversation.
        self._en_cours: dict[str, AtelierEvent] = {}

    def etat(self, session_id: str) -> tuple[int, AtelierEvent | None]:
        """Où reprendre le flux, et le message du tour ouvert — vus au même instant.

        Un paragraphe en train de s'écrire n'est pas encore dans le fil : on
        reprend à son premier mot, pas au milieu.
        """
        with self._verrou:
            entames = [e.seq for e in self._journaux.get(session_id) or () if e.raw_type in self.FRAGMENTS]
            return min(entames) - 1 if entames else self._rang, self._en_cours.get(session_id)

    def souscrire(self, session_id: str, depuis: int | None = None) -> queue.Queue:
        """`depuis` : le dernier numéro reçu ; ce qui l'a suivi est rendu d'abord."""
        # Plus large que le journal : on le rend d'un coup avant de suivre.
        file: queue.Queue = queue.Queue(maxsize=self.GARDES * 2 + 1)
        with self._verrou:
            if depuis is not None:
                # Zéro : une conversation qui vient de naître, son journal est complet.
                perdu = self._perdus.get(session_id, 0)
                if depuis < perdu or 0 < depuis < self._depart:
                    # Trop loin, ou d'avant un redémarrage : l'écran relit le fil.
                    file.put_nowait(AtelierEvent(kind="systeme", session_id=session_id, cause="relire"))
                else:
                    for ev in self._journaux.get(session_id) or ():
                        if ev.seq > depuis:
                            file.put_nowait(ev)
            self._abonnes.setdefault(session_id, []).append(file)
        return file

    def resilier(self, session_id: str, file: queue.Queue) -> None:
        with self._verrou:
            restants = self._abonnes.get(session_id) or []
            if file in restants:
                restants.remove(file)
            if not restants:
                self._abonnes.pop(session_id, None)

    def publier(self, session_id: str, ev: Any) -> None:
        with self._verrou:
            self._rang += 1
            ev.seq = self._rang
            if ev.kind != "heartbeat":
                self._retenir(session_id, ev)
            # Sous le verrou : deux événements arrivent dans l'ordre de leurs numéros.
            for file in self._abonnes.get(session_id) or []:
                try:
                    file.put_nowait(ev)
                except queue.Full:
                    pass

    def _retenir(self, session_id: str, ev: Any) -> None:
        journal = self._journaux.setdefault(session_id, deque())
        if ev.kind in ("fin", "erreur"):
            self._en_cours.pop(session_id, None)
        elif ev.kind == "systeme" and ev.cause == "message_parti":
            self._en_cours[session_id] = ev
            # Un tour neuf : le précédent se lit dans le fil.
            if journal:
                self._perdus[session_id] = journal[-1].seq
                journal.clear()
        self._journaux.move_to_end(session_id)
        if ev.kind in ("texte", "outil_debut") and ev.raw_type not in self.FRAGMENTS:
            entiers = [e for e in journal if e.raw_type not in self.FRAGMENTS]
            if len(entiers) != len(journal):
                journal.clear()
                journal.extend(entiers)
        journal.append(ev)
        while len(journal) > self.GARDES:
            self._perdus[session_id] = journal.popleft().seq
        while len(self._journaux) > self.CONVERSATIONS:
            ancienne, oublies = self._journaux.popitem(last=False)
            self._perdus[ancienne] = oublies[-1].seq


class DecisionBody(BaseModel):
    """La réponse à une question posée par un tour.

    `motif` n'est pas décoratif quand on refuse : il revient au modèle, qui le
    lit et en tient compte. `arguments` permet de laisser passer en corrigeant
    ce que l'outil allait faire — le CLI accepte des arguments amendés.
    """

    decision: str = "allow"
    motif: str = ""
    arguments: dict[str, Any] | None = None
    # « une_fois » ne vaut que pour cette demande ; « toujours » retient la
    # règle que le CLI suggère lui-même, et la question ne revient plus dans
    # cette conversation.
    portee: str = "une_fois"
    # Faux pour « classer » : retirer une demande d'un tour disparu ne doit pas
    # réveiller l'agent pour lui dire non.
    reprendre: bool = True
    # Quand la demande est une question, c'est ceci qu'on renvoie : une liste
    # de réponses, une par question posée, chacune pouvant en porter plusieurs
    # si le modèle a demandé un choix multiple.
    reponses: list[list[str]] | None = None


class CommitBody(BaseModel):
    message: str = ""


class PublishBody(BaseModel):
    """Nom du dépôt distant, et s'il doit être visible.

    Privé par défaut : ouvrir un projet est un geste de travail, le publier
    en est un autre, et c'est celui-là qui ne se rattrape pas.
    """

    name: str = ""
    private: bool = True
    description: str = ""


class PatchProjectBody(BaseModel):
    title: str | None = None
    archived: bool | None = None
    systeme: bool | None = None


class ProjectMcpBody(BaseModel):
    servers: list[str] = []


class SendMessageBody(BaseModel):
    message: str = ""
    attachments: list[str] = Field(default_factory=list)


class EnvoiBody(SendMessageBody):
    # Choisi par l'écran : il reconnaît à ce nom, dans le flux en direct, le
    # message qu'il a déjà affiché ; et un envoi répété ne se rejoue pas.
    envoi: str = ""


class McpServerBody(BaseModel):
    model_config = {"extra": "allow"}

    enabled: bool | None = None
    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    type: str | None = None
    url: str | None = None
    headers: dict[str, str] | None = None


class McpEnableBody(BaseModel):
    enabled: bool


class McpImportBody(BaseModel):
    mcpServers: dict[str, Any]
    replace: bool = False
    default_enabled: bool = True


class ProfileActivateBody(BaseModel):
    kind: str
    id: str


class CustomProfileBody(BaseModel):
    id: str = ""
    name: str = ""
    description: str = ""
    org_servers: list[str] = Field(default_factory=list)
    registry_servers: list[str] = Field(default_factory=list)
    tool_allowlist: list[str] | None = None
    # Ce que le profil laisse faire sans demander : seule la session peut l'ecrire.
    autorisations: dict[str, str] | None = None
    meta_tools: list[str] | None = None


class CompositionStepBody(BaseModel):
    """Une étape de composition, de l'un des quatre types du moteur.

    « tool » appelle un outil ; « elicit » demande une valeur ; « approval »
    attend un accord ; « wait_until » suspend le temps voulu. Les trois
    derniers suspendent l'exécution — c'est ce qui distingue un enchaînement
    d'un simple appel groupé.
    """

    type: str = "tool"
    tool: str = ""
    label: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)
    message: str = ""
    wait_seconds: int | None = None


class CompositionBody(BaseModel):
    """Ce que l'écran envoie pour écrire une composition.

    Deux formes. `steps` : la forme plate des quatre types d'étape, gardée pour
    les clients qui la connaissent. `definition` : la définition complète
    (`steps` tels que le moteur les lit, `input_schema` déclaré), que le
    compositeur de l'écran envoie pour ne rien perdre des blocs qu'il ne
    sait pas dessiner. Quand `definition` est présente, elle seule compte.
    """

    name: str = Field(min_length=1)
    description: str = ""
    steps: list[CompositionStepBody] = Field(default_factory=list)
    definition: dict[str, Any] | None = None


class ToolVariantBody(BaseModel):
    """Variante d'outil : le même outil, avec des paramètres déjà remplis."""

    tool: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    # L'ancienne forme : des valeurs figées. Ce qui n'est pas figé et reste obligatoire est exposé.
    parameters: dict[str, Any] = Field(default_factory=dict)
    # La forme complète : un mode par paramètre (`expose`, `fixe`, `cache`) ; ce qu'elle ne cite pas reste exposé.
    modes: dict[str, Any] | None = None


class AgentCreateBody(BaseModel):
    id: str = ""
    name: str
    desc: str = ""
    dir: str = ""
    freq: str = "0 8 * * *"
    model: str = ""
    mission: str = ""
    tools: list[str] = Field(default_factory=list)
    profile_kind: str = ""
    profile_id: str = ""
    # "platform" pour un agent qui entretient l'Atelier lui-même ; vide pour
    # un agent de travail. Sert au classement dans la liste.
    kind: str = ""
    # Ces quatre-là étaient absents, et donc silencieusement perdus en route :
    # le pilote appliquait ses valeurs par défaut sans que rien ne le dise.
    # Le plafond de tours surtout — c'est lui qui coupait un agent au milieu
    # de son travail, et on ne pouvait pas le relever depuis l'Atelier.
    # Laissés à None, ils ne sont pas transmis et le pilote décide, comme avant.
    max_turns: int | None = None
    tz: str | None = None
    cooldown_s: int | None = None
    max_per_day: int | None = None
    enabled: bool | None = None


class AgentDecideBody(BaseModel):
    actionId: str
    decision: str = "approve"
    resolved: dict[str, Any] | None = None


class AgentDaemonBody(BaseModel):
    paused: bool


class MetaPatchBody(BaseModel):
    vscode_url: str | None = None
    # write-only : stocké dans .secrets/vscode_password, jamais renvoyé
    vscode_password: str | None = None
    # Langue de l'Atelier : ce que le service fait rédiger la suit.
    langue: str | None = None
    # Le fil des conversations (Code et Assistant) : montrer le raisonnement
    # de l'agent, montrer ses actions et leurs résultats bruts. Masqués par
    # défaut ; retenus ici pour valoir sur tous les appareils de la personne.
    fil_raisonnement: bool | None = None
    fil_actions: bool | None = None
    # Le thème de l'interface : « systeme » (défaut, suit le système),
    # « clair » ou « sombre ».
    theme: str | None = None



class _EnvoisRecus:
    """Les identifiants d'envoi déjà vus, gardés dix minutes (voir `stream_events`)."""

    def __init__(self, duree_s: float = 600.0, maximum: int = 5000) -> None:
        self.duree_s = duree_s
        self.maximum = maximum
        self._vus: dict[tuple[str, str], float] = {}
        self._verrou = threading.Lock()

    def premier(self, session_id: str, envoi: str) -> bool:
        maintenant = time.monotonic()
        cle = (session_id, envoi[:100])
        with self._verrou:
            if len(self._vus) > self.maximum:
                self._vus = {k: t for k, t in self._vus.items() if maintenant - t < self.duree_s}
            t = self._vus.get(cle)
            if t is not None and maintenant - t < self.duree_s:
                return False
            self._vus[cle] = maintenant
            return True


_envois_recus = _EnvoisRecus()

def _slug_composition(nom: str) -> str:
    """Identifiant technique tiré du nom saisi."""
    sans_accent = (
        unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode("ascii")
    )
    return re.sub(r"[^a-z0-9]+", "_", sans_accent.lower()).strip("_")


def _definition_complete(slug: str, body: Any) -> dict[str, Any]:
    """Une définition venue de l'écran, gardée telle quelle : seuls manquants et doublons sont comblés.

    Un identifiant d'étape ne se refait jamais à partir du libellé : les
    étapes suivantes le citent, et renommer une étape ne doit pas casser leurs
    références. Les entrées déclarées (type, description, obligatoire) sont
    conservées ; une entrée que les étapes citent sans l'avoir déclarée est
    ajoutée en texte, comme le faisait la forme plate.
    """
    import copy

    from mcp_gateway.compositions.service import _entrees_referencees, _slug

    brut = copy.deepcopy(body.definition or {})
    etapes = brut.get("steps")
    if not isinstance(etapes, list) or not etapes:
        raise ValueError("Au moins une étape est nécessaire.")
    vus: set[str] = set()
    for i, etape in enumerate(etapes, start=1):
        if not isinstance(etape, dict):
            raise ValueError(f"Étape {i} : une étape est un objet.")
        identifiant = str(etape.get("step_id") or "").strip()
        if not identifiant:
            outil = str(etape.get("tool") or "").split("__")[-1]
            base = _slug(str(etape.get("label") or "") or outil or str(etape.get("type") or "")) or f"etape{i}"
            identifiant, n = base, 2
            while identifiant in vus:
                identifiant = f"{base}{n}"
                n += 1
        elif identifiant in vus:
            raise ValueError(f"Deux étapes portent l'identifiant « {identifiant} ».")
        vus.add(identifiant)
        etape["step_id"] = identifiant

    declare = brut.get("input_schema") if isinstance(brut.get("input_schema"), dict) else {}
    schema = {"type": "object", **declare}
    proprietes = dict(schema.get("properties") or {})
    requis = [r for r in (schema.get("required") or []) if r in proprietes]
    for nom in _entrees_referencees(etapes):
        if nom not in proprietes:
            proprietes[nom] = {"type": "string", "title": nom}
            requis.append(nom)
    schema["properties"] = proprietes
    schema["required"] = sorted(set(requis))
    return {
        "name": slug,
        "description": (body.description or body.name).strip(),
        "status": "temporary",
        "input_schema": schema,
        "steps": etapes,
    }


def _definition_composition(slug: str, body: Any) -> dict[str, Any]:
    """Traduit ce que l'écran a saisi en définition pour le moteur.

    Les entrées ne sont pas déclarées à part : elles se déduisent des
    `${input.x}` écrits dans les étapes, pour qu'elles ne puissent pas
    diverger de ce que ces étapes réclament réellement.
    """
    from mcp_gateway.compositions.service import _entrees_referencees, _slug

    if getattr(body, "definition", None) is not None:
        return _definition_complete(slug, body)

    steps: list[dict[str, Any]] = []
    vus: set[str] = set()
    for i, e in enumerate(body.steps, start=1):
        type_etape = (e.type or "tool").strip()
        libelle = (e.label or "").strip()
        if type_etape == "tool":
            outil = (e.tool or "").strip()
            if not outil:
                raise ValueError(f"Étape {i} : l'outil manque.")
            libelle = libelle or outil.split("__")[-1]
        elif not libelle:
            libelle = {"elicit": "demander", "approval": "approbation"}.get(
                type_etape, "attendre"
            )
        step_id = _slug(libelle) or f"etape{i}"
        base, n = step_id, 2
        while step_id in vus:
            step_id = f"{base}{n}"
            n += 1
        vus.add(step_id)

        etape: dict[str, Any] = {"step_id": step_id, "label": libelle, "type": type_etape}
        if type_etape == "tool":
            etape["tool"] = (e.tool or "").strip()
            etape["parameters"] = e.parameters or {}
        elif type_etape == "elicit":
            if not (e.message or "").strip():
                raise ValueError(f"Étape « {libelle} » : la question manque.")
            etape["elicit"] = {"message": e.message.strip()}
        elif type_etape == "approval":
            if not (e.message or "").strip():
                raise ValueError(f"Étape « {libelle} » : le message d'approbation manque.")
            etape["approval"] = {"message": e.message.strip()}
        elif type_etape == "wait_until":
            secondes = int(e.wait_seconds or 0)
            if secondes <= 0:
                raise ValueError(f"Étape « {libelle} » : une durée est nécessaire.")
            etape["wait_until"] = {"wait_seconds": secondes}
        else:
            raise ValueError(f"Étape {i} : type « {type_etape} » inconnu.")
        steps.append(etape)

    if not steps:
        raise ValueError("Au moins une étape est nécessaire.")
    entrees = _entrees_referencees(steps)
    return {
        "name": slug,
        "description": (body.description or body.name).strip(),
        "status": "temporary",
        "input_schema": {
            "type": "object",
            "properties": {k: {"type": "string", "title": k} for k in entrees},
            "required": sorted(entrees),
        },
        "steps": steps,
    }


def _reglages_code_server_au_demarrage(settings: AtelierSettings) -> None:
    """Les réglages de code-server, dès le démarrage : l'enveloppeur du processus
    `claude` et plus aucune valeur secrète, sans attendre qu'une conversation
    soit ouverte dans VS Code par l'Atelier."""
    from mcp_gateway.atelier.vscode_handoff import write_user_code_server_settings

    try:
        write_user_code_server_settings(settings)
    except OSError as exc:
        log.warning("réglages de code-server non écrits : %s", exc)


# Les routes qui changent la configuration de la personne sans passer par une commande : chacune laisse
# un état dans l'historique de l'instance (`instance_git.py`).
_ROUTES_DE_CONFIGURATION = ("/v1/projects", "/v1/fournisseurs", "/v1/meta", "/v1/mcp")


def _versionner_l_instance(app: FastAPI, settings: AtelierSettings) -> None:
    from mcp_gateway.atelier import instance_git

    if not instance_git.actif():
        return

    @app.middleware("http")
    async def noter_la_configuration(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        chemin = request.url.path or ""
        if request.method in {"PATCH", "PUT", "POST", "DELETE"} and response.status_code < 400 and \
                chemin.startswith(_ROUTES_DE_CONFIGURATION):
            # Après la réponse, hors de la boucle : l'historique ne ralentit jamais le geste.
            asyncio.get_running_loop().run_in_executor(
                None, lambda: instance_git.noter(settings, f"{request.method} {chemin}", acteur="personne")
            )
        return response

    # L'état de départ : le premier commit d'une instance qui n'en avait pas.
    threading.Thread(target=instance_git.noter, args=(settings, "Démarrage de l'Atelier"), daemon=True).start()


def build_app(
    *,
    settings: AtelierSettings | None = None,
    harness: Harness | None = None,
    use_fake: bool = False,
) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_dirs()
    if harness is None:
        harness = FakeHarness() if use_fake else ClaudeHarness(settings)
    store = SessionStore(settings, harness)
    projects = ProjectStore(settings)
    auth = OwnerAuth(settings)
    diffusion = DiffusionDesTours()
    # Tout tour y passe, d'où qu'il parte : l'écran n'a qu'un flux à suivre.
    store.publier = diffusion.publier
    # Les applications des projets : leur superviseur et le passage vers
    # l'hôte qui les sert (docs/atelier-applications.md).
    from mcp_gateway.atelier.apps.service import ServiceApps

    service_apps = ServiceApps(settings)

    def _registres_de(session_id: str) -> list[Path]:
        """Les fichiers où cette conversation peut grossir, ici ou ailleurs."""
        rec = store.get(session_id)
        return store.registres_de(rec) if rec else []

    def _absorber(session_id: str) -> None:
        """Faire entrer dans notre cahier ce qui vient d'être écrit ailleurs.

        Au moment où la veille le voit, plutôt qu'à la prochaine lecture : ce
        qui n'existe que dans le registre du CLI disparaît avec lui.
        """
        rec = store.get(session_id)
        if rec is not None:
            try:
                store.absorber_le_cli(rec)
            except OSError:
                pass

    veille = VeilleDesJournaux(diffusion, _registres_de, _absorber)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Avant tout : un service qui redémarre ne doit pas hériter d'états
        # que plus aucun processus ne porte.
        try:
            store.reconcilier_les_etats()
        except OSError:
            pass
        if not use_fake:
            # Les réglages partagés du CLI ne s'écrivaient qu'à l'ouverture d'une
            # conversation dans VS Code par l'Atelier. Un VS Code ouvert autrement,
            # un terminal, un agent de wikichat ne les recevaient jamais — l'effort
            # compris. On les pose dès le démarrage.
            try:
                write_claude_settings_env(settings)
            except OSError:
                pass
            _reglages_code_server_au_demarrage(settings)
            # Le fichier d'environnement unique, pour le shell et wikichat
            # qui le sourcent sans passer par nous.
            from mcp_gateway.atelier.env_secrets import ecrire_le_fichier

            try:
                await asyncio.to_thread(ecrire_le_fichier, settings)
            except OSError as exc:
                log.warning("fichier d'environnement non écrit : %s", exc)
            # Chaque projet porte dans son `.mcp.json` ce que l'agent y
            # recevra : VS Code ouvert directement sur un dossier aussi.
            from mcp_gateway.atelier.mcp_sync import lier_tous_les_projets

            try:
                await asyncio.to_thread(lier_tous_les_projets, settings)
            except OSError as exc:
                log.warning("liaison des projets : %s", exc)
            # Le relais LLM, par qui toutes les surfaces parlent au modèle.
            # Lancé ici s'il manque (un pod où l'init ne l'a pas démarré) ;
            # détaché, il survit aux redémarrages de l'Atelier.
            from mcp_gateway.atelier.relais_llm import assurer_le_relais

            try:
                if not await asyncio.to_thread(assurer_le_relais, settings):
                    log.warning("relais LLM absent : compaction de l'Atelier en repli")
            except OSError as exc:
                log.warning("relais LLM non lancé : %s", exc)
            # Une seule version du CLI partout, et le mode du service comme
            # point de départ de VS Code.
            for alignement in (
                lambda: aligner_le_lien_claude(settings),
                lambda: ecrire_mode_machine(settings),
            ):
                try:
                    alignement()
                except OSError:
                    pass
            # git pour github.com lit le fichier du jeton (voir `git_repos.poser_credential_helper`) : un terminal ou un agent
            # qui pousse n'a rien à lui passer, même avant le premier tour d'un agent.
            from mcp_gateway.atelier import git_repos as _git_repos

            try:
                await asyncio.to_thread(_git_repos.poser_credential_helper, settings)
            except OSError as exc:
                log.warning("git non configuré pour github.com : %s", exc)
            # Le socle des agents (`projects/CLAUDE.md`), depuis le code
            # déployé : une relance après un déploiement le met à jour.
            from mcp_gateway.atelier.socle import poser_le_socle

            try:
                await asyncio.to_thread(
                    poser_le_socle, settings, journal=getattr(app.state, "journal_unique", None) or "defaut"
                )
            except OSError as exc:
                log.warning("socle des agents non posé : %s", exc)
            # Les conversations du volume, avant que quelqu'un n'attende le premier agent.
            restaurer_au_demarrage(settings)
            await gateway_startup(app, settings)
        # Les vues proposées avant un changement de règle : la personne doit accepter la bonne déclaration, pas l'ancienne.
        from mcp_gateway.atelier.commandes.connecteurs import reprendre_les_vues_proposees

        try:
            await asyncio.to_thread(reprendre_les_vues_proposees, app)
        except Exception as exc:  # noqa: BLE001 — une proposition restée ancienne n'empêche pas de démarrer
            log.warning("propositions de vues non reprises : %s", exc)
        # Les groupes laissés par un Atelier mort sans rien arrêter, puis la
        # surveillance des applications.
        try:
            if os.environ.get("ATELIER_RELEVE_EN_COURS") != "1":
                await service_apps.superviseur.nettoyer_orphelins()
        except OSError as exc:
            log.warning("applications orphelines : %s", exc)
        service_apps.superviseur.lancer()
        # Les alertes graves des gardiens (autre processus) : on les lit, et on
        # prévient des nouvelles. Pas en mode factice : pas de gardiens à lire.
        surveillance_des_alertes = None
        if not use_fake:
            from mcp_gateway.atelier.carte import adresse_des_gardiens, lire_json

            async def lire_les_alertes() -> Any:
                return await lire_json(f"{adresse_des_gardiens()}/alertes")

            surveillance_des_alertes = asyncio.create_task(
                app.state.notifieur.surveiller_les_alertes(lire_les_alertes)
            )
        # Les SMS de la personne, si elle a ouvert la ligne.
        app.state.ligne.demarrer()
        yield
        # On ne relève plus ; une réponse en cours se finit avec les autres tours, ci-dessous.
        app.state.ligne.arreter()
        await asyncio.to_thread(app.state.appels.couper)
        # Un agent qui finit pendant l'arrêt ne reprend pas sa composition ici
        # (`etape_agent.py`) : le prochain démarrage le fera.
        app.state.arret_en_cours = True
        # Les tours en cours finissent avant l'extinction (borné par `arret_attente_s`).
        if settings.arret_attente_s > 0:
            await attendre_les_tours(
                app.state.harness,
                app.state.store,
                settings.arret_attente_s,
                bilan_dans=settings.work_dir / ".atelier-etat" / "arrets" / "bilans.jsonl",
            )
        await asyncio.to_thread(app.state.ligne.arreter, 5.0)
        if surveillance_des_alertes is not None:
            surveillance_des_alertes.cancel()
            try:
                await surveillance_des_alertes
            except asyncio.CancelledError:
                pass
        await service_apps.superviseur.fermer()
        await app.state.voix.fermer()
        etat_apps = getattr(getattr(app.state.app_apps, "interne", None), "state", None)
        if etat_apps is not None:
            await etat_apps.fermer_clients()
        if not use_fake and hasattr(app.state, "pool"):
            await gateway_shutdown(app)
        else:
            # La passerelle ferme la base quand elle a démarré ; sinon c'est à
            # nous, puisque c'est nous qui l'avons ouverte.
            base = getattr(app.state, "db", None)
            if base is not None:
                base.close()

    app = FastAPI(title="Atelier", version=__version__, lifespan=avec_surveillance_de_la_boucle(lifespan))
    app.state.settings = settings
    # Ce que le flux OAuth lit dans l'état : la clé que le propriétaire tape
    # pour consentir, et l'adresse publique qu'annoncent ses métadonnées.
    # La base est ouverte ici et non au démarrage de la passerelle : l'écran de
    # consentement répond avant elle, et en mode factice elle ne démarre pas.
    app.state.owner_key = auth.owner_key
    app.state.host_url = (settings.public_url or "").strip()
    # Ce que le cookie de session autorise, et d'où : voir `GardeDesCookies`.
    # Posé sur toute l'application — /v1, /pilote, /vscode — et non route par
    # route, pour qu'une route ajoutée demain n'y échappe pas.
    app.add_middleware(GardeDesCookies, public_url=app.state.host_url)
    app.state.db = connect(settings.gateway_db_path)
    migrate_auth_schema(app.state.db)
    # Le flux OAuth : c'est par lui qu'un client distant — Claude — obtient un
    # jeton pour `/mcp`, après que le propriétaire a tapé sa clé sur l'écran de
    # consentement. Aucune de ses routes n'est gardée : leur garde est la clé
    # demandée à l'écran. Monté avant le reste pour ne rien masquer.
    app.include_router(oauth_router)
    app.state.store = store
    # Quand la personne a écrit, par conversation : un agent ne se confirme pas seul (D-02).
    from mcp_gateway.atelier.messages_humains import MessagesHumains

    messages_humains = MessagesHumains(Path(settings.work_dir) / ".atelier-etat" / "messages-humains")
    app.state.messages_humains = messages_humains
    app.state.projects = projects
    app.state.auth = auth
    app.state.harness = harness
    app.state.use_fake = use_fake
    app.state.apps = service_apps
    app.state.diffusion = diffusion  # l'écran du navigateur relance l'agent en direct (navigateur_routes)
    # Les notifications : prévenir quand un agent attend la personne, ou a fini.
    # Branchées sur le crochet `avis` du harnais ; sans appareil inscrit, rien
    # ne part et rien ne coûte.
    from mcp_gateway.atelier.push import Notifieur

    notifieur = Notifieur(app.state.db, settings, auth.owner_key, store=store)
    app.state.notifieur = notifieur
    harness.avis = notifieur.avis  # type: ignore[attr-defined]
    # L'application de l'hôte des applications, servie sur son propre port
    # par `app.main` (voir `apps.serveur`). Construite ici pour partager les
    # magasins de ce processus ; rien de ses routes ne vit dans celle-ci.
    from mcp_gateway.atelier.apps.serveur import construire_app_apps
    from mcp_gateway.atelier.artifacts import secret_des_jetons

    app.state.app_apps = construire_app_apps(
        service_apps,
        origine_atelier=lambda: app.state.host_url,
        secret_artefacts=lambda: secret_des_jetons(auth.owner_key),
    )

    def _mcp_store() -> IntegratedMcpStore:
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        return IntegratedMcpStore(app.state.db)

    internal = (settings.vscode_internal_url or "").strip() or "http://127.0.0.1:8080"
    pw = resolve_vscode_password(settings) or ""
    auth_mode = (settings.vscode_upstream_auth or "atelier").strip().lower()
    app.state.vscode_upstream = VscodeUpstream(internal, pw, auth_mode=auth_mode)

    def _sync() -> dict[str, Any]:
        return sync_summary(settings)

    router = APIRouter(prefix="/v1")

    def require_owner(request: Request, authorization: Annotated[str | None, Header()] = None) -> str:
        """Clé au porteur (CLI, MCP), ou session de l'interface (voir `check_api`)."""
        return auth.check_api(
            bearer_from_header(authorization),
            request.cookies.get(COOKIE_NAME),
            request.headers.get(ENTETE_INTERFACE) == "1",
        )

    def require_owner_nav(request: Request, authorization: Annotated[str | None, Header()] = None) -> str:
        """Clé au porteur, ou session de navigation (liens /v1/vscode/open)."""
        return auth.check_navigation(
            bearer_from_header(authorization), request.cookies.get(COOKIE_NAME)
        )

    def _meta_payload() -> dict[str, Any]:
        from mcp_gateway.atelier.vscode_bridge import bridge_status

        vs = resolve_vscode_url(settings)
        st = bridge_status(settings)
        return {
            "vscode_url": vs,
            "vscode_ready": st["ready"],
            "vscode_password_configured": st["password_configured"],
            "default_slug": settings.default_slug,
            "assistant_slug": settings.assistant_slug,
            "projects_root": str(settings.projects_dir),
            "ui": load_ui_settings(settings),
            "langue": langue_atelier(settings),
            "langues": LANGUES,
            "models": _models_payload(),
        }

    def _models_payload(*, en_direct: bool = False) -> dict[str, Any]:
        from mcp_gateway.atelier.models_catalog import list_available_models

        return list_available_models(settings, en_direct=en_direct)

    @router.get("/models")
    def list_models(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        # Seule route qui interroge l'API (cache de 5 min) ; /meta n'attend jamais le réseau.
        return _models_payload(en_direct=True)

    # ── Les fournisseurs de modèles : voir, ajouter, tester, retirer ─────────────
    #
    # Lire est ouvert à la clé comme à l'interface (rien de secret n'est rendu).
    # Écrire est réservé à la session de la personne : la clé du propriétaire, un
    # agent la lit, et il ne doit pas pouvoir rediriger le trafic des modèles.

    def require_personne(_qui: str = Depends(require_owner)) -> str:
        if _qui != "session":
            raise HTTPException(
                403, "Réservé à la personne : à faire depuis l'interface de l'Atelier (onglet Modèles), pas avec la clé."
            )
        return _qui

    def _noter_fournisseur(action: str, identifiant: str, resultat: str, **details: Any) -> None:
        _noter_personne("fournisseur", action, identifiant, resultat, **details)

    def _noter_personne(type_objet: str, action: str, identifiant: str, resultat: str, **details: Any) -> None:
        """Une ligne au journal unique : jamais la clé ni le jeton, seulement qu'ils ont été donnés."""
        journal = getattr(app.state, "journal_unique", None)
        if journal is None:
            return
        from mcp_gateway.atelier.commandes.journal import Evenement, nouvel_identifiant

        try:
            journal.ecrire(
                Evenement(
                    id=nouvel_identifiant(),
                    source="commande",
                    acteur="personne",
                    objet={"type": type_objet, "id": identifiant},
                    action={"commande": action, "origine": "interface", "arguments": details},
                    resultat=resultat,
                )
            )
        except OSError:
            pass

    @router.get("/fournisseurs")
    def lire_les_fournisseurs(actualiser: bool = False, _owner: str = Depends(require_owner)) -> dict[str, Any]:
        """Ce qui est configuré, SSPCloud et Albert compris ; `actualiser` interroge chaque fournisseur."""
        from mcp_gateway.atelier import fournisseurs_gestion

        return fournisseurs_gestion.configuration(settings, en_direct=actualiser)

    @router.post("/fournisseurs/tester")
    def tester_un_fournisseur(body: FournisseurTestBody, _personne: str = Depends(require_personne)) -> dict[str, Any]:
        from mcp_gateway.atelier import fournisseurs_gestion as g

        try:
            return g.tester(settings, base_url=body.base_url, cle=body.cle, identifiant=body.identifiant)
        except g.ErreurFournisseur as exc:
            raise HTTPException(400, str(exc)) from None

    @router.put("/fournisseurs/{identifiant}")
    def regler_un_fournisseur(
        identifiant: str, body: FournisseurBody, _personne: str = Depends(require_personne)
    ) -> dict[str, Any]:
        from mcp_gateway.atelier import fournisseurs_gestion as g

        resume = {"nom": body.nom, "base_url": body.base_url, "authentifie": bool(body.cle.strip())}
        try:
            ligne = g.enregistrer(
                settings, identifiant, nom=body.nom, base_url=body.base_url, cle=body.cle, outils_natifs=body.outils_natifs
            )
        except g.ErreurFournisseur as exc:
            _noter_fournisseur("fournisseur_enregistrer", identifiant, "refus", motif=str(exc)[:200], **resume)
            raise HTTPException(400, str(exc)) from None
        _noter_fournisseur("fournisseur_enregistrer", identifiant, "fait", **resume)
        return ligne

    @router.delete("/fournisseurs/{identifiant}")
    def retirer_un_fournisseur(identifiant: str, _personne: str = Depends(require_personne)) -> dict[str, Any]:
        from mcp_gateway.atelier import fournisseurs_gestion as g

        try:
            rendu = g.retirer(settings, identifiant)
        except g.ErreurFournisseur as exc:
            _noter_fournisseur("fournisseur_retirer", identifiant, "refus", motif=str(exc)[:200])
            raise HTTPException(400, str(exc)) from None
        _noter_fournisseur("fournisseur_retirer", identifiant, "fait")
        return rendu

    # ── Le compte Claude (abonnement) : se connecter depuis l'interface ──────────
    #
    # `claude auth login` donne une adresse à ouvrir, puis attend le code de la page d'Anthropic.
    # Lire l'état est ouvert ; connecter et déconnecter sont réservés à la personne. Le code ne
    # passe ni par le journal ni par une réponse : on journalise seulement que la connexion a eu lieu.

    @router.get("/abonnement")
    def abonnement_etat(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        from mcp_gateway.atelier import abonnement, abonnement_connexion

        return {**abonnement_connexion.etat(settings), "modeles": [m for m, _ in abonnement.modeles(settings)]}

    @router.post("/abonnement/connexion")
    def abonnement_demarrer(_personne: str = Depends(require_personne)) -> dict[str, Any]:
        from mcp_gateway.atelier import abonnement_connexion as c

        try:
            return c.demarrer(settings)
        except c.ErreurConnexion as exc:
            raise HTTPException(502, str(exc)) from None

    @router.post("/abonnement/code")
    def abonnement_code(body: AbonnementCodeBody, _personne: str = Depends(require_personne)) -> dict[str, Any]:
        from mcp_gateway.atelier import abonnement_connexion as c

        try:
            rendu = c.terminer(settings, body.code)
        except c.ErreurConnexion as exc:
            _noter_personne("abonnement", "abonnement_connecter", "claude", "refus")
            raise HTTPException(400, str(exc)) from None
        _noter_personne("abonnement", "abonnement_connecter", "claude", "fait")
        return rendu

    @router.delete("/abonnement")
    def abonnement_deconnecter(_personne: str = Depends(require_personne)) -> dict[str, Any]:
        from mcp_gateway.atelier import abonnement_connexion as c

        rendu = c.deconnecter(settings)
        _noter_personne("abonnement", "abonnement_deconnecter", "claude", "fait")
        return rendu

    # ── Le compte GitHub : se connecter, voir ses dépôts ─────────────────────────
    #
    # Le jeton se colle ici, une fois. Lire l'état est ouvert (il ne porte jamais le jeton) ;
    # connecter, déconnecter et lister les dépôts (dont les privés) sont réservés à la personne.
    # Les agents de l'Assistant passent par les commandes du catalogue, pas par ces routes.

    @router.get("/github")
    def github_etat(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        from mcp_gateway.atelier import github_compte

        return github_compte.etat(settings)

    @router.put("/github")
    def github_connecter(body: GithubBody, _personne: str = Depends(require_personne)) -> dict[str, Any]:
        from mcp_gateway.atelier import github_compte as g

        try:
            rendu = g.connecter(settings, body.jeton)
        except g.ErreurGithub as exc:
            _noter_personne("github", "github_connecter", "compte", "refus", motif=str(exc)[:200])
            raise HTTPException(400, str(exc)) from None
        # Un connecteur à qui on a accordé ce jeton en gardait une copie : on la remet à jour, sinon il garderait l'ancien jusqu'à un nouvel « Accorder ».
        renouveles: list[str] = []
        renouveler = getattr(app.state, "renouveler_les_secrets", None)
        if renouveler is not None:
            try:
                renouveles = sorted({r["connecteur"] for r in renouveler(secret=settings.github_token_path.name) if r["etat"] == "renouvele"})
            except Exception as exc:  # noqa: BLE001 — le compte est connecté ; le connecteur se renouvellera à la main
                log.warning("renouvellement des connecteurs après GitHub : %s", exc)
        rendu["renouveles"] = renouveles
        _noter_personne("github", "github_connecter", "compte", "fait", login=rendu.get("login", ""), type=rendu.get("type", ""), renouveles=len(renouveles))
        return rendu

    @router.delete("/github")
    def github_deconnecter(_personne: str = Depends(require_personne)) -> dict[str, Any]:
        from mcp_gateway.atelier import github_compte as g

        rendu = g.deconnecter(settings)
        _noter_personne("github", "github_deconnecter", "compte", "fait")
        return rendu

    @router.get("/github/depots")
    def github_depots(
        q: str = "", actualiser: bool = False, _personne: str = Depends(require_personne)
    ) -> dict[str, Any]:
        from mcp_gateway.atelier import github_compte as g

        try:
            return g.depots(settings, q, actualiser=actualiser)
        except g.ErreurGithub as exc:
            raise HTTPException(400, str(exc)) from None

    def _lire_secret_interne() -> str:
        """Le secret partagé, ou une chaîne vide s'il n'a pas été posé."""
        try:
            return settings.internal_secret_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    @router.put("/internal/vscode-password")
    def register_vscode_password_internal(
        request: Request,
        password: Annotated[str, Header(alias="X-Code-Server-Password")] = "",
        secret: Annotated[str, Header(alias="X-Atelier-Internal-Secret")] = "",
    ) -> dict[str, str]:
        """code-server → Atelier : enregistre $PASSWORD sans action utilisateur.

        Cet appel écrit sur le PVC et réinitialise le client amont. Il était
        gardé par l'adresse d'origine seule, ce qui ne protégeait rien :
        derrière l'ingress, uvicorn voit celle du contrôleur — dans une plage
        privée — et non celle du visiteur. Mesuré depuis Internet, la requête
        passait la garde et n'échouait que sur la validation du corps.

        Un secret partagé décide désormais. L'adresse ne sert plus qu'à
        renseigner le journal.
        """
        attendu = _lire_secret_interne()
        if not attendu:
            raise HTTPException(503, "internal secret not configured")
        if not secrets.compare_digest(secret.strip(), attendu):
            log.warning(
                "secret interne refusé pour %s (depuis %s)",
                request.url.path,
                "cluster" if is_internal_request(request) else "hors cluster",
            )
            raise HTTPException(403, "invalid internal secret")
        pw = password.strip()
        if not pw:
            raise HTTPException(400, "X-Code-Server-Password required")
        save_vscode_password(settings, pw)
        app.state.vscode_upstream.reset(pw)
        return {"status": "ok"}

    @app.get("/health")
    def health(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> dict[str, Any]:
        """Sonde de vie. Le détail n'est rendu qu'à qui s'est authentifié.

        Ce point d'entrée reste ouvert : une sonde Kubernetes n'a pas
        d'identifiant. Mais il rendait aussi le nom des connecteurs branchés et
        le chemin absolu de la base — depuis Internet, à qui le demandait.
        Rien de secret, rien d'utile non plus à un visiteur : de la
        reconnaissance offerte.
        """
        payload: dict[str, Any] = {
            "status": "ok",
            "service": "atelier",
            "version": __version__,
        }
        try:
            auth.check_navigation(
                bearer_from_header(authorization), request.cookies.get(COOKIE_NAME)
            )
        except HTTPException:
            return payload
        payload["harness"] = type(harness).__name__
        payload["gateway_integrated"] = not use_fake
        if not use_fake and hasattr(app.state, "upstream_status"):
            payload["gateway_pool"] = app.state.upstream_status
            payload["gateway_db"] = str(settings.gateway_db_path)
        return payload

    @router.get("/health")
    def health_v1(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> dict[str, Any]:
        """Alias sous /v1 pour les recettes / clients."""
        return health(request, authorization)

    @router.get("/diagnostic")
    def lire_le_diagnostic(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        """Où en est ce service : version, interface, mode d'écoute, tours en cours. Lecture seule, sans secret."""
        return diagnostic_du_service(
            settings, harness, store, empreinte_interface(WEB_DIR) if WEB_DIR.is_dir() else "", __version__
        )

    @router.post("/auth/rotate")
    def rotate_owner(
        response: Response,
        _owner: str = Depends(require_owner),
    ) -> dict[str, str]:
        """Renouvelle la clé propriétaire et rend la nouvelle, une seule fois.

        Une clé se renouvelle parce qu'elle a fui — dans un journal, une URL,
        le transcript d'un agent. Il faut donc que le geste soit à portée de
        main : sans cette route, il fallait se connecter au pod et écrire dans
        un fichier, ce que personne ne fait à chaud.

        Toutes les sessions de navigation tombent avec elle, y compris celle
        qui vient de la demander : garder la sienne reviendrait à ne rien
        changer pour qui détient l'ancienne. La réponse porte la nouvelle clé
        — c'est le seul moment où elle transite, et l'appelant venait de
        prouver qu'il détenait la précédente.

        Les jetons des clients distants tombent aussi (voir `faire_tourner`),
        et l'écran de consentement doit réclamer la nouvelle clé dès le tour
        suivant : il la lit dans l'état de l'application, qu'on remet à jour ici.
        """
        neuve = auth.faire_tourner()
        app.state.owner_key = neuve
        service_apps.passage.fermer_tout()
        app.state.acces_conversation.fermer_tout()
        _effacer_cookies(response)
        log.warning(
            "clé propriétaire renouvelée — sessions de navigation fermées, "
            "jetons des clients distants révoqués"
        )
        return {"owner_key": neuve}

    @router.get("/oauth/clients")
    def list_oauth_clients(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        """Qui s'est enregistré auprès de ce service, et qui a été accordé.

        S'enregistrer ne prouve rien et n'ouvre rien : c'est le consentement,
        sous la clé, qui accorde. Mais sans cette liste le propriétaire ne
        voyait pas ce qui était branché chez lui, et n'avait pour sortir qu'un
        renouvellement de clé — qui coupe tout le reste avec.
        """
        return {"clients": lister_clients(app.state.db)}

    @router.put("/oauth/clients/{client_id}/delegue")
    def delegate_oauth_client(
        client_id: str, body: DelegueBody, _qui: str = Depends(require_owner)
    ) -> dict[str, Any]:
        """Désigner un client qui décide à la place de la personne. Jamais avec la clé : un agent la lit."""
        if _qui != "session":
            raise HTTPException(403, "Réservé à la personne : à faire depuis l'interface de l'Atelier.")
        if not deleguer_client(app.state.db, client_id, body.oui):
            raise HTTPException(404, "client inconnu")
        action = "client_deleguer" if body.oui else "client_retirer_la_delegation"
        _noter_personne("client_distant", action, client_id, "fait")
        return {"status": "ok", "delegue": body.oui}

    @router.delete("/oauth/clients/{client_id}")
    def revoke_oauth_client(
        client_id: str, _owner: str = Depends(require_owner)
    ) -> dict[str, Any]:
        """Débranche un client : son accord, ses jetons et lui-même."""
        retire = revoquer_client(app.state.db, client_id)
        if not retire:
            raise HTTPException(404, "client inconnu")
        log.warning("client distant révoqué : %s", client_id)
        return {"status": "ok"}

    def _effacer_cookies(response: Response) -> None:
        """Efface le cookie de session, et l'ancien nom s'il traîne encore.

        `__Host-` n'est accepté par le navigateur que `Secure` : un effacement
        posé sans cet attribut serait ignoré, et la session resterait là.
        """
        response.delete_cookie(
            COOKIE_NAME, path="/", secure=True, httponly=True, samesite="lax"
        )
        response.delete_cookie(COOKIE_ANCIEN, path="/")

    @router.post("/auth/cookie")
    def set_auth_cookie(
        response: Response,
        authorization: Annotated[str | None, Header()] = None,
    ) -> dict[str, str]:
        """Échange la clé contre une session de navigation — une fois.

        Le cookie portait la clé propriétaire elle-même, trente jours durant.
        Or cette clé ouvre tout — le harnais lance `claude` en
        `bypassPermissions` — et rien ne permettait de la révoquer sans se
        connecter au pod. Il porte désormais un identifiant de session, sans
        pouvoir propre, daté et révocable.

        C'est aussi le seul moment où l'interface montre la clé : elle la
        gardait dans `localStorage`, où le script de n'importe quelle page
        servie dans notre origine la lisait. Elle s'en sert ici, puis
        l'oublie ; tout le reste passe par ce cookie `HttpOnly`. D'où la garde
        par la clé seule : une session n'en ouvre pas une autre.
        """
        auth.check_token(bearer_from_header(authorization))
        sid = auth.ouvrir_session()
        response.set_cookie(
            key=COOKIE_NAME,
            value=sid,
            httponly=True,
            secure=True,
            samesite="lax",
            max_age=auth.DUREE_SESSION,
            path="/",
        )
        return {"status": "ok"}

    @router.delete("/auth/cookie")
    def clear_auth_cookie(request: Request, response: Response) -> dict[str, str]:
        """Ferme la session, côté serveur et côté navigateur.

        Effacer le cookie seul ne suffirait pas : l'identifiant rejoué depuis
        ailleurs resterait valable jusqu'à son expiration.
        """
        ferme = auth.fermer_session(request.cookies.get(COOKIE_NAME))
        # Les sessions de l'hôte des applications nées de celle-ci tombent avec.
        service_apps.passage.fermer_pour(request.cookies.get(COOKIE_NAME))
        _effacer_cookies(response)
        return {"status": "ok", "session_fermee": "oui" if ferme else "non"}

    @router.get("/meta")
    def meta(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        """Infos compte pour le hub (liens faces, chemins)."""
        return _meta_payload()

    @router.put("/meta")
    def put_meta(
        body: MetaPatchBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Persiste l’URL VS Code (+ mdp code-server write-only) sur le PVC."""
        patch: dict[str, Any] = {}
        if body.vscode_url is not None:
            patch["vscode_url"] = body.vscode_url.strip().rstrip("/")
        if body.langue is not None:
            code = body.langue.strip().lower()
            if code and code not in LANGUES:
                raise HTTPException(400, f"langue inconnue : {code}")
            patch["langue"] = code
        # Un réglage décoché s'efface : l'absence vaut le défaut, masqué.
        if body.fil_raisonnement is not None:
            patch["fil_raisonnement"] = True if body.fil_raisonnement else None
        if body.fil_actions is not None:
            patch["fil_actions"] = True if body.fil_actions else None
        if body.theme is not None:
            choix = body.theme.strip().lower()
            if choix not in {"systeme", "clair", "sombre"}:
                raise HTTPException(400, f"thème inconnu : {choix}")
            # Suivre le système est le défaut : il s'écrit par l'absence.
            patch["theme"] = None if choix == "systeme" else choix
        if patch:
            save_ui_settings(settings, patch)
        if body.vscode_password is not None:
            save_vscode_password(settings, body.vscode_password)
        return _meta_payload()

    @router.get("/projects")
    def list_projects(
        kind: str | None = None,
        include_archived: bool = False,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        items = projects.list_projects(include_archived=include_archived)
        if kind in ("assistant", "code"):
            items = [p for p in items if p.kind == kind]
        return {"projects": [p.to_dict() for p in items]}

    @router.post("/projects")
    async def create_project(
        request: Request,
        body: CreateProjectBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        kind = body.kind if body.kind in ("assistant", "code") else None
        try:
            rec = projects.create(body.slug, kind=kind, title=body.title)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        # Un projet de l'Atelier est un projet du réseau : le coordinateur
        # doit le connaître, sinon le suivi, l'audit et la clôture porteraient
        # sur un ensemble vide. L'échec ne remonte pas — créer un projet ne
        # dépend pas de la disponibilité du coordinateur.
        if rec.kind != "assistant":
            from mcp_gateway.atelier.wikichat_projects import declarer_projet

            await declarer_projet(request.app, rec)
        return rec.to_dict()

    @router.post("/projects/sync-wikichat")
    async def sync_projects_wikichat(
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Rattrape les projets créés avant que l'alignement existe."""
        from mcp_gateway.atelier.wikichat_projects import synchroniser

        return await synchroniser(request.app, projects.list_projects())

    def _chemin_projet(slug: str) -> Path:
        """Le dossier d'un projet, ou 404 s'il n'existe pas."""
        for projet in projects.list_projects(include_archived=True):
            if projet.slug == slug:
                return Path(projet.path)
        raise HTTPException(404, "unknown project")

    @router.get("/projects/{slug}/git")
    def project_git_state(
        slug: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """L'état du dépôt, et si la publication est seulement possible."""
        etat = git_repos.etat(_chemin_projet(slug))
        return {
            **etat.to_dict(),
            "can_publish": git_repos.publication_possible(settings),
            "owner": git_repos.proprietaire(settings),
        }

    @router.post("/projects/{slug}/git/init")
    def project_git_init(
        slug: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Rattrape un projet créé avant que les projets soient des dépôts."""
        try:
            return git_repos.initialiser(settings, _chemin_projet(slug)).to_dict()
        except (git_repos.ErreurDepot, OSError) as exc:
            raise HTTPException(500, str(exc)) from exc

    @router.post("/projects/{slug}/git/commit")
    def project_git_commit(
        slug: str,
        body: CommitBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            etat = git_repos.enregistrer(settings, _chemin_projet(slug), body.message)
        except (git_repos.ErreurDepot, OSError) as exc:
            raise HTTPException(500, str(exc)) from exc
        return etat.to_dict()

    @router.post("/projects/{slug}/git/publish")
    def project_git_publish(
        slug: str,
        body: PublishBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Crée le dépôt distant, le relie, et pousse.

        Tournée vers l'extérieur, donc jamais automatique : c'est une route
        qu'on appelle, pas un effet de bord de la création d'un projet.
        """
        chemin = _chemin_projet(slug)
        nom = (body.name or slug).strip()
        try:
            etat = git_repos.publier(
                settings,
                chemin,
                nom,
                description=body.description,
                prive=body.private,
            )
        except git_repos.ErreurDepot as exc:
            raise HTTPException(502, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, str(exc)) from exc
        return etat.to_dict()


    @router.patch("/projects/{slug}")
    def patch_project(
        slug: str,
        body: PatchProjectBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            rec = projects.patch(slug, title=body.title, archived=body.archived, systeme=body.systeme)
        except KeyError:
            raise HTTPException(404, "project not found") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if body.title is not None and rec.kind != "assistant":
            # L'agent lit le titre dans le contexte du projet : renommer le
            # projet le met à jour tout de suite, sans attendre le prochain tour.
            try:
                from mcp_gateway.atelier.project_context import ecrire_contexte

                ecrire_contexte(Path(rec.path), slug, settings)
            except Exception:  # noqa: BLE001 — le renommage a réussi ; le contexte se corrigera au prochain tour
                logging.getLogger("atelier.api").warning("contexte de %s non régénéré", slug)
        return rec.to_dict()

    def _project_path(slug: str) -> Path:
        for rec in projects.list_projects(include_archived=True):
            if rec.slug == slug:
                return Path(rec.path)
        raise HTTPException(404, "project not found")

    @router.get("/projects/{slug}/mcp")
    def get_project_mcp(
        slug: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        from mcp_gateway.atelier.mcp_sync import project_binding_state

        chemin = _project_path(slug)
        from mcp_gateway.atelier.mcp_sync import herite_du_pool

        return {
            "slug": slug,
            "inherits_pool": herite_du_pool(chemin),
            "connectors": project_binding_state(settings, chemin),
        }

    @router.put("/projects/{slug}/mcp")
    def put_project_mcp(
        slug: str,
        body: ProjectMcpBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        from mcp_gateway.atelier.mcp_sync import write_project_binding

        chemin = _project_path(slug)
        etat = write_project_binding(settings, chemin, list(body.servers))
        return {"slug": slug, "inherits_pool": False, "connectors": etat}

    @router.get("/projects/{slug}/profils")
    def get_profils_du_projet(slug: str, _owner: str = Depends(require_owner)) -> dict[str, Any]:
        _project_path(slug)
        return {"slug": slug, "profils": profils_du_projet(settings, slug)}

    @router.put("/projects/{slug}/profils")
    def put_profils_du_projet(
        slug: str,
        body: ProfilsDuProjetBody,
        _qui: str = Depends(require_owner),
    ) -> dict[str, Any]:
        # Un profil peut accorder des outils sans demande : la clé, un agent la lit.
        if _qui != "session":
            raise HTTPException(403, "Réservé à la personne : à faire depuis l'interface de l'Atelier.")
        _project_path(slug)
        try:
            profils = poser_les_profils_du_projet(settings, slug, body.profils)
        except Refus as exc:
            raise HTTPException(400, str(exc)) from exc
        _noter_personne("projet", "projet_profils", slug, "fait", profils=profils)
        return {"slug": slug, "profils": profils}

    @router.get("/projects/{slug}/assistant")
    def lire_l_assistant_du_projet(slug: str, _owner: str = Depends(require_owner)) -> dict[str, Any]:
        rec = assistant_projet.active(store, slug)
        if rec is None:
            raise HTTPException(404, "l'Assistant de ce projet n'est pas ouvert")
        return rec.to_dict()

    @router.post("/projects/{slug}/assistant")
    def ouvrir_l_assistant_du_projet(
        slug: str,
        body: OuvrirAssistantBody | None = None,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """L'Assistant du projet : sa conversation en cours, ou une neuve."""
        try:
            rec = assistant_projet.ouvrir(store, slug, neuve=body.neuve if body else False)
        except assistant_projet.ProjetInconnu as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:  # il répond encore, ou le projet est rangé
            raise HTTPException(409, str(exc)) from exc
        return rec.to_dict()

    @router.delete("/projects/{slug}")
    def delete_project(
        slug: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        # Un projet ne disparait que s'il ne reste rien : ni conversation,
        # ni fichier. Sinon on invite a l'archiver.
        liees = store.list_sessions(slug, include_archived=True)
        if liees:
            raise HTTPException(
                409,
                f"{len(liees)} conversation(s) rattachée(s) — archivez le projet",
            )
        try:
            projects.delete(slug)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        poser_les_profils_du_projet(settings, slug, [])  # un projet homonyme ne doit pas en hériter
        return {"deleted": slug}

    @router.get("/vscode/open")
    async def vscode_open(
        session: str | None = None,
        slug: str | None = None,
        _owner: str = Depends(require_owner_nav),
    ) -> Response:
        """Handoff hub → face VS Code intégrée (/vscode proxy, auth Atelier)."""
        from urllib.parse import quote

        slug_v = (slug or settings.default_slug).strip() or settings.default_slug
        # La page désigne la conversation par son identifiant Atelier ; le CLI
        # la connaît parfois sous un autre — c'est le cas de celles nées dans
        # VS Code, que l'Atelier a adoptées. Confier le mauvais identifiant
        # revient à demander une conversation qui n'existe pas, et l'extension
        # en ouvre une neuve sans rien dire. La correspondance ne se lit qu'ici.
        rec = store.get(session) if session else None
        if rec is not None:
            slug_v = rec.slug or slug_v
            session = store.identifiant_claude(rec)
        # Et le dossier de la fiche fait foi : une conversation « assistant »
        # travaille dans son propre répertoire, pas dans projects/<slug>. Tout
        # ce qu'on dépose pour VS Code doit atterrir là où il ouvrira.
        dossier = str(rec.cwd) if rec is not None and rec.cwd else folder_abs(settings, slug_v)
        if session:
            try:
                prepare_vscode_handoff(
                    settings,
                    slug_v,
                    session,
                    Path(dossier),
                    mode_permission=(rec.permission_mode if rec is not None else "")
                    or settings.permission_mode,
                    kind=rec.kind if rec is not None else "code",
                )
            except OSError:
                pass
        q = f"folder={quote(dossier, safe='')}"
        if session:
            q += f"&atelier_session={quote(session, safe='')}"
        return RedirectResponse(url=f"/vscode/?{q}", status_code=302)

    # ── Les artefacts ───────────────────────────────────────────────────
    #
    # Tout ce qui sort d'ici est produit par un agent et servi en bac à sable,
    # sans `allow-same-origin` : ni la clé, ni le cookie, ni l'API ne sont à
    # portée de son script. Deux régimes seulement diffèrent par ce qu'ils
    # chargent. Un artefact ordinaire est autonome (`CSP_SANDBOX`). Un corpus
    # charge ses feuilles de style, scripts et pages relatifs (`CSP_CORPUS`) ;
    # comme ces requêtes partent d'une origine opaque sans cookie, il est lu
    # sous un jeton porté dans le chemin (`artifacts.signer_jeton`).

    from urllib.parse import quote as _quote_artefact

    from mcp_gateway.atelier import artifacts as art
    from mcp_gateway.atelier.apps.routes import enregistrer_routes_apps, renvoi_par_code
    from mcp_gateway.atelier.panneau import enregistrer_panneau
    from mcp_gateway.atelier.artefacts_servis import ServeurArtefacts

    def _secret_artefacts() -> bytes:
        return art.secret_des_jetons(auth.owner_key)

    artefacts = ServeurArtefacts(
        settings.projects_dir, _secret_artefacts, lambda slug: f"/v1/artifacts/{slug}/"
    )

    def _session_owner(request: Request) -> str | None:
        """L'identifiant de la session owner du navigateur, s'il vaut encore."""
        sid = request.cookies.get(COOKIE_NAME)
        return sid if sid and auth.session_valide(sid) else None

    def _vers_l_hote_des_apps(request: Request, slug: str, rel: str, dossier: bool) -> Response | None:
        """Avec un second hôte, un navigateur lit les artefacts là-bas, pas ici.

        Rien de ce qu'un agent dépose ne doit s'exécuter dans l'origine de
        l'Atelier : la lecture passe par l'échange de code, vers
        `/<slug>/…` sur l'hôte des applications. Un client hors
        navigateur (clé au porteur) est encore servi ici. Sans second hôte, on
        sert ici comme avant : c'est le palier de secours.
        """
        if not service_apps.expose or request.headers.get("authorization"):
            return None
        sid = _session_owner(request)
        if not sid:
            return None
        artefacts.base(slug)
        destination = f"/{_quote_artefact(slug, safe='')}/"
        rel = rel.strip("/")
        if rel:
            destination += _quote_artefact(rel, safe="/") + ("/" if dossier else "")
        return renvoi_par_code(service_apps, sid, slug, destination)

    @router.get("/artifacts/{slug}")
    async def artifacts_racine(
        request: Request,
        slug: str,
        _owner: str = Depends(require_owner_nav),
    ) -> Response:
        """Ce qu'un projet donne à voir : le dossier `artifacts/`, derrière la porte."""
        artefacts.base(slug)
        ailleurs = _vers_l_hote_des_apps(request, slug, "", True)
        if ailleurs is not None:
            return ailleurs
        return artefacts.redirection(artefacts.url(slug, "", None, True), 308)

    @router.get("/artifacts/{slug}/{chemin:path}")
    async def artifacts_chemin(
        request: Request,
        slug: str,
        chemin: str,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Response:
        brut, rel = artefacts.separer_jeton(chemin)
        if brut is None:
            require_owner_nav(request, authorization)
            ailleurs = _vers_l_hote_des_apps(request, slug, rel, chemin.endswith("/"))
            if ailleurs is not None:
                return ailleurs
            return artefacts.servir(request, slug, rel)
        jeton = artefacts.lire_jeton(slug, brut)
        if jeton is None or jeton.perime() or service_apps.expose:
            # Un jeton périmé ne se rejoue pas. Une navigation qui porte encore
            # le cookie (un clic dans l'onglet ouvert depuis l'interface) est
            # renvoyée vers l'adresse sans jeton, qui en émet un neuf — ou,
            # avec un second hôte, qui mène à celui-ci.
            try:
                require_owner_nav(request, authorization)
            except HTTPException:
                return artefacts.refus(401, "jeton de lecture invalide ou périmé", True)
            return artefacts.redirection(
                artefacts.url(slug, rel, None, chemin.endswith("/")), 302
            )
        return artefacts.servir(request, slug, rel, jeton, brut)

    @router.options("/artifacts/{slug}/{chemin:path}")
    async def artifacts_preflight(slug: str, chemin: str) -> Response:
        """La requête préalable d'une page de corpus qui veut écrire chez elle."""
        brut, _ = artefacts.separer_jeton(chemin)
        return artefacts.preflight(brut is not None)

    @router.put("/artifacts/{slug}/{chemin:path}")
    async def artifacts_ecrire(
        request: Request,
        slug: str,
        chemin: str,
        authorization: Annotated[str | None, Header()] = None,
        if_match: Annotated[str | None, Header()] = None,
        if_none_match: Annotated[str | None, Header()] = None,
    ) -> Response:
        """Écrit un fichier d'un corpus — à l'adresse même où on le lit.

        Une page d'édition déposée dans un corpus ne pouvait rien enregistrer :
        elle appelait un serveur bricolé sur un port du pod, que le navigateur
        de son propriétaire ne joint pas. Lire et écrire à la même adresse : ce
        que `GET` rend, `PUT` le remplace.

        Depuis la page, c'est le jeton du chemin qui autorise — le cookie ne
        part pas d'une origine opaque — et il borne l'écriture à son corpus.
        Hors navigateur, la clé au porteur. Avec un second hôte, la page vit
        là-bas et y écrit : ici ne reste que la clé au porteur.
        """
        brut, _ = artefacts.separer_jeton(chemin)
        if brut is not None and service_apps.expose:
            return artefacts.refus(410, "les corpus s'écrivent sur l'hôte des applications", True)
        return await artefacts.ecrire(
            request,
            slug,
            chemin,
            sans_jeton=lambda: require_owner(request, authorization),
            if_match=if_match,
            if_none_match=if_none_match,
        )

    # ── Les applications des projets (docs/atelier-applications.md) ─────
    enregistrer_routes_apps(
        router,
        service_apps,
        require_owner=require_owner,
        require_owner_nav=require_owner_nav,
        session_de=_session_owner,
    )
    # Le panneau à droite du fil, et les fils wikichat d'une conversation.
    enregistrer_panneau(app, router, settings=settings, store=store, projects=projects,
                        service_apps=service_apps, diffusion=diffusion, require_owner=require_owner)

    @router.post("/sessions")
    def create_session(
        body: CreateSessionBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        kind = body.kind if body.kind in ("assistant", "code") else None
        try:
            rec = store.create(
                slug=body.slug,
                model=body.model,
                title=body.title,
                kind=kind,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return rec.to_dict()

    @router.get("/sessions")
    def list_sessions(
        slug: str | None = None,
        kind: str | None = None,
        include_archived: bool = False,
        sync_titles: bool = True,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if sync_titles:
            store.aligner_les_titres()
        sessions = store.list_sessions(slug, include_archived=include_archived)
        if kind in ("assistant", "code"):
            sessions = [s for s in sessions if s.kind == kind]
        # Archiver un projet range ses conversations avec lui. Sans cela elles
        # restaient listées « sans projet », comme orphelines — alors qu'un
        # projet archivé se rouvre, et ses conversations avec.
        if not include_archived:
            ranges = {p.slug for p in projects.list_projects(include_archived=True) if p.archived}
            sessions = [s for s in sessions if s.slug not in ranges]
        # Une conversation qui attend qu'on l'autorise n'est pas « en réponse »
        # : elle attend quelqu'un. La liste doit le dire, sinon l'agent reste
        # bloqué cinq minutes avant qu'on ouvre le fil — mesuré.
        en_attente = {d.session_id for d in harness.decisions.en_attente()}
        # Et celles qui dorment en attendant la personne : leur tour est arrêté,
        # mais elles attendent tout autant.
        en_attente |= {s.session_id for s in sessions if s.en_attente_de}
        # Ou dont la question a été laissée par le service précédent.
        en_attente |= {d.session_id for d in harness.decisions.orphelines() if d.veille}
        return {
            "sessions": [
                {**s.to_dict(), "attend_une_decision": s.session_id in en_attente}
                for s in sessions
            ]
        }

    @router.post("/sessions/sync-titles")
    def sync_session_titles(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        try:
            return store.sync_claude_titles()
        except OSError as exc:
            raise HTTPException(500, str(exc)) from exc

    @router.get("/sessions/{session_id}")
    def get_session(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        rec = store.get(session_id)
        if not rec:
            raise HTTPException(404, "session not found")
        return rec.to_dict()

    @router.patch("/sessions/{session_id}")
    def patch_session(
        session_id: str,
        body: PatchSessionBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            rec = store.patch(
                session_id,
                title=body.title,
                archived=body.archived,
                permission_mode=body.permission_mode,
                effort=body.effort,
                model=body.model,
            )
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return rec.to_dict()

    @router.get("/mcp/apercu")
    def apercu_mcp(
        request: Request,
        kind: str = "code",
        slug: str = "",
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Les connecteurs d'une conversation qui n'existe pas encore : de quoi les régler avant le premier message."""
        from mcp_gateway.atelier.session_mcp import apercu_avant_le_premier_message

        if kind not in ("code", "assistant"):
            raise HTTPException(400, "kind : code ou assistant")
        if kind == "assistant":
            cwd = Path(settings.assistant_root)
        else:
            from mcp_gateway.atelier.sessions import slug_de_projet_valide

            try:
                slug_de_projet_valide(slug, settings)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            cwd = Path(settings.projects_dir) / slug
        upstream = getattr(request.app.state, "upstream_status", {}) or {}
        return apercu_avant_le_premier_message(settings, kind, cwd, upstream)

    @router.get("/sessions/{session_id}/mcp")
    def get_session_mcp(
        session_id: str,
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        rec = store.get(session_id)
        if not rec:
            raise HTTPException(404, "session not found")
        upstream = getattr(request.app.state, "upstream_status", {}) or {}
        return store.get_mcp_state(rec, upstream)

    @router.patch("/sessions/{session_id}/mcp")
    def patch_session_mcp(
        session_id: str,
        body: PatchSessionMcpBody,
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            rec = store.patch_mcp_overlay(session_id, body.overlay)
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        upstream = getattr(request.app.state, "upstream_status", {}) or {}
        return store.get_mcp_state(rec, upstream)

    @router.delete("/sessions/{session_id}")
    def delete_session(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            store.delete(session_id)
        except KeyError:
            raise HTTPException(404, "session not found") from None
        return {"deleted": session_id}

    @router.post("/sessions/{session_id}/messages")
    def send_message(
        session_id: str,
        body: SendMessageBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if not store.get(session_id):
            raise HTTPException(404, "session not found")
        if not body.message.strip() and not body.attachments:
            raise HTTPException(400, "message or attachments required")
        if _owner == "session":
            messages_humains.noter(session_id, body.message)
        try:
            result = store.send(
                session_id, body.message, attachment_ids=body.attachments, autonome=_owner == "session"
            )
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except ValueError as exc:
            if _owner == "session":
                messages_humains.reprendre(session_id)
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            if _owner == "session":
                messages_humains.reprendre(session_id)
            raise HTTPException(500, str(exc)) from exc
        return {
            "session_id": session_id,
            "exit_code": result.exit_code,
            "text": result.text,
            "events": [
                {
                    "kind": e.kind,
                    "text": e.text,
                    "tool": e.tool,
                    "cause": e.cause,
                    "raw_type": e.raw_type,
                    "tool_id": e.tool_id,
                }
                for e in result.events
            ],
            "log_path": result.log_path,
            "transcript_path": result.transcript_path,
            "session": store.get(session_id).to_dict() if store.get(session_id) else None,
        }

    @router.post("/sessions/{session_id}/attachments")
    async def upload_session_attachment(
        session_id: str,
        file: UploadFile = File(...),
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        rec = store.get(session_id)
        if not rec:
            raise HTTPException(404, "session not found")
        if rec.kind == "assistant":
            from mcp_gateway.atelier.sessions import _normalize_assistant_cwd

            _normalize_assistant_cwd(settings, rec)
            store.save(rec)
        from mcp_gateway.atelier.session_attachments import save_upload

        data = await file.read()
        try:
            meta = save_upload(
                Path(rec.cwd),
                file.filename or "file",
                data,
                mime=file.content_type or "",
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return meta.to_dict()

    @router.delete("/sessions/{session_id}/attachments/{attachment_id}")
    def delete_session_attachment(
        session_id: str,
        attachment_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        rec = store.get(session_id)
        if not rec:
            raise HTTPException(404, "session not found")
        from mcp_gateway.atelier.session_attachments import delete_attachment

        ok = delete_attachment(Path(rec.cwd), attachment_id)
        if not ok:
            raise HTTPException(404, "attachment not found")
        return {"deleted": attachment_id}

    @router.get("/sessions/{session_id}/file")
    def file_des_messages(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Ce qui attend son tour dans cette conversation."""
        if not store.get(session_id):
            raise HTTPException(404, "session not found")
        return {"messages": harness.messages.en_attente(session_id)}

    @router.delete("/sessions/{session_id}/file/{message_id}")
    def annuler_un_message(
        session_id: str,
        message_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Retire un message avant son départ.

        Tant que l'agent ne l'a pas lu, il se reprend ; une fois dans le fil,
        non, et la réponse le dit (404).
        """
        if not harness.annuler_un_message(session_id, message_id):
            raise HTTPException(404, "message not queued")
        messages_humains.reprendre(session_id)
        diffusion.publier(
            session_id,
            AtelierEvent(kind="systeme", session_id=session_id, cause="message_retire", tool_id=message_id),
        )
        return {"annule": message_id}

    @router.post("/sessions/{session_id}/envois")
    def envoyer_un_message(
        session_id: str,
        body: EnvoiBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Prend un message et répond aussitôt : le tour se lit dans `/live`.

        `parti` : il ouvre un tour. `en_file` : un tour travaille, l'agent le
        lira à la prochaine étape. `deja` : le même envoi, répété par le réseau.
        """
        if not store.get(session_id):
            raise HTTPException(404, "session not found")
        message = body.message.strip()
        pieces = [x.strip() for x in body.attachments if x.strip()]
        if not message and not pieces:
            raise HTTPException(400, "message or attachments required")
        if body.envoi and not _envois_recus.premier(session_id, body.envoi):
            return {"etat": "deja", "message_id": ""}
        if _owner == "session":
            messages_humains.noter(session_id, body.message)
        try:
            identifiant = store.envoyer(
                session_id, message, attachment_ids=pieces, envoi=body.envoi, autonome=_owner == "session"
            )
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except ValueError as exc:
            if _owner == "session":
                messages_humains.reprendre(session_id)
            raise HTTPException(400, str(exc)) from exc
        return {"etat": "en_file" if identifiant else "parti", "message_id": identifiant}

    @router.get("/sessions/{session_id}/live")
    def suivre_en_direct(
        session_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
        depuis: int | None = None,
        last_event_id: str | None = Header(default=None),
    ) -> StreamingResponse:
        """Regarde un tour sans le déclencher.

        `depuis` : le dernier numéro déjà lu (rendu avec le fil) ; la suite
        arrive sans trou. Quand la ligne tombe, le navigateur se rebranche de
        lui-même avec `Last-Event-ID`, qui l'emporte.

        L'autre adresse porte le message : s'y brancher pour observer
        relancerait le tour. Celle-ci ne fait qu'écouter — un second onglet,
        une conversation reprise ailleurs, un écran resté ouvert.
        """
        bearer = (authorization or "").removeprefix("Bearer ").strip() or None
        if not auth.check_navigation(bearer, request.cookies.get(COOKIE_NAME)):
            raise HTTPException(401, "owner key required")
        if not store.get(session_id):
            raise HTTPException(404, "session not found")

        reprise = int(last_event_id) if (last_event_id or "").isdigit() else depuis

        def gen():
            # Après une coupure, le navigateur revient vite : une seconde, pas trois.
            yield "retry: 1000" + chr(10) + chr(10)
            file = diffusion.souscrire(session_id, reprise)
            # Tant que cet onglet regarde, on surveille aussi ce que VS Code
            # écrit de son côté : sans cela, il faudrait actualiser à la main
            # pour voir un message tapé dans l'autre fenêtre.
            veille.surveiller(session_id)
            try:
                while True:
                    try:
                        ev = file.get(timeout=15)
                    except queue.Empty:
                        # Un événement, pas un commentaire : l'écran sait ainsi
                        # que la ligne vit, et en rouvre une si elle se tait.
                        yield "event: battement" + chr(10) + "data: {}" + chr(10) + chr(10)
                        continue
                    yield ev.as_sse()
            finally:
                veille.relacher(session_id)
                diffusion.resilier(session_id, file)

        return StreamingResponse(gen(), media_type="text/event-stream")

    @router.get("/sessions/{session_id}/events")
    def stream_events(
        session_id: str,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
        message: str | None = None,
        attachments: str | None = None,
        envoi: str | None = None,
    ) -> StreamingResponse:
        """SSE : envoie un message (query ?message=) puis streame les événements du tour.

        `envoi` identifie cet envoi. `EventSource` se reconnecte seul quand la
        ligne tombe, avec la même adresse : sans identifiant, la reconnexion
        rejouait le message et relançait le tour. Un envoi déjà reçu reçoit un
        409, sur lequel `EventSource` ne se reconnecte plus ; le tour en cours
        reste visible par le flux en direct.

        `EventSource` ne sait pas poser d'en-tête, d'où la tentation de mettre
        la clé dans l'adresse — ce que faisait l'interface, à chaque message
        envoyé. Une URL traverse les journaux d'ingress, ceux du service,
        l'historique du navigateur et le `Referer` : la clé propriétaire s'est
        retrouvée en clair dans tout cela, observé en conditions réelles.

        Le cookie de session, lui, part tout seul en même origine, et ne porte
        qu'un identifiant révocable. Le paramètre n'est plus accepté : le
        laisser pour compatibilité reviendrait à garder la fuite ouverte.
        """
        qui = auth.check_navigation(
            bearer_from_header(authorization), request.cookies.get(COOKIE_NAME)
        )

        if not store.get(session_id):
            raise HTTPException(404, "session not found")
        # Les pièces jointes se lisent avant d'être exigées : le test les
        # employait une ligne trop tôt, et un message vide accompagné d'un
        # fichier levait un UnboundLocalError rendu en 500.
        attachment_ids = [
            x.strip() for x in (attachments or "").split(",") if x.strip()
        ]
        if not message and not attachment_ids:
            raise HTTPException(400, "message or attachments required")
        if envoi and not _envois_recus.premier(session_id, envoi):
            raise HTTPException(409, "envoi déjà reçu : le tour ne se rejoue pas")
        # Après le contrôle du doublon : une reconnexion ne redit pas un vieux « oui ».
        if qui == "session":
            messages_humains.noter(session_id, message or "")

        def gen():
            """Relaie les événements du tour à mesure qu'ils arrivent.

            Le tour était joué en entier avant qu'une seule ligne ne parte :
            la liste d'événements ne revenait qu'à la fin, si bien qu'on
            regardait une bulle vide pendant des minutes, puis que toute la
            réponse — texte, appels d'outils, résultats — tombait d'un bloc.

            Le tour part donc dans un fil, et dépose ses événements dans une
            file que cette fonction vide au fur et à mesure. La sentinelle dit
            que le fil a fini, quoi qu'il lui soit arrivé.
            """
            file: queue.Queue = queue.Queue()
            SENTINELLE = object()

            def travail() -> None:
                try:
                    rendu = store.send(
                        session_id,
                        message,
                        attachment_ids=attachment_ids,
                        on_event=file.put,
                        envoi=envoi or "",
                        # Ce tour remonte par le flux : une question posée en
                        # chemin s'affichera, donc elle peut attendre.
                        peut_attendre=True,
                        autonome=qui == "session",
                    )
                    for ev in rendu.events:
                        # Sa seule trace ici : le message a rejoint un autre tour.
                        if ev.cause == "message_en_file":
                            file.put(ev)
                except Exception as exc:  # noqa: BLE001
                    if qui == "session":
                        messages_humains.reprendre(session_id)
                    file.put(
                        AtelierEvent(kind="erreur", session_id=session_id, cause=str(exc))
                    )
                finally:
                    file.put(SENTINELLE)

            threading.Thread(target=travail, daemon=True).start()
            while True:
                try:
                    ev = file.get(timeout=15)
                except queue.Empty:
                    # Un tour peut se taire longtemps — le modèle réfléchit,
                    # une commande tourne, une question attend une réponse.
                    # Rien ne partait alors sur le fil, et le premier délai
                    # d'inactivité du chemin coupait la connexion : le tour
                    # continuait côté serveur, l'écran restait figé, et il
                    # fallait recharger pour voir la suite.
                    #
                    # Un commentaire SSE suffit à tenir le lien : le client
                    # l'ignore, les intermédiaires voient passer des octets.
                    yield ": battement" + chr(10) + chr(10)
                    continue
                if ev is SENTINELLE:
                    return
                yield ev.as_sse()

        return StreamingResponse(gen(), media_type="text/event-stream")

    @router.post("/sessions/{session_id}/fork")
    def fork_session(
        session_id: str,
        body: ForkBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Reprend la conversation d'avant le n-ième message, sous une nouvelle identité.

        C'est la seule façon honnête de corriger une question déjà posée : une
        session Claude ne se rembobine pas. On repart d'avant, l'originale
        reste intacte, et le fork hérite du dossier — donc du projet et des
        connecteurs.
        """
        try:
            fork = store.forker(session_id, body.rang, titre=body.titre)
        except KeyError:
            raise HTTPException(404, "session not found") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return fork.to_dict()

    @router.post("/sessions/{session_id}/interrupt")
    def interrupt(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            rec, _ = store.interrompre(session_id, doux=True)
        except KeyError:
            raise HTTPException(404, "session not found") from None
        # Ce qui attend part juste après l'arrêt : un « oui » encore en file garde sa valeur.
        if not harness.messages.en_attente(session_id):
            messages_humains.reprendre(session_id)
        return rec.to_dict()

    def relancer_apres_la_decision(session_id: str, message: str, *, jamais_libre: bool = False) -> bool:
        """Relance le travail d'une conversation qui dormait en attendant la personne.

        Le tour part dans un fil, comme celui d'un envoi : ses événements
        rejoignent le flux en direct de la conversation, que l'écran écoute
        déjà. Il peut attendre une autre question — qui s'endormira à son tour.
        `jamais_libre` : la demande venait d'un travail demandé à la voix.
        """

        diffusion.publier(
            session_id,
            AtelierEvent(
                kind="systeme",
                session_id=session_id,
                cause="message_systeme",
                text="Reprise : l'agent repart là où il attendait votre réponse.",
            )
        )

        # Un agent lancé qui dormait reprend sous son lancement : sa fin sera
        # classée comme celle de n'importe quel tour.
        lanceur = getattr(app.state, "lancements", None)
        if lanceur is not None and lanceur.reprendre_apres_veille(session_id, message):
            return True

        def travail() -> None:
            try:
                # La réponse a pu arriver pendant que le tour s'endormait : envoyée tout de
                # suite, elle resterait dans la file d'un tour qui ne la lira plus.
                store.attendre_la_fin_du_tour(session_id, DELAI_D_ENDORMISSEMENT_S)
                if lanceur is not None:
                    lanceur.attendre_l_endormissement(session_id, DELAI_D_ENDORMISSEMENT_S)
                    if lanceur.reprendre_apres_veille(session_id, message):
                        return
                store.send(
                    session_id,
                    message,
                    peut_attendre=True,
                    # Le message est de l'Atelier : l'agent reprend ce qu'il faisait.
                    autonome=True,
                    jamais_libre=jamais_libre,
                )
            except Exception:  # noqa: BLE001 — l'erreur est déjà dite dans le flux
                log.exception("reprise de %s", session_id[:8])

        threading.Thread(target=travail, daemon=True, name=f"reprise-{session_id[:8]}").start()
        return True

    @router.get("/decisions")
    def decisions_en_attente(
        session_id: str = "",
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Les questions qu'un tour attend, vives ou seulement tracées.

        Rendue sans filtre, cette liste sert la pastille de l'interface : une
        question posée dans une conversation qu'on a quittée doit se voir de
        n'importe où, sinon « elle peut attendre » devient « elle est oubliée ».
        """
        registre = harness.decisions
        vives = [d.to_dict() for d in registre.en_attente(session_id)]
        connues = {d["request_id"] for d in vives}
        orphelines = [
            d.to_dict()
            for d in registre.orphelines()
            if d.request_id not in connues and (not session_id or d.session_id == session_id)
        ]
        return {"vives": vives, "orphelines": orphelines}

    # L'écran et la notification peuvent répondre ensemble : la seconde réponse attend la première, et la trouve réglée.
    une_decision_a_la_fois = threading.Lock()

    def appliquer_la_decision(request_id: str, body: DecisionBody) -> dict[str, Any]:
        """Rend la réponse au tour qui l'attend — ou, s'il dort, le relance.

        Partagée par la route de l'interface et par celle de la notification :
        deux portes, une seule façon de trancher.
        """
        with une_decision_a_la_fois:
            return _appliquer_la_decision(request_id, body)

    def _appliquer_la_decision(request_id: str, body: DecisionBody) -> dict[str, Any]:
        choix = (body.decision or "").strip().lower()
        if choix not in ("allow", "deny"):
            raise HTTPException(400, "decision must be allow or deny")
        # La demande porte les suggestions du CLI, et elle disparaît dès qu'on
        # répond : on la prend donc avant. Si plus aucun tour ne l'attend, on
        # la relit sur le disque — une question relâchée ou survivante d'un
        # redémarrage reste une question, et y répondre veut encore dire
        # quelque chose.
        demande = harness.decisions.demande(request_id)
        vivante = demande is not None
        if demande is None:
            demande = harness.decisions.demande_tracee(request_id)
        if demande is None:
            raise HTTPException(404, "unknown decision")

        # Une question ne s'autorise pas, elle se répond. Le modèle attend un
        # avis, pas une permission — et ce qu'on lui rend part dans le message,
        # seul champ du protocole qui lui revienne mot pour mot.
        pour_toujours = (
            demande.genre != "question" and choix == "allow" and (body.portee or "") == "toujours"
            and not vaut_une_fois(store, demande)
        )
        if demande.genre == "question":
            reponse = reponse_aux_questions(demande, body.reponses or [])
        elif choix == "allow":
            # « Toujours » rend au CLI ses propres suggestions : c'est lui qui
            # les applique dans le tour courant, avec sa sémantique. Notre
            # registre, lui, les fera durer d'un tour à l'autre.
            reponse = reponse_autorisee(
                body.arguments,
                permissions_a_retenir(demande) if pour_toujours else None,
            )
        else:
            reponse = reponse_refusee(body.motif)

        retenue = None
        retenues: list[dict[str, Any]] = []
        if pour_toujours:
            for regle in regles_suggerees(demande):
                harness.decisions.retenir(regle)
                retenues.append(regle.to_dict())
            retenue = retenues[0] if retenues else None

        # Un tour qui attendait vraiment est réveillé là où il s'était arrêté.
        repris = harness.decisions.repondre(request_id, reponse) if vivante else False
        relance = False
        if not repris:
            if harness.decisions.demande_tracee(request_id) is None:  # réglée depuis qu'on l'a lue
                raise HTTPException(404, "unknown decision")
            dite = store.demande_dite(demande.session_id, request_id)  # avant de la clore : la marque part avec elle
            harness.decisions.clore(request_id, issue="accordee" if choix == "allow" else "refusee")
            store.suivre_les_demandes_dites(demande.session_id)
            store.dire_la_demande_reglee(
                demande, choix, str(reponse.get("message") or "") if demande.genre == "question" else ""
            )
            # Plus personne n'attendait : le tour s'était endormi (veille) ou le
            # service a redémarré. La réponse ne se perd pas — elle relance le
            # travail, avec un message écrit par l'Atelier. Sans conversation
            # (supprimée), il n'y a rien à relancer.
            endormie = store.get(demande.session_id)
            if not body.reprendre and endormie is not None and endormie.en_attente_de == request_id:
                store.abandonner_l_attente(demande.session_id, "sa demande a été classée sans réponse")
            if body.reprendre and store.get(demande.session_id) is not None:
                if choix == "allow" and demande.genre != "question" and not retenues:
                    # « Pour cette fois » : cette action, une seule fois. Une
                    # règle « toujours » retenue plus haut vaut déjà.
                    harness.decisions.accorder_une_fois(demande)
                relance = relancer_apres_la_decision(
                    demande.session_id,
                    message_de_reprise(
                        demande, choix, motif=body.motif or "", reponses=body.reponses
                    ),
                    jamais_libre=dite,
                )
        # Les autres appareils : la notification de cette question se referme.
        notifieur.decision_prise(request_id, choix == "allow")
        return {
            "ok": True,
            "request_id": request_id,
            "decision": choix,
            "regle": retenue,
            "regles": retenues,
            "reprise": repris or relance,
            "relance": relance,
        }

    def trancher_depuis_la_notification(request_id: str, accordee: bool) -> dict[str, Any]:
        """Le bouton d'une notification : « pour cette fois », comme le bouton de l'écran."""
        return appliquer_la_decision(
            request_id,
            DecisionBody(decision="allow" if accordee else "deny", portee="une_fois"),
        )

    @router.post("/decisions/{request_id}")
    def repondre_a_une_decision(
        request_id: str,
        body: DecisionBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Tranche une question. Un tour qui l'attend repart là où il s'était arrêté ;
        un tour endormi (ou perdu par un redémarrage) est relancé avec un message
        de l'Atelier (`reprise` dans la réponse)."""
        return appliquer_la_decision(request_id, body)

    @router.get("/sessions/{session_id}/regles")
    def regles_de_la_conversation(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Ce qu'on a accordé une fois pour toutes dans ce fil."""
        return {
            "regles": [r.to_dict() for r in harness.decisions.regles(session_id)]
        }

    @router.delete("/sessions/{session_id}/regles")
    def oublier_les_regles(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Tout redevient à décider.

        Une autorisation permanente doit pouvoir se reprendre, sinon elle
        n'est plus une décision mais un état de fait.
        """
        return {"oubliees": harness.decisions.oublier_les_regles(session_id)}

    @router.get("/sessions/{session_id}/transcript")
    def transcript(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> JSONResponse:
        # Relevé avant la lecture : ce qui arrive pendant qu'on lit sera rendu
        # par le flux, et l'écran reconnaît ce que le fil contenait déjà.
        curseur, ouvert = diffusion.etat(session_id)
        try:
            text = store.transcript_text(session_id)
        except KeyError:
            raise HTTPException(404, "session not found") from None
        from mcp_gateway.atelier.filtre_transcripts import filtre_pour

        # T10 : la clé du propriétaire ouvre cette route aux agents du pod ; les
        # lignes restent du JSON valide (une marque ne contient ni guillemet ni
        # barre oblique inverse).
        # Ligne par ligne : une expression régulière garde la main tout le temps
        # d'un appel, et d'un seul bloc un long fil arrêtait tout l'Atelier. Un
        # secret ne court pas sur deux lignes : dans une chaîne JSON, le retour
        # à la ligne est échappé.
        filtre = filtre_pour(settings)
        propre = "\n".join(filtre.texte(ligne) for ligne in text.split("\n"))
        return JSONResponse(
            {
                "session_id": session_id,
                "transcript": propre,
                "curseur": curseur,
                # Ce qui a été publié pendant la lecture : peut-être déjà dans le fil.
                "relu_jusqu_a": diffusion.etat(session_id)[0],
                "en_cours": ouvert is not None,
                "ouvert": {"id": ouvert.tool_id, "texte": ouvert.text, "envoi": ouvert.envoi} if ouvert else None,
                "file": harness.messages.en_attente(session_id),
            }
        )

    @router.get("/sessions/{session_id}/equipe")
    def equipe_de_la_conversation(
        session_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Ses sous-agents, les agents qu'elle a lancés, et les demandes qui attendent."""
        try:
            return app.state.equipe.de(session_id)
        except KeyError:
            raise HTTPException(404, "session not found") from None

    @router.get("/sessions/{session_id}/equipe/{agent}/fil")
    def fil_d_un_sous_agent(
        session_id: str,
        agent: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            return {"agent": agent, "fil": app.state.equipe.fil(session_id, agent)}
        except KeyError:
            raise HTTPException(404, "agent not found") from None

    @router.get("/mcp/servers")
    def mcp_list_servers(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        return {"servers": _mcp_store().list_servers(mask=True)}

    @router.get("/mcp/pool/status")
    def mcp_pool_status(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        if hasattr(app.state, "pool"):
            return {"status": app.state.pool.status(), "upstream": app.state.upstream_status}
        return {"status": {}, "upstream": {}}

    @router.get("/mcp/tools")
    def mcp_tools(request: Request, _owner: str = Depends(require_owner)) -> dict[str, Any]:
        """Outils de chaque service, pour choisir plus fin qu'un service entier."""
        from mcp_gateway.atelier.gateway_tools import build_tools_by_service

        return build_tools_by_service(request)

    @router.post("/mcp/servers/{name}/probe")
    async def mcp_probe_server(
        name: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """
        Sonde un serveur lancé en local pour connaître ses outils.

        Le pool ne connecte pas les serveurs stdio : leurs outils resteraient
        inconnus, et on ne pourrait proposer que le service entier. On lance
        donc le serveur le temps d'un `tools/list`, on met en cache, on ferme.
        """
        if app.state.use_fake or not hasattr(app.state, "db"):
            raise HTTPException(503, "gateway not available")
        from mcp_gateway.atelier.stdio_probe import (
            commande_depuis_config,
            probe_stdio_tools,
        )
        from mcp_gateway.registry import list_registry_servers
        from mcp_gateway.tool_cache import save_upstream_tools

        entree = next(
            (e for e in list_registry_servers(app.state.db) if e.server_id == name),
            None,
        )
        if entree is None:
            raise HTTPException(404, "connecteur inconnu")
        commande, args, env = commande_depuis_config(entree.config)
        if not commande:
            raise HTTPException(
                400, "ce connecteur n'est pas lancé en local : rien à sonder"
            )
        try:
            outils = await probe_stdio_tools(commande, args, env)
        except RuntimeError as exc:
            raise HTTPException(502, f"sondage impossible : {exc}") from exc
        save_upstream_tools(app.state.db, f"registry:{name}", name, outils)
        return {"server": name, "tools": len(outils)}

    def _compositions(request: Request):
        svc = getattr(request.app.state, "compositions", None)
        if svc is None:
            raise HTTPException(503, "compositions indisponibles")
        return svc

    @router.get("/compositions")
    def compositions_list(
        request: Request,
        status: str | None = None,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        return {"compositions": _compositions(request).list_compositions(status)}

    @router.post("/compositions")
    def compositions_create(
        request: Request,
        body: CompositionBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Enregistre un enchaînement d'appels, en brouillon.

        Ni validée ni promue : une composition à plusieurs étapes se teste
        avant d'être ouverte à l'appel. C'est ce que fait le bouton
        « Activer », qui valide puis promeut.
        """
        svc = _compositions(request)
        slug = _slug_composition(body.name)
        if not slug:
            raise HTTPException(400, "un nom utilisable est nécessaire")
        try:
            definition = _definition_composition(slug, body)
            return svc.create_composition(definition)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.put("/compositions/{comp_id}")
    def compositions_update(
        request: Request,
        comp_id: str,
        body: CompositionBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Réécrit une composition existante, sans changer son état.

        Une composition se corrige : la première version d'un enchaînement
        est rarement la bonne, et la refaire de zéro pour déplacer une étape
        n'aurait pas de sens.
        """
        svc = _compositions(request)
        slug = _slug_composition(body.name)
        if not slug:
            raise HTTPException(400, "un nom utilisable est nécessaire")
        try:
            return svc.update_composition(comp_id, _definition_composition(slug, body))
        except KeyError:
            raise HTTPException(404, "composition inconnue") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/compositions/{comp_id}")
    def composition_get(
        request: Request,
        comp_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        comp = _compositions(request).get_composition(comp_id)
        if not comp:
            raise HTTPException(404, "composition introuvable")
        return comp

    @router.post("/compositions/{comp_id}/promote")
    def composition_promote(
        request: Request,
        comp_id: str,
        body: dict[str, Any] | None = None,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        from mcp_gateway.compositions.service import EngagementsAConfirmer

        try:
            return _compositions(request).promote(comp_id, confirmation=(body or {}).get("confirmation"))
        except EngagementsAConfirmer as exc:
            return exc.en_reponse()
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/compositions/{comp_id}/demote")
    def composition_demote(
        request: Request,
        comp_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            return _compositions(request).demote(comp_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post("/compositions/{comp_id}/reconfirmer-la-source")
    def composition_reconfirmer_la_source(
        request: Request,
        comp_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Remet une variante à jour de son outil source, si elle s'y accorde encore (sinon 409 et rien n'est écrit)."""
        from mcp_gateway.compositions.variantes import VarianteInvalide

        try:
            return _compositions(request).reconfirmer_la_source(comp_id)
        except KeyError:
            raise HTTPException(404, "composition inconnue") from None
        except VarianteInvalide as exc:
            # Le message dit le refus ; chaque problème est listé à part, jamais répété dans le message.
            raise HTTPException(
                409,
                {
                    "message": "Cette variante ne peut pas être reconfirmée : elle ne s'accorde plus à l'outil source.",
                    "problemes": exc.problemes,
                },
            ) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/compositions/{comp_id}/validate")
    def composition_validate(
        request: Request,
        comp_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            return _compositions(request).validate(comp_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post("/compositions/verifier")
    def composition_verifier(
        request: Request,
        body: CompositionBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Vérifie un brouillon sans rien écrire : les messages sont ceux que l'enregistrement donnerait.

        Le compositeur l'appelle pendant la saisie. Le résultat est toujours
        200 : un brouillon faux est une réponse, pas une panne.
        """
        from mcp_gateway.compositions.executor import CompositionDefinition
        from mcp_gateway.compositions.validate import problemes_d_ecriture

        svc = _compositions(request)
        try:
            definition = _definition_composition(_slug_composition(body.name) or "brouillon", body)
        except ValueError as exc:
            return {"ok": False, "errors": [str(exc)]}
        verdict = svc.verifier(definition=definition)
        erreurs = list(verdict["errors"])
        try:
            erreurs = list(dict.fromkeys(problemes_d_ecriture(CompositionDefinition.from_dict(definition)) + erreurs))
        except (ValueError, KeyError, TypeError, AttributeError):
            pass  # `verifier` a déjà dit que la définition est illisible
        return {"ok": not erreurs, "errors": erreurs}

    @router.post("/compositions/essayer-etape")
    async def composition_essayer_une_etape(
        request: Request,
        body: dict[str, Any],
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Appelle l'outil d'une étape seule, pour voir ce qu'il rend et écrire la suite."""
        etape = body.get("etape")
        if not isinstance(etape, dict):
            raise HTTPException(400, "« etape » est nécessaire : l'étape à essayer.")
        try:
            return await _compositions(request).essayer_une_etape(
                etape,
                entrees=body.get("entrees") if isinstance(body.get("entrees"), dict) else {},
                etapes_connues=body.get("etapes") if isinstance(body.get("etapes"), dict) else {},
                confirmer=bool(body.get("confirmer")),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.delete("/compositions/{comp_id}")
    def composition_delete(
        request: Request,
        comp_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if not _compositions(request).delete_composition(comp_id):
            raise HTTPException(404, "composition introuvable")
        return {"deleted": comp_id}

    @router.post("/compositions/{comp_id}/execute")
    async def composition_execute(
        request: Request,
        comp_id: str,
        body: dict[str, Any] | None = None,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """
        Exécute une composition depuis l'Atelier.

        Contrairement aux méta-outils, cela ne dépend pas d'une exposition
        MCP : le service est branché sur l'appelant d'outils de la passerelle.
        """
        from mcp_gateway.compositions.service import EngagementsAConfirmer, LimiteDeRuns
        from mcp_gateway.compositions.variantes import VarianteObsolete

        try:
            return await _compositions(request).execute(
                comp_id,
                (body or {}).get("inputs") or {},
                acteur="écran",
                confirmation=(body or {}).get("confirmation"),
            )
        except EngagementsAConfirmer as exc:
            # Un aperçu à montrer, pas une erreur : la composition engage le quota.
            return exc.en_reponse()
        except LimiteDeRuns as exc:
            raise HTTPException(429, str(exc)) from exc
        except VarianteObsolete as exc:
            raise HTTPException(409, {"message": str(exc), "obsolete": exc.obsolete}) from exc
        except EntreesInvalides as exc:
            raise HTTPException(status_code=400, detail={"message": str(exc), "ecarts": exc.ecarts}) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(501, str(exc)) from exc

    @router.get("/composition-runs")
    def composition_runs_list(
        request: Request,
        status: str | None = None,
        composition_id: str | None = None,
        limit: int = 30,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Les exécutions de compositions, les plus récentes d'abord."""
        runs = _compositions(request).list_runs(status=status, composition_id=composition_id, limit=limit)
        return {"runs": runs}

    @router.get("/composition-runs/{run_id}")
    def composition_run_get(
        request: Request,
        run_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Une exécution : son état, et sa chronologie étape par étape."""
        svc = _compositions(request)
        run = svc.get_run(run_id)
        if not run:
            raise HTTPException(404, "exécution introuvable")
        # Les résultats d'étape peuvent porter un jeton que l'outil a rendu : la
        # chronologie les masque déjà, le détail ne les montre pas davantage.
        from mcp_gateway.compositions.executor import sans_secrets

        masque = sans_secrets(run)
        resultats = ((masque.get("state") or {}).get("step_results")) or {}
        for resultat in resultats.values():
            # `text` et `content` répètent le JSON tel que l'outil l'a écrit : le
            # masque par nom de champ ne les voit pas. On les refait du structuré masqué.
            if isinstance(resultat, dict) and isinstance(resultat.get("structured"), (dict, list)):
                resultat["text"] = json.dumps(resultat["structured"], ensure_ascii=False)
                resultat.pop("content", None)
        return {
            **masque,
            "events": svc.evenements(run_id),
            "progression": svc.progression(run),
        }

    @router.post("/composition-runs/{run_id}/resume")
    async def composition_run_resume(
        request: Request,
        run_id: str,
        body: dict[str, Any] | None = None,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Répond à une pause : l'accord d'une approbation, la valeur d'une question.

        L'écran répond « en personne » : c'est ce qui l'autorise à répondre à
        une approbation que le moteur réserve à la personne.
        """
        try:
            return await _compositions(request).resume(
                run_id, (body or {}).get("response"), par="personne"
            )
        except KeyError:
            raise HTTPException(404, "exécution introuvable") from None
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post("/composition-runs/{run_id}/cancel")
    def composition_run_cancel(
        request: Request,
        run_id: str,
        body: dict[str, Any] | None = None,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Annule une exécution en attente ou en cours (l'appel d'outil en cours va à son terme)."""
        try:
            run = _compositions(request).cancel_run(run_id, str((body or {}).get("raison") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if run is None:
            raise HTTPException(404, "exécution introuvable")
        return run

    @router.post("/composition-runs/{run_id}/retry")
    async def composition_run_retry(
        request: Request,
        run_id: str,
        body: dict[str, Any] | None = None,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Relance une exécution interrompue ou en échec, à l'étape qui a manqué ou depuis le début."""
        from mcp_gateway.compositions.service import ConfirmationRequise

        from mcp_gateway.compositions.service import EngagementsAConfirmer

        corps = body or {}
        try:
            return await _compositions(request).retry_run(
                run_id,
                depuis=str(corps.get("depuis") or "etape"),
                confirmer=bool(corps.get("confirmer")),
                confirmation=corps.get("confirmation"),
            )
        except EngagementsAConfirmer as exc:
            return exc.en_reponse()
        except KeyError:
            raise HTTPException(404, "exécution introuvable") from None
        except ConfirmationRequise as exc:
            raise HTTPException(409, str(exc)) from exc
        except EntreesInvalides as exc:
            raise HTTPException(400, detail={"message": str(exc), "ecarts": exc.ecarts}) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/composition-gpu")
    def composition_gpu(
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """La file d'attente du GPU : qui attend le slot, dans quel ordre, et qui le tient."""
        svc = _compositions(request)
        return {"file": svc.file_du_gpu(), "ressources": svc.ressources()}

    @router.post("/composition-runs/{run_id}/liberer-le-detenteur")
    async def composition_run_liberer_le_detenteur(
        request: Request,
        run_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Libère le slot GPU pour une exécution en file. Décision de la personne seule."""
        try:
            await _compositions(request).liberer_le_detenteur(run_id)
        except KeyError:
            raise HTTPException(404, "exécution introuvable") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True}

    @router.get("/mcp/servers/a-decrire")
    def mcp_a_decrire(
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Connecteurs branchés dont personne n'a encore décrit les outils."""
        from mcp_gateway.atelier.enrichissements import services_decrits
        from mcp_gateway.atelier.gateway_tools import build_tools_by_service

        decrits = services_decrits(settings)
        presents = {
            str(svc.get("key", "")).split("#")[0].replace("registry:", "")
            for svc in build_tools_by_service(request).get("services") or []
            if str(svc.get("key", "")).startswith("registry:")
        }
        return {"a_decrire": sorted(presents - decrits), "decrits": sorted(decrits)}

    @router.post("/mcp/servers/{name}/decrire")
    def mcp_decrire_serveur(
        request: Request,
        name: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Fait décrire un connecteur pour le rendre lisible à l'écran.

        Le travail se fait ici plutôt que dans un agent : c'est une question
        fermée, sans session ni outils, et on veut pouvoir la poser au moment
        où l'on branche le service.
        """
        from mcp_gateway.atelier.decrire_connecteur import decrire
        from mcp_gateway.atelier.gateway_tools import build_tools_by_service, tool_schema
        from mcp_gateway.atelier.llm import LlmIndisponible

        cle = f"registry:{name}"
        outils: list[dict[str, Any]] = []
        for svc in build_tools_by_service(request).get("services") or []:
            if str(svc.get("key", "")).split("#")[0] != cle:
                continue
            for t in svc.get("tools") or []:
                entree = dict(t)
                try:
                    entree["schema"] = (tool_schema(request, t["name"]) or {}).get("schema")
                except Exception:  # noqa: BLE001 — un schéma manquant n'empêche pas de décrire
                    entree["schema"] = None
                outils.append(entree)
        try:
            return decrire(settings, name, outils)
        except LlmIndisponible as exc:
            raise HTTPException(503, f"modèle injoignable : {exc}") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/mcp/tools/schema")
    def mcp_tool_schema(
        request: Request,
        tool: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        from mcp_gateway.atelier.gateway_tools import tool_schema

        data = tool_schema(request, tool)
        if not data:
            raise HTTPException(404, "outil inconnu du pool")
        return data

    @router.post("/mcp/tool-variants")
    def mcp_create_tool_variant(
        request: Request,
        body: ToolVariantBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """
        Enregistre une variante d'outil : le même outil, réglé paramètre par paramètre.

        Trois modes par paramètre : exposé (renommable, redécrit, avec une valeur par
        défaut), fixé (valeur imposée, visible) et caché (valeur imposée, absente de ce
        que voit l'appelant). La passerelle représente déjà une variante comme une
        composition à une seule étape : on réutilise ce mécanisme plutôt que d'en
        créer un second.
        """
        from mcp_gateway.compositions.variantes import VarianteInvalide

        svc = getattr(request.app.state, "compositions", None)
        if svc is None:
            raise HTTPException(503, "compositions indisponibles")
        # L'identifiant d'une composition est alphanumérique ; le nom saisi
        # reste le libellé lisible de l'étape.
        slug = re.sub(r"[^a-z0-9]+", "_", unicodedata.normalize("NFD", body.name)
                      .encode("ascii", "ignore").decode("ascii").lower()).strip("_")
        if not slug:
            slug = re.sub(r"[^a-z0-9]+", "_", body.tool.split("__")[-1].lower()).strip("_")
        try:
            cree, avertissements = svc.creer_variante(
                outil=body.tool,
                slug=slug,
                nom=body.name,
                description=body.description,
                modes=body.modes,
                parametres=body.parameters,
            )
            # Créer ne suffit pas : une variante reste inerte tant qu'elle
            # n'est pas validée puis promue, comme le fait la passerelle.
            comp_id = cree.get("id")
            verdict = svc.validate(comp_id)
            if not verdict.get("ok", False):
                raise HTTPException(
                    400,
                    "paramètres refusés : " + str(verdict.get("errors") or verdict),
                )
            promu = svc.promote(comp_id)
            from mcp_gateway.compositions.executor import tool_name_for_composition

            return {
                "id": comp_id,
                # Nom sous lequel la variante devient appelable : l'appelant
                # en a besoin pour la cocher aussitôt.
                "tool": tool_name_for_composition(slug),
                "composition": promu,
                "validation": verdict,
                # Ce que l'enregistrement a accepté mais qui mérite un regard
                # (une valeur fixée sous un nom qui évoque un secret).
                "avertissements": avertissements,
            }
        except HTTPException:
            raise
        except VarianteInvalide as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/mcp/overview")
    def mcp_overview(request: Request, _owner: str = Depends(require_owner)) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        return build_mcp_overview(request)

    @router.post("/mcp/reprobe")
    async def mcp_reprobe(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        if app.state.use_fake or not hasattr(app.state, "pool"):
            raise HTTPException(503, "gateway not available")
        app.state.upstream_status = await app.state.pool.startup()
        from mcp_gateway.atelier.mcp_sync import noter_les_sondes
        await asyncio.to_thread(noter_les_sondes, settings, app.state.upstream_status)

        # Le pool ne connecte pas les serveurs lancés en local : sans ce
        # passage, leurs outils resteraient inconnus et on ne pourrait
        # proposer que le service entier.
        sondes: dict[str, Any] = {}
        if hasattr(app.state, "db"):
            from mcp_gateway.atelier.stdio_probe import (
                commande_depuis_config,
                probe_stdio_tools,
            )
            from mcp_gateway.registry import list_registry_servers
            from mcp_gateway.tool_cache import save_upstream_tools

            for entree in list_registry_servers(app.state.db):
                commande, args, env = commande_depuis_config(entree.config)
                if not commande:
                    continue
                try:
                    outils = await probe_stdio_tools(commande, args, env)
                except RuntimeError as exc:
                    sondes[entree.server_id] = f"erreur : {exc}"
                    continue
                save_upstream_tools(
                    app.state.db, f"registry:{entree.server_id}", entree.server_id, outils
                )
                sondes[entree.server_id] = len(outils)

        return {"upstream": app.state.upstream_status, "sondes": sondes}

    @router.put("/mcp/servers/{name}")
    def mcp_upsert_server(
        name: str,
        body: McpServerBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        raw = body.model_dump(exclude_none=True)
        try:
            entry = _mcp_store().upsert(name, raw)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        summary = _sync()
        return {"name": name, "server": mask_server_entry(entry), "sync": summary}

    @router.patch("/mcp/servers/{name}")
    def mcp_patch_server(
        name: str,
        body: McpEnableBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            _mcp_store().set_enabled(name, body.enabled)
        except KeyError:
            raise HTTPException(404, "server not found") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {
            "name": name,
            "server": _mcp_store().list_servers(mask=True)[name],
            "sync": _sync(),
        }

    @router.delete("/mcp/servers/{name}")
    def mcp_delete_server(
        name: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            _mcp_store().delete(name)
        except KeyError:
            raise HTTPException(404, "server not found") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"deleted": name, "sync": _sync()}

    @router.post("/mcp/import")
    def mcp_import(
        body: McpImportBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        try:
            imported = _mcp_store().import_mcp_servers(
                body.mcpServers,
                default_enabled=body.default_enabled,
                replace=body.replace,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"imported": imported, "sync": _sync()}

    @router.post("/mcp/sync")
    def mcp_sync(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        return _sync()

    @router.get("/mcp/profiles")
    def mcp_profiles(
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        from mcp_gateway.profiles import profiles_payload

        return profiles_payload(request.app.state.db, request.app.state.catalog, request.app.state.bundles)

    @router.post("/mcp/profiles/activate")
    def mcp_activate_profile(
        body: ProfileActivateBody,
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        from mcp_gateway.db import log_audit
        from mcp_gateway.mcp.tools_registry import bump_tools_revision
        from mcp_gateway.profiles import activate_custom_profile, activate_org_profile

        conn = request.app.state.db
        catalog = request.app.state.catalog
        bundles = request.app.state.bundles
        try:
            if body.kind == "org":
                profile = activate_org_profile(conn, bundles, catalog, body.id)
            elif body.kind == "custom":
                profile = activate_custom_profile(conn, catalog, body.id)
            else:
                raise ValueError(f"kind invalide : {body.kind}")
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        log_audit(conn, "profile.activate", {"kind": body.kind, "id": body.id})
        return {
            "active_profile": {
                "kind": profile.kind,
                "id": profile.id,
                "label": profile.label,
            },
            "active_bundle": profile.bundle_id or profile.id,
            "tools_revision": bump_tools_revision(request.app),
        }

    def _reserve_a_la_personne(qui: str) -> None:
        """Accorder n'est jamais possible avec la cle : un agent la lit."""
        if qui != "session":
            raise HTTPException(403, "Réservé à la personne : à faire depuis l'interface de l'Atelier.")

    def _les_autorisations() -> dict[str, Any]:
        reglages: dict[str, dict[str, str]] = {}
        for (service, outil), (valeur, _origine) in autorisations.table(app.state.db).items():
            reglages.setdefault(service, {})[outil] = valeur
        lectures = {
            service: [o["short"] for o in outils if o["lecture"]]
            for service, outils in autorisations.outils_declares(app.state.db).items()
        }
        return {"reglages": reglages, "lectures": lectures}

    @router.get("/mcp/autorisations")
    def mcp_autorisations(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        """La table par défaut et, par service, les outils déclarés en lecture seule."""
        return _les_autorisations()

    @router.put("/mcp/autorisations/{service}")
    def mcp_regler_autorisation(
        service: str, body: AutorisationBody, _qui: str = Depends(require_owner)
    ) -> dict[str, Any]:
        _reserve_a_la_personne(_qui)
        try:
            autorisations.regler(app.state.db, service, body.outil, body.valeur)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        _noter_personne("autorisation", body.valeur or "effacer", f"{service}/{body.outil}", "fait")
        return _les_autorisations()

    @router.post("/mcp/autorisations/{service}/lectures")
    def mcp_rendre_libres_les_lectures(service: str, _qui: str = Depends(require_owner)) -> dict[str, Any]:
        _reserve_a_la_personne(_qui)
        nombre = autorisations.rendre_libres_les_lectures(app.state.db, service)
        _noter_personne("autorisation", "lectures_libres", service, "fait")
        return {"regles": nombre, **_les_autorisations()}

    @router.post("/mcp/profiles/custom")
    def mcp_create_profile(
        body: CustomProfileBody,
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if body.autorisations:
            _reserve_a_la_personne(_owner)
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        from mcp_gateway.db import log_audit
        from mcp_gateway.profiles import create_custom_profile, profiles_payload

        conn = request.app.state.db
        catalog = request.app.state.catalog
        if not body.name.strip():
            raise HTTPException(400, "Nom requis")
        try:
            create_custom_profile(
                conn,
                catalog,
                profile_id=body.id or None,
                name=body.name,
                description=body.description,
                org_servers=body.org_servers,
                registry_servers=body.registry_servers,
                tool_allowlist=body.tool_allowlist,
                meta_tools=body.meta_tools,
                autorisations=body.autorisations,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        log_audit(conn, "profile.create", {"id": body.id or body.name})
        return profiles_payload(conn, catalog, request.app.state.bundles)

    @router.put("/mcp/profiles/custom/{profile_id}")
    def mcp_update_profile(
        profile_id: str,
        body: CustomProfileBody,
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if body.autorisations is not None:
            _reserve_a_la_personne(_owner)
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        from mcp_gateway.db import log_audit
        from mcp_gateway.profiles import profiles_payload, update_custom_profile

        conn = request.app.state.db
        catalog = request.app.state.catalog
        try:
            update_custom_profile(
                conn,
                catalog,
                profile_id,
                name=body.name or None,
                description=body.description,
                org_servers=body.org_servers,
                registry_servers=body.registry_servers,
                tool_allowlist=body.tool_allowlist,
                meta_tools=body.meta_tools,
                autorisations=body.autorisations,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        log_audit(conn, "profile.update", {"id": profile_id})
        return profiles_payload(conn, catalog, request.app.state.bundles)

    @router.delete("/mcp/profiles/custom/{profile_id}")
    def mcp_delete_profile(
        profile_id: str,
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        from mcp_gateway.db import log_audit
        from mcp_gateway.profiles import delete_custom_profile, profiles_payload

        conn = request.app.state.db
        catalog = request.app.state.catalog
        if not delete_custom_profile(conn, profile_id):
            raise HTTPException(404, "Ce profil n'existe pas.")
        log_audit(conn, "profile.delete", {"id": profile_id})
        return profiles_payload(conn, catalog, request.app.state.bundles)

    @router.get("/mcp/profiles/{kind}/{profile_id}/pilote-bindings")
    def mcp_profile_pilote_bindings(
        kind: str,
        profile_id: str,
        request: Request,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        """Bindings pour le pilote Wikichat (outils coarse + consignes) — pas une UI dupliquée."""
        if app.state.use_fake:
            raise HTTPException(503, "gateway not available in fake harness mode")
        from mcp_gateway.profiles import get_custom_profile, org_profile_from_bundle

        conn = request.app.state.db
        catalog = request.app.state.catalog
        if kind == "org":
            if profile_id not in catalog.bundles:
                raise HTTPException(404, "profil org inconnu")
            profile = org_profile_from_bundle(conn, catalog, profile_id)
        elif kind == "custom":
            profile = get_custom_profile(conn, catalog, profile_id)
            if not profile:
                raise HTTPException(404, "profil perso introuvable")
        else:
            raise HTTPException(400, "kind invalide")
        tools: list[str] = ["Bash", "Read"]
        for sid in profile.registry_server_ids:
            tools.append(f"registry:{sid}")
        for org_key in profile.org_servers:
            if org_key not in tools:
                tools.append(org_key)
        mission_prefix = (profile.description or "").strip()
        if profile.mcp_instructions:
            mission_prefix = (profile.mcp_instructions or "").strip()
        return {
            "kind": profile.kind,
            "id": profile.id,
            "label": profile.label,
            "tools": tools,
            "mission_prefix": mission_prefix,
        }

    @router.get("/agent/overview")
    async def agent_overview(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_overview import build_pilote_overview

        try:
            return await build_pilote_overview(settings)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(503, f"wikichat pilote: {exc}") from exc

    @router.get("/agent/declares")
    async def agents_des_projets(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        """Les agents dédiés à un projet : la liste des projets les range sous le leur."""
        from mcp_gateway.atelier.agents_lancement import HorsDuChemin, agents_declares

        try:
            return {"agents": await agents_declares(app)}
        except HorsDuChemin as exc:
            raise HTTPException(503, str(exc)) from None

    @router.post("/agent/daemon")
    async def agent_daemon(
        body: AgentDaemonBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_client import pilote_post

        return await pilote_post(settings, "/pilote/api/daemon", {"paused": body.paused})

    @router.post("/agent")
    async def agent_create(
        body: AgentCreateBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_client import pilote_post

        payload = body.model_dump(exclude_none=True)
        cree = await pilote_post(settings, "/pilote/api/agent", payload)
        # Le dossier d'un agent n'est pas un projet : on le marque pour qu'il
        # cesse d'encombrer la liste de Code, où l'on n'ouvrira jamais de
        # conversation dessus.
        if body.dir:
            try:
                projects.marquer_dossier_agent(Path(body.dir), body.name)
            except OSError:
                pass
        return cree

    @router.get("/agent/tools")
    async def agent_tools(_owner: str = Depends(require_owner)) -> dict[str, Any]:
        """Outils intégrés reconnus par le harness, pour la sélection d'un agent."""
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_client import pilote_get

        return await pilote_get(settings, "/pilote/api/tools")

    @router.get("/agent/{agent_id}/transcript")
    async def agent_transcript(
        agent_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.filtre_transcripts import filtre_pour
        from mcp_gateway.atelier.pilote_client import pilote_get

        # T10 : la clé du propriétaire ouvre cette route aux agents du pod.
        return filtre_pour(settings).nettoyer(await pilote_get(settings, f"/pilote/api/agent/{agent_id}/transcript"))

    @router.post("/agent/{agent_id}/continue")
    async def agent_continue(
        agent_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_client import pilote_post

        return await pilote_post(settings, f"/pilote/api/agent/{agent_id}/continue", {})

    @router.post("/agent/{agent_id}/fire")
    async def agent_fire(
        agent_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_client import pilote_post

        return await pilote_post(settings, f"/pilote/api/agent/{agent_id}/fire", {})

    @router.post("/agent/{agent_id}/toggle")
    async def agent_toggle(
        agent_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_client import pilote_post

        return await pilote_post(settings, f"/pilote/api/agent/{agent_id}/toggle", {})

    @router.post("/agent/{agent_id}/decide")
    async def agent_decide(
        agent_id: str,
        body: AgentDecideBody,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier.pilote_client import pilote_post

        payload = body.model_dump(exclude_none=True)
        return await pilote_post(settings, f"/pilote/api/agent/{agent_id}/decide", payload)

    @router.delete("/agent/{agent_id}")
    async def agent_delete(
        agent_id: str,
        _owner: str = Depends(require_owner),
    ) -> dict[str, Any]:
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        from mcp_gateway.atelier import pilote_client
        from mcp_gateway.atelier.agents_parametres import RegistreDesParametres
        from mcp_gateway.atelier.commandes.modele import Refus

        retour = await pilote_client.pilote_delete(settings, f"/pilote/api/agent/{agent_id}")
        # Comme `atelier_agent_supprimer` : paramètres et exposition partent avec
        # l'agent, sinon son outil resterait listé sans qu'on puisse le retirer.
        try:
            RegistreDesParametres(settings).supprimer(agent_id)
        except Refus:
            pass
        # Ses jetons aussi : ils ne passeraient sinon à un agent du même nom.
        from mcp_gateway.jetons_agents import revoquer_tout

        revoquer_tout(app.state.db, agent_id)
        return retour

    app.include_router(router)
    from mcp_gateway.atelier.push_routes import construire_le_routeur_push

    for routes_push in construire_le_routeur_push(
        app, settings, require_owner, trancher_depuis_la_notification
    ):
        app.include_router(routes_push)
    enregistrer_les_commandes(app)
    enregistrer_les_lancements(app)
    app.state.equipe = Equipe(settings=settings, store=store, lanceur=app.state.lancements)

    # `atelier_decider` passe par la même porte que l'écran quand le tour dort.
    def trancher_depuis_l_outil(
        request_id: str, choix: str, args: dict[str, Any]
    ) -> dict[str, Any]:
        return appliquer_la_decision(
            request_id,
            DecisionBody(
                decision=choix,
                portee=args.get("portee") or "une_fois",
                motif=args.get("motif") or "",
                reponses=args.get("reponses") or [],
            ),
        )

    app.state.commandes.outils.trancher = trancher_depuis_l_outil
    # Un agent lancé qui finit ou se bloque : la personne en est prévenue.
    # Et son lanceur, quand c'est un agent, reçoit ses demandes et sa fin
    # (`relais_au_lanceur`) : il n'a pas à aller les chercher.
    from mcp_gateway.atelier.relais_au_lanceur import RelaisAuLanceur

    relais = RelaisAuLanceur(
        store=store, lanceur=app.state.lancements, projets=Path(settings.projects_dir)
    )
    app.state.relais_au_lanceur = relais
    app.state.lancements.relais = relais

    def _avis_fin(lancement: Any) -> None:
        notifieur.lancement(lancement)
        relais.fin(lancement)

    app.state.lancements.avis = _avis_fin
    _avis_de_base = harness.avis

    def _avis_demande(quoi: str, demande: Any) -> None:
        if _avis_de_base is not None:
            _avis_de_base(quoi, demande)
        relais.demande(quoi, demande)

    harness.avis = _avis_demande  # type: ignore[assignment]
    enregistrer_les_routes_des_processus(app)
    enregistrer_les_automates(app)
    enregistrer_les_accords(app)
    enregistrer_l_assistant(app)
    enregistrer_la_ligne(app)
    enregistrer_l_acces(app)
    enregistrer_la_voix(app)

    # La porte MCP de l'Atelier : ce que l'interface sait faire devient
    # appelable par un agent (voir mcp_endpoint).
    if not use_fake:
        register_mcp_endpoint(app, auth)

    register_vscode_proxy(app, settings, require_owner_nav)
    register_navigateur_routes(app, settings, require_owner_nav)
    register_modes_routes(app, settings, require_owner)

    @app.get("/pilote")
    @app.api_route("/pilote/{rest:path}", methods=["GET", "POST", "DELETE"])
    async def wikichat_pilote_proxy(
        request: Request,
        rest: str = "",
        _owner: str = Depends(require_owner_nav),
    ) -> Response:
        """Pilote agents Wikichat — même chemins que :3777/pilote (owner cookie/bearer)."""
        if app.state.use_fake:
            raise HTTPException(503, "wikichat pilote not available in fake harness mode")
        return await proxy_wikichat_pilote(request, settings, subpath=rest)

    # UI P3 — après les routes API pour ne pas les masquer
    if WEB_DIR.is_dir():

        @app.get("/")
        def ui_index() -> FileResponse:
            # `frame-src` nomme ce que le panneau encadre : l'hôte des
            # applications (créations, écran du navigateur) et le widget Atlas.
            # `frame-ancestors` répond à l'autre sens de la relation :
            # l'interface ne se laisse encadrer que par elle-même.
            return FileResponse(
                WEB_DIR / "index.html",
                media_type="text/html; charset=utf-8",
                headers={
                    "Cache-Control": "no-store",
                    "Content-Security-Policy": politique_interface(settings.apps_public_url),
                },
            )

        # La PWA : le manifeste, le service worker (à la racine, pour que sa
        # portée couvre l'application) et les icônes. Rien de secret : ces
        # fichiers se chargent avant toute connexion, comme la page.
        @app.get("/sw.js", include_in_schema=False)
        def service_worker() -> FileResponse:
            return FileResponse(
                WEB_DIR / "sw.js",
                media_type="application/javascript; charset=utf-8",
                headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
            )

        @app.get("/manifest.webmanifest", include_in_schema=False)
        def manifeste() -> FileResponse:
            return FileResponse(
                WEB_DIR / "manifest.webmanifest",
                media_type="application/manifest+json; charset=utf-8",
                headers={"Cache-Control": "no-cache"},
            )

        icons_dir = WEB_DIR / "icons"

        @app.get("/favicon.ico", include_in_schema=False)
        def favicon() -> FileResponse:
            return FileResponse(icons_dir / "favicon.ico", media_type="image/x-icon")

        if icons_dir.is_dir():
            app.mount("/icons", StaticFiles(directory=icons_dir), name="atelier-icons")

        css_dir = WEB_DIR / "css"
        js_dir = WEB_DIR / "js"
        if css_dir.is_dir():
            app.mount("/css", StaticFiles(directory=css_dir), name="atelier-css")
        if js_dir.is_dir():
            app.mount("/js", StaticFiles(directory=js_dir), name="atelier-js")

        @app.get("/v1/ui/version", include_in_schema=False)
        def version_interface(_owner: str = Depends(require_owner)) -> dict[str, str]:
            return {"empreinte": empreinte_interface(WEB_DIR)}

        @app.middleware("http")
        async def no_store_static_ui(request: Request, call_next):  # type: ignore[no-untyped-def]
            response = await call_next(request)
            path = request.url.path or ""
            if path.startswith("/js/") or path.startswith("/css/"):
                response.headers["Cache-Control"] = "no-store"
            return response

    _versionner_l_instance(app, settings)
    return app
