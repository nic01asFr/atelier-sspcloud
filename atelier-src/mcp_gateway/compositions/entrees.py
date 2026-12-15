"""Le contrôle des valeurs d'entrée contre un schéma : un sous-ensemble de JSON Schema.

Partagé par l'exécution des compositions et le lancement d'un agent paramétré
(docs/vision/agents-parametres.md, §4.1). Aucune dépendance : seuls les
mots-clés dont on se sert sont pris en charge, et un schéma sans `properties`
accepte tout, ce qui laisse les compositions anciennes telles qu'elles étaient.
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class EntreesInvalides(ValueError):
    """Des valeurs qui ne collent pas au schéma ; `ecarts` les dit toutes."""

    def __init__(self, ecarts: list[str]) -> None:
        self.ecarts = list(ecarts)
        super().__init__("valeurs refusées : " + " ; ".join(self.ecarts))


def _est_du_type(valeur: Any, attendu: str) -> bool:
    # `bool` est un `int` en Python : un booléen n'est ni un entier ni un nombre.
    if attendu == "string":
        return isinstance(valeur, str)
    if attendu == "integer":
        return isinstance(valeur, int) and not isinstance(valeur, bool)
    if attendu == "number":
        return isinstance(valeur, (int, float)) and not isinstance(valeur, bool)
    if attendu == "boolean":
        return isinstance(valeur, bool)
    if attendu == "array":
        return isinstance(valeur, list)
    if attendu == "object":
        return isinstance(valeur, dict)
    return True


def _date_valide(texte: str) -> bool:
    if not _DATE.fullmatch(texte):
        return False
    try:
        _dt.date.fromisoformat(texte)
    except ValueError:
        return False
    return True


def _nombre_ecrit(valeur: Any, attendu: Any) -> Any:
    """« 16 » pour un entier : le nombre, si le texte en est un ; sinon la valeur telle quelle."""
    if not isinstance(valeur, str) or attendu not in ("integer", "number"):
        return valeur
    try:
        return int(valeur.strip()) if attendu == "integer" else float(valeur.strip())
    except ValueError:
        return valeur


def _ecarts_de(nom: str, regle: dict[str, Any], valeur: Any, *, strict: bool = True) -> tuple[list[str], Any]:
    """Les écarts d'une valeur à sa règle, et la valeur retenue.

    `strict` (un agent) : le motif couvre toute la valeur, et « 16 » n'est pas
    un entier. Sinon (une composition, JSON Schema ordinaire) : le motif se
    cherche dans la valeur, et un nombre écrit en texte est lu comme nombre.
    """
    attendu = regle.get("type")
    if not strict:
        valeur = _nombre_ecrit(valeur, attendu)
    if isinstance(attendu, str) and not _est_du_type(valeur, attendu):
        return [f"« {nom} » doit être de type {attendu}"], valeur
    ecarts: list[str] = []
    if "enum" in regle and valeur not in regle["enum"]:
        ecarts.append(f"« {nom} » doit valoir l'une de : {', '.join(map(str, regle['enum']))}")
    if isinstance(valeur, str):
        motif = regle.get("pattern")
        trouve = re.fullmatch if strict else re.search
        if isinstance(motif, str) and trouve(motif, valeur) is None:
            ecarts.append(f"« {nom} » ne suit pas la forme {motif}")
        if regle.get("format") == "date" and not _date_valide(valeur):
            ecarts.append(f"« {nom} » doit être une date AAAA-MM-JJ")
        if isinstance(regle.get("maxLength"), int) and len(valeur) > regle["maxLength"]:
            ecarts.append(f"« {nom} » dépasse {regle['maxLength']} caractères")
        if isinstance(regle.get("minLength"), int) and len(valeur) < regle["minLength"]:
            ecarts.append(f"« {nom} » fait moins de {regle['minLength']} caractères")
    if _est_du_type(valeur, "number"):
        if isinstance(regle.get("minimum"), (int, float)) and valeur < regle["minimum"]:
            ecarts.append(f"« {nom} » doit valoir au moins {regle['minimum']}")
        if isinstance(regle.get("maximum"), (int, float)) and valeur > regle["maximum"]:
            ecarts.append(f"« {nom} » doit valoir au plus {regle['maximum']}")
    return ecarts, valeur


def valider_les_entrees(
    schema: dict[str, Any], valeurs: Any, *, inconnus_refuses: bool = False, strict: bool = False
) -> dict[str, Any]:
    """Les valeurs, `default` appliqués ; sinon `EntreesInvalides` avec tous les écarts."""
    if valeurs is None:
        valeurs = {}
    if not isinstance(valeurs, dict):
        raise EntreesInvalides(["les valeurs doivent former un objet"])
    proprietes = (schema or {}).get("properties") or {}
    if not isinstance(proprietes, dict):
        proprietes = {}
    refuser = inconnus_refuses or (schema or {}).get("additionalProperties") is False
    if not proprietes:
        # Aucun paramètre déclaré : tout passe, sauf si les inconnus sont refusés.
        if refuser and valeurs:
            raise EntreesInvalides([f"« {nom} » n'est pas un paramètre attendu" for nom in valeurs])
        return dict(valeurs)
    ecarts: list[str] = []
    sortie = dict(valeurs)
    for nom in (schema.get("required") or []):
        if nom not in valeurs and "default" not in (proprietes.get(nom) or {}):
            ecarts.append(f"« {nom} » est obligatoire")
    for nom, valeur in valeurs.items():
        regle = proprietes.get(nom)
        if regle is None:
            if refuser:
                ecarts.append(f"« {nom} » n'est pas un paramètre attendu")
            continue
        trouves, sortie[nom] = _ecarts_de(nom, regle if isinstance(regle, dict) else {}, valeur, strict=strict)
        ecarts.extend(trouves)
    for nom, regle in proprietes.items():
        if nom not in sortie and isinstance(regle, dict) and "default" in regle:
            sortie[nom] = regle["default"]
    if ecarts:
        raise EntreesInvalides(ecarts)
    return sortie
