"""Le contrat voix/1, sur un WebSocket.

Le son entre en PCM int16 petit-boutiste, mono, à 16 kHz, en trames binaires de 20 à 40 ms sans en-tête.
Les messages sont des objets JSON avec un champ « type ».

Du client : « ouvrir » (`mode`, `canal`, `cadence_sortie`), « couper », « fin_de_parole »,
« joue » (`actif`, `generation`), « fermer ».

Du service : « etat » (`etat` parmi ETATS), « texte » (`qui` parmi QUI, `texte`, `definitif`), « etape » (`texte`),
« baisser » (`actif`), « accord_attendu » (`outil`, `objet`), « vider » (`generation`), « erreur » (`code`, `phrase`).

« accord_attendu » vaut jusqu'à l'état « reflechit » ; une demande endormie est donc redite juste après lui.

En dictée, « fin_de_parole » reçoit toujours sa réponse, une fois tout le texte parti : un « texte » de `qui` « vous »,
vide et définitif. Il ne remplace rien et n'efface rien.

Le son sorti est à la cadence demandée, en trames de 40 ms au plus, coupées entre deux échantillons : un envoi plus
long est partagé en trames égales, donc de 20 ms au moins ; un reste plus court part tel quel. Chacune est précédée de
4 octets : la génération, petit-boutiste. Le client jette une trame d'une génération passée.

Au téléphone (`WS /telephone`), « ouvrir » porte aussi `appel`, avec `billet` et `preuve` la première fois, `reprise`
après une coupure. Le service répond d'abord « ouvert » : `reprise`, le jeton de la prochaine fois, et `generation`,
au-dessus de toutes les précédentes.

Les phrases de refus ne reprennent jamais ce que le client a envoyé.
"""

from __future__ import annotations

import json
import re
import struct
from dataclasses import dataclass
from typing import Any

VERSION = "voix/1"

CADENCE_ENTREE = 16000
CADENCES_SORTIE = (16000, 24000)
DUREE_TRAME_SORTIE_MS = 40  # au plus
MODES = ("conversation", "dictee")
CANAUX = ("page", "telephone")
ETATS = ("prepare", "ecoute", "reflechit", "parle")
# Qui parle, dans un message « texte » : la personne, ou l'agent.
QUI = ("vous", "assistant")
TYPES_SORTANTS = ("etat", "texte", "etape", "baisser", "accord_attendu", "vider", "erreur", "ouvert")
APPEL = re.compile(r"[A-Za-z0-9_-]{1,64}")  # l'identifiant d'un appel

TAILLE_TEXTE_MAX = 8 * 1024
TAILLE_TRAME_MAX = 64 * 1024

TYPE_INCONNU = "type_inconnu"
_INVALIDE = "message_invalide"


@dataclass(frozen=True)
class Ouvrir:
    mode: str
    canal: str
    cadence_sortie: int


@dataclass(frozen=True, repr=False)  # rien de ce qu'elle porte ne doit finir dans un journal
class OuvrirAppel:
    """Soit `billet` et `preuve`, soit `reprise`."""

    appel: str
    billet: str | None
    preuve: str | None
    reprise: str | None


@dataclass(frozen=True)
class Couper:
    pass


@dataclass(frozen=True)
class FinDeParole:
    pass


@dataclass(frozen=True)
class Joue:
    """Le client dit quand il commence et quand il finit de jouer."""

    actif: bool
    generation: int


@dataclass(frozen=True)
class Fermer:
    pass


Message = Ouvrir | Couper | FinDeParole | Joue | Fermer


class Refus(Exception):
    """Ce qui ne peut pas être accepté : un code pour le client, une phrase pour la personne."""

    def __init__(self, code: str, phrase: str) -> None:
        super().__init__(phrase)
        self.code = code
        self.phrase = phrase


def lire(brut: str) -> Message:
    objet = _lire_l_objet(brut)
    match objet["type"]:
        case "ouvrir":
            mode, canal, cadence = objet.get("mode"), objet.get("canal"), objet.get("cadence_sortie")
            if mode not in MODES or canal not in CANAUX or type(cadence) is not int or cadence not in CADENCES_SORTIE:
                raise _mal_forme()
            return Ouvrir(mode, canal, cadence)
        case "couper":
            return Couper()
        case "fin_de_parole":
            return FinDeParole()
        case "joue":
            actif, generation = objet.get("actif"), objet.get("generation")
            if type(actif) is not bool or type(generation) is not int or not 0 <= generation < 2**32:
                raise _mal_forme()
            return Joue(actif, generation)
        case "fermer":
            return Fermer()
        case _:
            raise Refus(TYPE_INCONNU, "Type de message inconnu.")


def lire_appel(brut: str) -> OuvrirAppel:
    """L'ouverture d'un appel, et rien d'autre."""
    objet = _lire_l_objet(brut)
    fixes = {"type": "ouvrir", "mode": "conversation", "canal": "telephone", "cadence_sortie": 16000}
    appel, *secrets = (objet.get(nom) for nom in ("appel", "billet", "preuve", "reprise"))
    if (
        any(objet.get(nom) != valeur for nom, valeur in fixes.items())
        or not isinstance(appel, str)
        or not APPEL.fullmatch(appel)
        or not all(secret is None or (isinstance(secret, str) and secret.isascii()) for secret in secrets)
        or [secret is None for secret in secrets] not in ([False, False, True], [True, True, False])
    ):
        raise _mal_forme()
    return OuvrirAppel(appel, *secrets)


def _lire_l_objet(brut: str) -> dict[str, Any]:
    if len(brut.encode("utf-8")) > TAILLE_TEXTE_MAX:
        raise Refus("trop_grand", "Message trop grand.")
    try:
        objet = json.loads(brut)
    except (ValueError, RecursionError):
        raise _mal_forme() from None
    if not isinstance(objet, dict) or not isinstance(objet.get("type"), str):
        raise _mal_forme()
    return objet


def _mal_forme() -> Refus:
    return Refus(_INVALIDE, "Message mal formé.")


def ecrire(type: str, **champs: Any) -> str:
    if type not in TYPES_SORTANTS:
        raise ValueError(f"type hors du contrat {VERSION} : {type}")
    return json.dumps({"type": type, **champs}, ensure_ascii=False, separators=(",", ":"))


def trame(generation: int, pcm: bytes) -> bytes:
    return struct.pack("<I", generation) + pcm
