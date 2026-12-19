from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Awaitable

from mcp_gateway.compositions.conditions import ConditionInvalide, evaluer, problemes_de
from mcp_gateway.compositions.refs import decrire, resolve_value
from mcp_gateway.compositions.ressources import mobilise

# `foreach` est un enchaînement d'appels d'outils, sans attente : il tient dans le même moteur qu'un `tool`.
SYNC_STEP_TYPES = {"tool", "foreach"}
# Qui peut répondre à une approbation : la personne seule (défaut), ou aussi un agent.
REPONSE_PAR = ("personne", "personne_ou_agent")
REPONSE_PAR_DEFAUT = "personne"
DURABLE_STEP_TYPES = {"tool", "elicit", "wait_until", "approval", "agent", "foreach", "subcomposition"}
SUSPENDING_STEP_TYPES = {"elicit", "wait_until", "wait_callback", "approval", "subcomposition", "agent"}
# « Pour chaque » : plafond dur d'éléments (au-delà, refus et non troncature), appels simultanés, et conduite en cas d'échec.
FOREACH_MAX_ITEMS = 50
FOREACH_CONCURRENCE_MAX = 10
FOREACH_SI_ERREUR = ("stop", "continue")
# Une composition lance une composition, qui en lance une autre : au plus cinq niveaux sous la première.
PROFONDEUR_MAX = 5
# Les états d'un lancement de l'Atelier après lesquels il ne jouera plus rien.
ETATS_FINAUX_D_AGENT = {"fini", "echec", "delai", "arrete", "interrompu"}


def _sans_bruit_http(detail: str) -> str:
    """Élague ce qu'une erreur HTTP transporte pour le développeur.

    Les clients HTTP ajoutent un renvoi vers la documentation du code de
    statut, et répètent l'URL appelée. Affiché à quelqu'un qui veut savoir
    pourquoi son analyse n'a pas tourné, ce contexte noie la cause.
    """
    texte = re.split(r"\s*For more information check:", detail, maxsplit=1)[0]
    texte = re.sub(r"\s*for url '[^']*'", "", texte)
    texte = re.sub(r"^Upstream error:\s*", "", texte.strip())
    return texte.strip() or detail.strip()


class ArretDemande(Exception):
    """Le run a été annulé pendant l'étape : on ne part pas sur l'élément suivant."""


class StepFailed(Exception):
    """Un outil a répondu qu'il avait échoué (isError), sans lever d'exception."""

    def __init__(self, step_id: str, tool: str | None, detail: str) -> None:
        self.step_id = step_id
        self.tool = tool
        self.detail = (detail or "").strip()
        shown = _sans_bruit_http(self.detail)[:300] or "sans détail"
        super().__init__(f"Étape « {step_id} » ({tool or 'outil inconnu'}) : {shown}")


@dataclass
class CompositionStep:
    step_id: str
    type: str = "tool"
    tool: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    optional: bool = False
    timeout_seconds: int | None = None
    elicit: dict[str, Any] | None = None
    wait_until: dict[str, Any] | None = None
    approval: dict[str, Any] | None = None
    _raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CompositionStep:
        step_id = raw.get("step_id") or raw.get("id")
        if not step_id:
            raise ValueError("step_id requis")
        return cls(
            step_id=str(step_id),
            type=str(raw.get("type", "tool")),
            tool=raw.get("tool"),
            parameters=dict(raw.get("parameters") or {}),
            optional=bool(raw.get("optional", False)),
            timeout_seconds=raw.get("timeout_seconds"),
            elicit=dict(raw["elicit"]) if raw.get("elicit") else None,
            wait_until=dict(raw["wait_until"]) if raw.get("wait_until") else None,
            approval=dict(raw["approval"]) if raw.get("approval") else None,
            _raw=dict(raw),
        )

    def to_dict(self) -> dict[str, Any]:
        out = dict(self._raw)
        out.update(
            {
                "step_id": self.step_id,
                "type": self.type,
                "tool": self.tool,
                "parameters": self.parameters,
                "optional": self.optional,
                "timeout_seconds": self.timeout_seconds,
            }
        )
        if self.elicit:
            out["elicit"] = self.elicit
        if self.wait_until:
            out["wait_until"] = self.wait_until
        if self.approval:
            out["approval"] = self.approval
        return out


