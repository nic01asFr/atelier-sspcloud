# Agents paramétrés, lot 3 : l'outil `agent_<id>` — plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** un agent que la personne a exposé apparaît dans la passerelle comme un outil `agent_<id>` ; l'appeler crée une exécution d'une composition implicite à une étape `agent` et répond tout de suite.

**Architecture :** le drapeau d'exposition est rangé côté Atelier, dans le fichier de l'agent (`RegistreDesParametres`), avec un instantané de sa description. L'Atelier branche une liste des agents exposés dans le service des compositions (`brancher_les_agents(..., exposes=...)`). La passerelle ajoute ces outils à sa liste (genre `agent`) et les traite par un gestionnaire de préfixe `agent_`, qui appelle `CompositionService.executer_l_agent`. L'exécution porte `composition_id = "agent:<id>"` ; sa définition est reconstruite à la demande, jamais enregistrée.

**Spec :** `docs/vision/agents-parametres.md`, §4.4 et §4.6.

## Global Constraints

- L'outil s'appelle `agent_<id>` ; son schéma d'entrée est celui des paramètres, sa description celle de l'agent.
- L'appel répond tout de suite : `{execution, lancement, conversation, voir}` ; le suivi passe par `gateway_composition_run_status(execution)`.
- La composition implicite n'apparaît pas dans la liste des compositions.
- **Exposer** est réservé à la personne (commande `RESERVEE`, `exposee_mcp=False`) ; retirer l'exposition est permis à tous.
- Toute modification par un modèle désactive l'agent **et retire son exposition**.
- Un agent exposé mais non activé est listé ; l'appel est refusé par la règle du lot 2 (« n'est pas activé »).

## Rulings de conception

- Nom d'outil : `agent_` + l'identifiant privé de son préfixe `agent-`, tirets en `_` (`agent-bati-3d` → `agent_bati_3d`). Refus d'exposer si le nom dépasse 64 caractères ou s'il est déjà celui d'un autre agent exposé.
- La liste ne lit que le registre local (pas d'appel au Pilote à chaque `tools/list`) ; la description vient d'un instantané pris à l'exposition, rafraîchi quand la personne modifie l'agent.
- La définition implicite cite chaque entrée par `${input.<clé>}` ; à la reprise, les clés viennent de `state.inputs`.
- Genre `agent` soumis à la liste blanche d'un profil personnalisé, comme les compositions ; visible en mode découverte.
- Les exécutions d'agent n'entrent pas dans `list_runs` (jointure interne inchangée) ; `get_run` les nomme « Agent <id> ».

## Review Focus

1. Un modèle qui modifie un agent exposé : l'exposition tombe, même si les seuls champs changés sont ceux de l'Atelier.
2. Un appel `agent_x` pour un agent qui n'est plus exposé (masqué entre la liste et l'appel) : refus, aucun lancement.
3. Des valeurs invalides : erreur immédiate, aucune exécution écrite.
4. Un nom `agent_…` qui ne désigne aucun agent exposé (outil amont `agent__x`) : laissé à l'amont.
5. Reprise d'une exécution `agent:<id>` après redémarrage : la définition se reconstruit sans la liste des agents exposés.

---

### Task 1 : exposer, masquer, et la liste des agents exposés (Atelier)

**Files :** `mcp_gateway/atelier/agents_parametres.py`, `mcp_gateway/atelier/commandes/agents.py`, test `tests/test_agents_exposition.py`.

**Interfaces — Produces :**
- `nom_d_outil(ident: str) -> str`
- `RegistreDesParametres.ecrire(ident, contenu)` garde `parametres`, `duree_min`, `expose`, `description` ; `supprimer` seulement si tout est vide.
- `agents_exposes(settings) -> list[dict]` : `{"agent", "outil", "description", "schema"}`.
- Commandes `atelier_agent_exposer` (RESERVEE, inverse masquer) et `atelier_agent_masquer` (REVERSIBLE, inverse exposer).

Tests (rouges d'abord) : nom d'outil ; exposer écrit le drapeau et la description ; un modèle ne peut pas exposer (commande non exposée aux modèles) ; masquer ; modification par un modèle retire l'exposition (y compris pour `duree_min` seul) ; modification par la personne garde l'exposition et rafraîchit la description ; collision de noms refusée ; `agents_exposes` ne liste que les exposés.

### Task 2 : la passerelle (service, liste, gestionnaire)

**Files :** `mcp_gateway/compositions/service.py`, `mcp_gateway/tools_exposure.py`, `mcp_gateway/profiles.py`, `mcp_gateway/mcp/gateway.py`, `mcp_gateway/atelier/etape_agent.py`, test `tests/test_outil_agent.py`.

**Interfaces — Consumes :** `agents_exposes(settings)`. **Produces :**
- `CompositionService.brancher_les_agents(lancer, lire, exposes=None)`, `agents_exposes() -> list[dict]`, `agent_pour_l_outil(nom) -> str | None`, `async executer_l_agent(ident, valeurs, session_id) -> dict`.
- `definition_d_agent(ident, cles, schema=None) -> CompositionDefinition`.

Tests : l'outil apparaît dans `tools_list` avec son schéma ; l'appel répond `{execution, lancement, conversation, voir}` et l'exécution est suspendue sur le lancement ; elle reprend à la fin ; valeurs invalides → erreur sans exécution ; agent non exposé → refus ; nom `agent_` inconnu → laissé à l'amont ; reprise après « redémarrage » sans `exposes` branché ; `list_compositions` ne contient rien de neuf ; `get_run` nomme l'agent.

### Task 3 : le geste dans la vue Automates

**Files :** `mcp_gateway/atelier/automates.py`, `web/js/controllers/automates.js`, `web/js/views/gardiens.js`, `web/js/views/journal.js`, `web/js/ui/etapes.js`, tests existants des automates.

Les fiches d'agent portent `expose` et `outil` ; gestes `exposer` / `masquer` ; « Exposer » demande confirmation et passe par la commande réservée.

### Task 4 : note de vision, suite complète, pod

Paragraphe « Lot 3 livré » au §7 ; suite complète ; essai sur le pod avec l'agent bâti 3D, remis en état ensuite.
