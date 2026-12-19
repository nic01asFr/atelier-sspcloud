"""La validation d'une composition, la même sur tous les chemins qui l'écrivent.

Deux niveaux :

- l'écriture (création, modification, enregistrement par un agent) refuse ce qui
  ne pourra jamais s'exécuter : structure fausse, référence vers une entrée non
  déclarée ou vers une étape qui n'a pas encore eu lieu, délai absurde ;
- la promotion y ajoute ce qui rend une composition publiable comme outil : un
  nom d'identifiant, des entrées requises déclarées, des outils connus.

Une composition qui passe l'écriture peut rester un brouillon lisible
(« Cadrage d'étude ») ; elle ne devient un outil qu'une fois le nom corrigé.
"""

from __future__ import annotations

import re
from typing import Any

from mcp_gateway.compositions.conditions import chemins_de, problemes_de
from mcp_gateway.compositions.executor import CompositionDefinition, CompositionStep, agent_de, condition_de
from mcp_gateway.compositions.refs import ReferenceInvalide, analyser, etape_visee, expressions_de
from mcp_gateway.compositions.ressources import problemes_de_mobilisation


class DefinitionRefusee(ValueError):
    """Une définition refusée, avec tous ses écarts : on les corrige d'un coup, pas un par essai.

    C'est une `ValueError` : les routes qui répondent 400 sur celle-ci
    continuent de le faire sans rien changer.
    """

    def __init__(self, problemes: list[str], prefixe: str = "") -> None:
        self.problemes = list(problemes)
        super().__init__(prefixe + "; ".join(self.problemes))


def valider_pour_ecriture(definition: CompositionDefinition) -> None:
    """Lève `DefinitionRefusee` si la définition ne pourra pas s'exécuter."""
    problemes = problemes_d_ecriture(definition)
    if problemes:
        raise DefinitionRefusee(problemes)


def problemes_d_ecriture(definition: CompositionDefinition) -> list[str]:
    problemes: list[str] = []
    try:
        if definition.has_suspending_steps():
            definition.validate_durable()
        else:
            definition.validate_sync()
    except ValueError as exc:
        problemes.append(str(exc))

    proprietes = (definition.input_schema or {}).get("properties") or {}
    for i, step in enumerate(definition.steps):
        problemes.extend(_delai(step))
        if step.type == "approval" and "allowed_roles" in (step.approval or {}):
            problemes.append(
                f"Étape « {step.step_id} » : allowed_roles n'existe plus, "
                "écrivez approval.reponse_par (« personne » ou « personne_ou_agent »)"
            )
        problemes.extend(f"Étape « {step.step_id} » : {p}" for p in problemes_de_mobilisation(step._raw))
        anterieures = {s.step_id for s in definition.steps[:i]}
        problemes.extend(_conditions(step, proprietes, anterieures))
        problemes.extend(_references(step, proprietes, anterieures))
    return problemes


def problemes_de_promotion(definition: CompositionDefinition) -> list[str]:
    """Ce qui empêche de publier la composition comme outil (l'écriture comprise)."""
    problemes: list[str] = []

    if not definition.name.strip():
        problemes.append("Nom de composition requis")
    elif not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", definition.name):
        problemes.append("Nom : identifiant alphanumérique (ex. deploy_garde)")

    proprietes = (definition.input_schema or {}).get("properties") or {}
    for cle in (definition.input_schema or {}).get("required") or []:
        if cle not in proprietes:
            problemes.append(f"Entrée requise « {cle} » absente du schéma")

    for step in definition.steps:
        if step.type == "tool" and (not step.tool or step.tool.endswith("__unavailable")):
            libelle = step._raw.get("label") or step.step_id
            problemes.append(f"Étape « {libelle} » : outil MCP requis")
        elif step.type == "elicit":
            if not str((step.elicit or {}).get("message", "")).strip():
                problemes.append(f"Étape « {step.step_id} » : message elicit requis")
        elif step.type == "approval":
            if not str((step.approval or {}).get("message", "")).strip():
                problemes.append(f"Étape « {step.step_id} » : message approval requis")
        elif step.type == "agent":
            if not agent_de(step):
                problemes.append(f"Étape « {step.step_id} » : agent requis")
        elif step.type == "wait_until":
            attente = step.wait_until or {}
            if not (attente.get("wait_seconds") or attente.get("resume_at") or attente.get("until") or attente.get("poll")):
                problemes.append(f"Étape « {step.step_id} » : durée wait_until requise")

    # Les écarts propres à l'écriture viennent après : un nom à corriger se lit avant une référence.
    for probleme in problemes_d_ecriture(definition):
        if probleme not in problemes:
            problemes.append(probleme)
    return problemes


