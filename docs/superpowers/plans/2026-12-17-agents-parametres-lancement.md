# Lancement unique des agents (Pilote, cron) — Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** « Lancer maintenant » de la vue Agents et le cron du Pilote passent par `lancer_l_agent`, comme l'outil `agent_<id>` et les jetons.

**Architecture:** Le Pilote de wikichat garde le cron. Quand il tire un trigger d'agent, sa demande à `POST /v1/lancements` porte `agent: <id>` ; l'Atelier lance alors par `lancer_l_agent` (consigne remplie avec les valeurs par défaut, budget, modèle, durée de l'agent), en gardant la branche que wikichat a choisie pour un tir planifié. « Lancer maintenant » dans la vue Agents appelle `lancer_l_agent` directement, au nom de la personne, dans le dossier du projet. Un agent que l'Atelier ne sait pas lancer ainsi (inconnu du Pilote, sans projet, Pilote muet) garde l'ancien chemin.

**Tech Stack:** Python (FastAPI, pytest) côté Atelier ; Node (node:test) côté wikichat.

**Spec:** `docs/vision/agents-parametres.md` §4.2 (« Lancer » et le cron passent par la même fonction) et §6 (« Qui déclenche le cron »).

## Global Constraints

- Origine du lancement : `agent:<id>` ; acteur : `personne` (vue Agents) ou `automate:<origine wikichat>` (cron, Pilote).
- Un refus de `lancer_l_agent` (valeurs, budget, modèle) n'est jamais contourné par l'ancien chemin : seuls « agent inconnu », « sans projet » et « Pilote illisible ou absent » y retombent.
- La définition de l'agent fait foi : message, modèle, outils et durée envoyés par wikichat sont ignorés sur ce chemin.
- `POST /v1/lancements` reste réservé à la clé du lanceur.
- Aucun fichier protégé touché.

## Review Focus

1. Un trigger wikichat qui n'est pas un agent du Pilote (réveil, routine) envoie `agent` : il doit être lancé comme avant.
2. Un agent dont le budget est épuisé, tiré par le cron : refus 403, pas de repli vers l'ancien chemin.
3. Le suivi côté wikichat d'un agent dont la durée dépasse 5 min : ne pas conclure « timeout » avant la durée réelle.
4. « Lancer maintenant » sur un agent sans projet (MoodBoard) : l'ancien `/fire` du Pilote, inchangé.
5. Une branche demandée par wikichat pour un tir planifié est conservée par `lancer_l_agent`.

---

### Task 1: `lancer_l_agent` sait dire « pas par ce chemin » et garde une branche

**Files:** Modify `atelier-src/mcp_gateway/atelier/agents_lancement.py`; Test `atelier-src/tests/test_lancement_agents_pilote.py` (nouveau).

**Interfaces — Produces:**
- `class HorsDuChemin(Refus)` : levée pour agent inconnu, sans projet, Pilote absent ou illisible.
- `lancer_l_agent(app, ident, valeurs, *, acteur, demandeur="", exiger_actif=False, branche="")` : `branche` non vide → `demande["branche"] = branche`.

- [ ] Tests rouges : `HorsDuChemin` pour agent inconnu, sans projet, Pilote absent ; un refus de valeurs reste un `Refus` qui n'est pas `HorsDuChemin` ; la branche passée arrive dans la demande au lanceur.
- [ ] Implémenter ; tests verts ; voisins (`tests/test_agents_lancement*.py`, `test_outil_agent*.py`) verts.
- [ ] Commit.

### Task 2: `POST /v1/lancements` avec `agent`

**Files:** Modify `atelier-src/mcp_gateway/atelier/lancements.py` (route `lancer`); Test `atelier-src/tests/test_lancement_agents_pilote.py`.

**Interfaces — Consumes:** Task 1. **Produces:** corps `{origine, agent, branche?, …}` → 202 `{statut: "fait", lancement}` par `lancer_l_agent(acteur=f"automate:{origine}")` ; `Refus` → 403 `{statut: "refus", erreur}` ; `HorsDuChemin` → chemin d'avant (commande `NOM_LANCER`).

- [ ] Tests rouges : agent de projet → lancement d'origine `agent:<id>` avec la consigne de la définition (pas le message envoyé) et la branche envoyée ; budget épuisé → 403 sans lancement ; agent inconnu → lancement d'avant avec le message envoyé ; sans `agent` → inchangé.
- [ ] Implémenter ; verts ; `tests/test_lancements*.py` verts.
- [ ] Commit.

### Task 3 (abandonnée après relecture) : « Lancer maintenant » d'un agent par `lancer_l_agent`

Ruling : abandonnée. Court-circuiter wikichat perdait sa comptabilité (dernier passage, historique, cooldown) et faisait diverger les deux boutons « Lancer ». La vue Agents garde `/fire`, et le Pilote envoie `agent` (tâche 4).


**Files:** Modify `atelier-src/mcp_gateway/atelier/automates.py` (geste `lancer` des triggers); Test `atelier-src/tests/test_lancement_agents_pilote.py`.

**Interfaces — Produces:** `POST /automates/action {id: "trigger.<id>", geste: "lancer"}` → `{id, geste, lancement: {...}}` ; `Refus` → 403 avec son texte ; `HorsDuChemin` → `/fire` du Pilote comme avant.

- [ ] Tests rouges : agent de projet → `lancer_l_agent` avec acteur `personne`, aucun appel `/fire` ; agent sans projet → `/fire` ; budget épuisé → 403 avec le motif.
- [ ] Implémenter ; verts ; `tests/test_automates*.py`, `tests/test_vue_agents.py` verts. Vérifier que la vue affiche l'erreur 403 (lecture de `web/js/controllers/automates.js`).
- [ ] Commit, note de vision (« Lancement unique livré »), suite complète détachée, PR.

### Task 4 (dépôt wikichat): le trigger d'un agent envoie `agent`

**Files:** `src/triggers.mjs` (`_runSpawnAction`), `src/sampler.mjs` (passage de `agent`), `src/lanceur-atelier.mjs` (`demandeDeLancement`, suivi), tests `src/lanceur-atelier.test.mjs`.

- [ ] Tests rouges : `demandeDeLancement({agent:"x"})` porte `agent: "x"` ; sans `agent`, rien ne change ; le suivi s'arrête à `lancement.plafonds.duree_s` + 60 s quand la réponse la donne.
- [ ] `_runSpawnAction` passe `agent: t.id` sauf pour le trigger générique de réveil (`"*"`).
- [ ] Tests node verts ; PR sur wikichat, à fusionner après celle de l'Atelier.
