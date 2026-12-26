"""Les agents planifiés ou à la demande : créer, modifier, supprimer, activer, désactiver.

**Où vit un agent.** Dans le Pilote de wikichat : un agent y est un trigger
`cron` dont l'action est `spawn_session` (`wikichat/src/pilote.mjs`). C'est
déjà ce que la vue Agents de l'Atelier crée (`POST /v1/agent`, relais de
`POST /pilote/api/agent`) et montre (`/v1/agent/overview`), et c'est wikichat
qui ordonne les automates (transverse §1.7, J-a). On ne pose donc pas un
second registre d'agents : ces commandes écrivent dans le Pilote par la même
API, et un agent créé ici apparaît dans la vue Agents comme les autres. Les
profils d'agents de l'Atelier (`/mcp/profiles/.../pilote-bindings`) ne sont
qu'un pré-remplissage d'outils dans ce formulaire ; la commande prend
directement la liste fermée d'outils.

**Règles (J-b, J-b2).**

- Un agent naît **désactivé**, avec un **budget obligatoire** : tours par
  lancement (`max_turns`), lancements par jour (`max_per_day`, 24 au plus),
  pause entre deux lancements (`cooldown_s`).
- L'activer est **réservé** à la personne (`atelier_agent_activer`, jamais
  exposée aux modèles) ; le désactiver est permis à tous.
- Une modification faite par un modèle **désactive** l'agent : la personne le
  réactive, en connaissance de la nouvelle consigne.
- Un modèle ne supprime pas un agent actif.

**À la demande.** Le Pilote ne connaît que les agents horaires. Un agent à la
demande y est un agent dont l'horaire ne tombe jamais (`0 0 31 2 *`, le 31
février) : il ne part que par « Lancer » (`/pilote/api/agent/<id>/fire`).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from mcp_gateway.atelier import projets_aide
from mcp_gateway.atelier.agents_parametres import (
    LONGUEUR_D_UN_NOM_D_OUTIL,
    RegistreDesParametres,
    agents_exposes,
    nom_d_outil,
    nom_d_outil_valide,
    obligatoires_sans_defaut,
    schema_des_parametres,
    verifier_la_consigne,
)
from mcp_gateway import jetons_agents
from mcp_gateway.atelier.commandes import structure
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.creations import entier, liste_de_noms, services_de, texte
from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, RESERVEE, REVERSIBLE, Commande, Contexte, Effet, Refus
from mcp_gateway.atelier.outils_d_agent import profils_demandes

log = logging.getLogger("atelier.commandes")

CREER = "atelier_agent_creer"
MODIFIER = "atelier_agent_modifier"
SUPPRIMER = "atelier_agent_supprimer"
ACTIVER = "atelier_agent_activer"
DESACTIVER = "atelier_agent_desactiver"
LANCER = "atelier_agent_lancer"
EXPOSER = "atelier_agent_exposer"
MASQUER = "atelier_agent_masquer"
JETON_EMETTRE = "atelier_agent_jeton_emettre"
JETON_REVOQUER = "atelier_agent_jeton_revoquer"

A_LA_DEMANDE = "0 0 31 2 *"
PREFIXE_ID = "agent-"
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_CHAMP_CRON = re.compile(r"^[0-9*,/\-]+$")

# Les outils intégrés qu'un agent lancé peut recevoir. WebSearch est refusé
# partout (`profils-acces.md`) ; le reste vient du pool, par nom de connecteur.
OUTILS_INTEGRES = ("Read", "Glob", "Grep", "WebFetch", "Bash", "Write", "Edit")
OUTILS_PAR_DEFAUT = ["Read", "Glob", "Grep"]
TOURS_MAX = 100
PAR_JOUR_MAX = 24
PAUSE_PAR_DEFAUT = 3600

_CHAMPS_MODIFIABLES = (
    "nom", "consigne", "description", "horaire", "budget", "outils", "modele", "parametres", "duree_min",
    "profils",
)
# Rangés côté Atelier (le Pilote perdrait ces champs), jamais envoyés au Pilote.
_CHAMPS_DE_L_ATELIER = ("parametres", "duree_min", "profils")
# À la demande, quelqu'un l'a lancé et attend le résultat ; à l'heure dite, personne ne regarde.
DUREE_MAX_MIN = 120
DUREE_MAX_HORAIRE_MIN = 30
DEMANDE_MAX = 8000


def _jeton_mcp(nom: str) -> str:
    return "mcp__" + re.sub(r"[^\w-]", "_", nom)


def _horaire(valeur: Any) -> str:
    """Un cron à cinq champs, ou l'horaire « à la demande »."""
    if valeur is None or valeur == "" or valeur == "manuel":
        return A_LA_DEMANDE
    if not isinstance(valeur, str):
        raise Refus("horaire : un cron à cinq champs (« 0 8 * * * »), ou absent pour un agent à la demande")
    champs = valeur.split()
    if len(champs) != 5 or not all(_CHAMP_CRON.match(c) for c in champs):
        raise Refus(f"horaire invalide : {valeur!r} (cinq champs cron, « 0 8 * * * » par exemple)")
    return " ".join(champs)


def _budget(valeur: Any) -> dict[str, int]:
    if not isinstance(valeur, dict):
        raise Refus(
            "budget obligatoire : {tours: 1-100, par_jour: 1-24, pause_s: 60 et plus} "
            "(tours par lancement, lancements par jour, pause entre deux)"
        )
    inconnus = set(valeur) - {"tours", "par_jour", "pause_s"}
    if inconnus:
        raise Refus(f"budget : champs inconnus {sorted(inconnus)}")
    tours = entier(valeur, "tours", minimum=1, maximum=TOURS_MAX)
    par_jour = entier(valeur, "par_jour", minimum=1, maximum=PAR_JOUR_MAX)
    pause = entier(valeur, "pause_s", minimum=60, maximum=7 * 86400)
    if tours is None or par_jour is None:
        raise Refus("budget : tours et par_jour sont obligatoires")
    return {"tours": tours, "par_jour": par_jour, "pause_s": pause if pause is not None else PAUSE_PAR_DEFAUT}