# Nom historique, gardé : `service.py` et les appelants extérieurs l'importent.
validate_for_promotion = problemes_de_promotion


def _delai(step: CompositionStep) -> list[str]:
    delai = step.timeout_seconds
    if delai is None:
        return []
    if isinstance(delai, bool) or not isinstance(delai, (int, float)) or delai <= 0:
        return [f"Étape « {step.step_id} » : timeout_seconds doit être un nombre de secondes positif"]
    return []


def _conditions(step: CompositionStep, proprietes: dict[str, Any], anterieures: set[str]) -> list[str]:
    """Le `when` d'une étape ne lit que ce qui existera : une entrée déclarée, ou une étape antérieure."""
    quand = condition_de(step)
    if quand is None:
        return []
    prefixe = f"Étape « {step.step_id} » : when : "
    mal_ecrites = problemes_de(quand)
    if mal_ecrites:
        return [prefixe + p for p in mal_ecrites]
    if any(True for _ in expressions_de(quand)):
        return [prefixe + "les valeurs d'une condition sont des constantes : une référence ${…} n'y est pas lue"]
    problemes: list[str] = []
    for chemin in chemins_de(quand):
        tete = re.match(r"[\w-]+", chemin.strip())
        nom = tete.group(0) if tete else ""
        if nom == "input":
            suite = re.match(r"input\.([\w-]+)", chemin.strip())
            if suite and suite.group(1) not in proprietes:
                problemes.append(prefixe + f"entrée « {suite.group(1)} » non déclarée")
        elif etape_visee(nom, anterieures) is None:
            problemes.append(
                prefixe + f"le chemin « {chemin} » vise « {nom} », qui n'est ni « input » ni une étape antérieure"
            )
    return problemes


def _references(step: CompositionStep, proprietes: dict[str, Any], anterieures: set[str]) -> list[str]:
    bloc = step._raw.get("foreach") if step.type == "foreach" else None
    if isinstance(bloc, dict):
        # `items` se lit avant la boucle ; seul `do` s'exécute pour chaque élément, avec ses variables.
        hors_de_la_boucle = {**step.to_dict(), "foreach": {k: v for k, v in bloc.items() if k != "do"}}
        zones = [(hors_de_la_boucle, False), (bloc.get("do"), True)]
    else:
        zones = [(step.to_dict(), False)]
    problemes: list[str] = []
    for valeur, dans_la_boucle in zones:
        problemes.extend(_references_d_une_zone(step, valeur, proprietes, anterieures, dans_la_boucle))
    return problemes


# Ce que « pour chaque » met à la disposition de son `do` ; `_parent` n'existe nulle part.
_VARIABLES_DE_BOUCLE = ("_item", "_index", "_root")


def _references_d_une_zone(
    step: CompositionStep, valeur: Any, proprietes: dict[str, Any], anterieures: set[str], dans_la_boucle: bool
) -> list[str]:
    problemes: list[str] = []
    for expression in expressions_de(valeur):
        try:
            ref = analyser(expression)
        except ReferenceInvalide as exc:
            problemes.append(f"Étape « {step.step_id} » : {exc}")
            continue
        texte = f"${{{expression.strip()}}}"
        if ref.racine == "input":
            if ref.chemin and isinstance(ref.chemin[0], str) and ref.chemin[0] not in proprietes:
                problemes.append(f"Référence {texte} : entrée « {ref.chemin[0]} » non déclarée")
        elif ref.racine == "variable":
            if ref.nom == "_now" or (dans_la_boucle and ref.nom in _VARIABLES_DE_BOUCLE):
                continue
            if ref.nom == "_parent":
                problemes.append(
                    f"Référence {texte} : « _parent » n'existe pas dans « pour chaque » "
                    "(${_root} donne la liste entière)"
                )
            else:
                problemes.append(
                    f"Référence {texte} : « {ref.nom} » n'existe que dans une boucle (foreach), "
                    "et seulement dans son « do »"
                )
        elif etape_visee(ref.nom, anterieures) is None:
            problemes.append(f"Référence {texte} : étape « {ref.nom} » inconnue ou ordre invalide")
    return problemes
