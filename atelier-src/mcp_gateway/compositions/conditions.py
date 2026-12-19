"""Les conditions d'une composition : un chemin, un opérateur, une valeur.

    {"path": "structured.state", "in": ["done", "succeeded"]}
    {"not": {"path": "structured.score", "lt": 0.7}}

Servent à `done_when` et `failed_when` d'une attente par interrogation, et au
`when` des étapes. Pas de logique plus riche : au-delà, on écrit une
sous-composition ou on délègue à un agent.

Une valeur absente ne lève rien : on interroge souvent un statut avant qu'il
porte le champ attendu, et « pas encore » n'est pas une erreur. La condition
est alors fausse, sauf pour `exists`.
"""

from __future__ import annotations

import re
from typing import Any

OPERATEURS_COMPARAISON = ("lt", "lte", "gt", "gte")
OPERATEURS = ("equals", "in", "exists", *OPERATEURS_COMPARAISON)

_SEGMENT = re.compile(r"\.?(?P<cle>[\w-]+)|\[(?P<index>\d+)\]")
_ABSENT = object()


class ConditionInvalide(ValueError):
    """Une condition qui ne peut pas être évaluée : elle est mal écrite."""


def problemes_de(condition: Any) -> list[str]:
    """Ce qui rend une condition inutilisable ; liste vide si elle est correcte."""
    if not isinstance(condition, dict):
        return ["la condition doit être un objet"]
    if "not" in condition:
        if len(condition) != 1:
            return ["« not » s'écrit seul : {\"not\": {condition}}"]
        interne = condition["not"]
        if not isinstance(interne, dict):
            return ["« not » attend une condition (un objet)"]
        return problemes_de(interne)

    problemes: list[str] = []
    chemin = condition.get("path")
    if not isinstance(chemin, str) or not chemin.strip():
        problemes.append("la condition demande un chemin (« path »)")
    elif _decouper(chemin) is None:
        problemes.append(f"chemin illisible : « {chemin} »")

    autres = [cle for cle in condition if cle != "path"]
    inconnus = [cle for cle in autres if cle not in OPERATEURS]
    for cle in inconnus:
        problemes.append(f"opérateur inconnu : « {cle} » (permis : {', '.join(OPERATEURS)}, not)")
    connus = [cle for cle in autres if cle in OPERATEURS]
    if not autres:
        problemes.append(f"la condition demande un opérateur ({', '.join(OPERATEURS)}, not)")
    elif len(connus) > 1:
        problemes.append("un seul opérateur par condition : " + ", ".join(connus))
    for cle in connus[:1]:
        valeur = condition[cle]
        if cle == "in" and not isinstance(valeur, list):
            problemes.append("« in » attend une liste")
        if cle == "exists" and not isinstance(valeur, bool):
            problemes.append("« exists » attend un booléen")
        if cle in OPERATEURS_COMPARAISON and not _est_nombre(valeur):
            problemes.append(f"« {cle} » attend un nombre")
    return problemes


def chemins_de(condition: Any) -> list[str]:
    """Les chemins qu'une condition lit, `not` compris : de quoi contrôler à l'écriture qu'ils mènent quelque part."""
    if not isinstance(condition, dict):
        return []
    if "not" in condition:
        return chemins_de(condition["not"])
    chemin = condition.get("path")
    return [chemin] if isinstance(chemin, str) else []


def evaluer(condition: Any, racine: Any) -> bool:
    """Vrai si la condition tient pour cette valeur ; `ConditionInvalide` si elle est mal écrite."""
    problemes = problemes_de(condition)
    if problemes:
        raise ConditionInvalide("; ".join(problemes))
    return _evaluer(condition, racine)


def _evaluer(condition: dict[str, Any], racine: Any) -> bool:
    if "not" in condition:
        return not _evaluer(condition["not"], racine)
    valeur = _lire(racine, str(condition["path"]))
    if "exists" in condition:
        return (valeur is not _ABSENT) is bool(condition["exists"])
    if valeur is _ABSENT:
        return False
    if "equals" in condition:
        return valeur == condition["equals"] and isinstance(valeur, bool) == isinstance(condition["equals"], bool)
    if "in" in condition:
        return any(
            valeur == autre and isinstance(valeur, bool) == isinstance(autre, bool)
            for autre in condition["in"]
        )
    if not _est_nombre(valeur):
        return False
    for operateur, comparer in (
        ("lt", lambda a, b: a < b),
        ("lte", lambda a, b: a <= b),
        ("gt", lambda a, b: a > b),
        ("gte", lambda a, b: a >= b),
    ):
        if operateur in condition:
            return comparer(valeur, condition[operateur])
    return False


def _est_nombre(valeur: Any) -> bool:
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)


def _decouper(chemin: str) -> list[str | int] | None:
    segments: list[str | int] = []
    position = 0
    texte = chemin.strip()
    while position < len(texte):
        trouve = _SEGMENT.match(texte, position)
        if trouve is None:
            return None
        segments.append(trouve.group("cle") if trouve.group("cle") is not None else int(trouve.group("index")))
        position = trouve.end()
    return segments or None


def _lire(racine: Any, chemin: str) -> Any:
    courant = racine
    for segment in _decouper(chemin) or []:
        if isinstance(segment, int):
            if not isinstance(courant, list) or segment >= len(courant):
                return _ABSENT
            courant = courant[segment]
        else:
            if not isinstance(courant, dict) or segment not in courant:
                return _ABSENT
            courant = courant[segment]
    return courant
