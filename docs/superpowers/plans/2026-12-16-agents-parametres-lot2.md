# Agents paramétrés, lot 2 : étape `agent` des compositions — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** une composition peut lancer un agent du Pilote (`{"type": "agent", "agent": "<id>", "parameters": {...}}`). L'exécution attend la fin du lancement, puis reprend seule avec son résultat.

**Architecture :**
- L'exécuteur durable gagne un type d'étape suspendante `agent`. Il appelle un lanceur injecté, puis se met en attente sur l'identifiant du lancement.
- Le service des compositions sait reprendre une exécution quand « son » lancement finit : il est prévenu par le lanceur, et il relit au démarrage.
- Le lanceur de l'Atelier gagne une liste d'écouteurs de fin. Le module `atelier/etape_agent.py` relie les deux au démarrage de la passerelle.

**Tech Stack :** Python 3.11, FastAPI, sqlite, pytest.

**Spec :** `docs/vision/agents-parametres.md`, §4.3 et §7 (lot 2). Le lot 1 est déjà fusionné (PR #121) : `lancer_l_agent`, `valider_les_entrees`.

## Global Constraints

- Le résultat de l'étape est `{etat, conversation, lancement, texte (borné), conclusion, modeles, tours, duree_s}`.
- Si le lancement finit en `delai` ou en erreur, l'étape échoue. Une étape `optional` laisse la suite continuer.
- Si l'Atelier redémarre pendant l'attente, les exécutions qui attendent un lancement déjà terminé sont prévenues.
- Le lancement porte en acteur l'exécution de composition (`composition:<run_id>`), et en origine `agent:<id>` (lot 1).
- Tout passe par `lancer_l_agent` : valeurs, budget et modèle sont contrôlés comme pour la commande.
- Fichiers protégés (`zones.json`, `install/atelier-init.sh`, `relais_llm.py`, `commandes/profils.py`…) : on n'y touche pas.
- Les textes visibles et les commentaires sont en français.

## Review Focus

1. **Reprise forgée.** `gateway_resume_composition` sur une étape `agent` ne doit pas permettre d'inventer le résultat d'un agent : refus. Seul le lanceur reprend.
2. **Lancement fini avant l'attente.** Un lancement qui échoue en une fraction de seconde peut finir avant que l'exécution soit écrite « suspendue ». L'exécution doit quand même reprendre.
3. **Profil de l'appelant.** Les étapes jouées après une reprise automatique gardent la session (et donc le profil) de qui a lancé la composition, pas celle de l'interface.
4. **Pas de bannière « répondez ».** Une attente d'agent ne demande rien à la personne : aucune notification d'attente ni de clôture.
5. **Double reprise.** Écouteur et relecture au démarrage peuvent arriver ensemble : une seule reprise joue la suite.

---

### Task 1 : l'étape `agent` dans l'exécuteur

**Files :**
- Modify : `atelier-src/mcp_gateway/compositions/executor.py`, `atelier-src/mcp_gateway/compositions/validate.py`
- Test : `atelier-src/tests/test_etape_agent.py` (nouveau)

**Interfaces :**
- Produces :
  - `LanceurDAgent = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]`. Il reçoit `(ident, valeurs)` et rend `{"lancement": str, "conversation": str}`.
  - `DurableCompositionExecutor(call_tool, lancer_agent: LanceurDAgent | None = None)`.
  - Suspension d'une étape agent : `{"reason": "agent", "step_id", "agent", "lancement", "conversation"}`.
  - `resume(definition, state, response)` : quand l'étape est `agent`, `response` est le résultat de l'étape (forme des Global Constraints).
  - `ETATS_FINAUX_D_AGENT = {"fini", "echec", "delai", "arrete", "interrompu"}`.

- [ ] **Step 1 : tests rouges** (exécuteur seul, faux lanceur `async def faux(ident, valeurs)`)
  - `test_une_etape_agent_suspend_sur_son_lancement` :
    - `parameters={"rnb": "${input.rnb}"}`, entrées `{"rnb": "NBC3PCQMH64H"}` ;
    - le faux reçoit `("agent-bati-3d", {"rnb": "NBC3PCQMH64H"})` ;
    - statut `suspended` ; `suspension["reason"] == "agent"` ; `suspension["lancement"] == "lc-1"`.
  - `test_un_agent_fini_reprend_avec_son_resultat` : la reprise avec `{"etat": "fini", "texte": "ok", ...}` donne `completed`. `step_results[id]["structured"]["texte"] == "ok"`. Une étape suivante qui cite `${construire.texte}` reçoit `ok`.
  - `test_un_agent_en_delai_fait_echouer_l_etape` : statut `failed`, et `error` contient « delai ».
  - `test_un_agent_facultatif_en_echec_laisse_continuer` : `optional=True` ; état `echec` ; statut `completed` ; `skipped_steps` contient l'étape.
  - `test_un_refus_au_lancement_fait_echouer_l_etape` : le faux lève `ValueError("budget")`. Statut `failed`, et `error` contient « budget ».
  - `test_sans_lanceur_l_etape_agent_echoue` : `lancer_agent=None`, statut `failed`.
  - `test_une_etape_agent_sans_agent_est_refusee_a_la_validation` : `validate_durable` lève. `validate_for_promotion` liste « agent requis ».

- [ ] **Step 2 : lancer, constater les échecs** — `python -m pytest tests/test_etape_agent.py -q -p no:cacheprovider`. Expected : FAIL (type `agent` non supporté).
- [ ] **Step 3 : implémenter.**
  - Ajouter `agent` à `DURABLE_STEP_TYPES` et `SUSPENDING_STEP_TYPES`.
  - Dans `_validate` (durable) et dans `validate_for_promotion`, `agent` doit être une chaîne non vide.
  - Le champ `agent` est lu dans `_raw`, sans nouvel attribut de dataclass.
  - `_execute_step` résout `parameters`, puis appelle le lanceur et rend la suspension.
  - `resume` traite `agent` : un état autre que `fini` est un échec, ou un saut si l'étape est `optional`.
  - `_run_from_index` reprend à `next_step_index`.
- [ ] **Step 4 : vert** — même commande. Expected : PASS.
- [ ] **Step 5 : commit** `Compositions : l'étape agent lance un agent et attend sa fin`.

### Task 2 : le service reprend les exécutions qui attendent un agent

**Files :**
- Modify : `atelier-src/mcp_gateway/compositions/service.py`
- Test : `atelier-src/tests/test_etape_agent.py`

**Interfaces :**
- Consumes : la Task 1.
- Produces, sur `CompositionService` :
  - `brancher_les_agents(lancer: Callable[[str, dict, str], Awaitable[dict]], lire: Callable[[str], dict | None]) -> None`. `lancer(ident, valeurs, acteur)` ; `lire(lancement_id)` rend le résultat de l'étape si le lancement est fini, `None` sinon.
  - `async lancement_fini(lancement_id: str) -> list[str]` : les exécutions reprises.
  - `async reprendre_les_agents_finis() -> list[str]` : relecture de toutes les attentes d'agent.
  - `resume(...)` public : refuse une étape `agent` avec `RuntimeError("…reprend seule…")`.

- [ ] **Step 1 : tests rouges** (vraie base `connect(tmp_path/"g.db")`, composition créée par `create_composition`)
  - `test_le_lancement_porte_l_execution_en_acteur` : `lancer` reçoit `acteur == f"composition:{run_id}"`.
  - `test_la_fin_du_lancement_reprend_l_execution` : `execute` donne `suspended` ; `lire` devient fini ; `lancement_fini("lc-1")` donne `[run_id]` ; `get_run` est `completed`.
  - `test_un_lancement_deja_fini_a_l_attente_reprend_tout_de_suite` : `lire` rend fini dès le départ. `execute` rend `completed` (Review Focus 2).
  - `test_la_relecture_reprend_les_attentes_finies` : sans écouteur, `reprendre_les_agents_finis()` reprend (redémarrage).
  - `test_une_reprise_manuelle_d_une_etape_agent_est_refusee` : `resume(run_id, {"etat": "fini"})` lève `RuntimeError`, et le run reste `suspended` (Review Focus 1).
  - `test_deux_avis_de_fin_ne_jouent_la_suite_qu_une_fois` : l'outil de l'étape suivante n'est appelé qu'une fois après deux `lancement_fini` successifs (Review Focus 5).
  - `test_la_reprise_garde_la_session_de_l_appelant` : `call_tool` à trois paramètres. L'étape `tool` après l'agent est appelée avec la session passée à `execute` (Review Focus 3).
  - `test_une_attente_d_agent_ne_previent_personne` : `prevenir` remplacé par un faux (monkeypatch de `mcp_gateway.notifications.prevenir`), aucun appel ni à l'attente ni à la reprise (Review Focus 4).
- [ ] **Step 2 : rouge.** Expected : FAIL (`brancher_les_agents` absent).
- [ ] **Step 3 : implémenter.**
  - `execute` construit un lanceur lié (`acteur=composition:<run_id>`) pour l'exécuteur.
  - Après une suspension `agent`, le service range `session_id` dans la suspension, écrit l'état, puis consulte `lire`. Si le lancement est déjà fini, il reprend aussitôt (`_reprendre_l_agent`, interne).
  - La reprise interne :
    - relit le run ;
    - ne fait rien s'il n'est plus `suspended` ou s'il attend un autre lancement ;
    - le passe en `running` avant tout `await`.
  - `_prevenir_attente` et `_clore_attente` ne sont pas appelés quand la suspension quittée ou posée est `agent`.
- [ ] **Step 4 : vert.** Plus les tests de compositions existants : `python -m pytest tests/test_entrees_des_valeurs.py tests/test_etape_agent.py -q -p no:cacheprovider`.
- [ ] **Step 5 : commit** `Compositions : une exécution qui attend un agent reprend à la fin de son lancement`.

### Task 3 : le lanceur prévient, l'Atelier branche l'étape

**Files :**
- Create : `atelier-src/mcp_gateway/atelier/etape_agent.py`
- Modify : `atelier-src/mcp_gateway/atelier/lancements.py` (`Lanceur.fins`, appel en fin de `_jouer` et dans `arreter` d'un lancement en attente), `atelier-src/mcp_gateway/atelier/gateway_runtime.py` (appel de `brancher_l_etape_agent(app)` après la création du service)
- Test : `atelier-src/tests/test_etape_agent.py`, `atelier-src/tests/test_lancements.py`

**Interfaces :**
- Consumes : `lancer_l_agent(app, ident, valeurs, *, acteur)` (lot 1), plus la Task 2.
- Produces :
  - `Lanceur.fins: list[Callable[[Lancement], None]]`. Chaque écouteur est appelé une fois par fin finale, jamais pour `en_attente`, et ses exceptions sont avalées et journalisées.
  - `resultat_du_lancement(l: Lancement | None) -> dict | None`. Il rend `None` si le lancement est absent ou pas final. `texte` est borné à 4000 caractères. `modeles` et `tours` viennent de `fin`. `duree_s` vient de `fin.duree_ms`, sinon de `cree_le`/`fini_le`.
  - `brancher_l_etape_agent(app) -> None`. Il ne fait rien sans `app.state.lancements`. Sinon il appelle `brancher_les_agents`, inscrit l'écouteur (`run_coroutine_threadsafe` sur la boucle de démarrage), et programme `reprendre_les_agents_finis()`.

- [ ] **Step 1 : tests rouges**
  - `test_lancements.py::test_les_ecouteurs_de_fin_sont_appeles_une_fois` : un lancement réel (store factice) qui finit appelle l'écouteur une fois, avec l'état `fini`. Un écouteur qui lève n'empêche pas les suivants.
  - `test_lancements.py::test_arreter_un_lancement_en_attente_previent_les_ecouteurs`.
  - `test_resultat_du_lancement_a_la_forme_de_la_note` : clés exactes `{etat, conversation, lancement, texte, conclusion, modeles, tours, duree_s}` ; `None` pour `en_cours` et `en_attente`.
  - `test_une_composition_lance_l_agent_et_reprend_seule` (bout en bout, fixture `atelier`, vrai lanceur avec store factice, agent du `FauxPilote`, modèles servis remplacés) :
    - exécution `suspended` ;
    - un lancement dont l'origine est `agent:agent-bati-3d` et l'acteur `composition:<run>` ;
    - après sa fin, le run passe `completed` dans les 5 s (attente active), et `output` porte `etat == "fini"`.
- [ ] **Step 2 : rouge.** Expected : FAIL (`Lanceur` n'a pas `fins`, module absent).
- [ ] **Step 3 : implémenter.**
  - `Lanceur._finir(lancement)` appelle chaque écouteur, depuis `_jouer` (après `_avertir`) et depuis `arreter` (branche « en attente »).
  - `etape_agent.py` contient les deux fonctions.
  - `Refus` levé par `lancer_l_agent` remonte tel quel : l'exécuteur en fait l'erreur de l'étape.
- [ ] **Step 4 : vert** : `python -m pytest tests/test_etape_agent.py tests/test_lancements.py tests/test_agents_lancement.py -q -p no:cacheprovider`.
- [ ] **Step 5 : commit** `Atelier : la fin d'un lancement reprend la composition qui l'attendait`.

### Task 4 : la note de vision

**Files :** `docs/vision/agents-parametres.md`.

- [ ] Ajouter au §7 une ligne « Lot 2 fait » : ce qui est livré, la reprise manuelle refusée, et la limite connue (une exécution abandonnée n'arrête pas l'agent déjà lancé).
- [ ] Commit `Vision : lot 2 des agents paramétrés livré`.

## Vérifications de clôture

- Suite complète, en arrière-plan : `cd atelier-src && python -m pytest -q -p no:cacheprovider`. Expected : seulement les 26 échecs de référence (`ref.txt`).
- `python scripts/verifier-zones.py origin/main HEAD`. Expected : 0 fichier protégé.
- Sur le pod, après déploiement : une composition temporaire `{"type":"agent","agent":"agent-agent-bati-3d","parameters":{"rnb":"${input.rnb}"}}` sur l'agent bâti 3D (paramètres posés puis retirés comme au lot 1). Elle se suspend, puis finit `completed` avec le texte de l'agent.
