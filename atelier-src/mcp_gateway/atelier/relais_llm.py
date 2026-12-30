"""Le relais LLM : ce qui manque à la passerelle pour que Claude Code compacte.

Mesuré le 25 septembre 2026 sur https://llm.lab.sspcloud.fr/api :

- en flux, `/v1/messages` rapporte `usage.input_tokens: 0` et
  `output_tokens: 0`, dans `message_start` comme dans `message_delta` (exact
  en non streamé). Le compteur de Claude Code reste à zéro, et sa compaction
  automatique ne se déclenche jamais, quel que soit le réglage de fenêtre ;
- `/v1/messages/count_tokens` répond 404 ;
- au-delà de la fenêtre (131 072 jetons pour les trois modèles), litellm
  répond 400 `ContextWindowExceededError`, que Claude Code ne reconnaît pas :
  sa compaction réactive, qui attend « prompt is too long », ne part pas.

Le relais se place entre les deux, en boucle locale. Il transmet tout tel quel
et en flux, sans tampon, et ne corrige que ces trois points : il remplit
l'usage nul par une estimation (caractères / `relais_llm_ratio`), répond
lui-même au décompte, et réécrit l'erreur de fenêtre. Plus un quatrième,
mesuré le 25 septembre : WebFetch appelle le petit modèle avec `"tools": []`,
que litellm refuse (400 « `tools` must not be an empty array ») — le modèle
répondait alors de mémoire. Le relais retire ce tableau vide. Mesuré avec son
prototype (essai B) : l'auto-compaction native part à ~106 000 jetons et la
conversation garde tout ce qu'elle savait. Un cinquième, mesuré le 15 décembre :
une image rendue par un outil (Read sur un png) n'arrivait jamais au modèle ;
le relais la sort du résultat d'outil (`images_hors_des_resultats`). Un
sixième, le même jour : chaque modèle n'admet que certains niveaux d'effort
(qwen4-35b-moe refuse « medium », qwen3-8-27b refuse « high ») ; sur ce refus,
Claude Code passait en silence à son modèle de secours. Le relais apprend les
niveaux admis du message d'erreur et rejoue une fois (`avec_effort`). Un
septième, mesuré le 23 décembre : comptée en caractères, une photo pesait
jusqu'à 128 000 jetons au lieu de 2 000, et chaque image regardée déclenchait
un résumé de plusieurs minutes (`jetons_d_une_image`). Un huitième, mesuré le
30 décembre : à la voix, le raisonnement est un silence, de 2 à 50 secondes.
La première requête après une phrase dite se fait sans lui (`sans_raisonner`) ;
après un outil, et pour un message écrit, l'agent raisonne comme avant.

Processus à part, pas route de l'Atelier : VS Code, le terminal et les agents
de wikichat parlent au modèle par lui (`ANTHROPIC_BASE_URL`). Servi par
l'Atelier, il tomberait à chaque `atelier-relancer`, et avec lui toutes les
conversations en cours hors de l'Atelier ; il partagerait aussi la boucle
d'événements d'un service qui a d'autres charges. Seul, il ne dépend que de
httpx et d'uvicorn, démarre en une seconde, et l'Atelier le relance s'il
manque (`assurer_le_relais`).

Ce qu'il ne fait jamais : journaliser un contenu, une clé ou un en-tête ;
écouter ailleurs qu'en 127.0.0.1. Les en-têtes d'authentification passent tels
quels : le relais n'a aucun secret à lui.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import logging
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from mcp_gateway.atelier.config import AtelierSettings, fenetre_du_modele, get_settings
from mcp_gateway.atelier.models_catalog import est_un_modele_de_conversation
from mcp_gateway.atelier.fournisseurs import (
    Fournisseur,
    charger_fournisseurs,
    fournisseur_du_modele,
    identifiant_sspcloud,
    modele_sspcloud_nu,
)
from mcp_gateway.atelier.traduction_openai import (
    TraducteurDeFlux,
    flux_depuis_message,
    reponse_vers_anthropic,
    vers_openai,
)

log = logging.getLogger("atelier.relais_llm")

HOTE = "127.0.0.1"
DUREE_DE_LA_LISTE_S = 300
DELAI_DE_LA_LISTE_S = 5.0
CHEMIN_SANTE = "/_relais/sante"

# Ce qui ne traverse pas un relais : les en-têtes de la connexion elle-même.
# `accept-encoding` aussi : on lit le flux pour le corriger, il doit arriver
# en clair.
_ECARTES_REQUETE = frozenset(
    {
        "host",
        "content-length",
        "accept-encoding",
        "connection",
        "keep-alive",
        "proxy-connection",
        "transfer-encoding",
        "te",
        "trailer",
        "upgrade",
    }
)
_ECARTES_REPONSE = frozenset(
    {"content-length", "content-encoding", "transfer-encoding", "connection", "keep-alive"}
)

_DEPASSEMENT = "ContextWindowExceeded"
_MAXIMUM = re.compile(r"maximum context length is (\d+)")
_TOTAL = re.compile(r"total of at least (\d+)")
_ENTREE = re.compile(r"at least (\d+) input tokens")


def sans_outils_vides(corps: dict[str, Any]) -> dict[str, Any] | None:
    """La requête sans `"tools": []`, ou None si elle n'en porte pas.

    L'API d'Anthropic accepte une liste d'outils vide ; litellm, derrière la
    passerelle, la refuse. Claude Code en envoie une pour l'extraction de
    WebFetch (modèle du créneau haiku). Sans outils, `tool_choice` n'a plus
    d'objet : il part avec.
    """
    if "tools" not in corps or corps["tools"] != []:
        return None
    return {k: v for k, v in corps.items() if k not in ("tools", "tool_choice")}


# Les niveaux d'effort, du plus bas au plus haut. « off » n'en est pas un :
# le proposer à la place d'un effort demandé couperait le raisonnement.
ORDRE_DES_EFFORTS = ("low", "medium", "high", "xhigh", "max")
_EFFORTS_ATTENDUS = re.compile(r"expected one of \(([^)]*)\)")
_EFFORTS_SUPPORTES = re.compile(r"Supported types are ([^.]*)\.")
_MOT = re.compile(r"[a-z]+")


def efforts_admis(message: str) -> list[str] | None:
    """Les efforts qu'un refus d'effort dit admis, dans son ordre, ou None.

    Deux formes relevées le 15 décembre, selon le modèle derrière litellm :
    « expected one of ('xhigh', 'high', 'low', 'off') » et « Supported types
    are xhigh (default), medium, and low. ».
    """
    trouve = _EFFORTS_ATTENDUS.search(message) or _EFFORTS_SUPPORTES.search(message)
    if trouve is None:
        return None
    admis: list[str] = []
    for mot in _MOT.findall(trouve.group(1)):
        if mot in ORDRE_DES_EFFORTS and mot not in admis:
            admis.append(mot)
    return admis or None


def effort_le_plus_proche(voulu: str, admis: list[str]) -> str | None:
    """Le niveau admis le plus proche de celui demandé ; à égalité, le plus haut."""
    if voulu not in ORDRE_DES_EFFORTS or not admis:
        return None
    rang = ORDRE_DES_EFFORTS.index(voulu)
    return min(
        admis,
        key=lambda e: (abs(ORDRE_DES_EFFORTS.index(e) - rang), -ORDRE_DES_EFFORTS.index(e)),
    )


def _effort_de(corps: dict[str, Any]) -> str | None:
    config = corps.get("output_config")
    if not isinstance(config, dict):
        return None
    effort = config.get("effort")
    return effort if isinstance(effort, str) else None


def avec_effort(corps: dict[str, Any], admis: list[str]) -> dict[str, Any] | None:
    """La requête avec un effort que le modèle admet, ou None si rien ne change."""
    voulu = _effort_de(corps)
    if voulu is None or voulu in admis:
        return None
    choisi = effort_le_plus_proche(voulu, admis)
    if choisi is None or choisi == voulu:
        return None
    return {**corps, "output_config": {**corps["output_config"], "effort": choisi}}


# Une phrase dite porte cette note en tête (`journal.avec_la_note`).
_NOTE_VOIX = re.compile(r"\A<note-voix>\n.*?\n</note-voix>\n\n", re.S)
_RAPPEL = "<system-reminder>"
SANS_RAISONNER = "none"


def ouvre_sur_une_phrase_dite(corps: dict[str, Any]) -> bool:
    """La requête est-elle la première depuis une phrase dite ?

    Dès qu'un outil a répondu, l'agent raisonne de nouveau : sans cela, il lisait mal ce qui lui était rendu. Le
    30 décembre 2026, à une question demandant plusieurs recherches, 1 réponse juste sur 5, contre 4 sur 5 ainsi.

    Le CLI réunit les messages qui se suivent : seul compte le dernier texte, hors de ses rappels. Un message tapé
    après une phrase interrompue, ou la demande d'un résumé, gardent ainsi leur raisonnement.
    """
    messages = [m for m in corps.get("messages") or [] if isinstance(m, dict) and m.get("role") == "user"]
    contenu = messages[-1].get("content") if messages else None
    blocs = [{"type": "text", "text": contenu}] if isinstance(contenu, str) else contenu or []
    blocs = [b for b in blocs if isinstance(b, dict)]
    if any(b.get("type") == "tool_result" for b in blocs):
        return False
    textes = [str(b.get("text") or "") for b in blocs if b.get("type") == "text"]
    textes = [t for t in textes if not t.lstrip().startswith(_RAPPEL)]
    return bool(textes) and _NOTE_VOIX.match(textes[-1]) is not None


def sans_raisonner(corps: dict[str, Any]) -> dict[str, Any]:
    """La même requête, à répondre tout de suite.

    Mesuré le 30 décembre 2026 sur qwen4-35b-moe : 0,6 à 0,9 s au lieu de 4 s pour une requête. Ni les autres
    efforts, ni `thinking: disabled`, ni un budget de raisonnement n'y changent rien.
    """
    config = corps.get("output_config")
    return {**corps, "output_config": {**(config if isinstance(config, dict) else {}), "effort": SANS_RAISONNER}}


MENTION_IMAGE = "[image : jointe juste après ce résultat]"


def images_hors_des_resultats(corps: dict[str, Any]) -> dict[str, Any] | None:
    """La requête où chaque image d'un `tool_result` suit le résultat, ou None.

    Mesuré le 15 décembre 2026 : l'adaptateur Anthropic d'OpenWebUI perd une
    image placée dans un résultat d'outil (qwen4-35b-moe lit « PIVOINE 47 »
    dans un message, répond « AUCUNE IMAGE » quand la même image vient de
    Read), et la traduction OpenAI n'en garde que le texte. Un agent ne voyait
    donc aucune image qu'il lisait. L'image passe à la fin du même message
    utilisateur (après les résultats, comme l'exige l'API), et le résultat
    garde une mention à sa place.
    """
    messages = corps.get("messages")
    if not isinstance(messages, list):
        return None
    sortie: list[Any] = []
    deplace = False
    for message in messages:
        contenu = message.get("content") if isinstance(message, dict) else None
        if not isinstance(message, dict) or message.get("role") != "user" or not isinstance(contenu, list):
            sortie.append(message)
            continue
        blocs: list[Any] = []
        images: list[dict[str, Any]] = []
        for bloc in contenu:
            interieur = bloc.get("content") if isinstance(bloc, dict) and bloc.get("type") == "tool_result" else None
            if not isinstance(interieur, list) or not any(isinstance(b, dict) and b.get("type") == "image" for b in interieur):
                blocs.append(bloc)
                continue
            garde: list[Any] = []
            for b in interieur:
                if isinstance(b, dict) and b.get("type") == "image":
                    images.append(b)
                    garde.append({"type": "text", "text": MENTION_IMAGE})
                else:
                    garde.append(b)
            blocs.append({**bloc, "content": garde})
        if images:
            deplace = True
            sortie.append({**message, "content": blocs + images})
        else:
            sortie.append(message)
    return {**corps, "messages": sortie} if deplace else None


# -- estimation ---------------------------------------------------------

# Assez de base64 pour l'en-tête d'un JPEG, métadonnées comprises (multiple de 4).
ENTETE_D_IMAGE = 200_000
# Une image dont la taille ne se lit pas : environ 1600 x 1600 pixels.
JETONS_IMAGE_INCONNUE = 2_500


def caracteres_de_la_requete(corps: dict[str, Any]) -> int:
    """Ce que pèse une requête : consigne, outils et messages, en caractères.

    Le JSON plutôt que le seul texte : les blocs d'outils sont du JSON, et le
    modèle les lit comme tels. Même mesure que le prototype, qui l'a comparée
    à l'usage exact d'appels non streamés. Les images n'y sont pas : leur
    encodage n'est pas lu comme du texte (`jetons_des_images`).
    """
    n = 0
    systeme = corps.get("system")
    if systeme:
        n += len(json.dumps(systeme, ensure_ascii=False))
    n += len(json.dumps(corps.get("tools") or [], ensure_ascii=False))
    n += len(json.dumps(_sans_les_images(corps.get("messages") or []), ensure_ascii=False))
    return n


def _est_une_image(valeur: Any) -> bool:
    return isinstance(valeur, dict) and valeur.get("type") == "image"


def _sans_les_images(valeur: Any) -> Any:
    """Les messages sans leurs images, y compris celles des résultats d'outil."""
    if isinstance(valeur, list):
        return [_sans_les_images(v) for v in valeur if not _est_une_image(v)]
    if isinstance(valeur, dict) and "content" in valeur:
        return {**valeur, "content": _sans_les_images(valeur["content"])}
    return valeur


