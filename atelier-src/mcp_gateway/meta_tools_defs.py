"""Définitions des meta-tools gateway (partagées API / MCP / widget).

`description` s'adresse à l'assistant : quand appeler, avec quoi, ce que
la réponse contient. `summary` s'adresse à la personne devant l'écran :
ce que l'outil fait pour elle, en quelques mots. Les confondre affichait
« Statut gateway : bundle actif, upstreams, version » dans l'interface.
"""
from __future__ import annotations

META_TOOLS = [
    {
        "name": "gateway_list_bundles",
        "summary": "Voir les profils proposés",
        "description": "Liste les presets bundle (lecture, etude_territoire, terrain, ops, createur, tout).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "gateway_use_bundle",
        "summary": "Changer de profil pour cette conversation",
        "description": "Active un preset bundle pour cette session MCP (filtre tools/list).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Identifiant bundle : lecture | etude_territoire | terrain | ops | createur | tout",
                }
            },
            "required": ["name"],
        },
    },
    {
        "name": "gateway_list_profiles",
        "summary": "Voir vos profils",
        "description": "Liste les profils org (presets institutionnels) et perso, avec le profil actif.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "gateway_get_profile",
        "summary": "Détail d'un profil",
        "description": "Détail d'un profil : consigne MCP, services, compositions en production. Sans argument = profil actif.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "description": "org | custom — optionnel si profil actif",
                    "enum": ["org", "custom"],
                },
                "id": {"type": "string", "description": "Identifiant profil"},
            },
        },
    },
    {
        "name": "gateway_use_profile",
        "summary": "Activer un profil",
        "description": "Active un profil org ou perso. Profil org : aligne la session MCP courante (et l'interface si la session est web-ui). Profil perso : lie cette session MCP à ce profil, et à elle seule ; tools/list et gateway_find_tools ne montrent alors que ce qu'il permet, et le choix suit ce client à ses reconnexions. Pour en sortir : gateway_use_bundle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["org", "custom"],
                    "description": "org = preset institutionnel, custom = profil perso",
                },
                "id": {"type": "string", "description": "Identifiant profil"},
            },
            "required": ["kind", "id"],
        },
    },
    {
        "name": "gateway_create_profile",
        "summary": "Créer un profil",
        "description": "Crée un profil perso (services, meta-tools, consigne). Option activate pour l'activer ensuite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nom affiché (requis)"},
                "id": {
                    "type": "string",
                    "description": "Identifiant slug optionnel (sinon dérivé du nom)",
                },
                "description": {
                    "type": "string",
                    "description": "Consigne courte pour l'assistant",
                },
                "org_servers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Ids serveurs org catalogue (ceremadoc, qgis, compute…)",
                },
                "registry_servers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Ids connecteurs registre perso (datagouv…)",
                },
                "tool_allowlist": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Liste blanche d'outils (vide = tous les outils des services)",
                },
                "meta_tools": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Meta-tools gateway autorisés",
                },
                "activate": {
                    "type": "boolean",
                    "description": "Si true, active le profil après création",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "gateway_update_profile",
        "summary": "Modifier un profil",
        "description": "Met à jour un profil perso. Champs omis = inchangés. Option activate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Identifiant profil perso"},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "org_servers": {"type": "array", "items": {"type": "string"}},
                "registry_servers": {"type": "array", "items": {"type": "string"}},
                "tool_allowlist": {"type": "array", "items": {"type": "string"}},
                "meta_tools": {"type": "array", "items": {"type": "string"}},
                "activate": {
                    "type": "boolean",
                    "description": "Si true, active le profil après mise à jour",
                },
            },
            "required": ["id"],
        },
    },
    {
        "name": "gateway_status",
        "summary": "Voir si les services répondent",
        "description": "Statut gateway : bundle actif, upstreams, version.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "gateway_list_compositions",
        "summary": "Voir vos compositions",
        "description": "Liste les compositions enregistrées (SQLite).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Filtrer : temporary | production",
                }
            },
        },
    },
    {
        "name": "gateway_save_composition",
        "summary": "Enregistrer un enchaînement pour le refaire plus tard",
        "description": (
            "Enregistre un enchaînement d'étapes sous un nom, en brouillon, pour le rejouer sans le redécrire. "
            "Utile quand un travail vient d'aboutir (« garde ça sous le nom cadrage d'étude »), ou pour construire "
            "un flux avec des attentes. Chaque étape a un `type` : "
            "`tool` (appelle un outil : `tool`, `parameters`), "
            "`elicit` (pose une question à la personne : `elicit.message`, `elicit.schema`), "
            "`approval` (demande un feu vert : `approval.message`, et `approval.reponse_par` = « personne » par défaut, "
            "ou « personne_ou_agent » pour qu'un assistant puisse répondre), "
            "`wait_until` (attend : `wait_until.wait_seconds`, ou `wait_until.poll` pour interroger l'outil de statut d'un job jusqu'à ce que `done_when` soit vrai : "
            "`tool`, `parameters`, `done_when` {path, equals|in|exists|lt|gt}, `failed_when`, `every_seconds`, `max_seconds`), "
            "`agent` (lance un agent de l'Atelier : `agent`, `parameters`), "
            "`foreach` (appelle un outil pour chaque élément d'une liste, dans l'ordre : `foreach.items` = une liste ou "
            "${étape.chemin}, `foreach.do` = {tool, parameters} où `${_item}`, `${_index}` et `${_root}` (la liste entière) "
            "se lisent, `max_items` (50 au plus : au-delà l'étape échoue, rien n'est tronqué), `concurrency` (1 par défaut, "
            "10 au plus), `on_error` = « stop » (défaut) ou « continue » ; rend {results, errors, count, total} où "
            "`results[i]` répond à l'élément i, `null` s'il a échoué), "
            "`subcomposition` (lance une autre composition, par nom ou identifiant : `subcomposition.composition`, "
            "`subcomposition.inputs` ; le parent attend sa fin, l'échec du fils fait échouer l'étape, cinq niveaux au plus, "
            "pas de cycle ; le résultat se lit comme celui de la dernière étape du fils). "
            "Toute étape accepte `when` {path, equals|in|exists|lt|lte|gt|gte, ou not} : elle n'a lieu que si la condition tient, "
            "sinon elle est ignorée (le `path` commence par `input.` ou par une étape antérieure, ex. `controle.structured.score`) ; "
            "lire le résultat d'une étape ignorée demande un repli : ${étape.structured.x ?? valeur}. "
            "Sur une étape `tool`, `gpu` {projet} prend le GPU d'un pod (avec file d'attente) et `reveil` {service} réveille un service. "
            "${input.nom} désigne une valeur qui change à chaque exécution (déduite, inutile de la déclarer), "
            "${step_<étape>.structured} reprend le résultat d'une étape précédente. "
            "Rend la composition enregistrée (id, statut « temporary ») et `avant_activation` : ce qui l'empêcherait encore "
            "d'être activée comme outil. Si l'enregistrement est refusé, l'erreur liste tous les écarts : corrigez et rappelez. "
            "L'activation en outil reste un geste de la personne, depuis l'écran Compositions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nom lisible, en langage courant (ex. « Cadrage d'étude »)."},
                "description": {"type": "string", "description": "Ce que fait cet enchaînement, en une phrase."},
                "input_schema": {
                    "type": "object",
                    "description": "Schéma JSON des entrées. Omis : déduit des ${input.x} écrits dans les étapes.",
                },
                "steps": {
                    "type": "array",
                    "description": "Les étapes, dans l'ordre.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string", "description": "Nom de l'étape."},
                            "type": {
                                "type": "string",
                                "enum": ["tool", "elicit", "approval", "wait_until", "agent", "foreach", "subcomposition"],
                                "description": "Genre d'étape. Défaut : tool.",
                            },
                            "tool": {"type": "string", "description": "Nom exact de l'outil (étape tool)."},
                            "parameters": {
                                "type": "object",
                                "description": "Arguments de l'outil (tool) ou valeurs transmises à l'agent (agent).",
                            },
                            "elicit": {"type": "object"},
                            "approval": {"type": "object"},
                            "wait_until": {"type": "object"},
                            "foreach": {
                                "type": "object",
                                "description": "Étape foreach : items, do {tool, parameters}, max_items, concurrency, on_error.",
                            },
                            "subcomposition": {
                                "type": "object",
                                "description": "Étape subcomposition : composition (nom ou identifiant), inputs.",
                            },
                            "when": {
                                "type": "object",
                                "description": "Condition d'exécution de l'étape : {path, equals|in|exists|lt|lte|gt|gte} ou {not: …}.",
                            },
                            "agent": {"type": "string", "description": "Identifiant de l'agent (étape agent)."},
                            "optional": {"type": "boolean", "description": "Un échec de cette étape n'arrête pas l'exécution."},
                            "gpu": {"type": "object"},
                            "reveil": {"type": "object"},
                        },
                    },
                },
            },
            "required": ["name", "steps"],
        },
    },
    {
        "name": "gateway_validate_composition",
        "summary": "Vérifier une composition sans la lancer",
        "description": (
            "Vérifie une composition sans rien exécuter ni modifier : références `${...}` (entrées, étapes antérieures), "
            "blocs de chaque étape, nom activable, et outils appelés que votre périmètre n'autorise pas. "
            "À appeler après `gateway_save_composition` et avant `gateway_run_composition`, ou sur une `definition` "
            "pas encore enregistrée. Rend {ok, errors} : `errors` liste tous les écarts, en clair."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "composition_id": {"type": "string", "description": "Une composition enregistrée."},
                "definition": {"type": "object", "description": "Ou une définition complète, non enregistrée."},
            },
        },
    },
    {
        "name": "gateway_run_composition",
        "summary": "Lancer une composition",
        "description": (
            "Lance une composition enregistrée (id vu dans `gateway_list_compositions`) avec ses `inputs`. "
            "Rend l'exécution : `run_id`, `status` (completed, failed, suspended), la sortie de la dernière étape, "
            "`suivi` (l'appel qui en donne l'état) et, si elle est suspendue, `attend` : ce qu'elle attend et qui peut y répondre. "
            "Une composition qui prend le GPU ne part pas au premier appel : elle rend `confirmation_requise` avec l'aperçu "
            "de ses engagements et un `jeton` ; montrez l'aperçu à la personne, puis rappelez avec `confirmation`=jeton. "
            "Erreur fréquente : entrées manquantes ou mal nommées, la réponse nomme les écarts."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "composition_id": {"type": "string"},
                "inputs": {"type": "object"},
                "confirmation": {
                    "type": "string",
                    "description": (
                        "Jeton rendu par un premier appel quand la composition engage le quota (GPU) : "
                        "montrez l'aperçu à la personne, puis rappelez avec ce jeton une fois qu'elle a accepté."
                    ),
                },
            },
            "required": ["composition_id"],
        },
    },
    {
        "name": "gateway_composition_run_status",
        "summary": "Voir où en est une exécution",
        "description": (
            "Dit où en est une exécution lancée : à utiliser après `gateway_run_composition`, pour une exécution suspendue "
            "ou longue (attente d'un pod, d'un job, d'une approbation). Rend l'exécution complète (statut, résultat par étape, "
            "erreur) et `progression` : étape courante, étapes faites sur total, temps écoulé, `attend` (ce qu'elle attend et "
            "qui peut répondre), prochain contrôle et dernier statut lu. Inutile de sonder plus d'une fois par minute : "
            "les attentes automatiques reprennent seules."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
        },
    },
    {
        "name": "gateway_composition_runs",
        "summary": "Lister les exécutions",
        "description": (
            "Liste les exécutions de compositions, les plus récentes d'abord : pour retrouver un `run_id` perdu, voir ce qui "
            "attend une réponse (`status`=suspended) ou ce qui a échoué (`status`=failed). Filtres : `composition_id`, "
            "`status`, `since` (date ISO), `limit`. Rend {executions: [{run_id, composition, status, created_at, updated_at, "
            "attend}]} ; le détail d'une exécution est dans `gateway_composition_run_status`."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "composition_id": {"type": "string"},
                "status": {
                    "type": "string",
                    "enum": ["running", "suspended", "completed", "failed", "abandoned", "interrupted"],
                },
                "since": {"type": "string", "description": "Date ISO : seulement les exécutions mises à jour depuis."},
                "limit": {"type": "integer", "description": "Au plus 100 ; défaut 30."},
            },
        },
    },
    {
        "name": "gateway_resume_composition",
        "summary": "Répondre à une composition en attente",
        "description": (
            "Répond à une exécution suspendue sur une question (`elicit`) ou une approbation (`approval`) : "
            "`response` est un objet qui respecte le schéma de la suspension (voir `attend` et `suspension.schema` dans "
            "`gateway_composition_run_status`) ; pour une approbation : {\"approved\": true} ou {\"approved\": false, \"reason\": ...}. "
            "Une approbation qui exige la personne (`reponse_par` = personne, le défaut) est refusée ici : prévenez la personne, "
            "elle répond depuis l'Atelier. Les attentes d'un job, d'un pod ou d'un agent reprennent seules : rien à répondre. "
            "Rend l'exécution après la reprise (même forme que `gateway_run_composition`)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "response": {"description": "Réponse à la question ou à l'approbation (objet)."},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "gateway_cancel_composition",
        "summary": "Annuler une exécution",
        "description": (
            "Renonce à une exécution en attente ou en cours : elle ne part pas sur l'étape suivante et libère ce qu'elle tenait "
            "(GPU, place dans la file). L'appel d'outil déjà parti va à son terme : un outil commencé ne se défait pas. "
            "Refusé si l'exécution est déjà finie. Rend {run_id, status: abandoned}."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}, "reason": {"type": "string", "description": "Pourquoi, pour la chronologie."}},
            "required": ["run_id"],
        },
    },
    {
        "name": "gateway_retry_composition_run",
        "summary": "Relancer une exécution en échec",
        "description": (
            "Relance une exécution `failed` ou `interrupted`. `depuis`=etape (défaut) reprend à l'étape qui a échoué sans rejouer "
            "ce qui a réussi ; `depuis`=debut ouvre une nouvelle exécution avec les mêmes entrées. Si l'Atelier s'est arrêté "
            "pendant un appel, l'étape est incertaine (elle a peut-être eu lieu) : la réponse le dit, et il faut rappeler avec "
            "`confirmer`=true pour la rejouer. Une relance qui engage le GPU rend l'aperçu et un jeton, comme le lancement. "
            "Rend l'exécution (même forme que `gateway_run_composition`)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "depuis": {"type": "string", "enum": ["etape", "debut"]},
                "confirmer": {"type": "boolean"},
                "confirmation": {"type": "string"},
            },
            "required": ["run_id"],
        },
    },
    {
        "name": "gateway_find_tools",
        "summary": "Chercher un outil",
        "description": (
            "Liste ou cherche les outils du profil actif. "
            "Sans argument : inventaire des noms et descriptions, SANS schémas — "
            "un aperçu de ce qui existe. "
            "Avec query, kind ou server : les outils correspondants AVEC leur "
            "inputSchema complet, prêts à l'appel. Décrivez l'intention "
            "(« exporter une carte en PDF ») plutôt qu'un nom d'outil, et groupez "
            "vos besoins en une seule recherche large plutôt qu'en plusieurs. "
            "Exécutez ensuite via gateway_call_tool."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Intention ou mots-clés. Omis : inventaire complet, sans troncature."
                    ),
                },
                "kind": {
                    "type": "string",
                    "description": "Filtre par nature d'outil.",
                    "enum": ["meta", "upstream", "composition"],
                },
                "server": {
                    "type": "string",
                    "description": "Filtre par service d'origine (qgis, compute, ceremadoc…).",
                },
                "limit": {
                    "type": "integer",
                    "description": (
                        "Maximum de résultats. Défaut : 10 pour une recherche, "
                        "illimité pour un inventaire."
                    ),
                },
            },
        },
    },
    {
        "name": "gateway_call_tool",
        "summary": "Utiliser un outil",
        "description": (
            "Exécute n'importe quel outil du profil actif, qu'il figure ou non "
            "dans la liste d'outils. Les arguments doivent respecter son "
            "inputSchema, obtenu via gateway_find_tools. En cas d'échec, la "
            "réponse rend le schéma ou des noms proches : corrigez et rappelez, "
            "sans refaire de recherche. Les outils hors du profil sont refusés."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nom exact de l'outil."},
                "arguments": {
                    "type": "object",
                    "description": "Arguments conformes à l'inputSchema de l'outil.",
                },
            },
            "required": ["name"],
        },
    },
]
