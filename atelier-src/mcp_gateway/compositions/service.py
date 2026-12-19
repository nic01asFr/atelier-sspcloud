from __future__ import annotations

import hashlib
import inspect
import json
import logging
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable

from mcp_gateway.compositions.executor import (
    CompositionDefinition,
    CompositionStep,
    DurableCompositionExecutor,
    PROFONDEUR_MAX,
    RunState,
    SyncCompositionExecutor,
    SONDAGE_CHAQUE_S,
    TAILLE_MAX_DETAIL,
    ToolCaller,
    _normalize_tool_result,
    new_run_id,
    sans_secrets,
    tool_name_for_composition,
)
from mcp_gateway.compositions.conditions import evaluer
from mcp_gateway.compositions import variantes
from mcp_gateway.compositions.entrees import EntreesInvalides, valider_les_entrees
from mcp_gateway.compositions.ressources import (
    ALERTE_APRES_S,
    BAIL_S,
    FournisseurDePods,
    Mobilisation,
    MobilisationImpossible,
    Registre,
    mobilise,
)
from mcp_gateway.compositions.stockage import StockageDesResultats
from mcp_gateway.compositions.refs import ReferenceInvalide, analyser, expressions_de, resolve_value
from mcp_gateway.compositions.validate import (
    DefinitionRefusee,
    problemes_d_ecriture,
    problemes_de_promotion,
)
from mcp_gateway.db import log_audit

log = logging.getLogger(__name__)

# La session de qui a lancé l'exécution, gardée dans une attente d'agent pour
# que la suite joue sous son profil. Jamais rendue : `_sans_session`.
_SESSION = "_session"
# Les attentes que le moteur conduit seul : elles ne demandent rien à la personne,
# donc ni bannière à l'attente ni bannière de clôture.
_ATTENTES_SANS_PERSONNE = ("agent", "poll", "ressource", "subcomposition")
# Le lanceur d'un run fils : « sous-composition:<run du parent> ». Ce n'est pas `parent_run_id` seul qui le dit,
# car une relance depuis le début lie aussi un run à celui qu'elle remplace.
PREFIXE_SOUS_COMPOSITION = "sous-composition:"

# Une exécution lancée par l'outil `agent_<id>` (docs/vision/agents-parametres.md,
# §4.4) : sa composition n'est pas enregistrée, elle se reconstruit à la demande.
PREFIXE_AGENT = "agent:"


def definition_d_agent(
    ident: str, cles: Iterable[str], schema: dict[str, Any] | None = None
) -> CompositionDefinition:
    """La composition implicite d'un agent exposé : une étape `agent`, chaque entrée citée."""
    return CompositionDefinition.from_dict(
        {
            "name": f"Agent {ident}",
            "description": f"Lancement de l'agent {ident} par son outil",
            "input_schema": schema or {"type": "object", "properties": {}},
            "steps": [
                {
                    "step_id": "agent",
                    "type": "agent",
                    "agent": ident,
                    "parameters": {cle: "${input.%s}" % cle for cle in cles},
                }
            ],
        }
    )


def _sans_session(suspension: Any) -> Any:
    if isinstance(suspension, dict) and _SESSION in suspension:
        return {k: v for k, v in suspension.items() if k != _SESSION}
    return suspension


def _apercu_resultat(resultat: object, limite: int = 130) -> str:
    """Ce qu'une étape a produit, réduit à ce qui tient dans une bannière.

    Une approbation posée seule — « Publier la synthèse ? » — demande de
    trancher sans rien montrer. La question est pourtant toujours *à propos*
    de ce que les étapes précédentes ont produit ; sans cet aperçu, on répond
    au hasard ou l'on va ouvrir l'application pour rien.
    """
    brut: object = resultat
    if isinstance(resultat, dict):
        if resultat.get("image"):
            return "Une image a été produite."
        brut = resultat.get("text")
        donnees = resultat.get("structured")
        # Un outil sérialise souvent son objet dans « text » : on le récupère
        # pour le dire en clair plutôt que de montrer ses accolades.
        if donnees is None and isinstance(brut, str) and brut[:1] in "{[":
            try:
                donnees = json.loads(brut)
            except json.JSONDecodeError:
                donnees = None
        if isinstance(donnees, dict):
            plat = _en_clair(donnees)
            if plat:
                return _borner(plat, limite)
            donnees = None
        if brut is None:
            brut = json.dumps(donnees if donnees is not None else resultat, ensure_ascii=False)
    elif resultat is None:
        return ""

    if not isinstance(brut, str):
        brut = json.dumps(brut, ensure_ascii=False)
    return _borner(brut, limite)


def _en_clair(obj: dict[str, Any]) -> str:
    """Un objet dit en français, sans sa ponctuation de machine.

    On ne garde que les valeurs simples : un sous-objet ne tient pas dans une
    bannière, et le montrer tronqué à mi-accolade renseigne moins que de
    l'omettre. Le détail complet reste dans le panneau du run.
    """
    morceaux = []
    for cle, valeur in obj.items():
        if isinstance(valeur, (dict, list)) or valeur is None:
            continue
        if isinstance(valeur, bool):
            valeur = "oui" if valeur else "non"
        morceaux.append(f"{_lisible(str(cle))} : {valeur}")
    return ", ".join(morceaux)


def _borner(texte: str, limite: int) -> str:
    plat = re.sub(r"\s+", " ", str(texte)).strip()
    if len(plat) > limite:
        plat = plat[: limite - 1].rstrip(" ,;:") + "…"
    return plat


def _apercu_derniere_etape(state_obj: dict[str, Any]) -> dict[str, str] | None:
    """La dernière étape aboutie, nommée et résumée — ou rien à montrer.

    On remonte depuis la fin : c'est presque toujours l'étape qui précède
    immédiatement la question qui la motive.
    """
    resultats = state_obj.get("step_results") or {}
    statuts = state_obj.get("step_status") or {}
    if not isinstance(resultats, dict) or not isinstance(statuts, dict):
        return None
    for sid in reversed(list(resultats)):
        if statuts.get(sid) not in (None, "succeeded"):
            continue
        texte = _apercu_resultat(resultats[sid])
        if texte:
            return {"etape": _lisible(sid), "texte": texte}
    return None


def _lisible(identifiant: str) -> str:
    """Un identifiant technique rendu au langage courant.

    Les noms circulent en snake_case parce que ce sont aussi des noms d'outils
    MCP. Affichés tels quels dans une notification — « publier_apres_accord » —
    ils signalent qu'on lit la plomberie du service plutôt que son propos.
    L'interface web fait déjà cette traduction ; la bannière la doit aussi.
    """
    mots = (identifiant or "").replace("_", " ").replace("-", " ").strip()
    return mots[:1].upper() + mots[1:] if mots else ""


def _single_view(step_result: object) -> object:
    """Une seule représentation du résultat d'étape.

    Le moteur en conserve trois pour le chaînage — `content` (format MCP),
    `text` (sérialisation) et `structured` (objet) — soit trois copies des
    mêmes données. Les renvoyer toutes triplait le poids de la réponse. On
    préfère l'objet, exploitable tel quel, et on retombe sur le texte sinon.
    Le détail complet reste lisible via gateway_composition_run_status.
    """
    if not isinstance(step_result, dict):
        return step_result
    if step_result.get("structured") is not None:
        return step_result["structured"]
    if step_result.get("text"):
        return step_result["text"]
    return step_result.get("content") or step_result


JETON_ENGAGEMENT_S = 600


class EngagementsAConfirmer(Exception):
    """La composition engage le quota : rien n'est lancé tant que la personne n'a pas confirmé.

    Ce n'est pas une erreur de l'appelant : c'est la règle des commandes
    engageantes de l'Atelier. `apercu` énumère les engagements et porte le
    jeton à rappeler (`confirmation`) une fois la personne d'accord.
    """

    def __init__(self, apercu: dict[str, Any]) -> None:
        self.apercu = apercu
        super().__init__("Cette composition engage le quota : elle attend la confirmation de la personne.")

    def en_reponse(self) -> dict[str, Any]:
        return {
            "status": "confirmation_requise",
            "engagements": self.apercu["engagements"],
            "jeton": self.apercu["jeton"],
            "raison": self.apercu.get("raison"),
            "comment": (
                "Rien n'a été lancé. Montrez ces engagements à la personne ; une fois qu'elle a accepté, "
                "rappelez la même commande avec `confirmation` = ce jeton (il vaut dix minutes, une fois, "
                "pour ces entrées et cette composition)."
            ),
        }


def engagements_de(definition: CompositionDefinition) -> list[dict[str, Any]]:
    """Ce que la composition engage : chaque étape qui prend le slot GPU.

    Réveiller un service ne figure pas ici : cela se défait, et le moteur ne
    déploie jamais rien seul.
    """
    sortie: list[dict[str, Any]] = []
    for etape in definition.steps:
        gpu = etape._raw.get("gpu")
        if isinstance(gpu, dict) and gpu.get("projet"):
            sortie.append(
                {
                    "etape": etape.step_id,
                    "genre": "gpu",
                    "reference": str(gpu["projet"]),
                    "effet": f"Fait passer le GPU au projet « {gpu['projet']} », ou attend son tour.",
                }
            )
    return sortie