def _valeur_de(texte_affiche: Any, motif: str) -> int | None:
    m = re.search(motif, str(texte_affiche or ""))
    return int(m.group(1)) if m else None


def _parametres(valeur: Any) -> dict[str, Any] | None:
    """Le schéma normalisé des paramètres ; None (ou vide) : aucun paramètre."""
    if valeur is None or valeur == {}:
        return None
    return schema_des_parametres(valeur)


def _duree_min(args: dict[str, Any]) -> int | None:
    return entier(args, "duree_min", minimum=1, maximum=DUREE_MAX_MIN)


def _coherence(
    consigne: str, parametres: dict[str, Any] | None, horaire: str | None, duree_min: int | None
) -> None:
    """La consigne ne cite que des paramètres déclarés ; un obligatoire sans défaut exclut un horaire.

    Un agent à horaire ne dure pas plus de `DUREE_MAX_HORAIRE_MIN`.
    """
    if horaire not in (None, A_LA_DEMANDE) and (duree_min or 0) > DUREE_MAX_HORAIRE_MIN:
        raise Refus(f"duree_min : {DUREE_MAX_HORAIRE_MIN} au plus pour un agent à horaire ({DUREE_MAX_MIN} à la demande)")
    verifier_la_consigne(consigne, parametres)
    requis = obligatoires_sans_defaut(parametres)
    if requis and horaire not in (None, A_LA_DEMANDE):
        raise Refus(
            f"un horaire ne fournit pas de valeurs : {', '.join(requis)} obligatoire(s) sans défaut. "
            "Donnez-leur un default, ou laissez l'agent à la demande"
        )


def definition_du_pilote(agent: dict[str, Any]) -> dict[str, Any]:
    """Un agent tel que le Pilote le montre, dans le vocabulaire des commandes.

    La forme lue est celle de `triggerToAgent` (`pilote.mjs`), la même que
    relit le formulaire d'édition de la vue Agents.
    """
    trigger = agent.get("trigger") or {}
    scope = agent.get("scope") or {}
    memoire = agent.get("memory") or {}
    mission = agent.get("mission")
    consigne = "\n".join(mission) if isinstance(mission, list) else str(mission or "")
    cron = str(agent.get("cron") or trigger.get("freq") or "")
    dossier = str(scope.get("dir") or "")
    modele = str(memoire.get("budget") or "")
    return {
        "id": str(agent.get("id") or ""),
        "nom": str(agent.get("name") or ""),
        "description": str(agent.get("desc") or ""),
        "consigne": consigne,
        "horaire": None if cron in ("", "—", A_LA_DEMANDE) else cron,
        "budget": {
            "tours": _valeur_de(memoire.get("turns"), r"--max-turns\s+(\d+)"),
            "par_jour": _valeur_de(trigger.get("cap"), r"^(\d+)"),
            "pause_s": _valeur_de(trigger.get("cooldown"), r"^(\d+)"),
        },
        "outils": [str(o) for o in scope.get("servers") or []],
        "modele": "" if modele == "—" else modele,
        "dossier": "" if dossier == "—" else dossier,
        "actif": bool(agent.get("enabled")),
    }


