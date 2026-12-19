"""Les références `${…}` d'une composition : un seul analyseur, deux usages.

Il résout une valeur à l'exécution et relève les références d'une définition à
l'enregistrement, de sorte que ce que le contrôle accepte est exactement ce que
l'exécution sait lire.

Grammaire d'une référence (l'espace autour est toléré) :

    ${input.a.b}            une entrée, chemin imbriqué permis
    ${etape.chemin}         le résultat d'une étape (le préfixe `step_` reste accepté)
    ${x.liste[0]}  ${x.liste.0}   un élément d'une liste
    ${x.liste[*].nom}       le même champ de chaque élément (un joker aplatit d'un niveau)
    ${_item} ${_index} ${_parent} ${_root}   dans une boucle
    ${_now}                 l'heure, ISO 8601 UTC
    ${ref ?? valeur}        repli si la référence est absente ou nulle (littéral JSON, sinon texte)
    $${…}                   un `${…}` littéral

Une référence qui occupe toute la valeur garde son type ; au milieu d'un texte
elle devient du texte. Une référence qui ne mène nulle part est une erreur qui la
nomme : la rendre vide laisserait l'étape suivante travailler sur rien.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterator, Mapping


class ReferenceInvalide(ValueError):
    """La référence est mal écrite."""


class ReferenceIntrouvable(ValueError):
    """La référence est bien écrite, mais ne mène à aucune valeur."""

    def __init__(self, ref: str, raison: str) -> None:
        self.ref = ref
        self.raison = raison
        super().__init__(f"Référence ${{{ref}}} introuvable : {raison}")


class _Joker:
    def __repr__(self) -> str:
        return "[*]"


JOKER = _Joker()

_VARIABLES = ("_item", "_index", "_parent", "_root", "_now")
_TETE = re.compile(r"[A-Za-z_][\w-]*")
_SEGMENT = re.compile(r"\.(?P<cle>[\w-]+)|\[(?P<index>\d+)\]|\[(?P<joker>\*)\]")
# `$${` est un `${` littéral ; sinon, une référence jusqu'à la première `}`.
_MOTIF = re.compile(r"\$\$\{|\$\{([^}]*)\}")


@dataclass(frozen=True)
class Reference:
    texte: str
    racine: str  # « input », « etape » ou « variable »
    nom: str  # « input », l'identifiant d'étape tel qu'écrit, ou « _item »…
    chemin: tuple[Any, ...]  # des clés (str), des index (int) et JOKER
    a_repli: bool = False
    repli: Any = None


def analyser(brut: str) -> Reference:
    """Lit une référence, sans le `${` ni le `}`."""
    corps, separateur, repli_brut = brut.partition("??")
    corps = corps.strip()
    tete = _TETE.match(corps)
    if not tete:
        raise ReferenceInvalide(f"Référence « {brut.strip()} » mal écrite : elle doit commencer par un nom.")
    chemin: list[Any] = []
    position = tete.end()
    while position < len(corps):
        segment = _SEGMENT.match(corps, position)
        if not segment:
            raise ReferenceInvalide(
                f"Référence « {corps} » mal écrite : « {corps[position:]} » n'est pas un chemin valide."
            )
        if segment.group("cle") is not None:
            chemin.append(segment.group("cle"))
        elif segment.group("index") is not None:
            chemin.append(int(segment.group("index")))
        else:
            chemin.append(JOKER)
        position = segment.end()

    nom = tete.group(0)
    racine = "input" if nom == "input" else "variable" if nom in _VARIABLES else "etape"

    a_repli = bool(separateur)
    repli: Any = None
    if a_repli:
        texte_repli = repli_brut.strip()
        if not texte_repli:
            raise ReferenceInvalide(f"Référence « {brut.strip()} » mal écrite : le repli après « ?? » est vide.")
        try:
            repli = json.loads(texte_repli)
        except json.JSONDecodeError:
            repli = texte_repli
    return Reference(corps, racine, nom, tuple(chemin), a_repli, repli)


def expressions_de(valeur: Any) -> Iterator[str]:
    """Le contenu de chaque `${…}` d'une valeur, structures imbriquées comprises (échappements exclus)."""
    if isinstance(valeur, str):
        for trouve in _MOTIF.finditer(valeur):
            if trouve.group(1) is not None:
                yield trouve.group(1)
    elif isinstance(valeur, Mapping):
        for v in valeur.values():
            yield from expressions_de(v)
    elif isinstance(valeur, (list, tuple)):
        for v in valeur:
            yield from expressions_de(v)


def references_de(valeur: Any) -> list[Reference]:
    """Les références d'une valeur ; `ReferenceInvalide` si l'une est mal écrite."""
    return [analyser(expression) for expression in expressions_de(valeur)]


def etape_visee(nom: str, identifiants: Any) -> str | None:
    """L'étape que désigne `nom` parmi `identifiants` : tel quel, ou sans le préfixe `step_`."""
    if nom in identifiants:
        return nom
    if nom.startswith("step_") and nom[5:] in identifiants:
        return nom[5:]
    return None