@dataclass
class CompositionDefinition:
    name: str
    description: str = ""
    status: str = "temporary"
    input_schema: dict[str, Any] = field(default_factory=dict)
    steps: list[CompositionStep] = field(default_factory=list)
    # Pour une variante d'outil : l'empreinte du schéma de l'outil quand on l'a
    # réglé et les paramètres cachés (voir compositions/variantes.py).
    variant: dict[str, Any] | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CompositionDefinition:
        steps = [CompositionStep.from_dict(s) for s in raw.get("steps") or []]
        return cls(
            name=str(raw["name"]),
            description=str(raw.get("description") or ""),
            status=str(raw.get("status") or "temporary"),
            input_schema=dict(raw.get("input_schema") or {"type": "object", "properties": {}}),
            steps=steps,
            variant=dict(raw["variant"]) if isinstance(raw.get("variant"), dict) else None,
        )

    def to_dict(self) -> dict[str, Any]:
        sortie: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "status": self.status,
            "input_schema": self.input_schema,
            "steps": [s.to_dict() for s in self.steps],
        }
        if self.variant is not None:
            sortie["variant"] = self.variant
        return sortie

    def has_suspending_steps(self) -> bool:
        # Une étape qui mobilise un pod peut attendre (service qui dort, slot GPU pris).
        return any(s.type in SUSPENDING_STEP_TYPES or mobilise(s._raw) for s in self.steps)

    def is_tool_variant(self) -> bool:
        """Composition 1 étape tool sans suspension → variante personnalisée d'un outil."""
        if self.has_suspending_steps() or len(self.steps) != 1:
            return False
        step = self.steps[0]
        if step.type != "tool" or not step.tool:
            return False
        if str(step.tool).startswith("composition_"):
            return False
        # Une étape qui n'a lieu que sous condition n'est pas l'outil, simplement personnalisé.
        if condition_de(step) is not None:
            return False
        return True

    def source_tool(self) -> str | None:
        if not self.is_tool_variant():
            return None
        return str(self.steps[0].tool or "")

    def validate_sync(self) -> None:
        self._validate(allowed=SYNC_STEP_TYPES, label="sync v0.4")
        self._valider_les_blocs()

    def validate_durable(self) -> None:
        self._validate(allowed=DURABLE_STEP_TYPES, label="durable v0.5")
        self._valider_les_blocs()

    def _valider_les_blocs(self) -> None:
        for step in self.steps:
            if step.type == "elicit":
                _validate_elicit_config(step.elicit, step.step_id)
            if step.type == "wait_until":
                _validate_wait_until_config(step.wait_until, step.step_id)
            if step.type == "approval":
                _validate_approval_config(step.approval, step.step_id)
            if step.type == "foreach":
                _validate_foreach_config(step._raw.get("foreach"), step.step_id)
            if step.type == "subcomposition":
                _validate_subcomposition_config(step._raw.get("subcomposition"), step.step_id)

    def _validate(self, allowed: set[str], label: str) -> None:
        if not self.name.strip():
            raise ValueError("name requis")
        if not self.steps:
            raise ValueError("au moins un step requis")
        seen: set[str] = set()
        for step in self.steps:
            if step.step_id in seen:
                raise ValueError(f"step_id dupliqué: {step.step_id}")
            seen.add(step.step_id)
            if step.type not in allowed:
                raise ValueError(
                    f"step {step.step_id}: type '{step.type}' non supporté en {label} "
                    f"(types: {sorted(allowed)})"
                )
            if step.type == "tool" and not step.tool:
                raise ValueError(f"step {step.step_id}: tool requis")
            if step.type == "agent" and not agent_de(step):
                raise ValueError(f"step {step.step_id}: agent requis")


def _validate_elicit_config(elicit: dict[str, Any] | None, step_id: str) -> None:
    if not elicit or not isinstance(elicit, dict):
        raise ValueError(f"step {step_id}: bloc elicit requis")
    if not str(elicit.get("message", "")).strip():
        raise ValueError(f"step {step_id}: elicit.message requis")
    schema = elicit.get("schema")
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError(f"step {step_id}: elicit.schema object requis")


def _validate_wait_until_config(wait_until: dict[str, Any] | None, step_id: str) -> None:
    if not wait_until or not isinstance(wait_until, dict):
        raise ValueError(f"step {step_id}: bloc wait_until requis")
    echeances = [cle for cle in ("wait_seconds", "resume_at", "until") if wait_until.get(cle)]
    if "poll" in wait_until:
        if echeances:
            raise ValueError(
                f"step {step_id}: wait_until.poll ne se cumule pas avec {', '.join(echeances)}"
            )
        problemes = problemes_d_interrogation(wait_until["poll"])
        if problemes:
            raise ValueError(f"step {step_id}: wait_until.poll : " + "; ".join(problemes))
        return
    if not echeances:
        raise ValueError(f"step {step_id}: wait_seconds, resume_at, until ou poll requis")


# Les réglages d'une attente par interrogation, avec leurs valeurs par défaut.
SONDAGE_CHAQUE_S = 30
SONDAGE_DUREE_MAX_S = 3600
SONDAGE_ERREURS_MAX = 3


def problemes_d_interrogation(poll: Any) -> list[str]:
    """Ce qui rend l'interrogation d'un job inutilisable ; liste vide si elle est correcte."""
    if not isinstance(poll, dict):
        return ["« poll » doit être un objet"]
    problemes: list[str] = []
    if not isinstance(poll.get("tool"), str) or not poll["tool"].strip():
        problemes.append("« tool » (l'outil de statut) est requis")
    if "parameters" in poll and not isinstance(poll["parameters"], dict):
        problemes.append("« parameters » doit être un objet")
    if "done_when" not in poll:
        problemes.append("« done_when » (la condition de fin) est requis")
    else:
        problemes.extend(f"done_when : {p}" for p in problemes_de(poll["done_when"]))
    if poll.get("failed_when") is not None:
        problemes.extend(f"failed_when : {p}" for p in problemes_de(poll["failed_when"]))
    for cle, entier in (("every_seconds", False), ("max_seconds", False), ("max_errors", True)):
        if cle not in poll:
            continue
        valeur = poll[cle]
        bon = isinstance(valeur, (int, float)) and not isinstance(valeur, bool) and valeur > 0
        if bon and entier and int(valeur) != valeur:
            bon = False
        if not bon:
            problemes.append(f"« {cle} » doit être un nombre positif" + (" entier" if entier else ""))
    return problemes


def _entier_borne(valeur: Any, plus_petit: int, plus_grand: int) -> bool:
    return isinstance(valeur, int) and not isinstance(valeur, bool) and plus_petit <= valeur <= plus_grand


def _validate_foreach_config(foreach: Any, step_id: str) -> None:
    if not foreach or not isinstance(foreach, dict):
        raise ValueError(f"step {step_id}: bloc foreach requis")
    if foreach.get("items") in (None, ""):
        raise ValueError(f"step {step_id}: foreach.items requis (une liste, ou une référence à une liste)")
    faire = foreach.get("do")
    if not faire or not isinstance(faire, dict):
        raise ValueError(f"step {step_id}: foreach.do requis (un objet {{\"tool\": ..., \"parameters\": {{...}}}})")
    if faire.get("type", "tool") != "tool":
        raise ValueError(
            f"step {step_id}: foreach.do ne sait appeler qu'un outil (type « {faire.get('type')} » refusé)"
        )
    if not isinstance(faire.get("tool"), str) or not faire["tool"].strip():
        raise ValueError(f"step {step_id}: foreach.do.tool requis")
    if "parameters" in faire and not isinstance(faire["parameters"], dict):
        raise ValueError(f"step {step_id}: foreach.do.parameters doit être un objet")
    if "max_items" in foreach and not _entier_borne(foreach["max_items"], 1, FOREACH_MAX_ITEMS):
        raise ValueError(f"step {step_id}: foreach.max_items doit être un entier de 1 à {FOREACH_MAX_ITEMS}")
    if "concurrency" in foreach and not _entier_borne(foreach["concurrency"], 1, FOREACH_CONCURRENCE_MAX):
        raise ValueError(
            f"step {step_id}: foreach.concurrency doit être un entier de 1 à {FOREACH_CONCURRENCE_MAX}"
        )
    if "on_error" in foreach and foreach["on_error"] not in FOREACH_SI_ERREUR:
        raise ValueError(f"step {step_id}: foreach.on_error doit valoir « stop » ou « continue »")