def inscrire_les_agents(app: Any, catalogue: Catalogue) -> None:
    settings = app.state.settings
    registre = RegistreDesParametres(settings)

    def pilote() -> Any:
        acces = services_de(app).pilote
        if acces is None:
            raise Refus("le Pilote de wikichat n'est pas joignable ici : aucun agent ne peut être touché")
        return acces

    async def agents_du_pilote() -> dict[str, dict[str, Any]]:
        try:
            donnees = await pilote().lire()
        except Refus:
            raise
        except Exception as exc:  # noqa: BLE001 — wikichat arrêté : on le dit
            raise Refus(f"Pilote de wikichat illisible : {type(exc).__name__}: {exc}") from None
        agents = donnees.get("agents") if isinstance(donnees, dict) else None
        systeme = donnees.get("system_agents") if isinstance(donnees, dict) else None
        tous: dict[str, dict[str, Any]] = {}
        for a in (agents or []):
            if isinstance(a, dict) and a.get("id"):
                tous[str(a["id"])] = {**a, "_pilote": True}
        for a in (systeme or []):
            if isinstance(a, dict) and a.get("id") and str(a["id"]) not in tous:
                tous[str(a["id"])] = {**a, "_pilote": False}
        return tous

    async def agent_existant(args: dict[str, Any]) -> dict[str, Any]:
        ident = texte(args, "agent", requis=True, maximum=64) or ""
        tous = await agents_du_pilote()
        agent = tous.get(ident)
        if agent is None:
            raise Refus(f"agent inconnu : {ident}")
        if not agent.get("_pilote"):
            raise Refus(
                f"{ident} est une tâche de la plateforme, pas un agent du Pilote : "
                "elle ne se modifie pas par ces commandes"
            )
        return agent

    def pool() -> set[str]:
        from mcp_gateway.atelier.mcp_sync import _pool_enabled

        try:
            return set(_pool_enabled(settings))
        except Exception as exc:  # noqa: BLE001
            raise Refus(f"catalogue des connecteurs illisible : {exc}") from None

    def outils_valides(noms: list[str] | None, deja: list[str] | None = None) -> list[str]:
        """La liste fermée d'outils, au format du Pilote (`Bash`, `mcp__<connecteur>`)."""
        if noms is None:
            return list(OUTILS_PAR_DEFAUT)
        deja = deja or []
        connus: set[str] | None = None
        jetons: list[str] = []
        for nom in noms:
            if nom in OUTILS_INTEGRES:
                jetons.append(nom)
                continue
            if nom == "WebSearch":
                raise Refus("WebSearch est refusé partout ; WebFetch lit une page dont on a l'adresse")
            if nom in deja:
                jetons.append(nom)
                continue
            if connus is None:
                connus = pool() | {"wikichat"}
            brut = nom[len("mcp__"):] if nom.startswith("mcp__") else nom
            trouve = next((c for c in connus if c == brut or _jeton_mcp(c) == _jeton_mcp(brut)), None)
            if trouve is None:
                raise Refus(
                    f"outil inconnu : {nom}. Outils intégrés : {', '.join(OUTILS_INTEGRES)} ; "
                    f"connecteurs : {', '.join(sorted(connus)) or 'aucun'}"
                )
            jetons.append(_jeton_mcp(trouve))
        if not jetons:
            raise Refus("outils : au moins un")
        return list(dict.fromkeys(jetons))

    def profils_valides(args: dict[str, Any]) -> list[str]:
        noms = liste_de_noms(args, "profils") or []
        if not noms:
            return []
        return profils_demandes(settings, noms)

    def dossier_de(projet: str | None, ident: str) -> Path:
        if projet:
            if projet == settings.assistant_slug:
                raise Refus(projets_aide.espace_de_l_assistant(settings))
            chemin = settings.projects_dir / projet
            if structure.slugifier(projet) != projet or not chemin.is_dir():
                raise Refus(projets_aide.projet_inconnu(settings, projet))
            return chemin
        # Un agent qui n'est dédié à aucun projet travaille dans un dossier à
        # lui, hors de la racine des projets (il n'encombre pas la liste de Code).
        return settings.work_dir / "agents" / ident

    def charge_pilote(ident: str, d: dict[str, Any], actif: bool) -> dict[str, Any]:
        budget = d["budget"]
        corps: dict[str, Any] = {
            "id": ident,
            "name": d["nom"],
            "desc": d.get("description") or "",
            "dir": d["dossier"],
            "freq": d["horaire"] or A_LA_DEMANDE,
            "mission": d["consigne"],
            "tools": d["outils"],
            "max_turns": budget["tours"],
            "max_per_day": budget["par_jour"],
            "cooldown_s": budget["pause_s"],
            "enabled": actif,
        }
        if d.get("modele"):
            corps["model"] = d["modele"]
        return corps

    async def ecrire_au_pilote(corps: dict[str, Any]) -> dict[str, Any]:
        try:
            retour = await pilote().ecrire("/pilote/api/agent", corps)
        except Refus:
            raise
        except Exception as exc:  # noqa: BLE001
            raise Refus(f"le Pilote a refusé l'agent : {type(exc).__name__}: {exc}") from None
        if not isinstance(retour, dict) or not retour.get("ok"):
            raise Refus(f"le Pilote a refusé l'agent : {retour}")
        return retour

    async def relu(ident: str) -> dict[str, Any]:
        agent = (await agents_du_pilote()).get(ident)
        if agent is None:
            raise Refus(f"l'agent {ident} n'apparaît pas dans le Pilote après l'écriture")
        return agent

    def preuve_de(agent: dict[str, Any]) -> dict[str, Any]:
        d = definition_du_pilote(agent)
        return {
            "pilote": d["id"],
            "actif": d["actif"],
            "horaire": d["horaire"] or "à la demande",
            "budget": d["budget"],
            "outils": d["outils"],
        }

    def voir(ident: str) -> str:
        return f"/?vue=agents&agent={ident}"

    def oublier_les_jetons(ident: str) -> None:
        """Les jetons d'un agent qui disparaît ne passent pas à un agent du même nom."""
        conn = getattr(app.state, "db", None)
        if conn is not None:
            jetons_agents.revoquer_tout(conn, ident)

    # ── Créer ───────────────────────────────────────────────────────────

    async def creer(ctx: Contexte, args: dict[str, Any]) -> Effet:
        nom = texte(args, "nom", requis=True, maximum=80) or ""
        consigne = texte(args, "consigne", requis=True, maximum=20000) or ""
        description = texte(args, "description", maximum=300) or ""
        projet = texte(args, "projet", maximum=60)
        horaire = _horaire(args.get("horaire"))
        budget = _budget(args.get("budget"))
        modele = texte(args, "modele", maximum=80) or ""
        parametres = _parametres(args.get("parametres"))
        duree_min = _duree_min(args)
        _coherence(consigne, parametres, horaire, duree_min)
        voulu = texte(args, "id", maximum=64)
        tous = await agents_du_pilote()
        if voulu:
            if not _ID.match(voulu):
                raise Refus("id : minuscules, chiffres et tirets")
            ident = voulu
            if ident in tous:
                raise Refus(f"un agent porte déjà l'identifiant {ident}")
        else:
            slug = structure.slugifier(nom) or "agent"
            # « Agent-bati-3d » donnait `agent-agent-bati-3d` : le préfixe n'est pas doublé.
            if slug.startswith(PREFIXE_ID) and len(slug) > len(PREFIXE_ID):
                slug = slug[len(PREFIXE_ID):]
            base = PREFIXE_ID + slug
            ident, n = base[:64], 2
            while ident in tous:
                suffixe = f"-{n}"
                ident = base[: 64 - len(suffixe)] + suffixe
                n += 1
        outils = outils_valides(liste_de_noms(args, "outils"), deja=liste_de_noms(args, "outils") if voulu else None)
        profils = profils_valides(args)
        dossier = dossier_de(projet, ident)
        dossier.mkdir(parents=True, exist_ok=True)
        definition = {
            "nom": nom,
            "description": description,
            "consigne": consigne,
            "horaire": None if horaire == A_LA_DEMANDE else horaire,
            "budget": budget,
            "outils": outils,
            "modele": modele,
            "dossier": str(dossier),
        }
        await ecrire_au_pilote(charge_pilote(ident, definition, actif=False))
        if parametres is not None or duree_min is not None or profils:
            registre.ecrire(ident, {"parametres": parametres, "duree_min": duree_min, "profils": profils})
        else:
            # Un fichier laissé par un agent supprimé ailleurs (vue Agents) ne passe pas au nouveau.
            registre.supprimer(ident)
        oublier_les_jetons(ident)
        agent = await relu(ident)
        if agent.get("enabled"):
            # Le Pilote n'a pas retenu la naissance désactivée : on corrige
            # tout de suite, et on le dit.
            await pilote().ecrire(f"/pilote/api/agent/{ident}/toggle", {})
            agent = await relu(ident)
            if agent.get("enabled"):
                raise Refus(f"l'agent {ident} est né actif et n'a pas pu être désactivé : désactivez-le à la main")
        return Effet(
            charge={
                "agent": ident,
                "nom": nom,
                "actif": False,
                "projet": projet or None,
                "dossier": str(dossier),
                "parametres": parametres,
                "duree_min": duree_min,
                "profils": profils,
            },
            objet_id=ident,
            titre="Agent créé, désactivé",
            resume=(
                f"« {nom} » ({'à la demande' if horaire == A_LA_DEMANDE else horaire}), "
                f"{budget['tours']} tours par lancement, {budget['par_jour']} lancements par jour au plus. "
                "La personne l'active dans la vue Agents."
            ),
            voir=voir(ident),
            preuve=preuve_de(agent),
            avant=None,
            apres={
                "agent": ident, **definition, "parametres": parametres, "duree_min": duree_min,
                "profils": profils, "actif": False,
            },
            inverse_arguments={"agent": ident},
        )

    schema_budget = {
        "type": "object",
        "description": "Obligatoire. tours : 1-100 par lancement ; par_jour : 1-24 ; pause_s : défaut 3600.",
        "properties": {
            "tours": {"type": "integer", "minimum": 1, "maximum": TOURS_MAX},
            "par_jour": {"type": "integer", "minimum": 1, "maximum": PAR_JOUR_MAX},
            "pause_s": {"type": "integer", "minimum": 60},
        },
        "required": ["tours", "par_jour"],
    }
    proprietes_agent = {
        "nom": {"type": "string", "description": "Le nom affiché dans la vue Agents."},
        "consigne": {"type": "string", "description": "Ce que l'agent fait à chaque lancement."},
        "description": {"type": "string"},
        "projet": {"type": "string", "description": "Slug du projet où il travaille ; absent : un dossier à lui."},
        "horaire": {
            "type": "string",
            "description": "Cron à cinq champs (« 0 8 * * * ») ; absent ou « manuel » : à la demande.",
        },
        "budget": schema_budget,
        "outils": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                f"Liste fermée : {', '.join(OUTILS_INTEGRES)}, ou le nom d'un connecteur du pool. "
                "Défaut : Read, Glob, Grep. Les connecteurs connus du Pilote sont réduits à la lecture."
            ),
        },
        "modele": {"type": "string", "description": "Facultatif ; défaut : celui du Pilote."},
        "parametres": {
            "type": "object",
            "description": (
                "Facultatif. JSON Schema restreint des valeurs que reçoit chaque lancement, cité dans la "
                "consigne par ${input.<nom>}. Chaîne : pattern, enum ou format date (200 caractères), ou "
                "\"libre\": true (2000 au plus) ; nombre : minimum et maximum ; booléen."
            ),
        },
        "profils": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "Facultatif. Profils perso (boîtes à outils) de la passerelle, par identifiant ou nom : "
                "à ses lancements l'agent n'a que leurs services et outils. Plusieurs s'additionnent ; "
                "liste vide : aucune limite."
            ),
        },
        "duree_min": {
            "type": "integer",
            "minimum": 1,
            "maximum": DUREE_MAX_MIN,
            "description": "Durée d'un lancement, en minutes : 1 à 120, 30 au plus avec un horaire. Défaut : celle du lanceur.",
        },
    }
    catalogue.ajouter(
        Commande(
            nom=CREER,
            description=(
                "Crée un agent planifié (horaire cron) ou à la demande, dédié à un projet ou non, dans "
                "le Pilote de wikichat (vue Agents). Il naît désactivé : seule la personne l'active. "
                "Le budget (tours par lancement, lancements par jour) est obligatoire."
            ),
            objet="agent",
            classe=REVERSIBLE,
            inverse=SUPPRIMER,
            regles=[
                "naît désactivé (J-b) ; l'activation est réservée à la personne",
                "budget obligatoire : tours par lancement, lancements par jour (24 au plus), pause",
                "outils en liste fermée : intégrés, ou connecteurs du pool ; jamais WebSearch",
                "écrit dans le Pilote de wikichat, comme la vue Agents : pas de second registre",
                "un agent dédié travaille dans le dossier de son projet ; sinon dans ~/work/agents/<id>",
            ],
            executer=creer,
            schema={
                "type": "object",
                "properties": {
                    **proprietes_agent,
                    "id": {"type": "string", "description": "Réservé à l'annulation d'une suppression."},
                },
                "required": ["nom", "consigne", "budget"],
            },
        )
    )

    # ── Modifier ────────────────────────────────────────────────────────

    async def modifier(ctx: Contexte, args: dict[str, Any]) -> Effet:
        agent = await agent_existant(args)
        ident = str(agent["id"])
        actuelle = {**definition_du_pilote(agent), "parametres": None, "duree_min": None, "profils": []}
        propre = registre.lire(ident)
        actuelle.update({k: v for k, v in propre.items() if k in _CHAMPS_DE_L_ATELIER})
        voulue = dict(actuelle)
        if "nom" in args:
            voulue["nom"] = texte(args, "nom", requis=True, maximum=80)
        if "consigne" in args:
            voulue["consigne"] = texte(args, "consigne", requis=True, maximum=20000)
        if "description" in args:
            voulue["description"] = texte(args, "description", maximum=300) or ""
        if "horaire" in args:
            h = _horaire(args.get("horaire"))
            voulue["horaire"] = None if h == A_LA_DEMANDE else h
        if "budget" in args:
            voulue["budget"] = _budget(args.get("budget"))
        if "outils" in args:
            voulue["outils"] = outils_valides(liste_de_noms(args, "outils"), deja=actuelle["outils"])
        if "modele" in args:
            voulue["modele"] = texte(args, "modele", maximum=80) or ""
        if "profils" in args:
            voulue["profils"] = profils_valides(args)
        if "parametres" in args:
            voulue["parametres"] = _parametres(args.get("parametres"))
        if "duree_min" in args:
            voulue["duree_min"] = _duree_min(args) if args.get("duree_min") is not None else None
        if any(k in args for k in ("consigne", "parametres", "horaire", "duree_min")):
            _coherence(voulue["consigne"], voulue["parametres"], voulue["horaire"], voulue["duree_min"])
        if not any(k in args for k in _CHAMPS_MODIFIABLES):
            raise Refus(f"rien à modifier : {', '.join(_CHAMPS_MODIFIABLES)}")
        budget = voulue["budget"]
        if not all(isinstance(budget.get(k), int) for k in ("tours", "par_jour", "pause_s")):
            raise Refus("cet agent n'a pas de budget lisible : passez budget en entier")
        avant = {k: actuelle[k] for k in _CHAMPS_MODIFIABLES if actuelle[k] != voulue[k]}
        apres = {k: voulue[k] for k in avant}
        # Un modèle qui change un agent actif le désactive : la personne
        # réactive en connaissance de la nouvelle définition.
        actif = actuelle["actif"] and ctx.est_la_personne
        # De même pour l'exposition comme outil (§4.6) : la personne réexpose.
        etait_expose = propre.get("expose") is True
        expose = etait_expose and ctx.est_la_personne
        if apres or actif != actuelle["actif"]:
            await ecrire_au_pilote(charge_pilote(ident, voulue, actif=actif))
        if (
            any(k in apres for k in _CHAMPS_DE_L_ATELIER)
            or expose != etait_expose
            or (expose and any(k in apres for k in ("description", "nom")))
        ):
            registre.ranger(
                ident,
                {
                    "parametres": voulue["parametres"],
                    "duree_min": voulue["duree_min"],
                    "profils": voulue["profils"],
                    "expose": expose,
                    "description": voulue["description"] or voulue["nom"],
                },
            )
        relu_ = await relu(ident)
        if relu_.get("enabled") and not actif:
            await pilote().ecrire(f"/pilote/api/agent/{ident}/toggle", {})
            relu_ = await relu(ident)
        desactive = actuelle["actif"] and not bool(relu_.get("enabled"))
        masque = etait_expose and not expose
        resume = ", ".join(sorted(apres)) or "déjà ainsi"
        if desactive:
            resume += " ; désactivé : la personne le réactive"
        if masque:
            resume += " ; n'est plus exposé comme outil : la personne le réexpose"
        inverse: dict[str, Any] | None = None
        if avant:
            inverse = {"agent": ident, **avant}
            if inverse.get("horaire") is None and "horaire" in avant:
                inverse["horaire"] = "manuel"
        return Effet(
            charge={
                "agent": ident,
                "modifie": sorted(apres),
                "avant": avant,
                "apres": apres,
                "desactive": desactive,
                "masque": masque,
            },
            objet_id=ident,
            titre="Agent modifié" if apres else "Agent inchangé",
            resume=resume,
            voir=voir(ident),
            preuve=preuve_de(relu_),
            avant={**avant, "actif": actuelle["actif"]},
            apres={**apres, "actif": bool(relu_.get("enabled"))},
            inverse_arguments=inverse,
        )

    catalogue.ajouter(
        Commande(
            nom=MODIFIER,
            description=(
                "Modifie un agent du Pilote : nom, consigne, description, horaire, budget, outils, modèle. "
                "Une modification par un modèle désactive l'agent ; la personne le réactive. "
                "Annuler remet les valeurs d'avant."
            ),
            objet="agent",
            classe=REVERSIBLE,
            inverse=MODIFIER,
            regles=[
                "ne touche que les champs donnés ; garde l'historique des lancements",
                "un agent modifié par un modèle est désactivé",
                "mêmes règles de budget et d'outils qu'à la création",
            ],
            executer=modifier,
            schema={
                "type": "object",
                "properties": {"agent": {"type": "string", "description": "Identifiant de l'agent."}, **proprietes_agent},
                "required": ["agent"],
            },
        )
    )

    # ── Supprimer ───────────────────────────────────────────────────────

    async def supprimer(ctx: Contexte, args: dict[str, Any]) -> Effet:
        agent = await agent_existant(args)
        ident = str(agent["id"])
        definition = definition_du_pilote(agent)
        propre = registre.lire(ident)
        if definition["actif"] and not ctx.est_la_personne:
            raise Refus(
                f"{ident} est actif : un modèle ne supprime pas un agent actif. "
                f"Désactivez-le d'abord ({DESACTIVER}), ou laissez la personne le faire."
            )
        conn = getattr(app.state, "db", None)
        if not ctx.est_la_personne and conn is not None and jetons_agents.lister(conn, ident):
            # La suppression révoque ses jetons, et l'annulation ne les rend pas :
            # ce serait révoquer, geste réservé à la personne (§4.6).
            raise Refus(
                f"{ident} a des jetons d'accès : sa suppression les révoquerait pour de bon. "
                "Seule la personne peut le supprimer."
            )
        try:
            retour = await pilote().supprimer(f"/pilote/api/agent/{ident}")
        except Refus:
            raise
        except Exception as exc:  # noqa: BLE001
            raise Refus(f"suppression refusée par le Pilote : {type(exc).__name__}: {exc}") from None
        if ident in await agents_du_pilote():
            raise Refus(f"l'agent {ident} est toujours dans le Pilote : {retour}")
        registre.supprimer(ident)
        oublier_les_jetons(ident)
        # L'inverse recrée l'agent, désactivé, sous le même identifiant.
        recreer: dict[str, Any] = {
            "id": ident,
            "nom": definition["nom"],
            "consigne": definition["consigne"] or "(consigne vide)",
            "description": definition["description"],
            "horaire": definition["horaire"] or "manuel",
            "outils": definition["outils"] or list(OUTILS_PAR_DEFAUT),
        }
        budget = definition["budget"]
        if all(isinstance(budget.get(k), int) for k in ("tours", "par_jour")):
            recreer["budget"] = {k: v for k, v in budget.items() if isinstance(v, int)}
            recreer["budget"]["par_jour"] = min(recreer["budget"]["par_jour"], PAR_JOUR_MAX)
            recreer["budget"]["tours"] = min(recreer["budget"]["tours"], TOURS_MAX)
            if recreer["budget"].get("pause_s", PAUSE_PAR_DEFAUT) < 60:
                recreer["budget"]["pause_s"] = 60
        if definition["modele"]:
            recreer["modele"] = definition["modele"]
        for cle in _CHAMPS_DE_L_ATELIER:
            if propre.get(cle) is not None:
                recreer[cle] = propre[cle]
        dossier = definition["dossier"]
        try:
            projet = Path(dossier).resolve().relative_to(settings.projects_dir.resolve()).parts[0]
            recreer["projet"] = projet
        except (ValueError, OSError, IndexError):
            pass
        return Effet(
            charge={"agent": ident, "supprime": True},
            objet_id=ident,
            titre="Agent supprimé",
            resume=f"« {definition['nom']} » retiré du Pilote ; son dossier et ses propositions restent",
            voir="/?vue=agents",
            preuve={"pilote": ident, "present": False},
            avant=definition,
            apres=None,
            inverse_arguments=recreer if "budget" in recreer else None,
        )

    schema_agent = {
        "type": "object",
        "properties": {"agent": {"type": "string", "description": "Identifiant de l'agent."}},
        "required": ["agent"],
    }
    catalogue.ajouter(
        Commande(
            nom=SUPPRIMER,
            description=(
                "Retire un agent du Pilote. Son dossier, ses propositions et l'historique de ses "
                "lancements restent. Un modèle ne supprime pas un agent actif. Annuler le recrée, désactivé."
            ),
            objet="agent",
            classe=REVERSIBLE,
            inverse=CREER,
            regles=[
                "un agent actif ne se supprime que par la personne",
                "ne touche ni au dossier ni aux propositions de l'agent",
                "l'annulation recrée l'agent désactivé, sous le même identifiant",
            ],
            executer=supprimer,
            schema=schema_agent,
        )
    )

    # ── Activer, désactiver ─────────────────────────────────────────────

    def basculer(voulu: bool) -> Any:
        async def executer(ctx: Contexte, args: dict[str, Any]) -> Effet:
            agent = await agent_existant(args)
            ident = str(agent["id"])
            definition = definition_du_pilote(agent)
            if voulu:
                budget = definition["budget"]
                if not all(isinstance(budget.get(k), int) for k in ("tours", "par_jour")):
                    raise Refus(f"{ident} n'a pas de budget lisible : fixez-le ({MODIFIER}) avant de l'activer")
            change = definition["actif"] != voulu
            if change:
                try:
                    await pilote().ecrire(f"/pilote/api/agent/{ident}/toggle", {})
                except Exception as exc:  # noqa: BLE001
                    raise Refus(f"le Pilote n'a pas basculé l'agent : {type(exc).__name__}: {exc}") from None
            relu_ = await relu(ident)
            if bool(relu_.get("enabled")) != voulu:
                raise Refus(f"l'agent {ident} n'est pas {'actif' if voulu else 'désactivé'} après la bascule")
            return Effet(
                charge={"agent": ident, "actif": voulu, "change": change},
                objet_id=ident,
                titre=("Agent activé" if voulu else "Agent désactivé") if change else "Agent inchangé",
                resume=(
                    f"prochain lancement : {relu_.get('next') or '—'} ; "
                    f"{definition['budget'].get('par_jour')} lancements par jour au plus, "
                    f"{definition['budget'].get('tours')} tours chacun"
                    if voulu
                    else "il ne part plus seul ; « Lancer » reste possible"
                ),
                voir=voir(ident),
                preuve=preuve_de(relu_),
                avant={"actif": definition["actif"]},
                apres={"actif": voulu},
                inverse_arguments={"agent": ident} if change else None,
            )

        return executer

    catalogue.ajouter(
        Commande(
            nom=ACTIVER,
            description=(
                "Active un agent du Pilote : il part seul selon son horaire, dans son budget. "
                "Réservée à la personne (J-b2) : un modèle ne l'appelle jamais."
            ),
            objet="agent",
            classe=RESERVEE,
            inverse=DESACTIVER,
            regles=["jamais par un modèle", "refusée sans budget lisible", "vérifie l'état après la bascule"],
            executer=basculer(True),
            schema=schema_agent,
            exposee_mcp=False,
        )
    )
    catalogue.ajouter(
        Commande(
            nom=DESACTIVER,
            description="Désactive un agent du Pilote : il ne part plus seul. Permis à tous (J-b2).",
            objet="agent",
            classe=REVERSIBLE,
            inverse=ACTIVER,
            regles=["l'annulation (réactiver) est réservée à la personne", "vérifie l'état après la bascule"],
            executer=basculer(False),
            schema=schema_agent,
        )
    )

    # ── Exposer comme outil, masquer ────────────────────────────────────

    def exposition(voulu: bool) -> Any:
        async def executer(ctx: Contexte, args: dict[str, Any]) -> Effet:
            ident = texte(args, "agent", requis=True, maximum=64) or ""
            propre = registre.lire(ident) if _ID.match(ident) else {}
            etait = propre.get("expose") is True
            try:
                agent = await agent_existant(args)
            except Refus:
                # Un agent supprimé hors des commandes laisse son exposition :
                # la masquer doit rester possible, sinon l'outil ne part plus.
                if voulu or not etait or ident in await agents_du_pilote():
                    raise
                agent = {"id": ident, "name": ident, "desc": propre.get("description") or ""}
            ident = str(agent["id"])
            definition = definition_du_pilote(agent)
            outil = nom_d_outil(ident)
            if voulu:
                if not nom_d_outil_valide(outil):
                    raise Refus(
                        f"le nom d'outil {outil} n'est pas admis : lettres et chiffres séparés par un seul _, "
                        f"{LONGUEUR_D_UN_NOM_D_OUTIL} caractères au plus"
                    )
                autre = next(
                    (e["agent"] for e in agents_exposes(settings) if e["outil"] == outil and e["agent"] != ident),
                    None,
                )
                if autre:
                    raise Refus(f"le nom d'outil {outil} est déjà celui de l'agent {autre} : masquez-le d'abord")
            registre.ranger(
                ident,
                {**propre, "expose": voulu, "description": definition["description"] or definition["nom"]},
            )
            if (registre.lire(ident).get("expose") is True) != voulu:
                raise Refus(f"l'exposition de {ident} n'a pas été écrite")
            change = etait != voulu
            return Effet(
                charge={"agent": ident, "outil": outil, "expose": voulu, "change": change},
                objet_id=ident,
                titre=("Agent exposé" if voulu else "Agent masqué") if change else "Agent inchangé",
                resume=(
                    f"outil {outil} de la passerelle ; il ne part que s'il est activé"
                    if voulu
                    else f"l'outil {outil} n'est plus proposé"
                ),
                voir=voir(ident),
                preuve={"outil": outil, "expose": voulu, "actif": definition["actif"]},
                avant={"expose": etait},
                apres={"expose": voulu},
                inverse_arguments={"agent": ident} if change else None,
            )

        return executer

    catalogue.ajouter(
        Commande(
            nom=EXPOSER,
            description=(
                "Expose un agent comme outil agent_<id> de la passerelle : un client l'appelle avec ses "
                "paramètres. Réservée à la personne : un modèle ne l'appelle jamais."
            ),
            objet="agent",
            classe=RESERVEE,
            inverse=MASQUER,
            regles=[
                "jamais par un modèle",
                "un nom d'outil n'appartient qu'à un agent",
                "une modification par un modèle retire l'exposition",
            ],
            executer=exposition(True),
            schema=schema_agent,
            exposee_mcp=False,
        )
    )
    catalogue.ajouter(
        Commande(
            nom=MASQUER,
            description="Retire un agent de la liste d'outils de la passerelle. Permis à tous.",
            objet="agent",
            classe=REVERSIBLE,
            inverse=EXPOSER,
            regles=["l'annulation (réexposer) est réservée à la personne", "les lancements déjà partis continuent"],
            executer=exposition(False),
            schema=schema_agent,
        )
    )

    # ── Jetons de portée agent:<id> (§4.5) ──────────────────────────────

    def base() -> Any:
        conn = getattr(app.state, "db", None)
        if conn is None:
            raise Refus("la base de la passerelle n'est pas ouverte ici : aucun jeton ne peut être émis")
        return conn

    async def emettre_un_jeton(ctx: Contexte, args: dict[str, Any]) -> Effet:
        if ctx.via:
            # Par une proposition acceptée ou une annulation, la valeur ne
            # reviendrait pas à l'écran : le jeton serait vivant et perdu.
            raise Refus("un jeton s'émet depuis la vue Agents, où sa valeur est montrée une fois")
        agent = await agent_existant(args)
        ident = str(agent["id"])
        try:
            valeur, fiche = jetons_agents.emettre(
                base(), ident, args.get("libelle"), args.get("duree_jours", jetons_agents.DUREE_PAR_DEFAUT_J)
            )
        except ValueError as exc:
            raise Refus(str(exc)) from None
        outil = nom_d_outil(ident)
        expose = registre.lire(ident).get("expose") is True if _ID.match(ident) else False
        actif = bool(definition_du_pilote(agent)["actif"])
        note = "Copiez-le maintenant : il ne sera plus affiché."
        if not (expose and actif):
            note += " Il reste sans effet tant que l'agent n'est pas exposé et activé."
        trace = {"ident": fiche["ident"], "libelle": fiche["libelle"], "expire_le": fiche["expire_le"]}
        return Effet(
            # La valeur n'est que dans la charge, rendue à la personne une fois :
            # ni la carte, ni le journal (que relit un modèle) ne la portent.
            charge={
                "agent": ident,
                "outil": outil,
                "jeton": valeur,
                **trace,
                "expose": expose,
                "actif": actif,
                "note": note,
            },
            objet_id=ident,
            titre="Jeton émis",
            resume=f"« {fiche['libelle']} » ouvre l'outil {outil} jusqu'au {fiche['expire_le'][:10]}",
            voir=voir(ident),
            preuve=trace,
            avant=None,
            apres=trace,
            inverse_arguments={"agent": ident, "ident": fiche["ident"]},
        )

    async def revoquer_un_jeton(ctx: Contexte, args: dict[str, Any]) -> Effet:
        # L'agent peut avoir disparu : ses jetons se révoquent quand même.
        ident = texte(args, "agent", requis=True, maximum=64) or ""
        jeton = texte(args, "ident", requis=True, maximum=64) or ""
        avant = next((j for j in jetons_agents.lister(base(), ident) if j["ident"] == jeton), None)
        if avant is None or not jetons_agents.revoquer(base(), ident, jeton):
            raise Refus(f"aucun jeton {jeton} pour l'agent {ident}")
        trace = {"ident": jeton, "libelle": avant["libelle"], "expire_le": avant["expire_le"]}
        return Effet(
            charge={"agent": ident, "ident": jeton, "revoque": True},
            objet_id=ident,
            titre="Jeton révoqué",
            resume=f"« {avant['libelle']} » n'ouvre plus rien",
            voir=voir(ident),
            preuve={"ident": jeton},
            avant=trace,
            apres=None,
            inverse_arguments=None,
        )

    catalogue.ajouter(
        Commande(
            nom=JETON_EMETTRE,
            description=(
                "Émet un jeton qui n'ouvre que l'outil de cet agent sur la passerelle : le lister, l'appeler, "
                "lire ses exécutions. Réservée à la personne : un modèle ne l'appelle jamais."
            ),
            objet="agent",
            classe=RESERVEE,
            inverse=JETON_REVOQUER,
            regles=[
                "jamais par un modèle",
                f"{jetons_agents.DUREE_MAX_J} jours au plus, {jetons_agents.DUREE_PAR_DEFAUT_J} par défaut",
                "la valeur n'est rendue qu'une fois",
                "sans effet tant que l'agent n'est pas exposé et activé",
            ],
            executer=emettre_un_jeton,
            schema={
                "type": "object",
                "properties": {
                    "agent": {"type": "string", "description": "Identifiant de l'agent."},
                    "libelle": {
                        "type": "string",
                        "maxLength": jetons_agents.LIBELLE_MAX,
                        "description": "À qui ou à quoi le jeton est confié.",
                    },
                    "duree_jours": {"type": "integer", "minimum": 1, "maximum": jetons_agents.DUREE_MAX_J},
                },
                "required": ["agent", "libelle"],
            },
            exposee_mcp=False,
        )
    )
    catalogue.ajouter(
        Commande(
            nom=JETON_REVOQUER,
            description="Révoque un jeton d'agent par son identifiant. Réservée à la personne.",
            objet="agent",
            classe=RESERVEE,
            regles=["jamais par un modèle", "un jeton révoqué ne revient pas : on en émet un autre"],
            executer=revoquer_un_jeton,
            schema={
                "type": "object",
                "properties": {
                    "agent": {"type": "string", "description": "Identifiant de l'agent."},
                    "ident": {"type": "string", "description": "Identifiant du jeton (pas sa valeur)."},
                },
                "required": ["agent", "ident"],
            },
            exposee_mcp=False,
        )
    )

    # ── Lancer avec des valeurs ─────────────────────────────────────────

    async def apercu_du_lancement(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        from mcp_gateway.atelier.agents_lancement import preparer_le_lancement

        ident = texte(args, "agent", requis=True, maximum=64) or ""
        # Un aperçu qui refuse : des valeurs fausses se disent avant le « Oui ».
        demande, avertissement, _ = await preparer_le_lancement(
            app, ident, args.get("valeurs"), precision=texte(args, "demande", maximum=DEMANDE_MAX) or ""
        )
        apercu: dict[str, Any] = {
            "agent": ident,
            "projet": demande["projet"],
            "modele": demande["modele"] or "celui du Pilote",
            "duree_s": (demande.get("plafonds") or {}).get("duree_s"),
            "consigne": demande["message"],
            "branche": None,
            "supervise": args.get("supervise") is True,
        }
        if avertissement:
            apercu["avertissement"] = avertissement
        return apercu

    async def lancer_avec_des_valeurs(ctx: Contexte, args: dict[str, Any]) -> Effet:
        from mcp_gateway.atelier.agents_lancement import lancer_l_agent

        ident = texte(args, "agent", requis=True, maximum=64) or ""
        l = await lancer_l_agent(
            app,
            ident,
            args.get("valeurs"),
            acteur=ctx.acteur,
            demandeur=ctx.demandeur,
            precision=texte(args, "demande", maximum=DEMANDE_MAX) or "",
            supervise=args.get("supervise") is True,
        )
        return Effet(
            charge={"lancement": l.en_dict()},
            objet_id=l.conversation,
            titre="Agent lancé",
            resume=f"{ident} dans {l.projet}, {l.plafonds.get('duree_s')} s au plus",
            voir=f"/?session={l.conversation}",
            preuve={"lancement": l.id, "conversation": l.conversation},
            apres={"lancement": l.id, "etat": l.etat},
        )

    catalogue.ajouter(
        Commande(
            nom=LANCER,
            description=(
                "Lance un agent du Pilote dédié à un projet, avec les valeurs de ses paramètres "
                "(par exemple un identifiant RNB). Les valeurs sont vérifiées, la consigne remplie, "
                "son budget et son modèle tenus. L'aperçu montre la consigne remplie."
            ),
            objet="agent",
            classe=ENGAGEANTE,
            executer=lancer_avec_des_valeurs,
            apercu=apercu_du_lancement,
            schema={
                "type": "object",
                "properties": {
                    "agent": {"type": "string", "description": "Identifiant de l'agent."},
                    "valeurs": {"type": "object", "description": "Les valeurs de ses paramètres."},
                    "demande": {
                        "type": "string",
                        "maxLength": DEMANDE_MAX,
                        "description": "Ce qu'on lui demande cette fois, ajouté après sa consigne. Absent : sa mission habituelle.",
                    },
                    "supervise": {
                        "type": "boolean",
                        "description": "true : il pose ses demandes d'autorisation. Absent : elles sont refusées.",
                    },
                },
                "required": ["agent"],
            },
            regles=[
                "la demande s'ajoute à la consigne, sans la remplacer ; l'aperçu montre les deux",
                "valeurs vérifiées contre les paramètres déclarés ; champ inconnu refusé",
                "une valeur libre entre dans un bloc de données, jamais dans la consigne même",
                "budget de l'agent tenu (par jour, pause), quel que soit le chemin",
                "modèle non servi refusé plutôt que remplacé",
                "dans le dossier du projet, sans branche",
            ],
        )
    )


__all__ = [
    "A_LA_DEMANDE",
    "ACTIVER",
    "CREER",
    "DESACTIVER",
    "EXPOSER",
    "JETON_EMETTRE",
    "JETON_REVOQUER",
    "LANCER",
    "MASQUER",
    "MODIFIER",
    "SUPPRIMER",
    "definition_du_pilote",
    "inscrire_les_agents",
]
