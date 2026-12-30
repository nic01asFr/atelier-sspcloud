"""Une conversation n'a qu'une histoire, même si elle s'écrit à deux endroits.

L'Atelier tient son journal ; le CLI lancé par VS Code tient le sien. Aucun des
deux ne lit l'autre, et — mesuré le 6 septembre — aucun n'est complet : sur une
conversation, quatre messages tapés dans VS Code manquaient à l'Atelier ; sur
une autre, les deux premiers tours n'existaient que chez nous. Ouvrir le même
fil des deux côtés montrait donc deux histoires partielles, chacune persuadée
d'être entière.

On ne choisit pas un registre contre l'autre : on les fond. Les deux portent
`uuid` et `timestamp`, ce qui rend la chose possible sans deviner.
"""

from __future__ import annotations

import json
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from mcp_gateway.atelier.events import sans_substituts

# Ce qu'un lecteur doit voir. Les autres types — événements de flux, opérations
# de file — appartiennent à la mécanique, pas à la conversation.
TYPES_MONTRES = ("user", "assistant", "result")

# Le texte d'un résultat d'outil au-delà ne part pas avec le fil : l'écran en
# montre 4000 caractères, et un seul `Read` en a rendu 11 Mo (24/12).
TEXTE_MAX_RESULTAT = 100_000
# Ce que le filtre des secrets voit au-delà de la coupe, pour y reconnaître un
# secret à cheval. Une valeur connue tient dans 4 Ko (`filtre_transcripts`).
MARGE_DE_COUPE = 4096
# Des champs que le CLI écrit pour lui-même ; le premier est le double exact du
# résultat d'outil. Aucun lecteur du fil ne les ouvre.
CHAMPS_NON_LUS = ("tool_use_result", "toolUseResult", "wire_tool_inputs", "tool_result_meta")

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# Le même geste s'écrit de deux façons : `/compact` chez nous,
# `<command-name>/compact</command-name>` chez le CLI. Sans cette équivalence,
# la fusion afficherait deux fois chaque commande.
_COMMANDE = re.compile(r"<command-name>\s*([^<]*?)\s*</command-name>")


# Ce que le CLI écrit dans le fil quand on l'arrête : un repère, pas une parole de la personne.
REPERE_D_ARRET = "[Request interrupted by user"


def texte_dune_entree(entree: dict[str, Any]) -> str:
    """Ce qui a été dit, quelle que soit la forme du contenu."""
    contenu = (entree.get("message") or {}).get("content")
    if isinstance(contenu, str):
        return contenu
    if not isinstance(contenu, list):
        return ""
    morceaux = [
        b.get("text", "")
        for b in contenu
        if isinstance(b, dict) and b.get("type") == "text"
    ]
    return " ".join(m for m in morceaux if m)


# La note que le service voix joint à une phrase dite : l'agent la lit, le fil montre la phrase seule.
_NOTE_VOIX = re.compile(r"\A<note-voix>\n.*?\n</note-voix>\n\n", re.S)
_BALISE_DE_NOTE = re.compile(r"<(?=\s*/?\s*note-voix)", re.I)


def avec_la_note(texte: str, note: str = "") -> str:
    """Ce que l'agent reçoit.

    La note passe en tête et ne contient aucune de ses balises : la première qui ferme est la bonne. Un message sans
    note qui en imite une en reçoit une vide, sinon son début ne s'afficherait pas.
    """
    if not note and not texte.startswith("<note-voix>"):
        return texte
    return f"<note-voix>\n{_BALISE_DE_NOTE.sub('‹', note)}\n</note-voix>\n\n{texte}"


def sans_la_note(texte: str) -> str:
    """Ce qu'on en montre."""
    return _NOTE_VOIX.sub("", texte, count=1)


