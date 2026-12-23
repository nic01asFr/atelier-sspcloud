# Plan : demander ou exécuter (lots 1 et 2)

**Goal:** chaque outil du pool dit s'il demande ou s'exécute ; un profil le précise ; les agents lancés reçoivent les règles.

**Architecture:** un module pur `atelier/autorisations.py` porte la table par défaut (gateway.db), la résolution et la compilation en
règles `allow`/`ask`. Le profil perso gagne le champ `autorisations`. `lancements` ajoute les règles au tour ; `harness.py`
(protégé) accepte la clé `ask`.

**Spec:** `docs/vision/autorisations-des-outils.md`

## Global Constraints
- Valeurs : `libre`, `demander` ; absent = aucune règle.
- Ne jamais élargir en silence : un outil nouveau, ou qui n'est plus en lecture seule, redemande.
- Accorder (`libre`) demande la session de la personne, jamais la seule clé.
- Jamais d'`allow` pour l'Atelier, wikichat, Onyxia, le navigateur.
- Sans réglage ni `autorisations`, rien ne change.
- Interface : texte 14 px au moins, cibles 44 px, jamais la couleur seule, pas de `confirm()`.

## Review Focus
- Connecteur dont les outils sont inconnus, `libre` au service : règle `mcp__<service>`, rien par outil.
- Deux profils en désaccord sur un outil : `demander` l'emporte.
- Outil passé de lecture seule à écriture après un accord « lectures » : redemande.
- Dossier qui autorise le connecteur entier et profil qui dit `demander` : la règle `ask` est posée.
- Profil modifié par la clé seule : les `autorisations` ne changent pas.

### Task 1: garder les annotations
Files: `tool_cache.py`, test `tests/test_autorisations_des_outils.py`. Colonne `annotations_json` ajoutée par migration.
Produit : `outils_declares(conn) -> dict[str, list[dict]]` (`name`, `short`, `lecture: bool`) dans `atelier/autorisations.py`.

### Task 2: table par défaut
`atelier/autorisations.py` : `regler(conn, service, outil, accord)` (`""` efface), `rendre_libres_les_lectures(conn, service) -> int`
(origine `declaration`), `table(conn) -> dict[tuple[str, str], tuple[str, str]]`, `valeur_de(service, outil, profils, table, lecture) -> str`.

### Task 3: champ du profil
`profiles.py` : colonne `autorisations`, `ResolvedProfile.autorisations: dict[str, str]`, clés = service ou nom qualifié.
`api.py` : `CustomProfileBody.autorisations` (session seule pour l'écrire).

### Task 4: compilation et agents lancés
`atelier/autorisations.py` : `regles(connecteurs, outils, profils, table) -> {"allow": [...], "ask": [...]}`.
`lancements.py` : ajout aux règles du tour ; `harness.py::fondre_les_regles` : clé `ask`.

### Task 5: API et interface
`api.py` : `GET /v1/mcp/autorisations`, `PUT /v1/mcp/autorisations/{service}`, `POST /v1/mcp/autorisations/{service}/lectures`.
`web/js/ui/autorisations.js` : section de la fiche d'un connecteur et choix par outil dans le formulaire de profil.
Suite `tests/js/autorisations.suite.mjs`.
