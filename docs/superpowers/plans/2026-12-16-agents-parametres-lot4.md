# Agents paramétrés, lot 4 : jetons de portée `agent:<id>` — plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** La personne émet depuis l'Atelier un jeton qui n'ouvre qu'un agent exposé : lister son outil, l'appeler, lire le statut des exécutions qu'il a lui-même lancées.

**Architecture:** Les jetons vivent dans la table existante `oauth_tokens`, avec la portée `agent:<id>`. `validate_credential` devient fermé par défaut : il n'admet plus que les portées `owner` et `mcp`, si bien qu'aucune porte existante ne s'ouvre à un jeton d'agent. Seule `/mcp` (`mcp_endpoint.py`) le reconnaît. Elle pose alors une variable de contexte `JETON_D_AGENT`, que la passerelle lit en tête de `handle_jsonrpc` pour répondre par une branche à part : trois gestes, rien d'autre.

**Tech Stack:** Python 3.11, FastAPI, sqlite, JS ES modules (tests `node --test`).

**Spec:** `docs/vision/agents-parametres.md` (§4.5, §4.6, §6, §7 lot 4).

## Global Constraints

- Durée bornée : 90 jours au plus, 30 par défaut ; libellé obligatoire ; révocable un par un (§4.5).
- Trois gestes seulement, et seulement sur la passerelle : lister l'outil de cet agent, l'appeler, lire le statut des exécutions qu'il a lancées. Ni autres outils, ni administration, ni conversations (§4.5).
- Le lancement garde le libellé du jeton en acteur : `jeton:<libellé>` (§4.5).
- Émettre et révoquer sont réservés à la personne (§4.6) : `RESERVEE`, `exposee_mcp=False`.
- Une modification par un modèle retire l'exposition. Les jetons ne sont pas révoqués, mais restent sans effet tant que l'agent n'est pas réexposé (§4.6).
- Jamais la valeur d'un jeton dans un journal, un instantané d'instance, un message d'erreur ou une sortie de test.

## Review Focus