def _entree_sans_la_note(entree: dict[str, Any]) -> dict[str, Any]:
    message = entree.get("message")
    contenu = message.get("content") if isinstance(message, dict) else None
    if isinstance(contenu, str):
        contenu = sans_la_note(contenu)
    elif isinstance(contenu, list):
        contenu = [
            {**b, "text": sans_la_note(b["text"])}
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
            else b
            for b in contenu
        ]
    else:
        return entree
    return {**entree, "message": {**message, "content": contenu}}


def normaliser(texte: str) -> str:
    """Ramène deux graphies d'un même message à une seule."""
    sans_couleur = _ANSI.sub("", texte or "")
    sans_balise = _COMMANDE.sub(r"\1", sans_couleur)
    return " ".join(sans_balise.split())


# Ce que le CLI glisse dans le fil sans que personne l'ait dit. Fondre les deux
# registres les a fait remonter : ils s'affichaient comme des messages de
# l'utilisateur, ce qu'ils ne sont pas.
#
# On n'écarte que le machinal. `[Request interrupted by user for tool use]`
# reste : c'est un geste réellement fait par quelqu'un, et une histoire qui
# l'efface ment sur ce qui s'est passé.
MARQUEURS_MECANIQUES = (
    "<task-notification>",
    "<local-command-stdout>",
    "<system-reminder>",
    "<command-message>",
    "Caveat: The messages below were generated",
)


def est_machinal(texte: str) -> bool:
    """Une entrée que le CLI s'est écrite à lui-même, et qu'il ne faut pas lire."""
    return normaliser(texte).startswith(MARQUEURS_MECANIQUES)


# Ce qui s'écrit au nom de la personne sans qu'elle l'ait dit : le résumé qu'une
# compaction injecte, un message de l'Atelier (reprise après une veille, reprise
# de main), un rappel du CLI. La mémoire de nuit et les compteurs lisaient tout
# cela comme des paroles (registre D-14) : des préférences venues du résumé du
# modèle étaient prêtées à la personne.
DEBUTS_SYNTHETIQUES = (
    "[Atelier]",
    "This session is being continued from a previous conversation",
    # La phrase que l'écran du navigateur écrit à l'agent quand la personne lui
    # rend la main : composée par l'Atelier, à la première personne.
    "J'ai pris la main sur ton navigateur",
)


def est_d_un_sous_agent(entree: dict[str, Any]) -> bool:
    """Une ligne d'un sous-agent : `parent_tool_use_id` dans le flux du CLI, `isSidechain` dans son registre."""
    return bool(entree.get("parent_tool_use_id") or entree.get("isSidechain"))


def est_synthetique(entree: dict[str, Any], texte: str = "") -> bool:
    """Vrai si cette entrée « utilisateur » n'est pas un mot de la personne."""
    if entree.get("isSynthetic") or entree.get("isMeta") or entree.get("isCompactSummary"):
        return True
    if est_d_un_sous_agent(entree):
        return True
    return normaliser(texte or texte_dune_entree(entree)).startswith(DEBUTS_SYNTHETIQUES)


def _couper(texte: str, filtrer: Callable[[str], str] | None) -> str:
    """Le début du texte, et combien il en manque.

    Un secret coupé en deux ne serait plus reconnu par le filtre de sortie : on
    filtre donc un peu plus loin que la coupe, puis on écarte cette marge.
    """
    if len(texte) <= TEXTE_MAX_RESULTAT:
        return texte
    debut = texte[: TEXTE_MAX_RESULTAT + MARGE_DE_COUPE]
    if filtrer is not None:
        debut = filtrer(debut)
    debut = debut[: min(TEXTE_MAX_RESULTAT, len(debut) - MARGE_DE_COUPE)]
    return f"{debut}\n[… résultat coupé : {len(texte) - len(debut)} caractères non affichés]"