def _empreinte(valeur: Any) -> str:
    brut = json.dumps(valeur, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()[:16]


class LimiteDeRuns(Exception):
    """Trop de runs occupent déjà le moteur : le lancement est refusé, rien n'est écrit."""


LIMITE_DE_RUNS = 20


class ReponseReservee(RuntimeError):
    """Cette réponse n'appartient qu'à la personne : un agent ne la donne pas à sa place."""


def phrase_d_attente(suspension: Any) -> str:
    """Ce que le run attend, en une phrase qu'un assistant peut répéter ou exécuter.

    Sans elle, un assistant devine à partir de la forme brute de la suspension
    s'il peut répondre lui-même, attendre, ou doit repasser la main.
    """
    if not isinstance(suspension, dict) or not suspension:
        return ""
    raison = suspension.get("reason")
    etape = suspension.get("step_id") or ""
    if raison == "approval":
        qui = (
            "la personne ou un agent peut y répondre, par gateway_resume_composition(response={\"approved\": true|false})"
            if suspension.get("reponse_par") == "personne_ou_agent"
            else "seule la personne peut y répondre : prévenez-la, ne répondez pas à sa place"
        )
        return f"Une approbation attend à l'étape « {etape} » : « {suspension.get('message') or ''} » ; {qui}."
    if raison == "elicit":
        return (
            f"Une question attend à l'étape « {etape} » : « {suspension.get('message') or ''} » ; "
            "répondez par gateway_resume_composition(response=<objet respectant le schéma de la suspension>)."
        )
    if raison == "poll":
        return (
            f"L'étape « {etape} » interroge un outil toutes les {int(suspension.get('every_seconds') or 0)} s "
            f"(prochain contrôle : {suspension.get('next_poll_at') or 'bientôt'}) ; rien à faire, l'exécution reprend seule."
        )
    if raison == "wait_until":
        return f"L'étape « {etape} » attend jusqu'à {suspension.get('resume_at') or 'une échéance'} ; l'exécution reprend seule."
    if raison == "ressource":
        position = suspension.get("position")
        rang = f", rang {position} dans la file" if position else ""
        return (
            f"L'étape « {etape} » attend {suspension.get('genre') or 'une ressource'} "
            f"« {suspension.get('reference') or ''} »{rang} ; l'exécution reprend seule."
        )
    if raison == "agent":
        return f"Un agent travaille pour l'étape « {etape} » ; l'exécution reprend seule à la fin de son lancement."
    if raison == "subcomposition":
        return (
            f"La sous-composition « {suspension.get('composition') or ''} » travaille pour l'étape « {etape} » "
            f"(exécution {suspension.get('run_id') or '?'}) ; l'exécution reprend seule à sa fin."
        )
    return f"L'exécution attend à l'étape « {etape} »."


class ConfirmationRequise(ValueError):
    """La relance rejouerait une étape qui a peut-être déjà eu lieu : la personne doit le confirmer."""


def _etapes_identifiees(etapes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les étapes décrites par un assistant, chacune avec son identifiant.

    L'identifiant vient du libellé (ou du nom court de l'outil), rendu unique ;
    tout ce que l'assistant a écrit d'autre est conservé. `ValueError` si une
    étape d'outil n'en nomme aucun.
    """
    steps: list[dict[str, Any]] = []
    vus: set[str] = set()
    for i, brute in enumerate(etapes, start=1):
        genre = str(brute.get("type") or "tool").strip()
        outil = str(brute.get("tool") or "").strip()
        if genre == "tool" and not outil:
            raise ValueError(f"Étape {i} : le nom de l'outil manque.")
        libelle = str(brute.get("label") or "").strip() or (outil.split("__")[-1] if outil else genre)
        step_id = _slug(libelle) or f"etape{i}"
        base = step_id
        n = 2
        while step_id in vus:
            step_id = f"{base}{n}"
            n += 1
        vus.add(step_id)
        # Tout ce que l'assistant écrit est conservé (approval, wait_until, gpu,
        # reveil, optional…) : seul l'identifiant et le libellé sont posés ici.
        etape = {**brute, "step_id": step_id, "label": libelle, "type": genre}
        if genre == "tool":
            etape.setdefault("parameters", {})
        steps.append(etape)
    return steps


class CompositionService:
    def __init__(self, db: sqlite3.Connection, call_tool: ToolCaller):
        self.db = db
        self._call_tool = call_tool
        self._sync = SyncCompositionExecutor(call_tool)
        self._durable = DurableCompositionExecutor(call_tool)
        # Les images et gros textes des résultats vont dans `runs/<run>/`, à côté de la base.
        self._stockage = StockageDesResultats(self._dossier_des_donnees())
        # L'étape `agent` : branchée par l'Atelier (`etape_agent.py`), absente sinon.
        # L'heure : injectable, pour que les épreuves règlent l'attente sans dormir.
        self._horloge: Callable[[], datetime] = _maintenant
        # Les pods (service qui dort, slot GPU) : branchés par l'Atelier, absents sinon.
        self._mobilisation: Mobilisation | None = None
        self._alerte_apres_s = ALERTE_APRES_S
        self._bail_s = BAIL_S
        # Au plus N runs qui occupent le moteur en même temps (réglable).
        self.limite_de_runs = LIMITE_DE_RUNS
        # Appelé quand un outil `composition_*` apparaît ou disparaît : le client
        # doit relire sa liste (notification MCP listChanged).
        self.a_la_liste_des_outils_changee: Callable[[], Any] | None = None
        # Les jetons d'engagement : en mémoire, comme ceux des commandes de l'Atelier.
        self._jetons_d_engagement: dict[str, dict[str, Any]] = {}
        self._lancer_un_agent: Callable[[str, dict[str, Any], str], Awaitable[dict[str, Any]]] | None = None
        self._lire_un_lancement: Callable[[str], dict[str, Any] | None] | None = None
        self._agents_exposes: Callable[[], list[dict[str, Any]]] | None = None

    def _dossier_des_donnees(self) -> Path | None:
        """Le dossier de la base ; aucun pour une base en mémoire."""
        try:
            for ligne in self.db.execute("PRAGMA database_list").fetchall():
                if ligne[1] == "main" and ligne[2]:
                    return Path(ligne[2]).parent
        except sqlite3.Error:
            log.exception("dossier de données de la passerelle introuvable")
        return None

    def _etat_json(self, run_id: str, state: RunState) -> str:
        """L'état tel qu'il s'écrit : les gros contenus sont déjà dans des fichiers."""
        return json.dumps(self._stockage.alleger_l_etat(run_id, state.to_dict()), ensure_ascii=False)

    def _etat_complet(self, brut: dict[str, Any]) -> RunState:
        """L'état tel qu'on s'en sert : les références sont remplacées par leur contenu."""
        complet = dict(brut)
        complet["step_results"] = self._stockage.rehydrater(brut.get("step_results") or {})
        return RunState.from_dict(complet)

    # ── l'étape agent ───────────────────────────────────────────────────

    def brancher_les_agents(
        self,
        lancer: Callable[[str, dict[str, Any], str], Awaitable[dict[str, Any]]],
        lire: Callable[[str], dict[str, Any] | None],
        exposes: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> None:
        """`lancer(ident, valeurs, acteur)` lance l'agent ; `lire(lancement)` rend
        le résultat de l'étape quand le lancement est fini, None sinon ;
        `exposes()` les agents que la personne a exposés comme outils
        (`{agent, outil, description, schema}`)."""
        self._lancer_un_agent = lancer
        self._lire_un_lancement = lire
        self._agents_exposes = exposes

    def agents_exposes(self) -> list[dict[str, Any]]:
        if self._agents_exposes is None:
            return []
        try:
            return [e for e in self._agents_exposes() if isinstance(e, dict) and e.get("agent") and e.get("outil")]
        except Exception:  # noqa: BLE001 — une liste illisible n'emporte pas celle des outils
            log.exception("agents exposés illisibles")
            return []

    def agent_pour_l_outil(self, nom: str) -> str | None:
        return next((str(e["agent"]) for e in self.agents_exposes() if e["outil"] == nom), None)

    async def executer_l_agent(
        self,
        ident: str,
        valeurs: Any,
        session_id: str | None = None,
        *,
        acteur: str | None = None,
        porteur: str = "",
    ) -> dict[str, Any]:
        """Une exécution de la composition implicite de l'agent ; répond dès la suspension.

        `KeyError` si l'agent n'est pas (ou plus) exposé, `EntreesInvalides` si
        les valeurs ne suivent pas ses paramètres : dans les deux cas, rien
        n'est écrit ni lancé. `acteur` remplace `composition:<exécution>` dans
        le lancement (un jeton : `jeton:<libellé>`) ; `porteur` est l'identifiant
        du jeton qui a appelé, seul à pouvoir relire l'exécution.
        """
        fiche = next((e for e in self.agents_exposes() if e["agent"] == ident), None)
        if fiche is None:
            raise KeyError(f"agent non exposé : {ident}")
        if self._lancer_un_agent is None:
            raise RuntimeError("aucun agent ne peut être lancé ici")
        schema = fiche.get("schema") or {}
        entrees = valider_les_entrees(schema, valeurs or {}, inconnus_refuses=True, strict=True)
        definition = definition_d_agent(ident, list(entrees), schema)
        comp_id = PREFIXE_AGENT + ident
        run_id = new_run_id()
        self._insert_run(
            run_id, comp_id, "running", RunState(inputs=dict(entrees)), definition, acteur or ("session" if session_id else None)
        )
        if porteur:
            from mcp_gateway.jetons_agents import noter_l_execution

            noter_l_execution(self.db, run_id, porteur)
        outcome = await DurableCompositionExecutor(
            self._appelant(session_id),
            lancer_agent=self._lanceur_pour(run_id, acteur),
            observateur=self._enregistreur(run_id),
            arret_demande=self._arret_demande(run_id),
            persister=self._persister(run_id),
            horloge=self._horloge,
            mobiliser=self._mobiliser_pour(run_id),
            apres_etape=self._apres_etape_pour(run_id),
        ).run(definition, entrees)
        log_audit(
            self.db,
            "composition.run",
            {"run_id": run_id, "composition_id": comp_id, "status": outcome.status},
        )
        return await self._apres_le_pas(run_id, comp_id, outcome.status, outcome.state, session_id)

    def _lanceur_pour(self, run_id: str, acteur: str | None = None) -> Any:
        """Le lanceur que l'exécuteur appelle : l'exécution en acteur du lancement, sauf autre acteur."""
        if self._lancer_un_agent is None:
            return None
        lancer = self._lancer_un_agent
        qui = acteur or f"composition:{run_id}"

        async def lance(ident: str, valeurs: dict[str, Any]) -> dict[str, Any]:
            return await lancer(ident, valeurs, qui)

        return lance

    def _fin_connue(self, lancement: str) -> dict[str, Any] | None:
        if self._lire_un_lancement is None or not lancement:
            return None
        try:
            return self._lire_un_lancement(lancement)
        except Exception:  # noqa: BLE001 — un registre illisible : on attendra l'avis de fin
            log.exception("lancement %s illisible", lancement)
            return None

    def _attentes_d_agent(self) -> list[tuple[str, str]]:
        """(exécution, lancement) de chaque exécution suspendue sur un agent."""
        sortie = []
        for row in self.db.execute(
            "SELECT id, state_json FROM composition_runs WHERE status = 'suspended'"
        ).fetchall():
            try:
                suspension = json.loads(row["state_json"] or "{}").get("suspension") or {}
            except (json.JSONDecodeError, AttributeError):
                continue
            if suspension.get("reason") == "agent":
                sortie.append((row["id"], str(suspension.get("lancement") or "")))
        return sortie

    async def lancement_fini(self, lancement: str) -> list[str]:
        """L'avis de fin d'un lancement : reprend les exécutions qui l'attendaient."""
        resultat = self._fin_connue(lancement)
        if resultat is None:
            return []
        repris = []
        for run_id, attendu in self._attentes_d_agent():
            if attendu == lancement and await self._reprendre_sans_lever(run_id, lancement, resultat):
                repris.append(run_id)
        return repris

    async def reprendre_les_agents_finis(self) -> list[str]:
        """Au démarrage : les lancements finis pendant que l'Atelier était arrêté."""
        repris = []
        for run_id, attendu in self._attentes_d_agent():
            resultat = self._fin_connue(attendu)
            if resultat is not None and await self._reprendre_sans_lever(run_id, attendu, resultat):
                repris.append(run_id)
        return repris

    async def _reprendre_sans_lever(self, run_id: str, lancement: str, resultat: dict[str, Any]) -> bool:
        """Une exécution en panne ne prive pas les suivantes de leur reprise."""
        try:
            return await self._reprendre_sur_agent(run_id, lancement, resultat) is not None
        except Exception:  # noqa: BLE001
            log.exception("reprise de %s après %s", run_id, lancement)
            return False

    async def _reprendre_sur_agent(
        self, run_id: str, lancement: str, resultat: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Reprend une exécution suspendue sur ce lancement ; None si elle ne l'attend plus.

        Le passage en « running » se fait avant toute attente : un second avis du
        même lancement trouve l'exécution déjà reprise et ne joue rien.
        """
        row = self.db.execute(
            "SELECT composition_id, status, state_json FROM composition_runs WHERE id = ?",
            (run_id,),
        ).fetchone()
        if not row or row["status"] != "suspended":
            return None
        state = self._etat_complet(json.loads(row["state_json"]))
        suspension = state.suspension or {}
        if suspension.get("reason") != "agent" or suspension.get("lancement") != lancement:
            return None
        return await self._reprendre_seul(
            run_id,
            row["composition_id"],
            state,
            resultat,
            suspension.get(_SESSION),
            {"lancement": lancement},
        )

    async def _reprendre_seul(
        self,
        run_id: str,
        comp_id: str,
        state: RunState,
        reponse: Any,
        session_id: str | None,
        audit: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Reprend une exécution suspendue sans personne : agent fini, job fini, échéance.

        Le passage en « running » se fait avant toute attente : un second avis
        pour la même attente trouve l'exécution déjà reprise et ne joue rien
        (None). Tout ce qui suit est couvert : une exécution passée « running »
        que rien ne finit n'est plus jamais relue, elle resterait bloquée.
        """
        definition = self._definition_du_run(run_id, comp_id, state)
        if not self._update_run(run_id, "running", state, attendu="suspended"):
            return None
        try:
            outcome = await DurableCompositionExecutor(
                self._appelant(session_id),
                lancer_agent=self._lanceur_pour(run_id),
                observateur=self._enregistreur(run_id),
                arret_demande=self._arret_demande(run_id),
                persister=self._persister(run_id),
                horloge=self._horloge,
                mobiliser=self._mobiliser_pour(run_id),
                apres_etape=self._apres_etape_pour(run_id),
                lancer_sous_composition=self._sous_compositions_pour(run_id, session_id),
            ).resume(definition, state, reponse)
            log_audit(
                self.db,
                "composition.resume",
                {"run_id": run_id, "composition_id": comp_id, "status": outcome.status, **audit},
            )
            return await self._apres_le_pas(run_id, comp_id, outcome.status, outcome.state, session_id)
        except Exception as exc:  # noqa: BLE001
            log.exception("reprise de %s", run_id)
            state.error = f"{type(exc).__name__}: {exc}"
            state.suspension = None
            state.current_step_id = None
            self._update_run(run_id, "failed", state)
            return self._run_result(run_id, comp_id, "failed", state)

    # ── l'étape subcomposition ──────────────────────────────────────────

    def _trouver_la_composition(self, reference: str) -> dict[str, Any] | None:
        """La composition qu'une étape désigne : par identifiant, sinon par nom ; None si elle n'existe pas.

        `ValueError` si le nom désigne plusieurs compositions : on ne devine pas.
        """
        reference = reference.strip()
        ligne = self.db.execute("SELECT id, name FROM compositions WHERE id = ?", (reference,)).fetchone()
        if ligne:
            return dict(ligne)
        lignes = self.db.execute("SELECT id, name FROM compositions WHERE name = ?", (reference,)).fetchall()
        if not lignes:
            lignes = [
                r
                for r in self.db.execute("SELECT id, name FROM compositions").fetchall()
                if str(r["name"]).casefold() == reference.casefold()
            ]
        if len(lignes) > 1:
            raise ValueError(
                f"« {reference} » désigne {len(lignes)} compositions : nommez-la par son identifiant "
                f"({', '.join(str(r['id']) for r in lignes)})"
            )
        return dict(lignes[0]) if lignes else None

    def _profondeur_du_run(self, run_id: str) -> int:
        """Combien de runs parents ce run a au-dessus de lui (0 pour un run lancé directement)."""
        profondeur = 0
        courant = run_id
        while profondeur <= PROFONDEUR_MAX + 1:
            ligne = self.db.execute(
                "SELECT launched_by, parent_run_id FROM composition_runs WHERE id = ?", (courant,)
            ).fetchone()
            if not ligne or not str(ligne["launched_by"] or "").startswith(PREFIXE_SOUS_COMPOSITION) or not ligne["parent_run_id"]:
                return profondeur
            profondeur += 1
            courant = ligne["parent_run_id"]
        return profondeur

    def _sous_compositions_pour(self, run_id: str, session_id: str | None) -> Any:
        """Ce que l'exécuteur du run appelle pour lancer une étape `subcomposition`.

        Le fils est un run à part : sa propre chronologie, ses propres reprises.
        Il s'exécute sous la session du parent, donc sous le profil de son
        lanceur : une composition fille ne donne jamais plus de droits.
        """

        async def lance(reference: str, entrees: dict[str, Any]) -> dict[str, Any]:
            cible = self._trouver_la_composition(reference)
            if cible is None:
                raise ValueError(f"la composition « {reference} » est introuvable")
            niveau = self._profondeur_du_run(run_id) + 1
            if niveau > PROFONDEUR_MAX:
                raise ValueError(
                    f"profondeur maximale dépassée : au plus {PROFONDEUR_MAX} niveaux de sous-compositions "
                    f"(« {cible['name']} » serait le niveau {niveau})"
                )
            lancement = await self.execute(
                cible["id"],
                entrees,
                session_id=session_id,
                acteur=f"{PREFIXE_SOUS_COMPOSITION}{run_id}",
                enfant_de=run_id,
            )
            fils = {
                "run_id": lancement["run_id"],
                "composition": cible["name"],
                "status": lancement["status"],
                "erreur": lancement.get("error"),
            }
            if lancement["status"] == "completed":
                fils["resultat"] = self._resultat_du_fils(lancement["run_id"], cible["name"])
            return fils

        return lance

    def _resultat_du_fils(self, run_id: str, nom: str) -> dict[str, Any]:
        """Le résultat qu'un fils terminé donne à l'étape de son parent : celui de sa dernière étape réussie.

        Comme si cette étape avait été écrite dans le parent : `${fils.structured.x}`
        se lit pareil. Le run et la composition y sont ajoutés pour les retrouver.
        """
        ligne = self.db.execute("SELECT state_json FROM composition_runs WHERE id = ?", (run_id,)).fetchone()
        etat = self._etat_complet(json.loads(ligne["state_json"])) if ligne else RunState()
        derniere: Any = None
        for etape in reversed(list(etat.step_results)):
            if etat.step_status.get(etape) == "succeeded":
                derniere = etat.step_results[etape]
                break
        base = dict(derniere) if isinstance(derniere, dict) else {"text": "", "structured": derniere}
        base.pop("content", None)  # double `text` et `structured` : le parent n'en garde pas une troisième copie
        return {**base, "run_id": run_id, "composition": nom}

    async def _reprendre_le_parent(self, enfant_id: str) -> dict[str, Any] | None:
        """Un fils est terminé : si son parent l'attend, le parent reprend. None si rien n'est à reprendre.

        Appelé à la fin de chaque pas d'un run, et par le planificateur pour ce
        qui a échappé à ce chemin (annulation, expiration, arrêt de l'Atelier).
        Le passage du parent en « running » est atomique : un second appel ne rejoue rien.
        """
        ligne = self.db.execute(
            "SELECT status, launched_by, parent_run_id, state_json FROM composition_runs WHERE id = ?", (enfant_id,)
        ).fetchone()
        if (
            not ligne
            or ligne["status"] not in ("completed", "failed", "abandoned")
            or not ligne["parent_run_id"]
            or not str(ligne["launched_by"] or "").startswith(PREFIXE_SOUS_COMPOSITION)
        ):
            return None
        parent = self.db.execute(
            "SELECT composition_id, status, state_json FROM composition_runs WHERE id = ?", (ligne["parent_run_id"],)
        ).fetchone()
        if not parent or parent["status"] != "suspended":
            return None
        etat = self._etat_complet(json.loads(parent["state_json"]))
        suspension = etat.suspension or {}
        if suspension.get("reason") != "subcomposition" or suspension.get("run_id") != enfant_id:
            return None
        nom = str(suspension.get("composition") or "")
        reponse: dict[str, Any] = {"status": ligne["status"], "run_id": enfant_id, "composition": nom}
        if ligne["status"] == "completed":
            reponse["resultat"] = self._resultat_du_fils(enfant_id, nom)
        else:
            reponse["erreur"] = json.loads(ligne["state_json"]).get("error")
        return await self._reprendre_seul(
            ligne["parent_run_id"],
            parent["composition_id"],
            etat,
            reponse,
            suspension.get(_SESSION),
            {"sous_composition": enfant_id},
        )

    async def _reprendre_le_parent_sans_lever(self, enfant_id: str) -> dict[str, Any] | None:
        try:
            return await self._reprendre_le_parent(enfant_id)
        except Exception:  # noqa: BLE001 — la fin d'un fils ne doit pas faire échouer la lecture de son résultat
            log.exception("reprise du parent après la fin de %s", enfant_id)
            return None

    async def reprendre_les_sous_compositions_finies(self, maintenant: datetime | None = None) -> list[str]:
        """Les parents dont le fils a fini sans que personne les prévienne : annulation, expiration, arrêt de l'Atelier."""
        repris: list[str] = []
        for run_id, suspension in self._attentes_en_cours():
            if suspension.get("reason") != "subcomposition" or not suspension.get("run_id"):
                continue
            if await self._reprendre_le_parent_sans_lever(str(suspension["run_id"])) is not None:
                repris.append(run_id)
        return repris

    def _enfants_en_cours(self, run_id: str) -> list[str]:
        return [
            ligne["id"]
            for ligne in self.db.execute(
                """SELECT id FROM composition_runs
                   WHERE parent_run_id = ? AND launched_by LIKE ? AND status IN ('suspended', 'running')""",
                (run_id, f"{PREFIXE_SOUS_COMPOSITION}%"),
            ).fetchall()
        ]

    # ── les pods : prendre, attendre, rendre ────────────────────────────

    def brancher_les_pods(
        self,
        fournisseur: FournisseurDePods,
        *,
        alerte_apres_s: float = ALERTE_APRES_S,
        bail_s: float = BAIL_S,
    ) -> None:
        """Branche ce qui sait réveiller un service et basculer le GPU (l'Onyxia, dans l'Atelier)."""
        self._mobilisation = Mobilisation(self.db, fournisseur, noter=self._noter)
        self._alerte_apres_s = float(alerte_apres_s)
        self._bail_s = float(bail_s)

    def _mobiliser_pour(self, run_id: str) -> Any:
        if self._mobilisation is None:
            return None
        mobilisation = self._mobilisation

        async def mobiliser(step: Any, state: RunState) -> dict[str, Any] | None:
            try:
                attente = await mobilisation.preparer(run_id, step.step_id, step._raw, self._horloge())
            except MobilisationImpossible as exc:
                raise ValueError(str(exc)) from exc
            return attente

        return mobiliser

    def _apres_etape_pour(self, run_id: str) -> Any:
        if self._mobilisation is None:
            return None
        mobilisation = self._mobilisation

        async def apres(step: Any) -> None:
            try:
                await mobilisation.rendre(run_id, self._horloge(), etape=step.step_id)
            except Exception:  # noqa: BLE001 — un rendu qui échoue sera repris par le balayage
                log.exception("rendu après l'étape %s du run %s", step.step_id, run_id)

        return apres

    def ressources(self, run_id: str | None = None) -> list[dict[str, Any]]:
        """Ce que les runs ont pris ou attendent d'un pod."""
        return Registre(self.db).lignes(run_id)

    def file_du_gpu(self) -> list[dict[str, Any]]:
        """La file d'attente du slot GPU, par ordre d'arrivée, avec qui le tient."""
        sortie: list[dict[str, Any]] = []
        for rang, ligne in enumerate(Registre(self.db).file_du_gpu(), start=1):
            brut = self.db.execute(
                "SELECT json_extract(state_json, '$.suspension') AS s FROM composition_runs WHERE id = ?",
                (ligne["run_id"],),
            ).fetchone()
            try:
                suspension = json.loads(brut["s"]) if brut and brut["s"] else {}
            except (json.JSONDecodeError, TypeError):
                suspension = {}
            sortie.append(
                {
                    "run_id": ligne["run_id"],
                    "step_id": ligne["step_id"],
                    "projet": ligne["reference"],
                    "position": rang,
                    "depuis": ligne["en_file_depuis"],
                    "detenteur": suspension.get("detenteur"),
                    "externe": bool(suspension.get("externe")),
                    "service": bool(suspension.get("service")),
                }
            )
        return sortie

    async def avancer_les_ressources(self, maintenant: datetime | None = None) -> list[str]:
        """Reprend les runs dont le pod est devenu disponible, par ordre d'arrivée dans la file."""
        if self._mobilisation is None:
            return []
        maintenant = maintenant or self._horloge()
        attentes = [(r, s) for r, s in self._attentes_en_cours() if s.get("reason") == "ressource"]
        attentes.sort(key=lambda a: str(a[1].get("en_file_depuis") or ""))
        reprises: list[str] = []
        for run_id, _ in attentes:
            try:
                if await self._avancer_une_ressource(run_id, maintenant):
                    reprises.append(run_id)
            except Exception:  # noqa: BLE001 — un run en panne ne prive pas les autres
                log.exception("attente d'un pod du run %s", run_id)
        return reprises

    async def _avancer_une_ressource(self, run_id: str, maintenant: datetime) -> bool:
        assert self._mobilisation is not None
        ligne = self.db.execute(
            "SELECT composition_id, status, state_json FROM composition_runs WHERE id = ?", (run_id,)
        ).fetchone()
        if not ligne or ligne["status"] != "suspended":
            return False
        state = self._etat_complet(json.loads(ligne["state_json"]))
        susp = dict(state.suspension or {})
        if susp.get("reason") != "ressource":
            return False
        comp_id = ligne["composition_id"]
        session_id = susp.get(_SESSION)
        definition = self._definition_du_run(run_id, comp_id, state)
        etape = _etape(definition, str(susp.get("step_id")))
        if etape is None:
            return False
        depuis = _date(susp.get("en_file_depuis")) or maintenant
        attendu_s = max(0.0, (maintenant - depuis).total_seconds())
        nom = "le GPU" if susp.get("genre") == "gpu" else f"le service « {susp.get('reference')} »"

        if attendu_s >= float(susp.get("attente_max_s") or 0):
            erreur = (
                f"Étape « {susp.get('step_id')} » : {nom} (projet « {susp.get('reference')} ») "
                f"est resté indisponible pendant {float(susp['attente_max_s']):g} s."
                if susp.get("genre") == "gpu"
                else f"Étape « {susp.get('step_id')} » : {nom} n'a pas répondu en {float(susp['attente_max_s']):g} s."
            )
            return await self._reprendre_seul(
                run_id, comp_id, state, {"ressource": "echec", "erreur": erreur}, session_id, {"pod": "delai"}
            ) is not None
        try:
            nouvelle = await self._mobilisation.preparer(run_id, str(susp["step_id"]), etape._raw, maintenant)
        except MobilisationImpossible as exc:
            return await self._reprendre_seul(
                run_id, comp_id, state, {"ressource": "echec", "erreur": str(exc)}, session_id, {"pod": "impossible"}
            ) is not None
        if nouvelle is None:
            return await self._reprendre_seul(
                run_id, comp_id, state, {"ressource": "prete"}, session_id, {"pod": "pret"}
            ) is not None

        change = False
        for cle in ("detenteur", "externe", "service", "position", "etat"):
            if nouvelle.get(cle) != susp.get(cle):
                susp[cle] = nouvelle.get(cle)
                change = True
        seuil = float(nouvelle.get("alerte_apres_s") or self._alerte_apres_s)
        if attendu_s >= seuil and not susp.get("alerte_envoyee"):
            susp["alerte_envoyee"] = True
            change = True
            self._noter(
                run_id,
                "ressource_alerte",
                str(susp.get("step_id")),
                {
                    "genre": susp.get("genre"),
                    "reference": susp.get("reference"),
                    "detenteur": susp.get("detenteur"),
                    "externe": bool(susp.get("externe")),
                    "service": bool(susp.get("service")),
                    "attendu_s": int(attendu_s),
                },
            )
            self._prevenir_ressource(run_id, susp, attendu_s)
        if change:
            state.suspension = susp
            self._update_run(run_id, "suspended", state, attendu="suspended")
        return False

    def _prevenir_ressource(self, run_id: str, susp: dict[str, Any], attendu_s: float) -> None:
        """Dit à la personne qu'un run attend un pod depuis longtemps ; l'attente ne cesse pas pour autant."""
        try:
            from mcp_gateway.notifications import prevenir

            ligne = self.db.execute(
                """SELECT c.name FROM composition_runs r
                   JOIN compositions c ON c.id = r.composition_id WHERE r.id = ?""",
                (run_id,),
            ).fetchone()
            nom = _lisible(ligne["name"] if ligne else "") or "Une composition"
            minutes = max(1, int(attendu_s // 60))
            if susp.get("genre") == "gpu":
                qui = susp.get("detenteur") or "un autre projet"
                nature = " (un service interactif : le suspendre arrête sa session)" if susp.get("service") else ""
                corps = (
                    f"Elle attend le GPU depuis {minutes} min : il est tenu par « {qui} »{nature}. "
                    "Vous pouvez continuer d'attendre, libérer le détenteur ou annuler l'exécution."
                )
            elif susp.get("etat") == "non_deploye":
                corps = (
                    f"Le service « {susp.get('reference')} » n'est pas déployé. Le déployer engage le quota : "
                    "c'est votre décision. L'exécution reprendra seule dès qu'il répondra."
                )
            else:
                corps = f"Le service « {susp.get('reference')} » ne répond pas depuis {minutes} min."
            prevenir(self.db, f"{nom} — attend un pod", corps, url="/#gateway", tag=f"run-{run_id}", run_id="")
        except Exception as exc:  # noqa: BLE001
            log.warning("Notification d'attente de pod non envoyée : %s", exc)

    async def liberer_le_detenteur(self, run_id: str) -> None:
        """Libère le slot GPU pour le run en file : décision de la personne, jamais d'un modèle.

        Un pod que l'Atelier gère se libère d'ici, de même qu'un service
        interactif déclaré au courtier (la confirmation que celui-ci exige est
        transmise : c'est la personne qui décide) ; un détenteur externe se
        libère là où il tourne.
        """
        if self._mobilisation is None:
            raise ValueError("Aucun pod n'est branché ici.")
        ligne = self.get_run(run_id)
        if not ligne:
            raise KeyError(run_id)
        susp = (ligne.get("state") or {}).get("suspension") or {}
        if ligne["status"] != "suspended" or susp.get("reason") != "ressource" or susp.get("genre") != "gpu":
            raise ValueError("Cette exécution n'attend pas le GPU.")
        detenteur = susp.get("detenteur")
        if not detenteur:
            raise ValueError("Le GPU n'est tenu par personne.")
        if susp.get("externe"):
            raise ValueError(
                f"Le GPU est tenu par « {detenteur} », hors de l'Atelier : il ne se libère pas d'ici."
            )
        service = bool(susp.get("service"))
        if service:
            await self._mobilisation.fournisseur.rendre_gpu(str(detenteur), confirme=True)
        else:
            await self._mobilisation.fournisseur.rendre_gpu(str(detenteur))
        self._noter(
            run_id,
            "ressource_detenteur_libere",
            str(susp.get("step_id")),
            {"detenteur": detenteur, "service": service},
        )

    async def balayer_les_ressources(self, maintenant: datetime | None = None) -> list[str]:
        """Rend ce que des runs finis ou morts retiennent encore."""
        if self._mobilisation is None:
            return []
        return await self._mobilisation.balayer(maintenant or self._horloge(), bail_s=self._bail_s)

    # ── ce que le planificateur relit ───────────────────────────────────

    def _attentes_en_cours(self) -> list[tuple[str, dict[str, Any]]]:
        """(exécution, suspension) de chaque exécution suspendue, sans charger leurs résultats."""
        sortie: list[tuple[str, dict[str, Any]]] = []
        for ligne in self.db.execute(
            "SELECT id, json_extract(state_json, '$.suspension') AS suspension "
            "FROM composition_runs WHERE status = 'suspended'"
        ).fetchall():
            try:
                suspension = json.loads(ligne["suspension"]) if ligne["suspension"] else None
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(suspension, dict):
                sortie.append((ligne["id"], suspension))
        return sortie

    async def reprendre_les_echeances(self, maintenant: datetime | None = None) -> list[str]:
        """Reprend les attentes de durée dont l'heure est venue ; rend les exécutions reprises."""
        maintenant = maintenant or self._horloge()
        reprises: list[str] = []
        for run_id, suspension in self._attentes_en_cours():
            echeance = _date(suspension.get("resume_at")) if suspension.get("reason") == "wait_until" else None
            if echeance is None or echeance > maintenant:
                continue
            if await self._reprendre_sans_lever_une_echeance(run_id, maintenant):
                reprises.append(run_id)
        return reprises

    async def _reprendre_sans_lever_une_echeance(self, run_id: str, maintenant: datetime) -> bool:
        try:
            ligne = self.db.execute(
                "SELECT composition_id, status, state_json FROM composition_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if not ligne or ligne["status"] != "suspended":
                return False
            state = self._etat_complet(json.loads(ligne["state_json"]))
            suspension = state.suspension or {}
            if suspension.get("reason") != "wait_until":
                return False
            resultat = await self._reprendre_seul(
                run_id,
                ligne["composition_id"],
                state,
                {"resumed_at": maintenant.isoformat()},
                suspension.get(_SESSION),
                {"echeance": True},
            )
            return resultat is not None
        except Exception:  # noqa: BLE001 — un run en panne ne prive pas les autres
            log.exception("reprise à l'échéance de %s", run_id)
            return False

    async def sonder_les_jobs_dus(self, maintenant: datetime | None = None) -> list[str]:
        """Interroge chaque job dont l'heure est venue ; rend les exécutions qui ont avancé."""
        maintenant = maintenant or self._horloge()
        avancees: list[str] = []
        for run_id, suspension in self._attentes_en_cours():
            if suspension.get("reason") != "poll":
                continue
            due = _date(suspension.get("next_poll_at"))
            if due is not None and due > maintenant:
                continue
            try:
                if await self.sonder(run_id, maintenant) is not None:
                    avancees.append(run_id)
            except Exception:  # noqa: BLE001 — un job en panne ne prive pas les autres
                log.exception("interrogation du run %s", run_id)
        return avancees

    def faire_expirer(self, maintenant: datetime | None = None) -> list[str]:
        """Fait échouer les demandes dont le délai déclaré est dépassé."""
        maintenant = maintenant or self._horloge()
        expirees: list[str] = []
        for run_id, suspension in self._attentes_en_cours():
            limite = _date(suspension.get("expire_at"))
            if limite is None or limite > maintenant:
                continue
            ligne = self.get_run(run_id)
            if not ligne or ligne["status"] != "suspended":
                continue
            state = RunState.from_dict(ligne.get("state") or {})
            etape = str(suspension.get("step_id") or "")
            state.error = (
                f"Délai d'attente dépassé : l'étape « {etape} » attendait une réponse "
                f"depuis plus de {float(suspension.get('ttl_seconds') or 0):g} s."
            )
            state.step_status[etape] = "failed"
            state.suspension = None
            state.current_step_id = None
            if self._update_run(run_id, "failed", state, attendu="suspended"):
                self._noter(run_id, "run_failed", etape, {"erreur": state.error, "expiree": True})
                expirees.append(run_id)
        return expirees

    # ── l'attente par interrogation ─────────────────────────────────────

    async def sonder(self, run_id: str, maintenant: datetime | None = None) -> dict[str, Any] | None:
        """Interroge le job qu'une étape `wait_until.poll` attend, si c'est l'heure.

        Rend None tant que le job tourne (ou si rien n'est dû) ; rend le
        résultat du run quand l'interrogation le fait avancer ou échouer.
        Aucun appel manuel : le planificateur la déclenche à l'échéance.
        """
        maintenant = maintenant or self._horloge()
        ligne = self.db.execute(
            "SELECT composition_id, status, state_json FROM composition_runs WHERE id = ?", (run_id,)
        ).fetchone()
        if not ligne or ligne["status"] != "suspended":
            return None
        state = self._etat_complet(json.loads(ligne["state_json"]))
        susp = state.suspension or {}
        if susp.get("reason") != "poll":
            return None
        due = _date(susp.get("next_poll_at"))
        if due is not None and due > maintenant:
            return None
        comp_id = ligne["composition_id"]
        definition = self._definition_du_run(run_id, comp_id, state)
        etape = _etape(definition, str(susp.get("step_id")))
        poll = ((etape.wait_until or {}).get("poll") or {}) if etape else {}
        if not poll:
            return None
        session_id = susp.get(_SESSION)
        n = int(susp.get("polls") or 0) + 1
        debut = _date(susp.get("started_at")) or maintenant
        ecoule = max(0.0, (maintenant - debut).total_seconds())
        outil = str(poll["tool"])

        resultat: dict[str, Any] | None = None
        erreur: str | None = None
        try:
            params = resolve_value(poll.get("parameters") or {}, state.inputs, state.step_results)
            brut = await self._appelant(session_id)(outil, params if isinstance(params, dict) else {})
            resultat = _normalize_tool_result(brut)
            if resultat["isError"]:
                erreur = (resultat["text"] or "").strip() or "réponse d'erreur sans détail"
        except Exception as exc:  # noqa: BLE001 — une panne du service de statut n'est pas celle du job
            erreur = f"{type(exc).__name__}: {exc}"

        erreurs = int(susp.get("errors") or 0)
        reponse: dict[str, Any] | None = None
        if erreur is not None:
            erreurs += 1
            issue = "erreur"
            if erreurs >= int(susp.get("max_errors") or 1):
                issue = "echec"
                reponse = {
                    "sondage": "echec",
                    "erreur": f"Étape « {susp.get('step_id')} » : {erreurs} interrogations de {outil} "
                    f"en erreur de suite : {erreur[:300]}",
                }
        else:
            erreurs = 0
            assert resultat is not None
            if poll.get("failed_when") and evaluer(poll["failed_when"], resultat):
                issue = "echec"
                reponse = {
                    "sondage": "echec",
                    "erreur": f"Étape « {susp.get('step_id')} » : le job a échoué "
                    f"(dernier statut : {_resume_du_statut(resultat)})",
                }
            elif evaluer(poll["done_when"], resultat):
                issue = "fini"
                reponse = {
                    "sondage": "fini",
                    "resultat": {**resultat, "polls": n, "waited_seconds": int(ecoule)},
                }
            else:
                issue = "en_cours"
        if reponse is None and ecoule >= float(susp.get("max_seconds") or SONDAGE_CHAQUE_S):
            issue = "echec"
            reponse = {
                "sondage": "echec",
                "erreur": f"Étape « {susp.get('step_id')} » : le job n'a pas fini en "
                f"{float(susp['max_seconds']):g} s ({n} interrogations)"
                + (f" ; dernier statut : {_resume_du_statut(resultat)}" if resultat else ""),
            }

        detail: dict[str, Any] = {"n": n, "issue": issue}
        if resultat is not None:
            detail["statut"] = _resume_du_statut(resultat)
        if erreur is not None:
            detail["erreur"] = erreur[:300]
        self._noter(run_id, "poll", str(susp.get("step_id")), detail)

        if reponse is not None:
            return await self._reprendre_seul(
                run_id, comp_id, state, reponse, session_id, {"interrogations": n}
            )
        susp["polls"] = n
        susp["errors"] = erreurs
        susp["next_poll_at"] = (maintenant + timedelta(seconds=float(susp.get("every_seconds") or SONDAGE_CHAQUE_S))).isoformat()
        state.suspension = susp
        self._update_run(run_id, "suspended", state, attendu="suspended")
        return None


    async def _apres_le_pas(
        self, run_id: str, comp_id: str, status: str, state: RunState, session_id: str | None
    ) -> dict[str, Any]:
        """Écrit l'état ; une attente d'agent garde la session, et reprend
        aussitôt si le lancement a déjà fini (un échec en une fraction de seconde
        arrive avant que l'exécution soit écrite « suspendue »)."""
        suspension = state.suspension or {}
        en_attente_d_agent = status == "suspended" and suspension.get("reason") == "agent"
        if status == "suspended" and suspension.get("reason") in _ATTENTES_SANS_PERSONNE and session_id:
            suspension[_SESSION] = session_id
        if not self._update_run(run_id, status, state, attendu="running"):
            # Le run n'est plus « en cours » : il a été annulé pendant l'étape.
            # Ce qui est écrit est la vérité ; la fin de l'étape n'y change rien.
            stocke = self.get_run(run_id) or {}
            return self._run_result(
                run_id, comp_id, str(stocke.get("status") or status), RunState.from_dict(stocke.get("state") or {})
            )
        if status in ("completed", "failed", "suspended"):
            self._noter(
                run_id, f"run_{status}", None, {"erreur": state.error} if state.error else {}
            )
        if status in ("completed", "failed", "abandoned") and self._mobilisation is not None:
            # Dans tous les cas de fin : un run qui plante ne garde jamais le GPU.
            await self._mobilisation.rendre(run_id, self._horloge())
        if status == "suspended" and suspension.get("reason") == "ressource" and suspension.get("demande_personne"):
            self._prevenir_ressource(run_id, suspension, 0)
        if en_attente_d_agent:
            lancement = str(suspension.get("lancement") or "")
            deja = self._fin_connue(lancement)
            if deja is not None:
                repris = await self._reprendre_sur_agent(run_id, lancement, deja)
                if repris is not None:
                    return repris
        if status == "suspended" and suspension.get("reason") == "subcomposition":
            # Le fils a pu finir avant que le parent soit écrit « suspendu » : il ne reviendrait plus.
            repris = await self._reprendre_le_parent_sans_lever(str(suspension.get("run_id") or ""))
            if repris is not None:
                return repris
        if status in ("completed", "failed", "abandoned"):
            # Si ce run est le fils d'une étape qui l'attend, son parent reprend.
            await self._reprendre_le_parent_sans_lever(run_id)
        return self._run_result(run_id, comp_id, status, state)

    def _appelant(self, session_id: str | None):
        """Lie la session à l'appelant d'outils, pour que le garde de profil sache.

        Une étape de composition passait par `internal=True`, qui court-circuite
        le contrôle entièrement : enregistrer une composition appelant
        `compute__exec` puis la lancer suffisait à sortir de son profil. Elle
        s'exécute donc sous celui de qui l'a lancée.

        Tous les appelants ne savent pas recevoir une session — les doubles des
        épreuves n'ont que deux paramètres. On ne la transmet qu'à qui l'accepte,
        plutôt que de faire dépendre le moteur d'une signature.
        """
        if session_id is None:
            return self._call_tool
        try:
            params = inspect.signature(self._call_tool).parameters
        except (TypeError, ValueError):
            return self._call_tool
        variadique = any(
            p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in params.values()
        )
        if len(params) < 3 and not variadique:
            return self._call_tool

        async def lie(nom: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return await self._call_tool(nom, arguments, session_id)

        return lie

    def bind_call_tool(self, call_tool: ToolCaller) -> None:
        """Rebranche le routeur MCP complet (meta-outils + upstream)."""
        self._call_tool = call_tool
        self._sync = SyncCompositionExecutor(call_tool)
        self._durable = DurableCompositionExecutor(call_tool)

    def list_compositions(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self.db.execute(
                "SELECT * FROM compositions WHERE status = ? ORDER BY created_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = self.db.execute(
                "SELECT * FROM compositions ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_summary(dict(r)) for r in rows]

    # ── Variantes d'outil ────────────────────────────────────────────────

    def _source_de_l_outil(self, outil: str) -> tuple[dict[str, Any] | None, bool]:
        """Le schéma d'un outil tel que le cache de la passerelle le connaît, et si son service y est connu.

        `(None, True)` : le service est connu mais l'outil n'en fait plus partie ;
        `(None, False)` : rien ne permet d'en juger (cache jamais rempli).
        """
        try:
            ligne = self.db.execute(
                "SELECT schema_json FROM upstream_tool_cache WHERE qualified_name = ? LIMIT 1", (outil,)
            ).fetchone()
            if ligne is not None:
                brut = ligne[0]
                try:
                    return (json.loads(brut) if brut else {}), True
                except json.JSONDecodeError:
                    return {}, True
            prefixe = outil.split("__")[0] + "__"
            n = self.db.execute(
                "SELECT COUNT(*) FROM upstream_tool_cache WHERE substr(qualified_name, 1, ?) = ?",
                (len(prefixe), prefixe),
            ).fetchone()[0]
            return None, n > 0
        except sqlite3.Error:
            return None, False

    def derive_de_la_variante(self, definition: CompositionDefinition) -> dict[str, Any] | None:
        """Ce qui rend une variante obsolète (outil disparu ou changé), ou `None`."""
        outil = definition.source_tool()
        if not outil:
            return None
        schema, serveur_connu = self._source_de_l_outil(outil)
        return variantes.etat_de_derive(outil, definition.variant, schema, serveur_connu=serveur_connu)

    def creer_variante(
        self,
        *,
        outil: str,
        slug: str,
        nom: str,
        description: str = "",
        modes: dict[str, Any] | None = None,
        parametres: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], list[str]]:
        """Fabrique une variante : la compose, l'écrit en brouillon, rend aussi ce qui mérite une mise en garde.

        `modes` : `{paramètre: {mode, name, description, default, value}}` ; ce qu'il ne cite pas
        reste exposé. `parametres` est l'ancienne forme (des valeurs fixées) : seuls les
        paramètres obligatoires non fixés restent alors exposés.
        """
        schema, _ = self._source_de_l_outil(outil)
        if modes is None:
            specs = {k: {"mode": variantes.MODE_FIXE, "value": v} for k, v in (parametres or {}).items()}
            reste = "requis"
        else:
            specs, reste = modes, "tout"
        compilation = variantes.compiler(outil, schema, specs, reste=reste)
        schema_entrees = compilation.input_schema
        # Une valeur imposée peut citer une entrée (`${input.x}`) : elle se déclare aussi.
        for cle in _entrees_referencees([{"parameters": compilation.parametres}]):
            if cle not in schema_entrees["properties"]:
                schema_entrees["properties"][cle] = {"type": "string", "title": cle}
                schema_entrees["required"].append(cle)
        cree = self.create_from_steps(
            nom=slug,
            description=description or nom,
            etapes=[{"tool": outil, "label": nom, "parameters": compilation.parametres}],
            schema_entrees=schema_entrees,
            variante=compilation.bloc,
        )
        return cree, compilation.avertissements

    def reconfirmer_la_source(self, comp_id: str) -> dict[str, Any]:
        """Remet une variante à jour de l'outil source tel qu'il est maintenant, si elle s'y accorde encore.

        Les modes de la variante sont rejoués contre le schéma actuel : un paramètre qui a
        disparu, une valeur qui n'est plus permise ou un nouveau paramètre obligatoire que
        rien ne couvre sont refusés (`VarianteInvalide`), et rien n'est écrit.
        """
        ligne = self.db.execute("SELECT definition_json FROM compositions WHERE id = ?", (comp_id,)).fetchone()
        if not ligne:
            raise KeyError(comp_id)
        brute = json.loads(ligne["definition_json"])
        definition = CompositionDefinition.from_dict(brute)
        outil = definition.source_tool()
        if not outil:
            raise ValueError("Cette composition n'est pas une variante d'outil.")
        schema, serveur_connu = self._source_de_l_outil(outil)
        if schema is None:
            raise variantes.VarianteInvalide(
                [f"L'outil « {outil} » n'existe plus : il n'y a rien à reconfirmer."]
                if serveur_connu
                else [f"L'outil « {outil} » n'est pas connu de la passerelle pour l'instant : réessayez quand son service est sondé."]
            )
        compilation = variantes.compiler(outil, schema, variantes.modes_depuis(brute, outil), reste="aucun")
        brute["steps"][0]["parameters"] = compilation.parametres
        brute["input_schema"] = compilation.input_schema
        brute["variant"] = compilation.bloc
        nouvelle = CompositionDefinition.from_dict(brute)
        problemes = problemes_d_ecriture(nouvelle)
        if problemes:
            raise DefinitionRefusee(problemes)
        self.db.execute(
            "UPDATE compositions SET definition_json = ? WHERE id = ?",
            (json.dumps(nouvelle.to_dict(), ensure_ascii=False), comp_id),
        )
        self.db.commit()
        log_audit(self.db, "composition.variante_reconfirmee", {"id": comp_id, "outil": outil})
        return self.get_composition(comp_id)  # type: ignore[return-value]

    def get_composition(self, comp_id: str) -> dict[str, Any] | None:
        row = self.db.execute(
            "SELECT * FROM compositions WHERE id = ?", (comp_id,)
        ).fetchone()
        if not row:
            return None
        return self._row_to_detail(dict(row))

    def _load_definition(
        self, comp_id: str, entrees: dict[str, Any] | None = None, *, reprise: bool = False
    ) -> CompositionDefinition:
        if comp_id.startswith(PREFIXE_AGENT):
            # Seulement pour reprendre une exécution déjà lancée par l'outil :
            # `execute("agent:<id>")` lancerait sinon un agent non exposé.
            if not reprise:
                raise KeyError(comp_id)
            # Reconstruite des entrées de l'exécution : la liste des agents
            # exposés peut avoir changé, ou n'être pas encore branchée.
            return definition_d_agent(comp_id[len(PREFIXE_AGENT):], list(entrees or {}))
        row = self.db.execute(
            "SELECT definition_json FROM compositions WHERE id = ?", (comp_id,)
        ).fetchone()
        if not row:
            raise KeyError(comp_id)
        return CompositionDefinition.from_dict(json.loads(row["definition_json"]))

    def engagements(self, definition: CompositionDefinition, _vus: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        """Ce que la composition engage, celles qu'elle lance comprises.

        Le parent qui en lance une autre engage ce qu'engage sa fille : c'est
        lui que la personne a confirmé, et le fils ne le redemande pas.
        """
        sortie = engagements_de(definition)
        for etape in definition.steps:
            if etape.type != "subcomposition":
                continue
            reference = str((etape._raw.get("subcomposition") or {}).get("composition") or "").strip()
            try:
                cible = self._trouver_la_composition(reference) if reference else None
                fille = self._load_definition(cible["id"]) if cible and cible["id"] not in _vus else None
            except (ValueError, KeyError):
                continue  # introuvable ou ambiguë : l'écriture et l'exécution le disent
            if cible is None or fille is None:
                continue
            for engagement in self.engagements(fille, (*_vus, cible["id"])):
                sortie.append({**engagement, "etape": f"{etape.step_id}/{engagement['etape']}"})
        return sortie

    def _valider_l_ecriture(self, comp: CompositionDefinition, comp_id: str | None = None) -> None:
        """La validation commune, plus ce que seule la base sait : les compositions que celle-ci lance."""
        problemes = problemes_d_ecriture(comp) + self.problemes_de_sous_compositions(comp, comp_id)
        if problemes:
            raise DefinitionRefusee(problemes)

    def problemes_de_sous_compositions(self, definition: CompositionDefinition, comp_id: str | None = None) -> list[str]:
        """Les écarts d'une définition vis-à-vis des compositions qu'elle lance : cible introuvable, cycle, profondeur.

        `comp_id` est la composition qu'on est en train d'écrire (None pour une nouvelle) :
        c'est elle qu'un cycle ramènerait à son point de départ.
        """
        problemes: list[str] = []
        hauteur = self._hauteur_des_sous_compositions(definition, comp_id, (comp_id,) if comp_id else (), problemes)
        if hauteur > PROFONDEUR_MAX:
            problemes.append(
                f"Trop de niveaux de sous-compositions (profondeur {hauteur}, au plus {PROFONDEUR_MAX} sont permis)"
            )
        return problemes

    def _hauteur_des_sous_compositions(
        self,
        definition: CompositionDefinition,
        racine: str | None,
        chemin: tuple[str, ...],
        problemes: list[str],
    ) -> int:
        """Le plus long enchaînement de sous-compositions sous cette définition ; les cycles et cibles perdues s'ajoutent à `problemes`."""
        hauteur = 0
        for etape in definition.steps:
            if etape.type != "subcomposition":
                continue
            reference = str((etape._raw.get("subcomposition") or {}).get("composition") or "").strip()
            if not reference:
                continue  # la forme du bloc est refusée par la validation commune
            try:
                cible = self._trouver_la_composition(reference)
            except ValueError as exc:
                problemes.append(f"Étape « {etape.step_id} » : {exc}")
                continue
            if cible is None:
                problemes.append(f"Étape « {etape.step_id} » : la composition « {reference} » est introuvable")
                continue
            if cible["id"] in chemin or cible["id"] == racine:
                noms = [self._nom_de(i) for i in chemin if i] + [cible["name"]]
                problemes.append(
                    f"Étape « {etape.step_id} » : cycle entre compositions ({' → '.join(noms)}) : "
                    "une composition ne peut pas se relancer elle-même, même de loin"
                )
                continue
            try:
                fille = self._load_definition(cible["id"])
            except KeyError:
                continue
            hauteur = max(
                hauteur, 1 + self._hauteur_des_sous_compositions(fille, racine, (*chemin, cible["id"]), problemes)
            )
        return hauteur

    def _nom_de(self, comp_id: str) -> str:
        ligne = self.db.execute("SELECT name FROM compositions WHERE id = ?", (comp_id,)).fetchone()
        return str(ligne["name"]) if ligne else comp_id

    def create_composition(self, definition: dict[str, Any]) -> dict[str, Any]:
        comp = CompositionDefinition.from_dict(definition)
        self._valider_l_ecriture(comp)
        comp_id = uuid.uuid4().hex[:12]
        self.db.execute(
            """INSERT INTO compositions (id, name, status, definition_json)
               VALUES (?, ?, ?, ?)""",
            (comp_id, comp.name, comp.status, json.dumps(comp.to_dict(), ensure_ascii=False)),
        )
        self.db.commit()
        log_audit(self.db, "composition.create", {"id": comp_id, "name": comp.name})
        return self.get_composition(comp_id)  # type: ignore[return-value]

    def create_from_steps(
        self,
        *,
        nom: str,
        description: str = "",
        etapes: list[dict[str, Any]] | None = None,
        schema_entrees: dict[str, Any] | None = None,
        variante: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Enregistre un enchaînement décrit par un assistant.

        L'assistant vient d'exécuter ces appels ; il connaît les outils et les
        valeurs. Ce qu'il ne sait pas formuler sans y penser, c'est le schéma
        d'entrée : on le déduit des ${input.x} qu'il a écrits, plutôt que de
        lui demander de le déclarer deux fois et de risquer l'écart.
        """
        etapes = etapes or []
        if not nom.strip():
            raise ValueError("Un nom est nécessaire.")
        if not etapes:
            raise ValueError("Au moins une étape est nécessaire.")

        steps = _etapes_identifiees(etapes)

        schema = schema_entrees or None
        if schema is None:
            entrees = _entrees_referencees(steps)
            listes = _entrees_en_liste(steps)
            schema = {
                "type": "object",
                "properties": {
                    k: ({"type": "array", "title": k} if k in listes else {"type": "string", "title": k})
                    for k in entrees
                },
                "required": sorted(entrees),
            }
        definition = {
            "name": nom.strip(),
            "description": description.strip(),
            "status": "temporary",
            "input_schema": schema,
            "steps": steps,
        }
        if variante is not None:
            definition["variant"] = variante
        return self.create_composition(definition)

    def update_composition(self, comp_id: str, definition: dict[str, Any]) -> dict[str, Any]:
        row = self.db.execute(
            "SELECT status, definition_json FROM compositions WHERE id = ?", (comp_id,)
        ).fetchone()
        if not row:
            raise KeyError(comp_id)
        comp = CompositionDefinition.from_dict(definition)
        comp.status = str(row["status"])
        if comp.variant is None:
            # L'éditeur de l'écran ne connaît pas le bloc `variant` : il se garde, mis au net.
            try:
                ancien = json.loads(row["definition_json"]).get("variant")
            except (json.JSONDecodeError, TypeError):
                ancien = None
            comp.variant = variantes.reporter_le_bloc(ancien, comp.to_dict())
        self._valider_l_ecriture(comp, comp_id)
        self.db.execute(
            "UPDATE compositions SET name = ?, definition_json = ? WHERE id = ?",
            (comp.name, json.dumps(comp.to_dict(), ensure_ascii=False), comp_id),
        )
        self.db.commit()
        log_audit(self.db, "composition.update", {"id": comp_id, "name": comp.name})
        return self.get_composition(comp_id)  # type: ignore[return-value]

    def validate(self, comp_id: str, mark: bool = True) -> dict[str, Any]:
        definition = self._load_definition(comp_id)
        errors = problemes_de_promotion(definition) + self.problemes_de_sous_compositions(definition, comp_id)
        ok = not errors
        if ok and mark:
            definition.status = "validated"
            self.db.execute(
                """UPDATE compositions SET status = ?, definition_json = ?
                   WHERE id = ?""",
                (
                    "validated",
                    json.dumps(definition.to_dict(), ensure_ascii=False),
                    comp_id,
                ),
            )
            self.db.commit()
            log_audit(self.db, "composition.validate", {"id": comp_id})
        return {"ok": ok, "errors": errors, "status": "validated" if ok and mark else None}

    async def essayer_une_etape(
        self,
        etape: dict[str, Any],
        entrees: dict[str, Any] | None = None,
        etapes_connues: dict[str, Any] | None = None,
        confirmer: bool = False,
    ) -> dict[str, Any]:
        """Appelle l'outil d'une étape seule, avec les valeurs qu'on lui donne, pour voir ce qu'il rend.

        L'essai sert à écrire la suite : il rend les champs réellement produits,
        que le compositeur propose ensuite comme références. Trois garde-fous :
        une étape qui agit sur le monde demande d'abord la confirmation de la
        personne ; une étape qui prend le GPU ne s'essaie pas seule, car l'appel
        direct contournerait la file d'attente (on essaie la composition
        entière, qui passe par l'aperçu des engagements) ; la ligne du journal
        ne garde pas les valeurs envoyées, qui peuvent porter des secrets.
        """
        from mcp_gateway.tool_hints import infer_tool_hints

        pas = CompositionStep.from_dict(etape)
        if pas.type != "tool" or not pas.tool:
            raise ValueError("Seule une étape « outil » s'essaie seule : les pauses et les boucles s'essaient avec la composition entière.")
        if mobilise(pas._raw):
            raise ValueError(
                f"Étape « {pas.step_id} » : elle mobilise un pod ou prend le GPU, ce qu'un essai seul contournerait. "
                "Essayez la composition entière : elle passe par l'aperçu des engagements et la file d'attente du GPU."
            )
        lecture_seule = bool((infer_tool_hints(pas.tool).get("annotations") or {}).get("readOnlyHint"))
        if not lecture_seule and not confirmer:
            return {
                "status": "confirmation_requise",
                "raison": f"« {pas.tool} » peut modifier quelque chose : il sera appelé pour de vrai avec les valeurs saisies.",
            }
        params = resolve_value(pas.parameters, entrees or {}, etapes_connues or {})
        debut = self._horloge()
        try:
            brut = await self._appelant(None)(pas.tool, params if isinstance(params, dict) else {})
        except Exception as exc:  # noqa: BLE001 — l'essai dit l'erreur, il ne la propage pas
            brut = {"isError": True, "content": [{"type": "text", "text": str(exc) or exc.__class__.__name__}]}
        duree_ms = int((self._horloge() - debut).total_seconds() * 1000)
        resultat = _normalize_tool_result(brut)
        log_audit(
            self.db,
            "composition.essai_etape",
            {"tool": pas.tool, "step_id": pas.step_id, "statut": "echec" if resultat["isError"] else "ok", "duree_ms": duree_ms},
        )
        if resultat["isError"]:
            return {"status": "echec", "erreur": resultat["text"], "duree_ms": duree_ms}
        return {"status": "ok", "resultat": sans_secrets(resultat), "duree_ms": duree_ms}

    def verifier(
        self,
        comp_id: str | None = None,
        definition: dict[str, Any] | None = None,
        outils_autorises: set[str] | None = None,
    ) -> dict[str, Any]:
        """Vérifie sans rien écrire ni marquer : `{"ok", "errors"}`.

        Reprend la validation de la promotion (références, blocs, nom) et, quand
        on connaît le périmètre de l'appelant, les outils qu'il n'a pas : une
        composition qu'il ne peut pas lancer se dit avant le lancement.
        """
        if definition is not None:
            etapes = definition.get("steps") if isinstance(definition, dict) else None
            if not isinstance(etapes, list) or not all(isinstance(e, dict) for e in etapes):
                return {
                    "ok": False,
                    "errors": ["Définition illisible : `steps` doit être une liste d'étapes (objets)."],
                }
            if any(not (e.get("step_id") or e.get("id")) for e in etapes):
                # Écrite comme à l'enregistrement (libellé, outil, paramètres) : les
                # identifiants se posent de la même façon, au lieu de refuser la forme.
                try:
                    definition = {**definition, "steps": _etapes_identifiees(etapes)}
                except ValueError as exc:
                    return {"ok": False, "errors": [f"Définition illisible : {exc}"]}
            try:
                courante = CompositionDefinition.from_dict(definition)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                return {"ok": False, "errors": [f"Définition illisible : {exc}"]}
        elif comp_id:
            courante = self._load_definition(comp_id)
        else:
            raise ValueError("Donnez composition_id ou definition.")
        erreurs = list(problemes_de_promotion(courante)) + self.problemes_de_sous_compositions(courante, comp_id)
        if outils_autorises is not None:
            for etape in courante.steps:
                outils = [etape.tool] if etape.type == "tool" else []
                faire = (etape._raw.get("foreach") or {}).get("do") if etape.type == "foreach" else None
                if isinstance(faire, dict) and isinstance(faire.get("tool"), str):
                    outils.append(faire["tool"])
                poll = (etape.wait_until or {}).get("poll") if etape.type == "wait_until" else None
                if isinstance(poll, dict) and isinstance(poll.get("tool"), str):
                    outils.append(poll["tool"])
                for outil in outils:
                    if outil and "${" not in outil and outil not in outils_autorises:
                        erreurs.append(
                            f"Étape « {etape.step_id} » : l'outil « {outil} » n'est pas disponible dans votre périmètre"
                        )
        return {"ok": not erreurs, "errors": erreurs}

    def promote(self, comp_id: str, status: str = "production", confirmation: str | None = None) -> dict[str, Any]:
        definition = self._load_definition(comp_id)
        errors = problemes_de_promotion(definition) + self.problemes_de_sous_compositions(definition, comp_id)
        if errors:
            raise DefinitionRefusee(errors, prefixe="Promotion refusée : ")
        self._refuser_une_collision_de_nom(comp_id, definition.name)
        # Les engagements sont approuvés ici, une fois : la composition promue ne les redemande plus.
        self._exiger_l_accord(comp_id, definition, {}, confirmation, genre="promotion")
        definition.status = status
        self.db.execute(
            """UPDATE compositions SET status = ?, definition_json = ?, promoted_at = datetime('now'),
                                       engagements_approuves = ?
               WHERE id = ?""",
            (
                status,
                json.dumps(definition.to_dict(), ensure_ascii=False),
                json.dumps(self.engagements(definition), sort_keys=True, ensure_ascii=False),
                comp_id,
            ),
        )
        self.db.commit()
        log_audit(self.db, "composition.promote", {"id": comp_id, "status": status})
        self._annoncer_le_changement_des_outils()
        return self.get_composition(comp_id)  # type: ignore[return-value]

    def _refuser_une_collision_de_nom(self, comp_id: str, nom: str) -> None:
        """Deux compositions ne se partagent pas un outil : le second écraserait le premier sans le dire."""
        outil = tool_name_for_composition(nom)
        for ligne in self.db.execute(
            "SELECT id, name FROM compositions WHERE status = 'production' AND id != ?", (comp_id,)
        ).fetchall():
            if tool_name_for_composition(ligne["name"]) == outil:
                raise ValueError(
                    f"Promotion refusée : l'outil « {outil} » existe déjà (composition « {ligne['name']} »). "
                    "Renommez l'une des deux."
                )

    def _annoncer_le_changement_des_outils(self) -> None:
        rappel = self.a_la_liste_des_outils_changee
        if rappel is None:
            return
        try:
            rappel()
        except Exception:  # noqa: BLE001 — une notification manquée ne défait pas une promotion
            log.exception("annonce du changement de la liste des outils")

    def demote(self, comp_id: str) -> dict[str, Any]:
        """Retire une composition des outils de l'assistant, sans la détruire.

        Activer était jusqu'ici sans retour : pour qu'un assistant cesse de voir
        une composition, il fallait la supprimer — et perdre du même coup sa
        définition et son historique. Elle redescend en « Testé » : elle reste
        là, s'exécute encore depuis l'écran, mais ne figure plus dans les outils.

        La définition n'est pas revalidée : on ne refuse pas de retirer quelque
        chose parce qu'il est devenu invalide, ce serait exactement le moment où
        l'on veut le retirer.
        """
        row = self.db.execute(
            "SELECT status, definition_json FROM compositions WHERE id = ?", (comp_id,)
        ).fetchone()
        if not row:
            raise KeyError(comp_id)
        definition = CompositionDefinition.from_dict(json.loads(row["definition_json"]))
        definition.status = "validated"
        self.db.execute(
            """UPDATE compositions SET status = 'validated', definition_json = ?,
                                       promoted_at = NULL
               WHERE id = ?""",
            (json.dumps(definition.to_dict(), ensure_ascii=False), comp_id),
        )
        self.db.commit()
        log_audit(self.db, "composition.demote", {"id": comp_id})
        self._annoncer_le_changement_des_outils()
        return self.get_composition(comp_id)  # type: ignore[return-value]

    def delete_composition(self, comp_id: str) -> bool:
        row = self.db.execute(
            "SELECT id, name FROM compositions WHERE id = ?", (comp_id,)
        ).fetchone()
        if not row:
            return False
        for ligne in self.db.execute(
            "SELECT id FROM composition_runs WHERE composition_id = ?", (comp_id,)
        ).fetchall():
            self._stockage.supprimer(ligne["id"])
        self.db.execute(
            "DELETE FROM composition_run_events WHERE run_id IN "
            "(SELECT id FROM composition_runs WHERE composition_id = ?)",
            (comp_id,),
        )
        self.db.execute("DELETE FROM composition_runs WHERE composition_id = ?", (comp_id,))
        self.db.execute("DELETE FROM compositions WHERE id = ?", (comp_id,))
        self.db.commit()
        log_audit(self.db, "composition.delete", {"id": comp_id, "name": row["name"]})
        return True

    def promoted_tools(self) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT id, name, definition_json FROM compositions WHERE status = 'production'"
        ).fetchall()
        tools: list[dict[str, Any]] = []
        for row in rows:
            definition = CompositionDefinition.from_dict(json.loads(row["definition_json"]))
            tool_name = tool_name_for_composition(row["name"])
            tools.append(
                {
                    "name": tool_name,
                    "description": definition.description or f"Composition: {definition.name}",
                    "inputSchema": definition.input_schema,
                    "_composition_id": row["id"],
                }
            )
        return tools

    def composition_id_for_tool(self, tool_name: str) -> str | None:
        if not tool_name.startswith("composition_"):
            return None
        rows = self.db.execute(
            "SELECT id, name FROM compositions WHERE status = 'production'"
        ).fetchall()
        for row in rows:
            if tool_name_for_composition(row["name"]) == tool_name:
                return row["id"]
        return None

    async def execute(
        self,
        comp_id: str,
        inputs: dict[str, Any] | None = None,
        persist: bool = True,
        session_id: str | None = None,
        acteur: str | None = None,
        confirmation: str | None = None,
        enfant_de: str | None = None,
    ) -> dict[str, Any]:
        """Lance une composition.

        `acteur` dit qui lance, en clair, pour la chronologie et le journal.
        L'identifiant de session, lui, est un secret : il sert à lier l'appelant
        d'outils et n'est jamais écrit. À défaut d'acteur, on note « session ».

        `enfant_de` : le run d'une composition qui lance celle-ci (étape
        `subcomposition`). Le fils ne repasse ni par l'accord d'engagements, déjà
        donné pour le parent qui les énumère, ni par la limite de runs, qu'un
        parent déjà admis a franchie.
        """
        definition = self._load_definition(comp_id)
        # Seule une variante réglée comme telle (elle porte le bloc `variant`) est tenue à ses réglages :
        # une composition à une étape écrite autrement garde son comportement d'avant.
        outil_source = definition.source_tool() if definition.variant is not None else None
        if outil_source:
            # Une variante dont l'outil a disparu ou changé ne part pas : on dit pourquoi.
            obsolete = self.derive_de_la_variante(definition)
            if obsolete:
                raise variantes.VarianteObsolete(obsolete)
            ecarts = variantes.refuser_les_arguments_imposes(definition.to_dict(), outil_source, inputs or {})
            if ecarts:
                raise EntreesInvalides(ecarts)
        # Avant toute exécution : des entrées fausses ne jouent aucune étape.
        inputs = valider_les_entrees(definition.input_schema, inputs or {})
        if outil_source:
            etape = definition.steps[0]
            etape.parameters = variantes.sans_les_absents(etape.parameters, inputs)
            if "parameters" in etape._raw:
                etape._raw["parameters"] = etape.parameters
        if persist and not enfant_de:
            self._exiger_l_accord(comp_id, definition, inputs, confirmation)
            self._verifier_la_limite()
        run_id = new_run_id()
        if persist:
            self._insert_run(
                run_id, comp_id, "running", RunState(inputs=dict(inputs or {})), definition,
                acteur or ("session" if session_id else None), parent_run_id=enfant_de,
            )

        appelant = self._appelant(session_id)
        if definition.has_suspending_steps():
            # Sans exécution enregistrée, rien ne reprendrait : pas d'agent lancé.
            outcome = await DurableCompositionExecutor(
                appelant,
                lancer_agent=self._lanceur_pour(run_id) if persist else None,
                observateur=self._enregistreur(run_id) if persist else None,
                arret_demande=self._arret_demande(run_id) if persist else None,
                persister=self._persister(run_id) if persist else None,
                horloge=self._horloge,
                mobiliser=self._mobiliser_pour(run_id) if persist else None,
                apres_etape=self._apres_etape_pour(run_id) if persist else None,
                lancer_sous_composition=self._sous_compositions_pour(run_id, session_id) if persist else None,
            ).run(definition, inputs)
            state = outcome.state
            status = outcome.status
        else:
            state = await SyncCompositionExecutor(
                appelant,
                observateur=self._enregistreur(run_id) if persist else None,
                arret_demande=self._arret_demande(run_id) if persist else None,
                persister=self._persister(run_id) if persist else None,
                horloge=self._horloge,
            ).run(definition, inputs)
            status = "failed" if state.error else "completed"

        if persist:
            log_audit(
                self.db,
                "composition.run",
                {"run_id": run_id, "composition_id": comp_id, "status": status},
            )
            return await self._apres_le_pas(run_id, comp_id, status, state, session_id)

        return self._run_result(run_id, comp_id, status, state)

    def _verifier_la_limite(self) -> None:
        """Compte les runs qui occupent le moteur : en cours, ou en attente d'une machine.

        Un run qui attend la personne n'en fait pas partie : des questions
        sans réponse n'empêchent pas d'en lancer d'autres.
        """
        occupes = self.db.execute(
            """SELECT COUNT(*) FROM composition_runs
               WHERE status = 'running'
                  OR (status = 'suspended'
                      AND json_extract(state_json, '$.suspension.reason') IN ('poll', 'ressource', 'agent'))"""
        ).fetchone()[0]
        if occupes >= self.limite_de_runs:
            raise LimiteDeRuns(
                f"Déjà {occupes} exécutions en cours (au plus {self.limite_de_runs} en même temps) : "
                "attendez qu'une finisse, ou annulez-en une."
            )

    # ── les engagements ─────────────────────────────────────────────────

    def _accord_deja_donne(self, comp_id: str, engagements: list[dict[str, Any]]) -> bool:
        """Une composition en production a fait approuver ses engagements, une fois, à la promotion."""
        ligne = self.db.execute(
            "SELECT status, engagements_approuves FROM compositions WHERE id = ?", (comp_id,)
        ).fetchone()
        return bool(
            ligne
            and ligne["status"] == "production"
            and ligne["engagements_approuves"] == json.dumps(engagements, sort_keys=True, ensure_ascii=False)
        )

    def _exiger_l_accord(
        self,
        comp_id: str,
        definition: CompositionDefinition,
        inputs: dict[str, Any],
        confirmation: str | None,
        *,
        genre: str = "execution",
    ) -> None:
        engagements = self.engagements(definition)
        if not engagements:
            return
        if genre == "execution" and (self._mobilisation is None or self._accord_deja_donne(comp_id, engagements)):
            # Sans pod branché, rien ne peut être engagé : l'étape échouera en le disant.
            return
        raison = None
        if confirmation:
            raison = self._consommer_le_jeton(str(confirmation), genre, comp_id, definition, inputs)
            if raison is None:
                return
        raise EngagementsAConfirmer(
            {
                "engagements": engagements,
                "jeton": self._emettre_le_jeton(genre, comp_id, definition, inputs),
                "raison": raison,
            }
        )

    def _emettre_le_jeton(self, genre: str, comp_id: str, definition: CompositionDefinition, inputs: dict[str, Any]) -> str:
        maintenant = self._horloge()
        for cle in [k for k, v in self._jetons_d_engagement.items() if v["expire"] < maintenant]:
            self._jetons_d_engagement.pop(cle, None)
        jeton = secrets.token_urlsafe(18)
        self._jetons_d_engagement[jeton] = {
            "genre": genre,
            "composition": comp_id,
            "definition": _empreinte(definition.to_dict()),
            "entrees": _empreinte(inputs),
            "expire": maintenant + timedelta(seconds=JETON_ENGAGEMENT_S),
        }
        return jeton

    def _consommer_le_jeton(
        self, jeton: str, genre: str, comp_id: str, definition: CompositionDefinition, inputs: dict[str, Any]
    ) -> str | None:
        """None si le jeton vaut pour cet appel (il est alors détruit), sinon la raison du refus."""
        trouve = self._jetons_d_engagement.get(jeton)
        if trouve is None:
            return "jeton inconnu ou déjà servi"
        if trouve["expire"] < self._horloge():
            self._jetons_d_engagement.pop(jeton, None)
            return f"jeton expiré (il vaut {JETON_ENGAGEMENT_S // 60} minutes)"
        if trouve["genre"] != genre or trouve["composition"] != comp_id:
            return "ce jeton a été donné pour une autre composition ou un autre geste"
        if trouve["definition"] != _empreinte(definition.to_dict()):
            return "la composition a été modifiée depuis l'aperçu"
        if trouve["entrees"] != _empreinte(inputs):
            return "ces entrées ne sont pas celles de l'aperçu"
        self._jetons_d_engagement.pop(jeton, None)
        return None

    async def resume(
        self, run_id: str, response: Any, session_id: str | None = None, par: str = "personne"
    ) -> dict[str, Any]:
        """Reprend un run suspendu. `par` dit qui répond : « personne » (l'écran) ou « agent » (un client MCP)."""
        row = self.db.execute(
            "SELECT * FROM composition_runs WHERE id = ?", (run_id,)
        ).fetchone()
        if not row:
            raise KeyError(run_id)
        if row["status"] != "suspended":
            raise RuntimeError(f"Run {run_id} n'est pas suspendu (status={row['status']})")

        comp_id = row["composition_id"]
        state = self._etat_complet(json.loads(row["state_json"]))
        definition = self._definition_du_run(run_id, comp_id, state)
        if (state.suspension or {}).get("reason") == "agent":
            # Le résultat d'un agent vient de son lancement, pas d'un appelant :
            # sinon n'importe qui inventerait ce que l'agent a rendu.
            raise RuntimeError(
                f"Run {run_id} attend la fin d'un agent : l'exécution reprend seule à la fin de son lancement"
            )

        suspension = state.suspension or {}
        if suspension.get("reason") == "subcomposition":
            raise RuntimeError(
                f"Run {run_id} attend la fin de la sous-composition « {suspension.get('composition') or ''} » "
                f"(exécution {suspension.get('run_id') or '?'}) : l'exécution reprend seule à sa fin"
            )
        if (
            par == "agent"
            and suspension.get("reason") == "approval"
            and (suspension.get("reponse_par") or "personne") == "personne"
        ):
            raise ReponseReservee(
                f"Run {run_id} : cette approbation est réservée à la personne (reponse_par = personne). "
                "Prévenez-la : elle répond depuis l'Atelier."
            )

        # Avant de passer en cours : une réponse refusée laisse le run en attente.
        DurableCompositionExecutor.verifier_la_reponse(definition, state, response)
        if not self._update_run(run_id, "running", state, attendu="suspended"):
            raise RuntimeError(f"Run {run_id} n'est plus suspendu : un autre l'a repris ou abandonné")
        outcome = await DurableCompositionExecutor(
            self._appelant(session_id),
            lancer_agent=self._lanceur_pour(run_id),
            observateur=self._enregistreur(run_id),
            arret_demande=self._arret_demande(run_id),
            persister=self._persister(run_id),
            horloge=self._horloge,
            mobiliser=self._mobiliser_pour(run_id),
            apres_etape=self._apres_etape_pour(run_id),
            lancer_sous_composition=self._sous_compositions_pour(run_id, session_id),
        ).resume(definition, state, response)
        log_audit(
            self.db,
            "composition.resume",
            {"run_id": run_id, "composition_id": comp_id, "status": outcome.status},
        )
        return await self._apres_le_pas(run_id, comp_id, outcome.status, outcome.state, session_id)

    def list_runs(
        self,
        *,
        status: str | None = None,
        limit: int = 30,
        include_state: bool = False,
        composition_id: str | None = None,
        since: str | None = None,
    ) -> list[dict[str, Any]]:
        """Liste les runs. Par défaut sans state_json (évite de charger des Mo de step_results)."""
        limit = max(1, min(limit, 100))
        # Ne pas SELECT state_json sauf include_state — colonnes lourdes (sorties QGIS).
        cols = (
            "r.id, r.composition_id, r.status, r.created_at, r.updated_at, "
            "r.finished_at, r.launched_by, r.parent_run_id, c.name AS composition_name"
        )
        if include_state:
            cols += ", r.state_json"
        filtres: list[str] = []
        valeurs: list[Any] = []
        if status:
            filtres.append("r.status = ?")
            valeurs.append(status)
        if composition_id:
            filtres.append("r.composition_id = ?")
            valeurs.append(composition_id)
        if since:
            # Les dates sont écrites « AAAA-MM-JJ HH:MM:SS » : on normalise le « T » de l'ISO.
            filtres.append("r.updated_at >= ?")
            valeurs.append(since.replace("T", " "))
        clause = ("WHERE " + " AND ".join(filtres)) if filtres else ""
        rows = self.db.execute(
            f"""SELECT {cols}
               FROM composition_runs r
               JOIN compositions c ON c.id = r.composition_id
               {clause}
               ORDER BY r.updated_at DESC LIMIT ?""",
            (*valeurs, limit),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            data = dict(row)
            if include_state:
                raw_state = data.pop("state_json", None)
                data["state"] = json.loads(raw_state) if raw_state else {}
                if isinstance(data["state"], dict) and "suspension" in data["state"]:
                    data["state"]["suspension"] = _sans_session(data["state"]["suspension"])
            elif data.get("status") == "suspended":
                # Charger uniquement la suspension pour l'inbox
                raw = self.db.execute(
                    "SELECT state_json FROM composition_runs WHERE id = ?",
                    (data["id"],),
                ).fetchone()
                susp = None
                state_obj: Any = None
                if raw and raw["state_json"]:
                    try:
                        state_obj = json.loads(raw["state_json"])
                        susp = state_obj.get("suspension") if isinstance(state_obj, dict) else None
                    except json.JSONDecodeError:
                        susp = None
                data["state"] = {"suspension": _sans_session(susp)} if susp else {}
                # Un aperçu de ce que la composition a produit, pas les
                # résultats : la boîte de réception doit dire sur quoi porte la
                # demande — on n'approuve pas à l'aveugle — sans rapatrier pour
                # autant la sortie d'un rendu cartographique.
                if susp and isinstance(state_obj, dict):
                    apercu = _apercu_derniere_etape(state_obj)
                    if apercu:
                        data["apercu"] = apercu
            else:
                data["state"] = {}
            out.append(data)
        return out

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        # Le nom de la composition accompagne le run : seule la liste le
        # joignait, si bien qu'un run ouvert seul s'affichait sous son
        # identifiant — l'utilisateur cliquait « Zone etude QGIS » et lisait
        # « 968983409ac2 ».
        row = self.db.execute(
            """SELECT r.*, c.name AS composition_name
               FROM composition_runs r
               LEFT JOIN compositions c ON c.id = r.composition_id
               WHERE r.id = ?""",
            (run_id,),
        ).fetchone()
        if not row:
            return None
        data = dict(row)
        if not data.get("composition_name") and str(data.get("composition_id") or "").startswith(PREFIXE_AGENT):
            data["composition_name"] = "Agent " + str(data["composition_id"])[len(PREFIXE_AGENT):]
        data.pop("definition_json", None)
        data["etape_incertaine"] = (
            self._etape_incertaine(run_id) if data.get("status") == "interrupted" else None
        )
        data["state"] = json.loads(data.pop("state_json"))
        if isinstance(data["state"], dict) and "suspension" in data["state"]:
            data["state"]["suspension"] = _sans_session(data["state"]["suspension"])
        # Lancer un run et le relire donnaient deux formes différentes du même
        # objet : le lancement renvoie « output », la relecture seulement
        # « state ». L'écran, qui sert les deux chemins, ne trouvait le résultat
        # que dans un cas — et affichait un dépliant technique dans l'autre.
        etapes = list(data["state"].get("step_results") or {})
        derniere = etapes[-1] if etapes else None
        data["output"] = (
            _single_view(data["state"]["step_results"][derniere]) if derniere else None
        )
        data["output_step"] = derniere
        return data

    def progression(self, run: dict[str, Any]) -> dict[str, Any]:
        """Où en est un run, lisible d'un coup d'œil : l'étape, le temps écoulé, ce qu'il attend, le prochain contrôle."""
        state = RunState.from_dict(run.get("state") or {})
        suspension = state.suspension or {}
        try:
            total = len(self._definition_du_run(run["id"], run["composition_id"], state).steps)
        except Exception:  # noqa: BLE001 — la progression est un confort : sans définition, on n'a pas le total
            total = None
        faites = sum(1 for etat in state.step_status.values() if etat in ("succeeded", "skipped"))
        debut = _date(run.get("created_at"))
        fin = _date(run.get("finished_at")) or self._horloge()
        dernier_statut = None
        for evenement in reversed(self.evenements(run["id"])):
            if evenement["kind"] == "poll":
                dernier_statut = evenement["detail"].get("statut")
                break
        return {
            "etape_courante": state.current_step_id or suspension.get("step_id"),
            "etapes_faites": faites,
            "etapes_total": total,
            "ecoule_s": max(0, int((fin - debut).total_seconds())) if debut else None,
            "attend": phrase_d_attente(state.suspension),
            "prochain_controle": suspension.get("next_poll_at") or suspension.get("resume_at"),
            "dernier_statut_lu": dernier_statut,
        }

    def _insert_run(
        self,
        run_id: str,
        comp_id: str,
        status: str,
        state: RunState,
        definition: CompositionDefinition | None = None,
        lance_par: str | None = None,
        parent_run_id: str | None = None,
    ) -> None:
        """Écrit le run avec la définition qu'il suit : modifier la composition ensuite ne le change pas."""
        figee = json.dumps(definition.to_dict(), ensure_ascii=False) if definition else None
        self.db.execute(
            """INSERT INTO composition_runs
                   (id, composition_id, status, state_json, definition_json, launched_by, parent_run_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (run_id, comp_id, status, self._etat_json(run_id, state), figee, lance_par, parent_run_id),
        )
        self.db.commit()
        self._noter(run_id, "run_started", None, {"composition": comp_id})

    def _persister(self, run_id: str) -> Callable[[RunState], None]:
        """Écrit l'état du run après chaque étape, tant qu'il est « en cours »."""

        def ecrire(state: RunState) -> None:
            self._update_run(run_id, "running", state, attendu="running")

        return ecrire

    def _arret_demande(self, run_id: str) -> Callable[[], bool]:
        """Vrai dès que le run n'est plus « en cours » : annulé, ou repris par un autre."""

        def demande() -> bool:
            ligne = self.db.execute(
                "SELECT status FROM composition_runs WHERE id = ?", (run_id,)
            ).fetchone()
            return ligne is not None and ligne["status"] != "running"

        return demande

    def _enregistreur(self, run_id: str) -> Callable[[str, str | None, dict[str, Any], int | None], None]:
        """Ce que l'exécuteur appelle à chaque fait du run : il va dans la chronologie."""

        def noter(genre: str, step_id: str | None, detail: dict[str, Any], duree_ms: int | None) -> None:
            self._noter(run_id, genre, step_id, detail, duree_ms)
            if genre in ("step_succeeded", "step_failed", "item_succeeded", "item_failed") and detail.get("tool"):
                self._journaliser_l_appel(run_id, genre, step_id, detail, duree_ms)

        return noter

    def _journaliser_l_appel(
        self, run_id: str, genre: str, step_id: str | None, detail: dict[str, Any], duree_ms: int | None
    ) -> None:
        """Une ligne au journal unique par appel d'outil : qui, quelle composition, quelle étape, combien de temps.

        Ni les valeurs envoyées ni le résultat n'y entrent : ils peuvent porter
        des secrets, et la chronologie du run les garde, masqués, pour qui veut lire.
        """
        try:
            ligne = self.db.execute(
                """SELECT r.launched_by, r.composition_id, c.name
                   FROM composition_runs r LEFT JOIN compositions c ON c.id = r.composition_id
                   WHERE r.id = ?""",
                (run_id,),
            ).fetchone()
            echec = genre in ("step_failed", "item_failed")
            entree: dict[str, Any] = {
                "run_id": run_id,
                "composition": (ligne["name"] or ligne["composition_id"]) if ligne else "",
                "step_id": step_id,
                "tool": detail.get("tool"),
                "statut": "echec" if echec else "ok",
                "duree_ms": duree_ms,
                "acteur": (ligne["launched_by"] or "") if ligne else "",
            }
            if echec:
                entree["erreur"] = str(detail.get("erreur") or "")[:300]
            log_audit(self.db, "composition.step", entree)
        except sqlite3.Error:
            log.exception("journal : appel du run %s non consigné", run_id)

    def _noter(
        self,
        run_id: str,
        genre: str,
        step_id: str | None,
        detail: dict[str, Any] | None = None,
        duree_ms: int | None = None,
    ) -> None:
        """Ajoute un fait à la chronologie ; une chronologie qui échoue ne doit jamais faire échouer le run."""
        try:
            self.db.execute(
                """INSERT INTO composition_run_events (run_id, seq, step_id, kind, duration_ms, detail_json)
                   VALUES (?, (SELECT COALESCE(MAX(seq), 0) + 1 FROM composition_run_events WHERE run_id = ?),
                           ?, ?, ?, ?)""",
                (
                    run_id,
                    run_id,
                    step_id,
                    genre,
                    duree_ms,
                    json.dumps(detail or {}, ensure_ascii=False, default=str),
                ),
            )
            self.db.commit()
        except sqlite3.Error:
            log.exception("chronologie du run %s : %s non consigné", run_id, genre)

    def evenements(self, run_id: str) -> list[dict[str, Any]]:
        """La chronologie d'un run, dans l'ordre."""
        lignes = self.db.execute(
            """SELECT seq, step_id, kind, at, duration_ms, detail_json
               FROM composition_run_events WHERE run_id = ? ORDER BY seq""",
            (run_id,),
        ).fetchall()
        return [
            {
                "seq": ligne["seq"],
                "step_id": ligne["step_id"],
                "kind": ligne["kind"],
                "at": ligne["at"],
                "duration_ms": ligne["duration_ms"],
                "detail": json.loads(ligne["detail_json"] or "{}"),
            }
            for ligne in lignes
        ]

    def _definition_du_run(self, run_id: str, comp_id: str, state: RunState) -> CompositionDefinition:
        """La définition que le run a reçue au lancement.

        Un run écrit avant l'instantané n'en a pas : on prend alors la
        composition telle qu'elle est, une seule fois, et on la fige pour que
        les reprises suivantes ne dépendent plus de ses modifications.
        """
        ligne = self.db.execute(
            "SELECT definition_json FROM composition_runs WHERE id = ?", (run_id,)
        ).fetchone()
        if ligne and ligne["definition_json"]:
            return CompositionDefinition.from_dict(json.loads(ligne["definition_json"]))
        definition = self._load_definition(comp_id, state.inputs, reprise=True)
        self.db.execute(
            "UPDATE composition_runs SET definition_json = ? WHERE id = ?",
            (json.dumps(definition.to_dict(), ensure_ascii=False), run_id),
        )
        self.db.commit()
        return definition

    async def reprendre_apres_redemarrage(self) -> list[str]:
        """Au démarrage : les runs que l'arrêt de l'Atelier a laissés « en cours ».

        Arrêté entre deux étapes, un run repart seul à la suivante. Arrêté pendant
        l'appel d'un outil, il est *incertain* : l'outil a peut-être agi, et le
        rejouer pourrait dupliquer un job. Il attend alors la confirmation de la
        personne, sauf si l'étape se déclare `rejouable`.
        """
        repris: list[str] = []
        lignes = self.db.execute("SELECT id FROM composition_runs WHERE status = 'running'").fetchall()
        for ligne in lignes:
            run_id = ligne["id"]
            try:
                if await self._interrompre_puis_reprendre(run_id):
                    repris.append(run_id)
            except Exception:  # noqa: BLE001 — un run en panne ne prive pas les autres
                log.exception("reprise du run %s après redémarrage", run_id)
        return repris

    async def _interrompre_puis_reprendre(self, run_id: str) -> bool:
        row = self.get_run(run_id)
        if not row or row["status"] != "running":
            return False
        state = RunState.from_dict(row.get("state") or {})
        evenements = self.evenements(run_id)
        incertaine = (
            evenements[-1]["step_id"] if evenements and evenements[-1]["kind"] == "step_started" else None
        )
        if incertaine:
            try:
                definition = self._definition_du_run(run_id, row["composition_id"], state)
                rejouable = bool(_etape(definition, incertaine) and _etape(definition, incertaine)._raw.get("rejouable"))
            except KeyError:
                rejouable = False
        else:
            rejouable = False

        if not evenements:
            etat_a_ecrire = "Interrompu par un redémarrage : on ne sait pas où le run en était."
            automatique = False
        elif incertaine and not rejouable:
            etat_a_ecrire = (
                f"Étape « {incertaine} » : l'Atelier s'est arrêté pendant son appel ; "
                "elle a peut-être déjà eu lieu."
            )
            automatique = False
        else:
            etat_a_ecrire = None
            automatique = True

        state.suspension = None
        state.current_step_id = None
        state.error = etat_a_ecrire
        if not self._update_run(run_id, "interrupted", state, attendu="running"):
            return False
        self._noter(
            run_id,
            "run_interrupted",
            incertaine if not automatique else None,
            {
                "etape_incertaine": incertaine if not automatique else None,
                "reprise_auto": automatique,
                "chronologie_absente": not evenements,
            },
        )
        if not automatique:
            return False
        await self._reprendre_le_cours(run_id, "interrupted", None)
        return True

    async def retry_run(
        self,
        run_id: str,
        *,
        depuis: str = "etape",
        confirmer: bool = False,
        session_id: str | None = None,
        confirmation: str | None = None,
    ) -> dict[str, Any]:
        """Relance un run interrompu ou en échec.

        `depuis="etape"` reprend à l'étape en échec ou incertaine : ce qui a
        réussi n'est pas rejoué. `depuis="debut"` ouvre un nouveau run avec les
        mêmes entrées, lié au premier. Une étape incertaine (l'Atelier s'est
        arrêté pendant l'appel) demande `confirmer=True`.
        """
        row = self.get_run(run_id)
        if not row:
            raise KeyError(run_id)
        if row["status"] not in ("interrupted", "failed"):
            raise ValueError("Seule une exécution interrompue ou en échec peut être relancée.")
        if depuis == "debut":
            resultat = await self.execute(
                row["composition_id"],
                dict((row.get("state") or {}).get("inputs") or {}),
                session_id=session_id,
                confirmation=confirmation,
            )
            self.db.execute(
                "UPDATE composition_runs SET parent_run_id = ? WHERE id = ?", (run_id, resultat["run_id"])
            )
            self.db.commit()
            return resultat
        if depuis != "etape":
            raise ValueError("depuis : « etape » ou « debut ».")
        incertaine = self._etape_incertaine(run_id) if row["status"] == "interrupted" else None
        if incertaine and not confirmer:
            raise ConfirmationRequise(
                f"L'étape « {incertaine} » a peut-être déjà eu lieu : l'Atelier s'est arrêté pendant son appel. "
                "Confirmez pour la rejouer."
            )
        return await self._reprendre_le_cours(run_id, row["status"], session_id)

    def _etape_incertaine(self, run_id: str) -> str | None:
        for evenement in reversed(self.evenements(run_id)):
            if evenement["kind"] == "run_interrupted":
                return evenement["detail"].get("etape_incertaine")
        return None

    async def _reprendre_le_cours(self, run_id: str, attendu: str, session_id: str | None) -> dict[str, Any]:
        """Remet le run « en cours » et le rejoue depuis la première étape non réussie."""
        row = self.get_run(run_id)
        if not row:
            raise KeyError(run_id)
        comp_id = row["composition_id"]
        state = self._etat_complet(row.get("state") or {})
        state.error = None
        state.suspension = None
        state.current_step_id = None
        state.step_status = {k: v for k, v in state.step_status.items() if v == "succeeded"}
        definition = self._definition_du_run(run_id, comp_id, state)
        if not self._update_run(run_id, "running", state, attendu=attendu):
            raise ValueError("Cette exécution a déjà été relancée ou changée d'état.")
        self._noter(run_id, "run_retried", None, {"depuis_l_etat": attendu})
        try:
            outcome = await DurableCompositionExecutor(
                self._appelant(session_id),
                lancer_agent=self._lanceur_pour(run_id),
                observateur=self._enregistreur(run_id),
                arret_demande=self._arret_demande(run_id),
                persister=self._persister(run_id),
                horloge=self._horloge,
                mobiliser=self._mobiliser_pour(run_id),
                apres_etape=self._apres_etape_pour(run_id),
                lancer_sous_composition=self._sous_compositions_pour(run_id, session_id),
            ).relancer(definition, state)
        except Exception as exc:  # noqa: BLE001 — un run « en cours » que rien ne finit resterait bloqué
            log.exception("relance du run %s", run_id)
            state.error = f"{type(exc).__name__}: {exc}"
            self._update_run(run_id, "failed", state)
            return self._run_result(run_id, comp_id, "failed", state)
        log_audit(
            self.db,
            "composition.retry",
            {"run_id": run_id, "composition_id": comp_id, "status": outcome.status},
        )
        return await self._apres_le_pas(run_id, comp_id, outcome.status, outcome.state, session_id)

    def purger(self, jours: int = 90) -> int:
        """Efface les runs terminés depuis plus de `jours` jours, avec leur chronologie et leurs fichiers.

        Jamais un run en cours, en attente ou interrompu : ceux-là ont encore
        quelque chose à faire ou à décider. Rend le nombre de runs effacés.
        """
        anciens = self.db.execute(
            """SELECT id FROM composition_runs
               WHERE status IN ('completed', 'failed', 'abandoned')
                 AND COALESCE(finished_at, updated_at) < datetime('now', ?)""",
            (f"-{int(jours)} days",),
        ).fetchall()
        for ligne in anciens:
            run_id = ligne["id"]
            self._stockage.supprimer(run_id)
            self.db.execute("DELETE FROM composition_run_events WHERE run_id = ?", (run_id,))
            self.db.execute("DELETE FROM composition_runs WHERE id = ?", (run_id,))
        self.db.commit()
        if anciens:
            log_audit(self.db, "composition.purge", {"runs": len(anciens), "jours": int(jours)})
        return len(anciens)

    def abandon_run(self, run_id: str, reason: str = "") -> dict[str, Any] | None:
        """Ancien nom de `cancel_run`, que les routes et l'écran appellent encore."""
        return self.cancel_run(run_id, reason)

    def cancel_run(self, run_id: str, reason: str = "") -> dict[str, Any] | None:
        """Renonce à un run en attente ou en cours.

        Un run en cours n'est pas coupé : l'appel d'outil qui tourne va à son
        terme, car on ne sait pas défaire ce qu'un outil a commencé. Mais le run
        ne part pas sur l'étape suivante, et la fin de l'étape ne réécrit pas
        l'annulation.

        Sans ce geste, une exécution mise en attente ne peut plus que reprendre :
        elle reste dans la liste des choses à traiter, et dans le compteur, sans
        limite de temps. Quiconque lance une composition par curiosité et tombe
        sur une question qu'il ne comprend pas garde la trace pour toujours.
        """
        row = self.get_run(run_id)
        if not row:
            return None
        if row["status"] not in ("suspended", "running"):
            raise ValueError("Seule une exécution en attente ou en cours peut être annulée.")
        state = RunState.from_dict(row.get("state") or {})
        state.suspension = None
        state.current_step_id = None
        state.error = reason or "Annulée."
        if not self._update_run(run_id, "abandoned", state, attendu=("suspended", "running")):
            raise ValueError("Seule une exécution en attente ou en cours peut être annulée.")
        self._noter(run_id, "run_abandoned", None, {"raison": state.error})
        # Annuler le parent annule ce qu'il avait lancé : un fils sans parent travaillerait pour rien.
        for enfant in self._enfants_en_cours(run_id):
            try:
                self.cancel_run(enfant, "Le run qui l'avait lancé a été annulé.")
            except ValueError:
                pass  # déjà fini ou annulé entre-temps
        return self.get_run(run_id)

    def _update_run(
        self,
        run_id: str,
        status: str,
        state: RunState,
        *,
        attendu: str | Iterable[str] | None = None,
    ) -> bool:
        """Écrit l'état d'un run ; avec `attendu`, seulement s'il est encore dans cet état.

        La condition est dans l'écriture même, pas dans une lecture qui la
        précède : deux acteurs qui reprennent ou abandonnent le même run
        arrivent ensemble, un seul passe. Rend False pour celui qui perd, sans
        rien avoir écrit.
        """
        precedent = self.db.execute(
            "SELECT status, state_json FROM composition_runs WHERE id = ?", (run_id,)
        ).fetchone()
        conditions = "id = ?"
        parametres: list[Any] = [
            status,
            self._etat_json(run_id, state),
            status,
            run_id,
        ]
        if attendu is not None:
            etats = [attendu] if isinstance(attendu, str) else list(attendu)
            conditions += " AND status IN (" + ",".join("?" * len(etats)) + ")"
            parametres.extend(etats)
        curseur = self.db.execute(
            f"""UPDATE composition_runs SET status = ?, state_json = ?, updated_at = datetime('now'),
                   finished_at = CASE WHEN ? IN ('completed', 'failed', 'abandoned')
                                      THEN datetime('now') ELSE NULL END
               WHERE {conditions}""",
            parametres,
        )
        self.db.commit()
        if curseur.rowcount == 0:
            return False
        avant = precedent["status"] if precedent else None
        # Attendre un agent ne demande rien à la personne : ni bannière à
        # l'attente, ni bannière de clôture à la reprise.
        if _raison(state.suspension) in _ATTENTES_SANS_PERSONNE or (
            avant == "suspended" and _raison_enregistree(precedent) in _ATTENTES_SANS_PERSONNE
        ):
            return True
        if status == "suspended" and avant != "suspended":
            # Au passage en attente seulement : une exécution reprise puis
            # suspendue de nouveau préviendra, mais une simple réécriture d'état
            # ne doit pas faire sonner le téléphone une seconde fois.
            self._prevenir_attente(run_id, state)
        elif avant == "suspended" and status != "suspended":
            self._clore_attente(run_id, status, state)
        return True

    def _clore_attente(self, run_id: str, status: str, state: RunState) -> None:
        """Retirer du téléphone une demande à laquelle on a déjà répondu.

        Une bannière d'approbation reste affichée jusqu'à ce qu'on la touche.
        Si l'exécution s'est terminée entre-temps — reprise depuis un autre
        appareil, abandonnée, expirée — la bannière survit et n'invite plus qu'à
        un geste voué à échouer. C'est exactement ce qui s'est produit à
        l'épreuve : « approuver » sur une demande morte, et un message d'erreur
        pour toute réponse.

        On ne peut pas fermer une notification à distance ; on peut la
        remplacer. Un même `tag` écrase la précédente, donc cet envoi occupe la
        place de la demande et dit ce qu'elle est devenue, sans bouton.
        """
        try:
            from mcp_gateway.notifications import prevenir

            ligne = self.db.execute(
                """SELECT c.name FROM composition_runs r
                   JOIN compositions c ON c.id = r.composition_id
                   WHERE r.id = ?""",
                (run_id,),
            ).fetchone()
            nom = _lisible(ligne["name"] if ligne else "") or "Une composition"
            etat = {
                "completed": "terminée",
                "failed": "échec",
                "abandoned": "abandonnée",
            }.get(status, status)
            corps = {
                "completed": "Terminée.",
                "failed": (state.error or "").strip()[:180] or "L'exécution a échoué.",
                "abandoned": "Demande abandonnée.",
            }.get(status, f"Exécution {status}.")
            prevenir(
                self.db,
                f"{nom} — {etat}",
                corps,
                url="/#gateway",
                tag=f"run-{run_id}",
                # Sans run_id, pas de bouton : il n'y a plus rien à décider.
                run_id="",
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("Notification de clôture non envoyée : %s", exc)

    def _prevenir_attente(self, run_id: str, state: RunState) -> None:
        """Dire qu'une exécution attend, sans jamais la faire échouer pour autant.

        C'est ici que le service cesse d'attendre qu'on vienne le regarder. Le
        pod tourne forcément à cet instant — il est en train d'attendre — donc
        la notification part toujours d'un service vivant.
        """
        try:
            from mcp_gateway.notifications import prevenir

            suspension = getattr(state, "suspension", None) or {}
            raison = suspension.get("reason", "")
            corps = {
                "approval": "Une composition demande votre approbation.",
                "elicit": "Une composition attend une réponse de votre part.",
                "wait_until": "Une composition reprend et attend une échéance.",
            }.get(raison, "Une composition attend votre réponse.")
            message = suspension.get("message")
            if message:
                corps = str(message)[:150]

            # Ce que la composition a produit jusqu'ici, sous la question. Une
            # bannière repliée n'en montre rien ; dépliée, elle donne de quoi
            # trancher sans ouvrir l'application, ce qui est tout l'intérêt de
            # pouvoir répondre depuis le téléphone.
            apercu = _apercu_derniere_etape(
                {
                    "step_results": getattr(state, "step_results", None) or {},
                    "step_status": getattr(state, "step_status", None) or {},
                }
            )
            if apercu:
                corps = corps + "\n\n" + apercu["etape"] + " : " + apercu["texte"]

            # Le nom de la composition dans le titre : « une composition
            # attend » ne dit pas laquelle, et l'on en a plusieurs.
            ligne = self.db.execute(
                """SELECT c.name FROM composition_runs r
                   JOIN compositions c ON c.id = r.composition_id
                   WHERE r.id = ?""",
                (run_id,),
            ).fetchone()
            nom = _lisible(ligne["name"] if ligne else "") or "Une composition"

            # Android replie la bannière sur une ligne quand elle porte des
            # boutons : le titre est parfois tout ce qu'on lit avant de décider.
            # Il doit donc nommer l'étape, pas seulement la composition.
            etape = _lisible(suspension.get("step_id") or "")
            titre = f"{nom} — {etape}" if etape else f"{nom} attend votre réponse"

            prevenir(
                self.db,
                titre,
                corps,
                url="/#gateway",
                tag=f"run-{run_id}",
                # Répondre depuis la bannière, sans ouvrir l'application. Seules
                # les approbations s'y prêtent : une question ouverte demande un
                # écran, deux boutons n'y suffisent pas.
                run_id=run_id if raison == "approval" else "",
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("Notification d'attente non envoyée : %s", exc)

    @staticmethod
    def _run_result(
        run_id: str, comp_id: str, status: str, state: RunState
    ) -> dict[str, Any]:
        """Résultat d'un run, taillé pour un client MCP.

        L'état complet renvoyait trois fois les mêmes données (`state`,
        `outputs`, et `step_results` dans les deux) : un run de six livrables
        atteignait 122 Ko, au-delà de ce qu'un client accepte. On ne renvoie
        donc que la sortie de la dernière étape ; le détail par étape reste en
        base, accessible via gateway_composition_run_status.
        """
        step_ids = list(state.step_results)
        last_id = step_ids[-1] if step_ids else None
        return {
            "run_id": run_id,
            "composition_id": comp_id,
            "status": status,
            "suspension": _sans_session(state.suspension),
            "steps": state.step_status,
            "error": state.error,
            "output": _single_view(state.step_results.get(last_id)) if last_id else None,
            "output_step": last_id,
            # Les étapes intermédiaires ne sont pas incluses : les relire via
            # gateway_composition_run_status(run_id).
            "truncated_steps": [s for s in step_ids[:-1]] if len(step_ids) > 1 else [],
        }

    def _row_to_summary(self, row: dict[str, Any]) -> dict[str, Any]:
        brute = json.loads(row["definition_json"])
        definition = CompositionDefinition.from_dict(brute)
        return {
            "id": row["id"],
            "name": row["name"],
            "status": row["status"],
            "description": definition.description,
            "input_schema": definition.input_schema,
            "steps": len(definition.steps),
            "durable": definition.has_suspending_steps(),
            "variant": definition.is_tool_variant(),
            "source_tool": definition.source_tool(),
            "variante": variantes.decrire(brute, definition.source_tool()),
            "obsolete": self.derive_de_la_variante(definition),
            "tool_name": tool_name_for_composition(row["name"]),
            "created_at": row["created_at"],
            "promoted_at": row.get("promoted_at"),
        }

    def _row_to_detail(self, row: dict[str, Any]) -> dict[str, Any]:
        summary = self._row_to_summary(row)
        summary["definition"] = json.loads(row["definition_json"])
        return summary


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _date(valeur: Any) -> datetime | None:
    if not isinstance(valeur, str) or not valeur:
        return None
    try:
        date = datetime.fromisoformat(valeur)
    except ValueError:
        return None
    return date if date.tzinfo else date.replace(tzinfo=timezone.utc)


def _resume_du_statut(resultat: dict[str, Any]) -> str:
    """Le dernier statut lu, lisible et sans secret, pour un message ou la chronologie."""
    valeur = resultat.get("structured")
    brut = json.dumps(sans_secrets(valeur), ensure_ascii=False) if valeur is not None else str(resultat.get("text") or "")
    return brut[:200]


def _raison(suspension: Any) -> str:
    return str(suspension.get("reason") or "") if isinstance(suspension, dict) else ""


def _raison_enregistree(row: Any) -> str:
    try:
        return _raison(json.loads(row["state_json"] or "{}").get("suspension"))
    except (json.JSONDecodeError, AttributeError, KeyError, IndexError, TypeError):
        return ""


def _etape(definition: CompositionDefinition, step_id: str) -> Any:
    return next((s for s in definition.steps if s.step_id == step_id), None)


def _chemins_de_condition(condition: Any) -> list[str]:
    """Les `path` d'une condition `when`, `not` imbriqués compris."""
    if not isinstance(condition, dict):
        return []
    chemins = [condition["path"]] if isinstance(condition.get("path"), str) else []
    return chemins + _chemins_de_condition(condition.get("not"))


def _entrees_en_liste(steps: list[dict[str, Any]]) -> set[str]:
    """Les entrées qu'une étape `foreach` parcourt : ce sont des listes, pas du texte."""
    listes: set[str] = set()
    for etape in steps:
        items = (etape.get("foreach") or {}).get("items") if isinstance(etape.get("foreach"), dict) else None
        if not isinstance(items, str):
            continue
        try:
            ref = analyser(items.strip()[2:-1]) if items.strip().startswith("${") and items.strip().endswith("}") else None
        except ReferenceInvalide:
            ref = None
        if ref is not None and ref.racine == "input" and ref.chemin and isinstance(ref.chemin[0], str) and len(ref.chemin) == 1:
            listes.add(ref.chemin[0])
    return listes


def _entrees_referencees(steps: list[dict[str, Any]]) -> list[str]:
    """Les entrées d'une composition sont celles que ses étapes citent."""
    trouvees: set[str] = set()
    # Une entrée n'est parfois citée que par la condition `when` d'une étape.
    for etape in steps:
        for chemin in _chemins_de_condition(etape.get("when")):
            racine, _, reste = chemin.partition(".")
            if racine == "input" and reste:
                trouvees.add(reste.split(".")[0])
    for expression in expressions_de(steps):
        try:
            ref = analyser(expression)
        except ReferenceInvalide:
            continue  # la validation d'écriture la refusera, avec son explication
        if ref.racine == "input" and ref.chemin and isinstance(ref.chemin[0], str):
            trouvees.add(ref.chemin[0])
    return sorted(trouvees)


def _slug(texte: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", texte.lower()).strip("_")