def _images(valeur: Any) -> list[dict[str, Any]]:
    if isinstance(valeur, list):
        return [i for v in valeur for i in ([v] if _est_une_image(v) else _images(v))]
    if isinstance(valeur, dict) and "content" in valeur:
        return _images(valeur["content"])
    return []


def _dimensions(octets: bytes) -> tuple[int, int] | None:
    """Largeur et hauteur d'un PNG ou d'un JPEG, lues dans son en-tête."""
    if octets[:8] == b"\x89PNG\r\n\x1a\n" and len(octets) >= 24:
        return int.from_bytes(octets[16:20], "big"), int.from_bytes(octets[20:24], "big")
    if octets[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 <= len(octets) and octets[i] == 0xFF:
        marqueur = octets[i + 1]
        if 0xC0 <= marqueur <= 0xCF and marqueur not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(octets[i + 7 : i + 9], "big"), int.from_bytes(octets[i + 5 : i + 7], "big")
        i += 2 + int.from_bytes(octets[i + 2 : i + 4], "big")
    return None


def jetons_d_une_image(bloc: dict[str, Any]) -> int:
    """Un jeton pour 32 x 32 pixels, plus deux : mesuré le 23/12 sur qwen4-35b-moe,
    exact de 512 x 512 (258) à 3000 x 3000 (8 838), quel que soit le poids du fichier.
    """
    source = bloc.get("source")
    donnees = source.get("data") if isinstance(source, dict) else None
    taille = None
    if isinstance(donnees, str):
        try:
            taille = _dimensions(base64.b64decode(donnees[:ENTETE_D_IMAGE]))
        except (binascii.Error, ValueError):
            taille = None
    if taille is None:
        return JETONS_IMAGE_INCONNUE
    return round(taille[0] / 32) * round(taille[1] / 32) + 2


def jetons_de_la_requete(corps: dict[str, Any], ratio: float) -> int:
    """L'entrée d'une requête : son texte estimé, et ses images comptées à leurs pixels."""
    images = sum(jetons_d_une_image(b) for b in _images(corps.get("messages") or []))
    return estimer(caracteres_de_la_requete(corps), ratio) + images


def estimer(caracteres: int, ratio: float) -> int:
    if caracteres <= 0:
        return 0
    return max(1, int(caracteres / (ratio if ratio > 0 else 3.4)))


def _caracteres_du_delta(delta: dict[str, Any]) -> int:
    n = 0
    for champ in ("text", "partial_json", "thinking"):
        valeur = delta.get(champ)
        if isinstance(valeur, str):
            n += len(valeur)
    return n


def _caracteres_du_contenu(contenu: Any) -> int:
    if not isinstance(contenu, list):
        return 0
    n = 0
    for bloc in contenu:
        if not isinstance(bloc, dict):
            continue
        for champ in ("text", "thinking"):
            if isinstance(bloc.get(champ), str):
                n += len(bloc[champ])
        if "input" in bloc:
            n += len(json.dumps(bloc["input"], ensure_ascii=False))
    return n


# -- l'erreur de fenêtre --------------------------------------------------


def erreur_trop_long(texte: str, fenetre: int) -> dict[str, Any] | None:
    """L'erreur de litellm dans les mots de l'API Anthropic, ou rien.

    Claude Code reconnaît « prompt is too long: N tokens > M maximum » et
    compacte alors de lui-même. N doit dépasser M : litellm compte la sortie
    demandée dans le total (122 881 d'entrée + 8 192 de sortie = 131 073),
    c'est ce total qu'on rapporte quand il est dit.
    """
    if _DEPASSEMENT not in texte:
        return None
    m = _MAXIMUM.search(texte)
    maximum = int(m.group(1)) if m else fenetre
    total = _TOTAL.search(texte)
    entree = _ENTREE.search(texte)
    n = int(total.group(1)) if total else (int(entree.group(1)) if entree else maximum + 1)
    if n <= maximum:
        n = maximum + 1
    return {
        "type": "error",
        "error": {
            "type": "invalid_request_error",
            "message": f"prompt is too long: {n} tokens > {maximum} maximum",
        },
    }


# -- correction du flux ----------------------------------------------------


class CorrecteurDuFlux:
    """Corrige, ligne à ligne, l'usage d'un flux SSE `/v1/messages`.

    Rien n'est retenu : chaque ligne sort dès qu'elle est lue. Seules deux
    lignes changent — `message_start` et `message_delta` — et seulement quand
    l'amont y a mis zéro. Un amont qui se met un jour à compter reprend la
    main sans qu'on touche à rien.
    """

    def __init__(self, entree_estimee: int, ratio: float, fenetre: int) -> None:
        self.entree_estimee = entree_estimee
        self.ratio = ratio
        self.fenetre = fenetre
        self.entree_rapportee = entree_estimee
        self.caracteres_sortie = 0
        self.corrige = False

    def ligne(self, ligne: str) -> str:
        if not ligne.startswith("data:"):
            return ligne
        charge = ligne[5:].strip()
        if not charge.startswith("{"):
            return ligne
        try:
            ev = json.loads(charge)
        except json.JSONDecodeError:
            return ligne
        if not isinstance(ev, dict):
            return ligne
        genre = ev.get("type")
        if genre == "content_block_delta":
            delta = ev.get("delta")
            if isinstance(delta, dict):
                self.caracteres_sortie += _caracteres_du_delta(delta)
            return ligne
        if genre == "content_block_start":
            bloc = ev.get("content_block")
            if isinstance(bloc, dict):
                self.caracteres_sortie += _caracteres_du_contenu([bloc]) if bloc.get("text") else 0
            return ligne
        if genre == "message_start":
            message = ev.get("message")
            if not isinstance(message, dict):
                return ligne
            usage = dict(message.get("usage") or {})
            if not usage.get("input_tokens"):
                usage["input_tokens"] = self.entree_estimee
                self.corrige = True
            if not usage.get("output_tokens"):
                usage["output_tokens"] = 1
            self.entree_rapportee = int(usage["input_tokens"] or 0)
            message["usage"] = usage
            return "data: " + json.dumps(ev, ensure_ascii=False)
        if genre == "message_delta":
            usage = dict(ev.get("usage") or {})
            if not usage.get("input_tokens"):
                usage["input_tokens"] = self.entree_rapportee
                self.corrige = True
            if not usage.get("output_tokens"):
                usage["output_tokens"] = max(1, estimer(self.caracteres_sortie, self.ratio))
                self.corrige = True
            ev["usage"] = usage
            return "data: " + json.dumps(ev, ensure_ascii=False)
        if genre == "error":
            texte = json.dumps(ev, ensure_ascii=False)
            reecrite = erreur_trop_long(texte, self.fenetre)
            if reecrite is not None:
                return "data: " + json.dumps(reecrite, ensure_ascii=False)
        return ligne


def corriger_reponse_entiere(
    corps: dict[str, Any], entree_estimee: int, ratio: float
) -> dict[str, Any]:
    """Même correction pour une réponse non streamée (exacte en pratique)."""
    usage = dict(corps.get("usage") or {})
    if not usage.get("input_tokens"):
        usage["input_tokens"] = entree_estimee
    if not usage.get("output_tokens"):
        usage["output_tokens"] = max(1, estimer(_caracteres_du_contenu(corps.get("content")), ratio))
    corps["usage"] = usage
    return corps


# -- l'application ASGI ----------------------------------------------------

Envoyer = Callable[[dict[str, Any]], Awaitable[None]]


def _entetes_pour_l_amont(scope: dict[str, Any]) -> list[tuple[str, str]]:
    sortie: list[tuple[str, str]] = []
    for cle, valeur in scope.get("headers") or []:
        nom = cle.decode("latin-1")
        if nom.lower() in _ECARTES_REQUETE:
            continue
        sortie.append((nom, valeur.decode("latin-1")))
    sortie.append(("accept-encoding", "identity"))
    return sortie


def _entetes_pour_le_client(reponse: httpx.Response) -> list[tuple[bytes, bytes]]:
    return [
        (k.encode("latin-1"), v.encode("latin-1"))
        for k, v in reponse.headers.multi_items()
        if k.lower() not in _ECARTES_REPONSE
    ]


async def _repondre_json(send: Envoyer, statut: int, corps: dict[str, Any], entetes=()) -> None:
    donnees = json.dumps(corps, ensure_ascii=False).encode("utf-8")
    liste = [(k, v) for k, v in entetes if k.lower() not in (b"content-type", b"content-length")]
    liste += [(b"content-type", b"application/json"), (b"content-length", str(len(donnees)).encode())]
    await send({"type": "http.response.start", "status": statut, "headers": liste})
    await send({"type": "http.response.body", "body": donnees})


class RelaisLLM:
    """Application ASGI du relais. `amont` : la base de la passerelle (…/api)."""

    def __init__(
        self,
        amont: str,
        *,
        ratio: float = 3.4,
        client: httpx.AsyncClient | None = None,
        fournisseurs: Callable[[], list[Fournisseur]] | None = None,
    ) -> None:
        self.amont = amont.rstrip("/")
        self.ratio = ratio
        self._client = client
        # Relus à chaque requête : déposer une clé suffit, sans redémarrage.
        self._fournisseurs = fournisseurs or (lambda: [])
        # (instant, entrées) de la dernière liste lue, par source.
        self._listes: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        # Les efforts admis, appris d'un refus, par modèle.
        self._efforts: dict[str, list[str]] = {}
        # Les modèles qui refusent de répondre sans raisonner.
        self._raisonnent_toujours: set[str] = set()

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            # Pas d'échéance de lecture courte : un tour de raisonnement peut
            # se taire longtemps avant son premier jeton.
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(connect=30.0, read=900.0, write=120.0, pool=30.0),
                follow_redirects=False,
            )
        return self._client

    async def fermer(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Envoyer) -> None:
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await self.fermer()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            return
        corps = b""
        while True:
            message = await receive()
            corps += message.get("body", b"")
            if not message.get("more_body"):
                break
        await self.relayer(scope, corps, send)

    async def relayer(self, scope: dict[str, Any], brut: bytes, send: Envoyer) -> None:
        methode = scope.get("method", "GET")
        chemin = scope.get("path", "/")
        requete = scope.get("query_string", b"").decode("latin-1")
        debut = time.monotonic()

        if chemin == CHEMIN_SANTE:
            await _repondre_json(send, 200, {"ok": True, "amont": self.amont})
            return

        if methode == "GET" and chemin.rstrip("/") in ("/v1/models", "/models"):
            await self._catalogue(scope, send)
            return

        messages = methode == "POST" and chemin.rstrip("/") in ("/v1/messages", "/v1/messages/count_tokens")
        corps: dict[str, Any] = {}
        if messages:
            try:
                charge = json.loads(brut or b"{}")
                corps = charge if isinstance(charge, dict) else {}
            except (json.JSONDecodeError, UnicodeDecodeError):
                corps = {}
        entree = jetons_de_la_requete(corps, self.ratio) if messages else 0
        modele = str(corps.get("model") or "")
        nu = modele_sspcloud_nu(modele)
        if messages and nu != modele:
            # `claude-ssp-<modèle>` : l'identifiant public du catalogue ; l'amont
            # ne connaît que le nom nu.
            corps["model"] = modele = nu
            brut = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        fenetre = fenetre_du_modele(modele)
        if messages:
            avec_images = images_hors_des_resultats(corps)
            if avec_images is not None:
                corps = avec_images
                brut = json.dumps(corps, ensure_ascii=False).encode("utf-8")

        if messages and chemin.rstrip("/").endswith("/count_tokens"):
            # L'amont répond 404 ; Claude Code se rabat alors sur sa propre
            # estimation, bien plus basse. Mieux vaut la nôtre, cohérente
            # avec l'usage qu'on rapporte en flux.
            await _repondre_json(send, 200, {"input_tokens": entree})
            self._noter(methode, chemin, modele, None, 200, entree, None, debut)
            return

        cible = fournisseur_du_modele(self._fournisseurs(), modele) if messages else None
        if cible is not None:
            await self._via_fournisseur(send, corps, cible, entree, fenetre, debut)
            return

        if messages:
            nettoye = sans_outils_vides(corps)
            if nettoye is not None:
                corps = nettoye
                brut = json.dumps(corps, ensure_ascii=False).encode("utf-8")
            connus = self._efforts.get(modele)
            ajuste = avec_effort(corps, connus) if connus else None
            if ajuste is not None:
                corps = ajuste
                brut = json.dumps(corps, ensure_ascii=False).encode("utf-8")

        url = self.amont + chemin + (f"?{requete}" if requete else "")
        reponse = None
        refuse_sans_raisonner = False
        if messages and modele not in self._raisonnent_toujours and ouvre_sur_une_phrase_dite(corps):
            vite = json.dumps(sans_raisonner(corps), ensure_ascii=False).encode("utf-8")
            reponse = await self._envoyer(scope, methode, url, vite, send)
            if reponse is None:
                return
            if reponse.status_code in (400, 422):
                await reponse.aclose()
                reponse = None
                refuse_sans_raisonner = True
        if reponse is None:
            reponse = await self._envoyer(scope, methode, url, brut, send)
            if refuse_sans_raisonner and reponse is not None and reponse.status_code < 400:
                log.info("%s raisonne toujours : une phrase dite y part comme les autres", modele)
                self._raisonnent_toujours.add(modele)
        if reponse is None:
            return
        if messages and reponse.status_code == 400:
            # Un effort refusé fait basculer Claude Code, sans le dire, sur
            # son modèle de secours. On apprend ce que le modèle admet, et on
            # rejoue une fois.
            refus = (await reponse.aread()).decode("utf-8", "replace")
            admis = efforts_admis(refus)
            ajuste = avec_effort(corps, admis) if admis else None
            if admis:
                self._efforts[modele] = admis
            if ajuste is not None:
                log.info(
                    "effort %s refusé par %s : rejoué en %s",
                    _effort_de(corps), modele, _effort_de(ajuste),
                )
                await reponse.aclose()
                corps = ajuste
                brut = json.dumps(corps, ensure_ascii=False).encode("utf-8")
                reponse = await self._envoyer(scope, methode, url, brut, send)
                if reponse is None:
                    return

        try:
            type_contenu = reponse.headers.get("content-type", "")
            if messages and "event-stream" in type_contenu:
                sortie = await self._flux(reponse, send, entree, fenetre)
                self._noter(methode, chemin, modele, True, reponse.status_code, entree, sortie, debut)
            elif messages:
                await self._entier(reponse, send, corps, entree, fenetre)
                self._noter(methode, chemin, modele, False, reponse.status_code, entree, None, debut)
            else:
                await self._transparent(reponse, send)
        finally:
            await reponse.aclose()

    async def _envoyer(
        self, scope: dict[str, Any], methode: str, url: str, brut: bytes, send: Envoyer
    ) -> httpx.Response | None:
        """La réponse de l'amont, en flux ; None si l'amont est injoignable (502 déjà rendu)."""
        try:
            demande = self.client.build_request(
                methode, url, headers=_entetes_pour_l_amont(scope), content=brut
            )
            return await self.client.send(demande, stream=True)
        except httpx.HTTPError as exc:
            log.warning("amont injoignable : %s", type(exc).__name__)
            await _repondre_json(
                send,
                502,
                {"type": "error", "error": {"type": "api_error", "message": "relais LLM : passerelle injoignable"}},
            )
            return None

    async def _lire_liste(self, source: str, url: str, entetes: list[tuple[str, str]]) -> list[dict[str, Any]]:
        """Les modèles de conversation d'une source, en cache 5 min ; périmé plutôt que rien."""
        connu = self._listes.get(source)
        if connu and time.monotonic() - connu[0] < DUREE_DE_LA_LISTE_S:
            return connu[1]
        try:
            reponse = await self.client.get(url, headers=entetes, timeout=DELAI_DE_LA_LISTE_S)
            donnees = reponse.json() if reponse.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            donnees = None
        if not isinstance(donnees, dict) or not isinstance(donnees.get("data"), list):
            return connu[1] if connu else []
        entrees = [e for e in donnees["data"] if isinstance(e, dict) and est_un_modele_de_conversation(e)]
        self._listes[source] = (time.monotonic(), entrees)
        return entrees

    async def _catalogue(self, scope: dict[str, Any], send: Envoyer) -> None:
        """`GET /v1/models` : les modèles de l'amont et des fournisseurs, en un seul catalogue.

        Claude Code lit cette liste (`CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY`)
        pour remplir son sélecteur `/model`. Filtrée, pour qu'il ne propose ni
        embeddings, ni lecture de documents, ni modèle écarté ; préfixée
        (`albert/…`) pour les fournisseurs, dont la clé reste ici.
        """
        elements: list[dict[str, Any]] = []
        for e in await self._lire_liste("amont", f"{self.amont}/v1/models", _entetes_pour_l_amont(scope)):
            elements.append({"id": identifiant_sspcloud(str(e["id"])), "display_name": str(e.get("name") or e["id"]), "description": "SSP Cloud"})
        for f in self._fournisseurs():
            entetes = [("authorization", f"Bearer {f.cle}"), ("accept-encoding", "identity")]
            for e in await self._lire_liste(f.id, f"{f.base_url}/models", entetes):
                natif = str(e["id"]) in f.outils_natifs
                elements.append(
                    {
                        "id": f.identifiant_public(str(e["id"])),
                        "display_name": f"{f.nom} · {e['id']}",
                        "description": f.nom + ("" if natif else " (outils imposés par l'Atelier)"),
                    }
                )
        donnees = [
            {"type": "model", "id": x["id"], "display_name": x["display_name"], "description": x["description"], "created_at": "1970-01-01T00:00:00Z"}
            for x in elements
        ]
        await _repondre_json(
            send,
            200,
            {"data": donnees, "has_more": False, "first_id": donnees[0]["id"] if donnees else None, "last_id": donnees[-1]["id"] if donnees else None},
        )

    async def _via_fournisseur(
        self,
        send: Envoyer,
        corps: dict[str, Any],
        cible: tuple[Fournisseur, str],
        entree: int,
        fenetre: int,
        debut: float,
    ) -> None:
        """Un modèle d'un fournisseur OpenAI : on traduit, on appelle avec SA clé.

        La clé que le CLI envoie est celle de SSPCloud : elle ne part jamais
        chez un autre fournisseur.
        """
        fournisseur, modele_amont = cible
        # Un modèle dont l'analyse native des appels d'outils échoue chez le
        # fournisseur est contraint ; son flux est alors rejoué, pas diffusé.
        contraint = modele_amont not in fournisseur.outils_natifs
        charge = vers_openai(corps, modele_amont, contraint=contraint)
        flux_demande = bool(corps.get("stream"))
        modele = str(corps.get("model") or "")
        try:
            demande = self.client.build_request(
                "POST",
                f"{fournisseur.base_url}/chat/completions",
                headers={
                    "authorization": f"Bearer {fournisseur.cle}",
                    "content-type": "application/json",
                    "accept-encoding": "identity",
                },
                content=json.dumps(charge, ensure_ascii=False).encode("utf-8"),
            )
            reponse = await self.client.send(demande, stream=True)
        except httpx.HTTPError as exc:
            log.warning("fournisseur %s injoignable : %s", fournisseur.id, type(exc).__name__)
            await _repondre_json(
                send,
                502,
                {"type": "error", "error": {"type": "api_error", "message": f"{fournisseur.nom} injoignable"}},
            )
            return
        try:
            if reponse.status_code >= 400:
                texte = (await reponse.aread()).decode("utf-8", "replace")
                reecrite = erreur_trop_long(texte, fenetre)
                if reecrite is not None:
                    await _repondre_json(send, 400, reecrite)
                else:
                    message = f"{fournisseur.nom} : HTTP {reponse.status_code} — {texte[:300]}"
                    await _repondre_json(
                        send, reponse.status_code, {"type": "error", "error": {"type": "api_error", "message": message}}
                    )
                self._noter("POST", "/v1/messages", modele, flux_demande, reponse.status_code, entree, None, debut)
            elif charge.get("stream"):
                sortie = await self._flux_traduit(reponse, send, modele, entree, fenetre)
                self._noter("POST", "/v1/messages", modele, True, 200, entree, sortie, debut)
            else:
                try:
                    donnees = json.loads(await reponse.aread())
                except (json.JSONDecodeError, UnicodeDecodeError):
                    donnees = None
                if not isinstance(donnees, dict):
                    await _repondre_json(
                        send, 502, {"type": "error", "error": {"type": "api_error", "message": f"{fournisseur.nom} : réponse illisible"}}
                    )
                else:
                    message = corriger_reponse_entiere(reponse_vers_anthropic(donnees, modele), entree, self.ratio)
                    if flux_demande:
                        await self._rejouer(send, message, entree, fenetre)
                    else:
                        await _repondre_json(send, 200, message)
                self._noter("POST", "/v1/messages", modele, flux_demande, reponse.status_code, entree, None, debut)
        finally:
            await reponse.aclose()

    async def _rejouer(self, send: Envoyer, message: dict[str, Any], entree: int, fenetre: int) -> None:
        """Un message entier, rendu comme un flux SSE."""
        correcteur = CorrecteurDuFlux(entree, self.ratio, fenetre)
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/event-stream"), (b"cache-control", b"no-cache")],
            }
        )
        for ev in flux_depuis_message(message):
            data = correcteur.ligne("data: " + json.dumps(ev, ensure_ascii=False))
            texte = f"event: {ev['type']}\n{data}\n\n"
            await send({"type": "http.response.body", "body": texte.encode("utf-8"), "more_body": True})
        await send({"type": "http.response.body", "body": b""})

    async def _flux_traduit(
        self, reponse: httpx.Response, send: Envoyer, modele: str, entree: int, fenetre: int
    ) -> int:
        traducteur = TraducteurDeFlux(modele)
        correcteur = CorrecteurDuFlux(entree, self.ratio, fenetre)
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/event-stream"), (b"cache-control", b"no-cache")],
            }
        )

        async def emettre(evenements: list[dict[str, Any]]) -> None:
            for ev in evenements:
                data = correcteur.ligne("data: " + json.dumps(ev, ensure_ascii=False))
                texte = f"event: {ev['type']}\n{data}\n\n"
                await send({"type": "http.response.body", "body": texte.encode("utf-8"), "more_body": True})

        async for ligne in reponse.aiter_lines():
            await emettre(traducteur.ligne(ligne))
        await emettre(traducteur.fin())
        await send({"type": "http.response.body", "body": b""})
        return estimer(correcteur.caracteres_sortie, self.ratio)

    async def _flux(
        self, reponse: httpx.Response, send: Envoyer, entree: int, fenetre: int
    ) -> int:
        correcteur = CorrecteurDuFlux(entree, self.ratio, fenetre)
        await send(
            {
                "type": "http.response.start",
                "status": reponse.status_code,
                "headers": _entetes_pour_le_client(reponse),
            }
        )
        # Ligne à ligne, envoyée dès qu'elle est lue : aucun tampon au-delà
        # d'une ligne, le texte arrive au CLI au même rythme qu'à nous.
        async for ligne in reponse.aiter_lines():
            await send(
                {
                    "type": "http.response.body",
                    "body": (correcteur.ligne(ligne) + "\n").encode("utf-8"),
                    "more_body": True,
                }
            )
        await send({"type": "http.response.body", "body": b""})
        return estimer(correcteur.caracteres_sortie, self.ratio)

    async def _entier(
        self,
        reponse: httpx.Response,
        send: Envoyer,
        corps_requete: dict[str, Any],
        entree: int,
        fenetre: int,
    ) -> None:
        donnees = await reponse.aread()
        entetes = _entetes_pour_le_client(reponse)
        if reponse.status_code >= 400:
            texte = donnees.decode("utf-8", "replace")
            reecrite = erreur_trop_long(texte, fenetre)
            if reecrite is not None:
                await _repondre_json(send, 400, reecrite, entetes)
                return
        elif reponse.status_code == 200 and not corps_requete.get("stream"):
            try:
                charge = json.loads(donnees)
            except (json.JSONDecodeError, UnicodeDecodeError):
                charge = None
            if isinstance(charge, dict) and charge.get("type") == "message":
                await _repondre_json(send, 200, corriger_reponse_entiere(charge, entree, self.ratio), entetes)
                return
        entetes = [(k, v) for k, v in entetes] + [(b"content-length", str(len(donnees)).encode())]
        await send({"type": "http.response.start", "status": reponse.status_code, "headers": entetes})
        await send({"type": "http.response.body", "body": donnees})

    async def _transparent(self, reponse: httpx.Response, send: Envoyer) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": reponse.status_code,
                "headers": _entetes_pour_le_client(reponse),
            }
        )
        async for morceau in reponse.aiter_bytes():
            await send({"type": "http.response.body", "body": morceau, "more_body": True})
        await send({"type": "http.response.body", "body": b""})

    @staticmethod
    def _noter(
        methode: str,
        chemin: str,
        modele: str,
        flux: bool | None,
        statut: int,
        entree: int,
        sortie: int | None,
        debut: float,
    ) -> None:
        # Des nombres et un nom de modèle, jamais un contenu ni un en-tête.
        log.info(
            "%s %s modele=%s flux=%s statut=%s entree~%s sortie~%s %.1fs",
            methode,
            chemin,
            modele or "-",
            "-" if flux is None else int(flux),
            statut,
            entree,
            "-" if sortie is None else sortie,
            time.monotonic() - debut,
        )