def _alleger_resultat(valeur: Any, filtrer: Callable[[str], str] | None) -> Any:
    if isinstance(valeur, str):
        return _couper(valeur, filtrer)
    if isinstance(valeur, list):
        return [_alleger_resultat(v, filtrer) for v in valeur]
    if isinstance(valeur, dict):
        # Les octets d'une image ou d'un document : l'écran n'en montre rien.
        octets = valeur.get("type") == "base64"
        return {
            k: "" if octets and k == "data" else _alleger_resultat(v, filtrer) for k, v in valeur.items()
        }
    return valeur


def alleger(entree: dict[str, Any], filtrer: Callable[[str], str] | None = None) -> dict[str, Any]:
    """L'entrée sans ce que personne ne lit. Les paroles, elles, restent entières."""
    allegee = {k: v for k, v in entree.items() if k not in CHAMPS_NON_LUS}
    message = allegee.get("message")
    contenu = message.get("content") if isinstance(message, dict) else None
    if isinstance(contenu, list):
        allegee["message"] = {
            **message,
            "content": [
                _alleger_resultat(b, filtrer) if isinstance(b, dict) and b.get("type") == "tool_result" else b
                for b in contenu
            ],
        }
    return allegee


def _entree_montree(
    ligne: str,
    *,
    allegee: bool = False,
    filtrer: Callable[[str], str] | None = None,
    sous_agents: bool = False,
) -> dict[str, Any] | None:
    """L'entrée d'une ligne de registre, ou rien si elle n'est pas à montrer."""
    ligne = ligne.strip()
    if not ligne.startswith("{"):
        return None
    try:
        e = json.loads(ligne)
    except json.JSONDecodeError:
        return None
    if not isinstance(e, dict) or e.get("type") not in TYPES_MONTRES:
        return None
    if est_d_un_sous_agent(e) and not sous_agents:
        return None
    if allegee:
        e = alleger(e, filtrer)
    # Un emoji coupé en deux dans le transcrit du CLI donne un substitut isolé
    # que `json.loads` accepte mais que la réponse JSON refuse ensuite
    # d'encoder : on le retire ici.
    e = sans_substituts(e)
    if e.get("type") == "user":
        e = _entree_sans_la_note(e)
        if est_machinal(texte_dune_entree(e)):
            return None
    return e


def _entrees(chemin: Path) -> list[dict[str, Any]]:
    if not chemin.is_file():
        return []
    try:
        flux = chemin.open(encoding="utf-8", errors="replace")
    except OSError:
        return []
    with flux:
        return [e for e in map(_entree_montree, flux) if e is not None]


def fondre(
    registres: list[Path], lire: Callable[[Path], list[dict[str, Any]]] = _entrees
) -> list[dict[str, Any]]:
    """Une histoire unique, ordonnée, sans doublon.

    L'ordre des registres compte : le premier a raison sur la forme. On donne
    donc le journal de l'Atelier en tête, dont la graphie est celle que sait
    déjà lire l'affichage.

    Deux dédoublonnages, et ils ne font pas le même travail. Le `uuid` attrape
    l'entrée strictement identique, présente des deux côtés. Le texte normalisé
    attrape le même geste écrit autrement — mais seulement quand il y a du
    texte : un tour qui n'appelle que des outils n'en a pas, et les fondre sur
    un texte vide les réduirait tous à un seul.

    Le texte ne fond qu'entre registres, et en comptant : un « oui » dit deux
    fois dans une même histoire reste deux fois ; il ne s'efface que s'il a déjà
    été retenu dans un registre précédent, autant de fois qu'il l'y a été.
    """
    vus_uuid: set[str] = set()
    # (type, texte) → combien de fois retenu dans les registres déjà lus.
    retenus_avant: dict[tuple[str, str], int] = {}
    retenues: list[tuple[str, int, dict[str, Any]]] = []
    rang = 0
    for chemin in registres:
        a_fondre = dict(retenus_avant)
        retenus_ici: dict[tuple[str, str], int] = {}
        # Une entrée sans horodatage (le `result` qui clôt un tour, dans le
        # journal de l'Atelier) prend celui de l'entrée qui la précède dans son
        # registre. Sans cela elle remontait au début de l'histoire : l'affichage
        # la lisait comme la réponse du tour, puis montrait la vraie réponse une
        # seconde fois (constaté sur le pod le 26/09).
        precedent = ""
        for e in lire(chemin):
            if e.get("timestamp"):
                precedent = str(e.get("timestamp"))
            elif precedent:
                e = {**e, "timestamp": precedent}
            uid = str(e.get("uuid") or "")
            if uid and uid in vus_uuid:
                continue
            texte = normaliser(texte_dune_entree(e))
            cle = (str(e.get("type")), texte)
            if texte and a_fondre.get(cle, 0) > 0:
                a_fondre[cle] -= 1
                continue
            if uid:
                vus_uuid.add(uid)
            if texte:
                retenus_ici[cle] = retenus_ici.get(cle, 0) + 1
            retenues.append((str(e.get("timestamp") or ""), rang, e))
            rang += 1
        for cle, n in retenus_ici.items():
            retenus_avant[cle] = retenus_avant.get(cle, 0) + n
    # Sans horodatage, l'entrée garde sa place d'arrivée plutôt que de remonter
    # en tête : mieux vaut un ordre approximatif qu'une histoire réécrite.
    dates = [h for h, _, _ in retenues if h]
    defaut = min(dates) if dates else ""
    retenues.sort(key=lambda x: (x[0] or defaut, x[1]))
    return [e for _, _, e in retenues]