def resolve_value(
    value: Any,
    inputs: Mapping[str, Any],
    step_results: Mapping[str, Any],
    scope: Mapping[str, Any] | None = None,
) -> Any:
    """Remplace les références d'une valeur (texte, liste, dictionnaire imbriqués)."""
    if isinstance(value, str):
        return _resoudre_texte(value, inputs, step_results, scope or {})
    if isinstance(value, list):
        return [resolve_value(v, inputs, step_results, scope) for v in value]
    if isinstance(value, dict):
        return {k: resolve_value(v, inputs, step_results, scope) for k, v in value.items()}
    return value


def _resoudre_texte(
    texte: str, inputs: Mapping[str, Any], etapes: Mapping[str, Any], scope: Mapping[str, Any]
) -> Any:
    if "${" not in texte:
        return texte
    entiere = _MOTIF.fullmatch(texte)
    if entiere and entiere.group(1) is not None:
        return _evaluer(entiere.group(1), inputs, etapes, scope)

    def remplacer(trouve: re.Match[str]) -> str:
        if trouve.group(1) is None:
            return "${"
        return _en_texte(_evaluer(trouve.group(1), inputs, etapes, scope))

    return _MOTIF.sub(remplacer, texte)


def _en_texte(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, str):
        return valeur
    return json.dumps(valeur, ensure_ascii=False)


def _evaluer(
    expression: str, inputs: Mapping[str, Any], etapes: Mapping[str, Any], scope: Mapping[str, Any]
) -> Any:
    ref = analyser(expression)
    try:
        valeur = _valeur(ref, inputs, etapes, scope)
    except ReferenceIntrouvable:
        if ref.a_repli:
            return ref.repli
        raise
    if valeur is None and ref.a_repli:
        return ref.repli
    return valeur


def _valeur(
    ref: Reference, inputs: Mapping[str, Any], etapes: Mapping[str, Any], scope: Mapping[str, Any]
) -> Any:
    if ref.racine == "input":
        racine: Any = inputs
    elif ref.racine == "variable":
        if ref.nom == "_now":
            racine = scope.get("_now") or datetime.now(timezone.utc).isoformat()
        elif ref.nom in scope:
            racine = scope[ref.nom]
        else:
            raise ReferenceIntrouvable(
                ref.texte, f"« {ref.nom} » n'existe que dans une boucle « pour chaque »."
            )
    else:
        identifiant = etape_visee(ref.nom, etapes)
        if identifiant is None:
            raise ReferenceIntrouvable(
                ref.texte,
                f"l'étape « {ref.nom} » n'a pas de résultat (inconnue, pas encore exécutée, ignorée par sa condition « when », ou en échec).",
            )
        racine = etapes[identifiant]
    return _parcourir(racine, ref.chemin, ref)


def _parcourir(courant: Any, chemin: tuple[Any, ...], ref: Reference) -> Any:
    for i, segment in enumerate(chemin):
        if segment is JOKER:
            if not isinstance(courant, list):
                raise ReferenceIntrouvable(
                    ref.texte, f"« [*] » demande une liste, et la valeur est {decrire(courant)}."
                )
            reste = chemin[i + 1 :]
            sorties: list[Any] = []
            for k, element in enumerate(courant):
                try:
                    sorties.append(_parcourir(element, reste, ref))
                except ReferenceIntrouvable as exc:
                    raise ReferenceIntrouvable(ref.texte, f"élément [{k}] : {exc.raison}") from None
            if JOKER in reste:
                return [x for sortie in sorties for x in sortie]
            return sorties
        if isinstance(segment, int):
            courant = _element(courant, segment, ref)
        elif isinstance(courant, dict):
            if segment not in courant:
                raise ReferenceIntrouvable(ref.texte, f"« {segment} » est absent.")
            courant = courant[segment]
        elif isinstance(courant, list) and segment.isdigit():
            courant = _element(courant, int(segment), ref)
        else:
            raise ReferenceIntrouvable(
                ref.texte, f"« {segment} » est introuvable : la valeur est {decrire(courant)}."
            )
    return courant


def _element(courant: Any, index: int, ref: Reference) -> Any:
    if not isinstance(courant, list):
        raise ReferenceIntrouvable(
            ref.texte, f"[{index}] demande une liste, et la valeur est {decrire(courant)}."
        )
    if index >= len(courant):
        raise ReferenceIntrouvable(ref.texte, f"[{index}] est hors de la liste ({len(courant)} éléments).")
    return courant[index]


def decrire(valeur: Any) -> str:
    if valeur is None:
        return "nulle"
    return {
        dict: "un objet",
        list: "une liste",
        str: "un texte",
        bool: "un booléen",
        int: "un nombre",
        float: "un nombre",
    }.get(type(valeur), "d'un autre type")