def _validate_subcomposition_config(sous: Any, step_id: str) -> None:
    if not sous or not isinstance(sous, dict):
        raise ValueError(f"step {step_id}: bloc subcomposition requis")
    cible = sous.get("composition")
    if not isinstance(cible, str) or not cible.strip():
        raise ValueError(
            f"step {step_id}: subcomposition.composition requis (le nom ou l'identifiant de la composition à lancer)"
        )
    if "inputs" in sous and not isinstance(sous["inputs"], dict):
        raise ValueError(f"step {step_id}: subcomposition.inputs doit être un objet")


def condition_de(step: CompositionStep) -> dict[str, Any] | None:
    """La condition `when` d'une étape ; None si elle s'exécute toujours."""
    quand = step._raw.get("when")
    return quand if quand is not None else None


def _validate_approval_config(approval: dict[str, Any] | None, step_id: str) -> None:
    if not approval or not isinstance(approval, dict):
        raise ValueError(f"step {step_id}: bloc approval requis")
    if not str(approval.get("message", "")).strip():
        raise ValueError(f"step {step_id}: approval.message requis")
    reponse_par = approval.get("reponse_par", REPONSE_PAR_DEFAUT)
    if reponse_par not in REPONSE_PAR:
        raise ValueError(
            f"step {step_id}: approval.reponse_par doit valoir « personne » ou « personne_ou_agent » (reçu : {reponse_par!r})"
        )


def agent_de(step: CompositionStep) -> str:
    """L'identifiant de l'agent du Pilote qu'une étape `agent` lance ; vide sinon."""
    valeur = step._raw.get("agent")
    return valeur.strip() if isinstance(valeur, str) else ""