def histoire_unifiee(
    registres: list[Path], lire: Callable[[Path], list[dict[str, Any]]] = _entrees
) -> str:
    """La conversation fondue, au format de lignes que l'affichage attend."""
    lignes = [json.dumps(e, ensure_ascii=False) for e in fondre(registres, lire)]
    return "\n".join(lignes) + ("\n" if lignes else "")


@dataclass
class _Registre:
    """Ce qu'on a déjà lu d'un registre, et de quoi savoir s'il a été réécrit."""

    entrees: list[dict[str, Any]] = field(default_factory=list)
    octets: int = 0
    empreinte: bytes = b""
    verrou: threading.Lock = field(default_factory=threading.Lock)


class LectureDuFil:
    """Le fil tel que la page le demande : allégé, et sans relire ce qui a été lu.

    La page redemande le fil entier à chaque reprise. Un registre ne fait
    qu'ajouter : on garde ses entrées allégées et on ne lit que la suite. S'il a
    été coupé ou réécrit (« reprendre ici »), les derniers octets lus ne sont
    plus à leur place, et on repart du début.

    Les lignes des sous-agents n'en sont pas, sauf `sous_agents` : c'est alors
    le fil de l'un d'eux qu'on lit, et toutes ses lignes sont marquées.
    """

    _EMPREINTE = 256

    def __init__(
        self,
        filtrer: Callable[[str], str] | None = None,
        fichiers_max: int = 16,
        *,
        sous_agents: bool = False,
    ) -> None:
        self._filtrer = filtrer
        self._sous_agents = sous_agents
        self._fichiers_max = fichiers_max
        self._gardes: OrderedDict[Path, _Registre] = OrderedDict()
        self._verrou = threading.Lock()

    def texte(self, registres: list[Path]) -> str:
        return histoire_unifiee(registres, self._lire)

    def _registre(self, chemin: Path) -> _Registre:
        with self._verrou:
            garde = self._gardes.setdefault(chemin, _Registre())
            self._gardes.move_to_end(chemin)
            while len(self._gardes) > self._fichiers_max:
                self._gardes.popitem(last=False)
            return garde

    def _lire(self, chemin: Path) -> list[dict[str, Any]]:
        garde = self._registre(chemin)
        with garde.verrou:
            try:
                with chemin.open("rb") as flux:
                    return self._suivre(flux, garde)
            except OSError:
                garde.entrees, garde.octets, garde.empreinte = [], 0, b""
                return []

    def _suivre(self, flux: Any, garde: _Registre) -> list[dict[str, Any]]:
        flux.seek(garde.octets - len(garde.empreinte))
        if flux.read(len(garde.empreinte)) != garde.empreinte:
            garde.entrees, garde.octets, garde.empreinte = [], 0, b""
            flux.seek(0)
        for brute in flux:
            e = _entree_montree(
                brute.decode("utf-8", errors="replace"),
                allegee=True,
                filtrer=self._filtrer,
                sous_agents=self._sous_agents,
            )
            if not brute.endswith(b"\n"):
                # Une ligne sans fin est peut-être en cours d'écriture : on la
                # montre si elle se lit, sans la tenir pour acquise.
                return [*garde.entrees, e] if e is not None else list(garde.entrees)
            garde.octets += len(brute)
            garde.empreinte = (garde.empreinte + brute[-self._EMPREINTE :])[-self._EMPREINTE :]
            if e is not None:
                garde.entrees.append(e)
        return list(garde.entrees)


