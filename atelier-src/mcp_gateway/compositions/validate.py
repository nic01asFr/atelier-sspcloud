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

from mcp_gateway.compositions.executor import CompositionDefinition, CompositionStep, agent_de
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


def _references(step: CompositionStep, proprietes: dict[str, Any], anterieures: set[str]) -> list[str]:
    problemes: list[str] = []
    for expression in expressions_de(step.to_dict()):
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
            if ref.nom != "_now":
                problemes.append(
                    f"Référence {texte} : « {ref.nom} » n'existe que dans une boucle (foreach)"
                )
        elif etape_visee(ref.nom, anterieures) is None:
            problemes.append(f"Référence {texte} : étape « {ref.nom} » inconnue ou ordre invalide")
    return problemes