def tool_name_for_composition(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")
    return f"composition_{slug or 'unnamed'}"


ToolCaller = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
# Reçoit chaque fait d'un run : (genre, étape ou None, détail, durée en ms ou None).
Observateur = Callable[[str, str | None, dict[str, Any], int | None], None]
# Lance un agent du Pilote avec ses valeurs : rend {"lancement", "conversation"}.
LanceurDAgent = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
# Lance une composition (nom ou identifiant, entrées) comme un run à part. Rend
# {"run_id", "composition", "status", "erreur", "resultat"} : `resultat` n'est
# là que si le fils est terminé (« completed »).
LanceurDeSousComposition = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
# Prépare les pods d'une étape : rend None si l'outil peut être appelé, sinon la suspension d'attente.
Mobilisateur = Callable[["CompositionStep", "RunState"], Awaitable["dict[str, Any] | None"]]
# Appelé après chaque étape réussie : rend ce que l'étape avait déclaré à libérer.
ApresEtape = Callable[["CompositionStep"], Awaitable[None]]


@dataclass
class RunState:
    inputs: dict[str, Any] = field(default_factory=dict)
    step_results: dict[str, Any] = field(default_factory=dict)
    step_status: dict[str, str] = field(default_factory=dict)
    current_step_id: str | None = None
    error: str | None = None
    suspension: dict[str, Any] | None = None
    next_step_index: int = 0
    skipped_steps: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "inputs": self.inputs,
            "step_results": self.step_results,
            "step_status": self.step_status,
            "current_step_id": self.current_step_id,
            "error": self.error,
            "suspension": self.suspension,
            "next_step_index": self.next_step_index,
            "skipped_steps": self.skipped_steps,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> RunState:
        return cls(
            inputs=dict(raw.get("inputs") or {}),
            step_results=dict(raw.get("step_results") or {}),
            step_status=dict(raw.get("step_status") or {}),
            current_step_id=raw.get("current_step_id"),
            error=raw.get("error"),
            suspension=raw.get("suspension"),
            next_step_index=int(raw.get("next_step_index") or 0),
            skipped_steps=dict(raw.get("skipped_steps") or {}),
        )


@dataclass
class ExecutionOutcome:
    status: str
    state: RunState

    @property
    def suspended(self) -> bool:
        return self.status == "suspended"


class SyncCompositionExecutor:
    def __init__(
        self,
        call_tool: ToolCaller,
        observateur: Observateur | None = None,
        arret_demande: Callable[[], bool] | None = None,
        persister: Callable[[RunState], None] | None = None,
        horloge: Callable[[], datetime] | None = None,
    ):
        self._call_tool = call_tool
        self._observateur = observateur
        self._arret_demande = arret_demande
        self._persister = persister
        self._horloge = horloge

    async def run(
        self, definition: CompositionDefinition, inputs: dict[str, Any] | None = None
    ) -> RunState:
        definition.validate_sync()
        outcome = await DurableCompositionExecutor(
            self._call_tool,
            observateur=self._observateur,
            arret_demande=self._arret_demande,
            persister=self._persister,
            horloge=self._horloge,
        ).run(definition, inputs)
        return outcome.state


class DurableCompositionExecutor:
    def __init__(
        self,
        call_tool: ToolCaller,
        lancer_agent: LanceurDAgent | None = None,
        observateur: Observateur | None = None,
        arret_demande: Callable[[], bool] | None = None,
        persister: Callable[[RunState], None] | None = None,
        horloge: Callable[[], datetime] | None = None,
        mobiliser: Mobilisateur | None = None,
        apres_etape: ApresEtape | None = None,
        lancer_sous_composition: LanceurDeSousComposition | None = None,
    ):
        self._call_tool = call_tool
        self._horloge = horloge or (lambda: datetime.now(timezone.utc))
        self._mobiliser = mobiliser
        self._apres_etape = apres_etape
        self._lancer_sous_composition = lancer_sous_composition
        self._lancer_agent = lancer_agent
        self._observateur = observateur
        self._arret_demande = arret_demande
        # Écrit l'état après chaque étape : sans cela, un redémarrage perdrait ce qui est déjà fait.
        self._persister = persister

    def _noter(
        self, genre: str, step_id: str | None, detail: dict[str, Any] | None = None, duree_ms: int | None = None
    ) -> None:
        if self._observateur is not None:
            self._observateur(genre, step_id, detail or {}, duree_ms)

    async def run(
        self, definition: CompositionDefinition, inputs: dict[str, Any] | None = None
    ) -> ExecutionOutcome:
        definition.validate_durable()
        state = RunState(inputs=dict(inputs or {}))
        return await self._run_from_index(definition, state, 0)

    async def relancer(self, definition: CompositionDefinition, state: RunState) -> ExecutionOutcome:
        """Reprend un run interrompu ou en échec : les étapes réussies ne sont pas rejouées."""
        definition.validate_durable()
        return await self._run_from_index(definition, state, 0)

    @staticmethod
    def verifier_la_reponse(definition: CompositionDefinition, state: RunState, response: Any) -> None:
        """Refuse une réponse mal formée avant qu'elle ne change quoi que ce soit.

        Le service l'appelle avant de faire passer le run en cours : sans cela,
        une réponse refusée laissait l'exécution à « en cours », sans plus
        personne pour la reprendre.
        """
        if not state.suspension:
            raise ValueError("Run non suspendu")
        step_id = state.suspension.get("step_id") or state.current_step_id
        if not step_id:
            raise ValueError("step_id suspension manquant")
        step = _find_step(definition, step_id)
        if step.type == "elicit":
            _validate_elicit_response(step.elicit or {}, response)
        elif step.type == "approval":
            if not isinstance(response, dict) or "approved" not in response:
                raise ValueError("Réponse approval doit contenir approved (bool)")

    async def resume(
        self, definition: CompositionDefinition, state: RunState, response: Any
    ) -> ExecutionOutcome:
        definition.validate_durable()
        self.verifier_la_reponse(definition, state, response)
        step_id = state.suspension.get("step_id") or state.current_step_id
        step = _find_step(definition, step_id)
        self._noter("step_resumed", step_id, {"type": step.type})
        if step.type == "elicit":
            state.step_results[step_id] = _wrap_structured(response)
            state.step_status[step_id] = "succeeded"
        elif step.type == "wait_until":
            verdict = response.get("sondage") if isinstance(response, dict) and (step.wait_until or {}).get("poll") else None
            if verdict == "echec":
                erreur = str(response.get("erreur") or f"Étape « {step_id} » : l'interrogation a échoué")
                state.step_status[step_id] = "failed"
                self._noter("step_failed", step_id, {"erreur": erreur, "facultative": step.optional})
                state.suspension = None
                state.current_step_id = None
                if not step.optional:
                    state.error = erreur
                    return ExecutionOutcome("failed", state)
                state.skipped_steps[step_id] = erreur
            elif verdict == "fini":
                state.step_results[step_id] = response["resultat"]
                state.step_status[step_id] = "succeeded"
            else:
                state.step_results[step_id] = _wrap_structured(response or {"resumed_at": _utcnow_iso()})
                state.step_status[step_id] = "succeeded"
        elif step.type == "approval":
            if response.get("approved") is False and not step.optional:
                state.step_status[step_id] = "failed"
                state.error = str(response.get("reason") or "Rejeté")
                self._noter("step_failed", step_id, {"erreur": state.error})
                state.suspension = None
                state.current_step_id = None
                return ExecutionOutcome("failed", state)
            state.step_results[step_id] = _wrap_structured(response)
            state.step_status[step_id] = "succeeded"
        elif step.type == "tool" and (state.suspension or {}).get("reason") == "ressource":
            # Le pod est prêt (ou ne le sera jamais) : on rejoue la même étape, qui appelle son outil.
            if isinstance(response, dict) and response.get("ressource") == "echec":
                erreur = str(response.get("erreur") or f"Étape « {step_id} » : le pod n'a pas pu être mobilisé")
                state.step_status[step_id] = "failed"
                self._noter("step_failed", step_id, {"erreur": erreur, "facultative": step.optional})
                state.suspension = None
                state.current_step_id = None
                if not step.optional:
                    state.error = erreur
                    return ExecutionOutcome("failed", state)
                state.skipped_steps[step_id] = erreur
            else:
                state.step_status.pop(step_id, None)
        elif step.type == "agent":
            resultat = response if isinstance(response, dict) else {}
            # Ses champs aussi au premier niveau : `${construire.texte}` se lit
            # comme on l'écrit, sans passer par `.structured`.
            state.step_results[step_id] = {**resultat, **_wrap_structured(resultat)}
            etat = str(resultat.get("etat") or "")
            if etat != "fini":
                erreur = (
                    f"Étape « {step_id} » : l'agent {agent_de(step)} a fini en {etat or 'état inconnu'}"
                    f" (lancement {resultat.get('lancement') or '?'})"
                )
                if str(resultat.get("erreur") or "").strip():
                    erreur += f" : {str(resultat['erreur']).strip()[:300]}"
                state.step_status[step_id] = "failed"
                self._noter("step_failed", step_id, {"erreur": erreur, "facultative": step.optional})
                state.suspension = None
                state.current_step_id = None
                if not step.optional:
                    state.error = erreur
                    return ExecutionOutcome("failed", state)
                state.skipped_steps[step_id] = erreur
            else:
                state.step_status[step_id] = "succeeded"
        elif step.type == "subcomposition":
            fin = response if isinstance(response, dict) else {}
            if fin.get("status") == "completed":
                state.step_results[step_id] = fin.get("resultat") or {}
                state.step_status[step_id] = "succeeded"
            else:
                # Le fils a échoué ou a été annulé : l'étape du parent échoue, sauf si elle est facultative.
                echec = self._echec_de_reprise(step, state, _echec_du_fils(step, fin))
                if echec is not None:
                    return echec
        else:
            raise ValueError(f"Reprise non supportée pour type {step.type}")
        start_index = state.next_step_index
        state.suspension = None
        state.current_step_id = None
        return await self._run_from_index(definition, state, start_index)

    async def _run_from_index(
        self, definition: CompositionDefinition, state: RunState, start_index: int
    ) -> ExecutionOutcome:
        steps = definition.steps
        for index in range(start_index, len(steps)):
            step = steps[index]
            if state.step_status.get(step.step_id) in ("succeeded", "skipped") or step.step_id in state.skipped_steps:
                continue
            if self._arret_demande is not None and self._arret_demande():
                # Annulé pendant l'étape précédente : on ne part pas sur la suivante.
                state.current_step_id = None
                return ExecutionOutcome("abandoned", state)
            state.current_step_id = step.step_id
            state.next_step_index = index
            debut = time.monotonic()
            try:
                if not self._condition_tient(step, state):
                    # Une étape dont la condition est fausse n'a pas lieu : ni échec, ni pause, ni appel.
                    state.step_status[step.step_id] = "skipped"
                    self._noter("step_skipped", step.step_id, {"condition": condition_de(step)})
                    if self._persister is not None:
                        state.next_step_index = index + 1
                        self._persister(state)
                    continue
                state.step_status[step.step_id] = "in_progress"
                self._noter("step_started", step.step_id, _debut_d_etape(step))
                debut = time.monotonic()
                suspend = await self._execute_step(step, state)
                duree = int((time.monotonic() - debut) * 1000)
                if suspend:
                    state.step_status[step.step_id] = "suspended"
                    state.suspension = suspend
                    # L'attente d'un pod rejoue la même étape ; les autres attentes passent à la suivante.
                    state.next_step_index = index if suspend.get("reason") == "ressource" else index + 1
                    self._noter(
                        "step_suspended", step.step_id, {"raison": suspend.get("reason")}, duree
                    )
                    return ExecutionOutcome("suspended", state)
                state.step_status[step.step_id] = "succeeded"
                self._noter("step_succeeded", step.step_id, _fin_d_etape(step, state), duree)
                await self._rendre_apres(step)
            except ArretDemande:
                # Annulé au milieu de l'étape : ce qui est fait reste lisible, rien d'autre ne part.
                state.step_status[step.step_id] = "abandoned"
                state.current_step_id = None
                return ExecutionOutcome("abandoned", state)
            except Exception as exc:
                state.step_status[step.step_id] = "failed"
                self._noter(
                    "step_failed",
                    step.step_id,
                    {"erreur": str(exc), "facultative": step.optional, "tool": step.tool},
                    int((time.monotonic() - debut) * 1000),
                )
                state.current_step_id = None
                if not step.optional:
                    state.error = str(exc)
                    return ExecutionOutcome("failed", state)
                # Une étape déclarée facultative ne doit pas condamner le run :
                # sa panne est consignée, le statut final reste celui des autres.
                state.skipped_steps[step.step_id] = str(exc)
            if self._persister is not None:
                state.next_step_index = index + 1
                self._persister(state)
        state.current_step_id = None
        state.suspension = None
        state.next_step_index = len(steps)
        status = "failed" if state.error else "completed"
        return ExecutionOutcome(status, state)

    def _condition_tient(self, step: CompositionStep, state: RunState) -> bool:
        """Vrai si l'étape doit avoir lieu : sans `when`, toujours.

        La condition lit les entrées (`input.x`) et les résultats des étapes
        déjà faites, avec ou sans le préfixe `step_`. Une étape ignorée n'a pas
        de résultat : ce qu'on en lit est absent, donc faux.
        """
        quand = condition_de(step)
        if quand is None:
            return True
        racine: dict[str, Any] = {}
        for etape, resultat in state.step_results.items():
            racine[etape] = resultat
            racine[f"step_{etape}"] = resultat
        racine["input"] = state.inputs
        return evaluer(quand, racine)

    def _echec_de_reprise(
        self, step: CompositionStep, state: RunState, erreur: str
    ) -> ExecutionOutcome | None:
        """L'étape reprise a échoué : le run échoue, sauf si l'étape est facultative (rend alors None)."""
        state.step_status[step.step_id] = "failed"
        self._noter("step_failed", step.step_id, {"erreur": erreur, "facultative": step.optional})
        state.suspension = None
        state.current_step_id = None
        if not step.optional:
            state.error = erreur
            return ExecutionOutcome("failed", state)
        state.skipped_steps[step.step_id] = erreur
        return None

    async def _execute_step(
        self, step: CompositionStep, state: RunState
    ) -> dict[str, Any] | None:
        if step.type == "foreach":
            return await self._executer_pour_chaque(step, state)
        if step.type == "subcomposition":
            return await self._lancer_la_sous_composition(step, state)
        if step.type == "tool":
            if mobilise(step._raw):
                if self._mobiliser is None:
                    raise ValueError(f"Étape « {step.step_id} » : aucun pod ne peut être mobilisé ici")
                attente = await self._mobiliser(step, state)
                if attente:
                    return attente
            params = resolve_value(step.parameters, state.inputs, state.step_results)
            assert step.tool
            raw = await self._appeler_dans_le_delai(step, params if isinstance(params, dict) else {})
            result = _normalize_tool_result(raw)
            state.step_results[step.step_id] = result
            if result["isError"]:
                # Un outil MCP signale son échec dans une réponse valide, pas par
                # une exception : sans cette lecture, l'étape passerait pour réussie.
                raise StepFailed(step.step_id, step.tool, result["text"])
            annonce = _echec_annonce_dans_le_resultat(result)
            if annonce:
                raise StepFailed(step.step_id, step.tool, annonce)
            return None
        if step.type == "elicit":
            return _build_elicit_suspend(step, state, self._horloge())
        if step.type == "wait_until":
            return _build_wait_until_suspend(step, state, self._horloge())
        if step.type == "approval":
            return _build_approval_suspend(step, state, self._horloge())
        if step.type == "agent":
            return await self._lancer_l_agent(step, state)
        raise ValueError(f"Type step inconnu: {step.type}")

    async def _rendre_apres(self, step: CompositionStep) -> None:
        if self._apres_etape is not None and step._raw.get("gpu"):
            await self._apres_etape(step)

    async def _appeler_dans_le_delai(
        self, step: CompositionStep, params: dict[str, Any], outil: str | None = None
    ) -> dict[str, Any]:
        """Appelle l'outil ; au-delà de `timeout_seconds`, l'appel est interrompu et l'étape échoue.

        Sans cela, un outil qui ne répond pas bloquait le run sans limite.
        Dans une boucle, le délai vaut pour chaque appel, et `outil` est celui de la boucle.
        """
        outil = outil or step.tool
        assert outil
        delai = step.timeout_seconds
        if not delai:
            return await self._call_tool(outil, params)
        try:
            return await asyncio.wait_for(self._call_tool(outil, params), timeout=float(delai))
        except asyncio.TimeoutError:
            raise TimeoutError(
                f"Étape « {step.step_id} » ({outil}) : délai de {float(delai):g} s dépassé"
            ) from None

    async def _executer_pour_chaque(self, step: CompositionStep, state: RunState) -> None:
        """Appelle l'outil pour chaque élément de la liste, dans l'ordre, sans jamais en tronquer une.

        Le résultat garde la place de chaque élément : un élément en échec
        laisse `null` à son rang et paraît dans `errors`, de sorte que
        `results[i]` correspond toujours à `items[i]`.
        """
        cfg = step._raw["foreach"]
        items = resolve_value(cfg["items"], state.inputs, state.step_results)
        if not isinstance(items, list):
            raise ValueError(
                f"Étape « {step.step_id} » : « items » doit être une liste, et la valeur est {decrire(items)}"
            )
        plafond = int(cfg.get("max_items") or FOREACH_MAX_ITEMS)
        if len(items) > plafond:
            conseil = (
                "découpez la liste"
                if plafond >= FOREACH_MAX_ITEMS
                else f"découpez la liste, ou relevez max_items (jusqu'à {FOREACH_MAX_ITEMS})"
            )
            raise ValueError(
                f"Étape « {step.step_id} » : {len(items)} éléments, et « pour chaque » en accepte au plus {plafond} : {conseil}"
            )
        faire = cfg["do"]
        outil = str(faire["tool"])
        a_resoudre = faire.get("parameters") or {}
        si_erreur = cfg.get("on_error") or "stop"
        resultats: list[Any] = [None] * len(items)
        erreurs: list[dict[str, Any]] = []
        reussis = 0
        arret = asyncio.Event()
        interrompu = False

        async def un_element(rang: int, item: Any) -> None:
            nonlocal reussis, interrompu
            if arret.is_set():
                return
            if self._arret_demande is not None and self._arret_demande():
                interrompu = True
                arret.set()
                return
            debut = time.monotonic()
            try:
                scope = {"_item": item, "_index": rang, "_root": items}
                params = resolve_value(a_resoudre, state.inputs, state.step_results, scope)
                brut = await self._appeler_dans_le_delai(step, params if isinstance(params, dict) else {}, outil)
                resultat = _normalize_tool_result(brut)
                if resultat["isError"]:
                    raise StepFailed(step.step_id, outil, resultat["text"])
                annonce = _echec_annonce_dans_le_resultat(resultat)
                if annonce:
                    raise StepFailed(step.step_id, outil, annonce)
            except Exception as exc:  # noqa: BLE001 — l'échec d'un élément se range, il ne coupe pas la boucle d'office
                erreurs.append({"index": rang, "erreur": str(exc)})
                self._noter(
                    "item_failed",
                    step.step_id,
                    {"index": rang, "tool": outil, "erreur": str(exc)},
                    int((time.monotonic() - debut) * 1000),
                )
                if si_erreur == "stop":
                    arret.set()
                return
            # Le contenu brut (`content`) double déjà `text` et `structured` : on ne le garde pas par élément.
            resultats[rang] = {c: resultat[c] for c in ("text", "structured", "image", "image_type")}
            reussis += 1
            self._noter(
                "item_succeeded", step.step_id, {"index": rang, "tool": outil}, int((time.monotonic() - debut) * 1000)
            )

        place = asyncio.Semaphore(int(cfg.get("concurrency") or 1))

        async def borne(rang: int, item: Any) -> None:
            async with place:
                await un_element(rang, item)

        await asyncio.gather(*(borne(rang, item) for rang, item in enumerate(items)))
        erreurs.sort(key=lambda e: e["index"])
        # Même en échec, ce qui a été fait reste lisible : c'est ce qui permet de comprendre.
        state.step_results[step.step_id] = {
            "results": resultats,
            "errors": erreurs,
            "count": reussis,
            "total": len(items),
        }
        if interrompu:
            raise ArretDemande()
        if erreurs and si_erreur == "stop":
            raise ValueError(
                f"Étape « {step.step_id} » : l'élément {erreurs[0]['index']} a échoué : {erreurs[0]['erreur']}"
            )
        if items and reussis == 0:
            raise ValueError(
                f"Étape « {step.step_id} » : toutes les {len(items)} itérations ont échoué ; "
                f"la première : {erreurs[0]['erreur']}"
            )
        return None

    async def _lancer_la_sous_composition(self, step: CompositionStep, state: RunState) -> dict[str, Any] | None:
        """Lance la composition fille. Terminée, son résultat devient celui de l'étape ; sinon le parent attend."""
        if self._lancer_sous_composition is None:
            raise ValueError(f"Étape « {step.step_id} » : aucune sous-composition ne peut être lancée ici")
        cfg = step._raw["subcomposition"]
        cible = str(cfg["composition"]).strip()
        entrees = resolve_value(cfg.get("inputs") or {}, state.inputs, state.step_results)
        fils = await self._lancer_sous_composition(cible, entrees if isinstance(entrees, dict) else {})
        self._noter(
            "sous_composition",
            step.step_id,
            {"run_id": fils.get("run_id"), "composition": fils.get("composition") or cible, "status": fils.get("status")},
        )
        if fils.get("status") == "completed":
            state.step_results[step.step_id] = fils.get("resultat") or {}
            return None
        if fils.get("status") in ("failed", "abandoned"):
            raise ValueError(_echec_du_fils(step, fils))
        return {
            "reason": "subcomposition",
            "step_id": step.step_id,
            "composition": fils.get("composition") or cible,
            "run_id": fils.get("run_id"),
        }

    async def _lancer_l_agent(self, step: CompositionStep, state: RunState) -> dict[str, Any]:
        if self._lancer_agent is None:
            raise ValueError(f"Étape « {step.step_id} » : aucun agent ne peut être lancé ici")
        valeurs = resolve_value(step.parameters, state.inputs, state.step_results)
        ident = agent_de(step)
        lance = await self._lancer_agent(ident, valeurs if isinstance(valeurs, dict) else {})
        return {
            "reason": "agent",
            "step_id": step.step_id,
            "agent": ident,
            "lancement": str(lance.get("lancement") or ""),
            "conversation": str(lance.get("conversation") or ""),
        }


_SECRET = re.compile(
    r"token|secret|passw|passwd|mot_de_passe|api[_-]?key|authorization|cookie|cl[eé]f?$|credential",
    re.IGNORECASE,
)
# Au-delà, le détail d'un événement n'est plus qu'un aperçu : la chronologie sert à lire, pas à archiver.
TAILLE_MAX_DETAIL = 60_000


def sans_secrets(valeur: Any) -> Any:
    """Copie de la valeur dont les champs au nom de secret sont masqués."""
    if isinstance(valeur, dict):
        return {
            k: "***" if _SECRET.search(str(k)) else sans_secrets(v) for k, v in valeur.items()
        }
    if isinstance(valeur, list):
        return [sans_secrets(v) for v in valeur]
    return valeur


def _debut_d_etape(step: CompositionStep) -> dict[str, Any]:
    """Ce qui permet de comprendre l'appel sans en garder les valeurs, qui peuvent être secrètes."""
    detail: dict[str, Any] = {"type": step.type}
    if step.tool:
        detail["tool"] = step.tool
    if step.parameters:
        detail["parametres"] = sorted(step.parameters)
    return detail


def _echec_du_fils(step: CompositionStep, fils: dict[str, Any]) -> str:
    """Pourquoi l'étape du parent échoue : la composition fille a échoué, ou a été annulée."""
    nom = fils.get("composition") or str((step._raw.get("subcomposition") or {}).get("composition") or "")
    etat = {"failed": "a échoué", "abandoned": "a été annulée"}.get(
        str(fils.get("status")), f"a fini en {fils.get('status') or 'état inconnu'}"
    )
    texte = f"Étape « {step.step_id} » : la sous-composition « {nom} » (exécution {fils.get('run_id') or '?'}) {etat}"
    cause = str(fils.get("erreur") or "").strip()
    return texte + (f" : {cause[:1000]}" if cause else "")


def _fin_d_etape(step: CompositionStep, state: RunState) -> dict[str, Any]:
    detail: dict[str, Any] = {"type": step.type}
    if step.tool:
        detail["tool"] = step.tool
    resultat = state.step_results.get(step.step_id)
    if step.type == "foreach" and isinstance(resultat, dict):
        # Les éléments sont dans la chronologie, un par un : l'étape n'en garde que le bilan.
        detail["resultat"] = {
            "count": resultat.get("count"),
            "total": resultat.get("total"),
            "erreurs": len(resultat.get("errors") or []),
        }
        return detail
    if isinstance(resultat, dict):
        # Le texte d'un résultat structuré en est la copie sérialisée : on ne garde
        # que la version dont les secrets sont masqués. Un texte libre reste tel quel.
        structure = resultat.get("structured")
        resume: dict[str, Any] = {"image": bool(resultat.get("image"))}
        if structure is not None:
            resume["structured"] = sans_secrets(structure)
        else:
            resume["text"] = resultat.get("text")
        brut = json.dumps(resume, ensure_ascii=False)
        if len(brut) > TAILLE_MAX_DETAIL:
            resume = {"tronque": True, "apercu": brut[:4000], "image": resume["image"]}
        detail["resultat"] = resume
    return detail


def _find_step(definition: CompositionDefinition, step_id: str) -> CompositionStep:
    for step in definition.steps:
        if step.step_id == step_id:
            return step
    raise KeyError(step_id)


def _avec_expiration(suspension: dict[str, Any], cfg: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Une demande n'expire que si l'étape le déclare : on ne devine pas la patience de la personne.

    Le délai par défaut de `ttl_seconds` n'est qu'une indication d'affichage ;
    une question posée le soir doit encore l'être le lendemain matin.
    """
    delai = cfg.get("ttl_seconds")
    if isinstance(delai, (int, float)) and not isinstance(delai, bool) and delai > 0:
        suspension["expire_at"] = (now + timedelta(seconds=float(delai))).isoformat()
    return suspension


def _build_elicit_suspend(step: CompositionStep, state: RunState, now: datetime) -> dict[str, Any]:
    cfg = step.elicit or {}
    message = resolve_value(cfg.get("message", ""), state.inputs, state.step_results)
    suspension = {
        "reason": "elicit",
        "step_id": step.step_id,
        "message": message,
        "schema": cfg.get("schema") or {"type": "object", "properties": {}},
        "ttl_seconds": int(cfg.get("ttl_seconds") or 300),
    }
    return _avec_expiration(suspension, cfg, now)


def _build_wait_until_suspend(
    step: CompositionStep, state: RunState, now: datetime
) -> dict[str, Any]:
    cfg = step.wait_until or {}
    if cfg.get("poll"):
        poll = cfg["poll"]
        return {
            "reason": "poll",
            "step_id": step.step_id,
            "started_at": now.isoformat(),
            "next_poll_at": now.isoformat(),
            "polls": 0,
            "errors": 0,
            "every_seconds": float(poll.get("every_seconds") or SONDAGE_CHAQUE_S),
            "max_seconds": float(poll.get("max_seconds") or SONDAGE_DUREE_MAX_S),
            "max_errors": int(poll.get("max_errors") or SONDAGE_ERREURS_MAX),
        }
    if cfg.get("resume_at"):
        resume_at = str(cfg["resume_at"])
    elif cfg.get("until"):
        seconds = _parse_duration(str(cfg["until"]))
        resume_at = (now + timedelta(seconds=seconds)).isoformat()
    else:
        seconds = int(cfg.get("wait_seconds") or 0)
        resume_at = (now + timedelta(seconds=seconds)).isoformat()
    return {
        "reason": "wait_until",
        "step_id": step.step_id,
        "resume_at": resume_at,
        "ttl_seconds": int(cfg.get("ttl_seconds") or 86400),
    }


def _parse_duration(spec: str) -> int:
    """Parse +5m, +1h, +30s ou entier secondes."""
    s = spec.strip()
    if s.startswith("+"):
        s = s[1:]
    if s.endswith("s") and s[:-1].isdigit():
        return int(s[:-1])
    if s.endswith("m") and s[:-1].isdigit():
        return int(s[:-1]) * 60
    if s.endswith("h") and s[:-1].isdigit():
        return int(s[:-1]) * 3600
    if s.isdigit():
        return int(s)
    raise ValueError(f"Durée wait_until invalide: {spec}")


def _build_approval_suspend(step: CompositionStep, state: RunState, now: datetime) -> dict[str, Any]:
    cfg = step.approval or {}
    message = resolve_value(cfg.get("message", ""), state.inputs, state.step_results)
    schema = cfg.get("response_schema") or {
        "type": "object",
        "properties": {
            "approved": {"type": "boolean"},
            "reason": {"type": "string"},
        },
        "required": ["approved"],
    }
    suspension = {
        "reason": "approval",
        "step_id": step.step_id,
        "message": message,
        "schema": schema,
        "reponse_par": cfg.get("reponse_par") or REPONSE_PAR_DEFAUT,
        "ttl_seconds": int(cfg.get("ttl_seconds") or 86400),
    }
    return _avec_expiration(suspension, cfg, now)


def _validate_elicit_response(schema: dict[str, Any], response: Any) -> None:
    if not isinstance(response, dict):
        raise ValueError("Réponse elicit doit être un objet JSON")
    required = schema.get("required") or []
    for key in required:
        if key not in response:
            raise ValueError(f"Champ requis manquant: {key}")


def _wrap_structured(value: Any) -> dict[str, Any]:
    return {"structured": value, "text": json.dumps(value, ensure_ascii=False)}


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_tool_result(result: dict[str, Any]) -> dict[str, Any]:
    structured = result.get("structuredContent")
    content = result.get("content") or []
    texts: list[str] = []
    if structured is None:
        for block in content:
            if block.get("type") == "text":
                texts.append(block.get("text", ""))
                try:
                    structured = json.loads(block.get("text", ""))
                except (json.JSONDecodeError, TypeError):
                    pass
    else:
        texts.append(json.dumps(structured, ensure_ascii=False))
    # Une étape qui rend une image — une carte QGIS, par exemple — n'exposait
    # rien d'utilisable : seuls les blocs texte étaient relevés, donc « .text »
    # restait vide et « .structured » nul. L'image était bien dans le résultat
    # et n'atteignait jamais l'étape suivante, alors qu'un modèle sait la lire.
    #
    # Elle devient une partie nommée, comme les deux autres : « .image » rend
    # les données du premier bloc image, « .image_type » son type MIME — ce que
    # réclame l'outil qui les reçoit.
    image = None
    image_type = None
    for block in content:
        if block.get("type") == "image" and block.get("data"):
            image = block["data"]
            image_type = block.get("mimeType") or "image/png"
            break

    return {
        "content": content,
        "text": "\n".join(texts),
        "structured": structured,
        "image": image,
        "image_type": image_type,
        "isError": bool(result.get("isError")),
    }


def _echec_annonce_dans_le_resultat(resultat: dict[str, Any]) -> str | None:
    """Le texte d'un échec que l'outil dit dans son résultat sans marquer l'erreur MCP.

    Des ponts rendent `{"ok": false, "code": "OBJET_INCONNU", ...}` comme une
    réponse ordinaire : l'étape passait pour réussie et la suivante partait sur
    un résultat qui n'en était pas un. Seul un `ok: false` qui s'explique (un
    `code`, une `error` ou une `erreur`) compte : sans explication, c'est une
    donnée (« rien trouvé »), et une étape `optional` peut de toute façon échouer.
    """
    structure = resultat.get("structured")
    if not isinstance(structure, dict) or structure.get("ok") is not False:
        return None
    # Le message se lit dans les champs, pas dans le texte brut : celui-ci peut
    # porter un JSON aux accents échappés. `message` et `corrige` complètent une
    # explication, ils n'en font pas une à eux seuls.
    if not any(structure.get(cle) for cle in ("code", "error", "erreur")):
        return None
    morceaux = [str(structure[cle]).strip() for cle in ("code", "error", "erreur", "message", "corrige") if structure.get(cle)]
    return " : ".join(m for m in morceaux if m)


def new_run_id() -> str:
    return uuid.uuid4().hex[:16]