def a_absorber(
    chemin: Path, depuis: int, connus: set[str] | None = None
) -> tuple[list[dict[str, Any]], int]:
    """Ce qui a été écrit ailleurs et qu'on n'a pas, et où l'on en est.

    Le critère est le `uuid`, pas la provenance. On avait d'abord repris les
    seules entrées estampillées d'un autre point d'entrée que le nôtre — ce qui
    marchait pour ce que VS Code tape, mais laissait dehors trente-sept entrées
    de nos propres tours, que notre harnais ne consigne pas ligne à ligne. Le
    `uuid` les attrape toutes sans jamais rien reprendre deux fois.

    Une entrée sans `uuid` n'est pas reprise : on ne saurait pas la reconnaître
    au passage suivant, et un doublon ne se retire plus d'un journal qui ne fait
    qu'ajouter.

    On repart de l'octet où l'on s'était arrêté. Si le fichier a rétréci, c'est
    qu'il a été réécrit sous nos pieds : on repart du début plutôt que de lire
    au milieu d'une ligne.
    """
    if not chemin.is_file():
        return [], depuis
    try:
        taille = chemin.stat().st_size
    except OSError:
        return [], depuis
    debut = 0 if taille < depuis else depuis
    deja = connus or set()
    retenues: list[dict[str, Any]] = []
    vus: set[str] = set()
    try:
        with chemin.open(encoding="utf-8", errors="replace") as flux:
            flux.seek(debut)
            for ligne in flux:
                ligne = ligne.strip()
                if not ligne.startswith("{"):
                    continue
                try:
                    e = json.loads(ligne)
                except json.JSONDecodeError:
                    continue
                if not isinstance(e, dict) or e.get("type") not in TYPES_MONTRES:
                    continue
                if est_d_un_sous_agent(e):
                    continue
                uid = str(e.get("uuid") or "")
                if not uid or uid in deja or uid in vus:
                    continue
                if e.get("type") == "user" and est_machinal(texte_dune_entree(e)):
                    continue
                vus.add(uid)
                retenues.append(e)
    except OSError:
        return [], depuis
    return retenues, taille


def uuids_connus(chemin: Path) -> set[str]:
    """Les entrées que notre cahier porte déjà."""
    return {
        str(e.get("uuid"))
        for e in _entrees(chemin)
        if e.get("uuid")
    }


def paroles_humaines(entrees: list[dict[str, Any]]) -> int:
    """Combien de fois quelqu'un a pris la parole.

    Ni les retours d'outils, ni le machinal : ce qu'on compte doit être ce que
    le lecteur voit, sans quoi le nombre affiché ment sur le fil.
    """
    n = 0
    for e in entrees:
        if e.get("type") != "user":
            continue
        contenu = (e.get("message") or {}).get("content")
        if isinstance(contenu, list) and any(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in contenu
        ):
            continue
        texte = normaliser(texte_dune_entree(e))
        if texte and not texte.startswith(REPERE_D_ARRET):
            n += 1
    return n