1. Un jeton `agent:x` qui atteint une autre surface : `/v1/*`, `/mcp/onyxia`, un autre outil, `gateway_call_tool`, `gateway_find_tools`, un prompt ou une ressource.
2. Un porteur qui lit une exécution qu'il n'a pas lancée (celle de la personne, ou celle d'un autre jeton).
3. La valeur du jeton qui fuit : journal des commandes, `arguments_au_journal`, instantané d'instance, message d'erreur.
4. Un jeton expiré ou révoqué qui marche encore dans une session MCP déjà ouverte.
5. Un agent masqué, désactivé, modifié par un modèle ou supprimé : l'appel par jeton est refusé, et la suppression emporte ses jetons.

---

### Task 1 : le module des jetons d'agent, et la porte fermée par défaut

**Files:**
- Create: `atelier-src/mcp_gateway/jetons_agents.py`
- Modify: `atelier-src/mcp_gateway/auth.py` (`validate_credential`)
- Test: `atelier-src/tests/test_jetons_agents.py`

**Interfaces:**
- Produces :
  - `PREFIXE_PORTEE = "agent:"`, `DUREE_PAR_DEFAUT_J = 30`, `DUREE_MAX_J = 90`, `LIBELLE_MAX = 60`, `PLAFOND_PAR_AGENT = 10`, `PLAFOND_EN_COURS = 3`.
  - `@dataclass(frozen=True) JetonDAgent(agent: str, ident: str, libelle: str)` ; `ident = client_key(valeur)`.
  - `JETON_D_AGENT: ContextVar[JetonDAgent | None]` (défaut None).
  - `emettre(conn, agent, libelle, duree_jours=30) -> tuple[str, dict]` : la valeur et `{ident, libelle, expire_le, cree_le}`. `ValueError` pour un libellé vide ou trop long, une durée hors de 1–90, ou plus de 10 jetons vivants.
  - `lister(conn, agent) -> list[dict]` : jetons vivants, sans valeur.
  - `revoquer(conn, agent, ident) -> bool` ; `revoquer_tout(conn, agent) -> int`.
  - `porteur(conn, valeur) -> JetonDAgent | None` : None si inconnu, expiré ou d'une autre portée.
  - `noter_l_execution(conn, execution, ident)`, `a_lance(conn, ident, execution) -> bool`, `en_cours(conn, ident) -> int` (exécutions `running` ou `suspended`).
  - `auth.validate_credential` vrai seulement pour les portées `owner` et `mcp`.

- [ ] **Step 1 : tests rouges**
  - `test_un_jeton_emis_designe_son_agent` : `porteur(conn, valeur) == JetonDAgent(agent, ident, libelle)`.
  - `test_la_liste_ne_montre_jamais_la_valeur` : aucune valeur de `lister` ne contient la valeur émise.
  - `test_duree_par_defaut_et_bornes` (paramétré : 0 et 91 refusés ; 30 jours par défaut, à la minute près).
  - `test_libelle_requis_et_borne`.
  - `test_plafond_de_jetons_vivants_par_agent` : le onzième est refusé.
  - `test_revoquer_un_par_un` : un autre jeton du même agent reste valable.
  - `test_un_jeton_expire_n_est_plus_reconnu`.
  - `test_un_jeton_d_agent_n_ouvre_pas_validate_credential` ; la clé et un jeton `mcp` l'ouvrent toujours.
  - `test_l_execution_appartient_a_son_jeton` (`a_lance`, `en_cours`).
- [ ] **Step 2 :** `python -m pytest tests/test_jetons_agents.py -q -p no:cacheprovider`. Expected : FAIL (module absent).
- [ ] **Step 3 :** implémenter.
  - La table `jetons_agents_executions(execution TEXT PRIMARY KEY, jeton TEXT NOT NULL, cree_le TEXT DEFAULT datetime('now'))` se crée à la première écriture ou lecture (`CREATE TABLE IF NOT EXISTS`).
  - `revoquer` compare `client_key(token)` des lignes de portée `agent:<agent>`.
- [ ] **Step 4 :** même commande. Expected : PASS. Puis `tests/test_connecteur_distant.py` vert.
- [ ] **Step 5 :** commit.

### Task 2 : la passerelle répond à un jeton d'agent par trois gestes

**Files:**
- Modify: `atelier-src/mcp_gateway/compositions/service.py` (`executer_l_agent`, `_lanceur_pour`)
- Modify: `atelier-src/mcp_gateway/mcp/gateway.py`
- Test: `atelier-src/tests/test_jeton_agent_passerelle.py`

**Interfaces:**
- Consumes : Task 1 (`JETON_D_AGENT`, `noter_l_execution`, `a_lance`, `en_cours`, `PLAFOND_EN_COURS`).
- Produces :
  - `executer_l_agent(ident, valeurs, session_id=None, *, acteur=None, porteur="")`. `acteur` remplace `composition:<run>` ; `porteur` note l'exécution au nom du jeton avant de lancer.
  - `McpGateway._pour_un_jeton_d_agent(jeton, body, session_id) -> dict`, appelée en tête de `handle_jsonrpc` quand `JETON_D_AGENT.get()` n'est pas None.

- [ ] **Step 1 : tests rouges.** Passerelle réelle, service réel, lanceur faux ; reprendre `Monde` de `tests/test_outil_agent.py`. La variable de contexte est posée dans le test.
  - `test_la_liste_ne_contient_que_l_outil_de_l_agent_et_le_suivi` : noms = `{agent_bati_3d, gateway_composition_run_status}`, même quand un autre agent est exposé.
  - `test_agent_masque_liste_sans_son_outil_et_appel_refuse`.
  - `test_l_appel_lance_avec_le_libelle_en_acteur` : acteur `jeton:<libellé>` ; `a_lance` vrai.
  - `test_un_autre_outil_est_refuse` (paramétré : `agent_autre`, `gateway_call_tool`, `gateway_find_tools`, `gateway_run_composition`, `atelier_conversations`) ; aucun appel au pool, aucun lancement.
  - `test_le_statut_d_une_execution_d_autrui_est_introuvable` : celle de la personne, et celle d'un autre jeton. Même message que pour un identifiant inconnu.
  - `test_le_statut_de_sa_propre_execution_se_lit`.
  - `test_plafond_d_executions_en_cours` : la quatrième est refusée.
  - `test_prompts_et_ressources_hors_portee` : `prompts/list`, `resources/list` vides ; `prompts/get`, `resources/read` en erreur ; une méthode inconnue en erreur.
  - `test_initialize_nomme_l_agent` : les consignes citent l'outil, et aucun méta-outil.
- [ ] **Step 2 :** `python -m pytest tests/test_jeton_agent_passerelle.py -q -p no:cacheprovider`. Expected : FAIL.
- [ ] **Step 3 :** implémenter. La branche est la première instruction de `handle_jsonrpc`. L'outil de l'agent vient de `outils_d_agents(self.compositions)`, filtré sur `jeton.agent`. Le statut se lit par `compositions.get_run` après `a_lance`.
- [ ] **Step 4 :** même commande, puis `tests/test_outil_agent.py`. Expected : PASS.
- [ ] **Step 5 :** commit.

### Task 3 : `/mcp` reconnaît le jeton d'agent (fichier protégé)

**Files:**
- Modify: `atelier-src/mcp_gateway/atelier/mcp_endpoint.py` (zone protégée : la PR le dit, la personne fusionne)
- Test: `atelier-src/tests/test_jeton_agent_porte_mcp.py`

**Interfaces:**
- Consumes : Task 1 (`porteur`, `JETON_D_AGENT`) ; Task 2 (branche de la passerelle).

- [ ] **Step 1 : tests rouges.** Une petite application FastAPI : `state.db` (base passerelle), `state.mcp` (passerelle de Task 2), `register_mcp_endpoint(app, auth)` avec un faux `auth`. Plus l'Atelier de test (`atelier`) pour `/v1`.
  - `test_un_jeton_d_agent_ne_voit_que_son_outil_par_mcp`.
  - `test_un_jeton_d_agent_n_ouvre_pas_v1` (`/v1/sessions`, `/v1/commandes`).
  - `test_un_jeton_revoque_est_refuse_dans_la_meme_session` : même `Mcp-Session-Id`, 401 après révocation.
  - `test_la_cle_proprietaire_garde_toute_la_passerelle` : liste complète, variable de contexte vide.
- [ ] **Step 2 :** Expected : FAIL (401 pour le jeton d'agent).
- [ ] **Step 3 :** `_autoriser` rend le porteur d'agent quand `valider` refuse. La requête pose `JETON_D_AGENT` autour de `handle_jsonrpc` et le remet à zéro dans `finally`. Pas de note « appel sans profil » pour un jeton d'agent.
- [ ] **Step 4 :** Expected : PASS ; `tests/test_conversation_mcp_atelier.py` vert.
- [ ] **Step 5 :** commit.

### Task 4 : les commandes réservées, et la suppression qui emporte les jetons

**Files:**
- Modify: `atelier-src/mcp_gateway/atelier/commandes/agents.py`
- Modify: `atelier-src/mcp_gateway/atelier/api.py` (`agent_delete`)
- Modify: `atelier-src/mcp_gateway/atelier/automates.py` (fiche d'agent : `jetons`)
- Test: `atelier-src/tests/test_commandes_jetons_agents.py`, `atelier-src/tests/test_vue_agents.py` (+1)

**Interfaces:**
- Consumes : Task 1.
- Produces :
  - `atelier_agent_jeton_emettre {agent, libelle, duree_jours?}` : `RESERVEE`, `exposee_mcp=False`, inverse `atelier_agent_jeton_revoquer`. La charge porte `{agent, outil, jeton, ident, libelle, expire_le, expose, note}`. `avant`, `apres` et `preuve` ne portent jamais la valeur.
  - `atelier_agent_jeton_revoquer {agent, jeton}` (`jeton` = ident) : `RESERVEE`, `exposee_mcp=False`, sans inverse.
  - La fiche d'agent de `liste_des_automates` gagne `jetons: [{ident, libelle, expire_le}]` et le geste `"jetons"`.

- [ ] **Step 1 : tests rouges.**
  - `test_emettre_est_reserve_a_la_personne` : refusé pour `ORIGINE_CLE` et `ORIGINE_MCP`.
  - `test_emettre_rend_la_valeur_une_fois_et_le_journal_ne_la_garde_pas` : la valeur est dans la charge ; la ligne de journal sérialisée ne la contient pas.
  - `test_revoquer_par_l_identifiant`.
  - `test_annuler_l_emission_revoque`.
  - `test_agent_inconnu_refuse`.
  - `test_supprimer_l_agent_revoque_ses_jetons` (commande `atelier_agent_supprimer`).
  - `test_la_fiche_d_agent_liste_ses_jetons_sans_valeur` (dans `test_vue_agents.py`).
- [ ] **Step 2 :** Expected : FAIL.
- [ ] **Step 3 :** implémenter. La base est `app.state.db`. `agent_delete` (api.py) appelle `revoquer_tout`, comme il range déjà le registre.
- [ ] **Step 4 :** Expected : PASS ; `tests/test_commandes_agents.py`, `tests/test_agents_exposition.py`, `tests/test_vue_agents.py` verts.
- [ ] **Step 5 :** commit.

### Task 5 : l'écran des jetons dans la vue Agents

**Files:**
- Modify: `web/js/controllers/automates.js`, `web/js/views/gardiens.js` (et l'API JS si un appel manque)
- Test: `atelier-src/tests-js/automates.test.mjs` (+ tests)

**Interfaces:**
- Consumes : Task 4 (commandes, `fiche.jetons`, geste `jetons`).
- Produces :
  - Contrôleur : `jetons(id)` ouvre ou ferme le panneau (`state.jetonsOuverts`).
  - `emettreJeton(id, libelle, duree)` : appelle la commande et garde la valeur dans `state.jetonNeuf = {agent, valeur, outil}`, une seule fois.
  - `revoquerJeton(id, ident)` : demande confirmation.
  - Vue : la liste « libellé · expire le … · Révoquer » ; le formulaire « Libellé », durée 7, 30 ou 90 jours, « Émettre ».
  - Après émission, la valeur dans un champ en lecture seule, avec « Copier », la mention « Elle ne sera plus affichée », et l'exemple `{"url": "<origine>/mcp", "headers": {"Authorization": "Bearer …"}}`.

- [ ] **Step 1 : tests rouges** (`node --test tests-js/*.test.mjs`).
  - `emettreJeton appelle atelier_agent_jeton_emettre et garde la valeur une fois`.
  - `revoquerJeton demande confirmation et n'appelle rien si refusée`.
  - `la valeur neuve s'efface quand le panneau se ferme`.
- [ ] **Step 2 :** Expected : FAIL.
- [ ] **Step 3 :** implémenter.
- [ ] **Step 4 :** Expected : PASS (tous les tests JS).
- [ ] **Step 5 :** commit.

### Task 6 : note de vision

- [ ] Ajouter « Lot 4 livré » au §7 de `docs/vision/agents-parametres.md`, avec ce qui reste ouvert au §6. Commit.

## Vérifications finales

- Suite complète, détachée : `cd atelier-src && python -m pytest -q -p no:cacheprovider`. Expected : les 26 échecs de référence, aucun nouveau.
- `python scripts/verifier-zones.py origin/main HEAD`. Expected : un fichier protégé, `mcp_endpoint.py`, annoncé dans la PR.