# -- côté Atelier : savoir s'il répond, le lancer s'il manque --------------


def adresse_du_relais(settings: AtelierSettings) -> str:
    return f"http://{HOTE}:{settings.relais_llm_port}"


_SONDE: dict[int, tuple[float, bool]] = {}
_SONDE_DUREE = 5.0


def relais_en_service(settings: AtelierSettings, *, delai: float = 0.3) -> bool:
    """Vrai si le relais est voulu et qu'il écoute. Sondé au plus toutes les 5 s."""
    if not settings.relais_llm:
        return False
    port = settings.relais_llm_port
    maintenant = time.monotonic()
    deja = _SONDE.get(port)
    if deja is not None and maintenant - deja[0] < _SONDE_DUREE:
        return deja[1]
    try:
        with socket.create_connection((HOTE, port), timeout=delai):
            ok = True
    except OSError:
        ok = False
    _SONDE[port] = (maintenant, ok)
    return ok


def oublier_la_sonde() -> None:
    _SONDE.clear()


def base_url_des_tours(settings: AtelierSettings) -> str:
    """L'adresse que les tours donnent au CLI : le relais s'il répond, sinon l'amont."""
    if relais_en_service(settings):
        return adresse_du_relais(settings)
    return settings.anthropic_base_url.strip()


def assurer_le_relais(settings: AtelierSettings, *, attente: float = 3.0) -> bool:
    """Lance le relais s'il ne répond pas. Vrai s'il répond au retour.

    Détaché de l'Atelier (nouvelle session) : il doit survivre à ses
    redémarrages, puisque VS Code et le terminal passent par lui.
    """
    if not settings.relais_llm:
        return False
    oublier_la_sonde()
    if relais_en_service(settings):
        return True
    journal = settings.work_dir / "logs" / "relais-llm.log"
    journal.parent.mkdir(parents=True, exist_ok=True)
    options: dict[str, Any] = {}
    if os.name == "posix":
        options["start_new_session"] = True
    with journal.open("ab") as sortie:
        subprocess.Popen(  # noqa: S603 — notre propre module, sans shell
            [sys.executable, "-m", "mcp_gateway.atelier.relais_llm"],
            stdin=subprocess.DEVNULL,
            stdout=sortie,
            stderr=subprocess.STDOUT,
            cwd=str(Path(__file__).resolve().parents[2]),
            **options,
        )
    fin = time.monotonic() + attente
    while time.monotonic() < fin:
        oublier_la_sonde()
        if relais_en_service(settings):
            return True
        time.sleep(0.2)
    return False


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Relais LLM de l'Atelier (boucle locale)")
    parser.add_argument("--port", type=int, default=settings.relais_llm_port)
    parser.add_argument("--amont", default=settings.anthropic_base_url)
    parser.add_argument("--ratio", type=float, default=settings.relais_llm_ratio)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # httpx journalise chaque requête avec son adresse complète : notre ligne
    # suffit, et une adresse ne doit jamais devenir un canal pour un secret.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    import uvicorn

    # Boucle locale seulement, sans option pour en sortir : le relais porte
    # les clés des appelants vers la passerelle.
    uvicorn.run(
        RelaisLLM(
            args.amont,
            ratio=args.ratio,
            fournisseurs=lambda: charger_fournisseurs(get_settings()),
        ),
        host=HOTE,
        port=args.port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
