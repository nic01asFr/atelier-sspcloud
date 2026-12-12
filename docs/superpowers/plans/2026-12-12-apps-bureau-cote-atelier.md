# Applications de bureau par projet — côté Atelier : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** l'Atelier sait, pour un connecteur qui le déclare, passer le projet à chaque appel, copier les fichiers du projet entre lui et le service, et ouvrir le bureau du projet — sans qu'aucun service ne soit encore modifié.

**Architecture:** une déclaration lue dans l'entrée du pool (`atelier.projets`, `par_projet` sur une vue) ; un en-tête `X-Atelier-Projet` ajouté aux entrées des connecteurs déclarants dans la liste d'un projet ; un client d'échange de fichiers en flux et une synchro par différence vers `<projet>/apps/<connecteur>/` ; deux commandes pour l'agent et une synchro automatique en fin de tour ; un relais de bureau par projet. Un connecteur qui ne déclare rien garde exactement le comportement d'aujourd'hui.

**Tech Stack:** Python 3.11, FastAPI, httpx (client synchrone, `MockTransport` en test), pytest ; JS du panneau (`node --test`).

**Spec:** `docs/vision/apps-bureau-standard.md` (PR #112, accord de Nicolas du 12/12/2026). Le contrat précis est écrit par la tâche 1 dans `docs/vision/apps-bureau-contrat.md`.

## Global Constraints

- Aucune modification des services MCP (BlenderRemoteMCP, QGIS, n8n) dans ce plan. Ils seront changés plus tard **dans leur pod**, puis versionnés sur une branche dédiée de leur dépôt.
- Un connecteur sans `atelier.projets` ni `par_projet` : comportement inchangé, au caractère près (`.mcp.json`, bureau, fin de tour).
- Le jeton d'un service n'apparaît jamais dans un `.mcp.json`, un journal, un bilan, une réponse d'outil ou un message d'erreur.
- Le service ne voit jamais le volume de l'Atelier : il ne reçoit que ce que l'Atelier lui dépose.
- Les fichiers venus d'un service vont sous `<dossier du projet>/apps/<connecteur>/` et nulle part ailleurs.
- Seuil des fichiers lourds par défaut : 50 Mo (`lourds_au_dela_mo`), au-dessus : rapatrié seulement sur demande nominative.
- `apps/` est ajouté au `.gitignore` du projet au premier rapatriement (choix provisoire, question 3 de la spec).
- Français dans le code et les messages ; pas d'emoji ; un test doit avoir pu voir le défaut.
- Suite : `cd atelier-src && python -m pytest -q -p no:cacheprovider` ; zones : `python3 scripts/verifier-zones.py origin/main HEAD` (0 fichier protégé attendu).

## Review Focus

- Service qui ne répond pas, 401 ou 404 sur l'échange pendant la fin d'un tour : le tour se termine normalement, une ligne au journal, rien d'autre (tâche 5).
- Liste du service contenant `../x`, `/etc/x`, `a/../../b` ou un nom vide : refusé, rien écrit hors de `apps/<connecteur>/` (tâche 3).
- Fichier modifié localement dans `apps/<connecteur>/` puis rapatrié : le service gagne, c'est un miroir ; dit dans le contrat et figé par un test (tâche 3).
- Fichier au-delà du seuil : non téléchargé, listé « laissé » dans le bilan avec sa taille (tâche 3).
- Projet dont le slug est invalide ou conversation sans projet : les commandes refusent en le disant, aucun appel au service (tâche 4).

---

### Task 1: Le contrat écrit, et sa lecture dans le pool

**Files:**
- Create: `docs/vision/apps-bureau-contrat.md`
- Create: `atelier-src/mcp_gateway/atelier/apps/services_par_projet.py`
- Modify: `atelier-src/mcp_gateway/atelier/apps/bureaux.py` (champ `par_projet` de `VueService`, lu par `lire_vue`)
- Test: `atelier-src/tests/test_services_par_projet.py`, `atelier-src/tests/test_bureaux.py` (ajouts)

**Interfaces:**
- Produces:
  - `ServiceParProjet` (dataclass gelée) : `connecteur: str`, `amont: str` (http(s)://hote[:port], mêmes règles que `_amont_valide`), `echange: str` (chemin commençant par `/`, contient `{slug}`), `lourds_au_dela_octets: int`, `jeton: Jeton | None` (même forme que pour les vues).
  - `services_par_projet(pool: dict[str, Any], *, boucle_locale: bool = False) -> tuple[dict[str, ServiceParProjet], list[dict[str, str]]]`
  - `VueService.par_projet: bool` (défaut faux).

Le contrat (`apps-bureau-contrat.md`) fixe, en une page :
- la déclaration `atelier.projets` : `{"amont": "http://blender-remote-mcp:8100", "echange": "/v1/projets/{slug}/fichiers", "lourds_au_dela_mo": 50, "jeton": {"depuis": "entete:Authorization", "pose": "entete:Authorization"}}` ; `par_projet: true` sur une vue ;
- l'en-tête `X-Atelier-Projet: <slug>` sur chaque requête MCP d'un projet ;
- l'interface d'échange : `GET {echange}` → `{"fichiers": [{"chemin", "taille", "sha256"}]}` ; `GET {echange}/{chemin}` → le contenu en flux ; `PUT {echange}/{chemin}` → écrit en flux, en-tête `X-Sha256` vérifié par le service ; chemins relatifs au dossier du projet chez le service, `/` comme séparateur, ni `..` ni chemin absolu ;
- le bureau par projet : l'Atelier relaie `/_services/<c>/<vue>/p/<slug>/…` vers `/projets/<slug>/…` chez l'amont ;
- `apps/<connecteur>/` est un miroir : le service gagne.

- [ ] **Step 1: Écrire les tests qui échouent** — `test_services_par_projet.py` :
  `test_declaration_complete_lue` (le `ServiceParProjet` attendu, `lourds_au_dela_octets == 50 * 1024 * 1024`), `test_sans_declaration_rien` (pool sans `atelier.projets` → `({}, [])`), `test_echange_sans_slug_refuse` (`/v1/fichiers` → une erreur, pas de service), `test_amont_boucle_locale_refuse` (`http://localhost:8100` → erreur), `test_connecteur_desactive_ignore` (`enabled: false` → absent). Dans `test_bureaux.py` : `test_vue_par_projet_lue` et `test_vue_sans_par_projet_faux`.
- [ ] **Step 2: Les lancer** — `python -m pytest -q -p no:cacheprovider tests/test_services_par_projet.py tests/test_bureaux.py` ; attendu : échec à l'import de `services_par_projet`, et sur `par_projet`.
- [ ] **Step 3: Écrire le contrat, `services_par_projet` et `par_projet`** — réutiliser `_amont_valide`, `_chemin_valide`, `_jeton` de `bureaux.py` (les rendre importables, sans changer leur comportement).
- [ ] **Step 4: Relancer** — même commande ; attendu : tout passe, et `tests/test_bureaux.py` entier aussi.
- [ ] **Step 5: Commit** — `git add docs/vision/apps-bureau-contrat.md atelier-src/mcp_gateway/atelier/apps/services_par_projet.py atelier-src/mcp_gateway/atelier/apps/bureaux.py atelier-src/tests/test_services_par_projet.py atelier-src/tests/test_bureaux.py && git commit -m "Applications de bureau : le contrat par projet, et sa lecture dans le pool"`

### Task 2: Le projet passé au service à chaque appel

**Files:**
- Modify: `atelier-src/mcp_gateway/atelier/gateway_mcp.py` (méthode `connecteurs_par_projet`)
- Modify: `atelier-src/mcp_gateway/atelier/mcp_sync.py` (`compute_binding_merged`)
- Test: `atelier-src/tests/test_entete_projet_des_connecteurs.py`

**Interfaces:**
- Consumes: la clé `atelier.projets` de l'entrée du registre (tâche 1 pour sa forme ; ici seule sa présence compte).
- Produces: `IntegratedMcpStore.connecteurs_par_projet() -> set[str]` (connecteurs actifs dont l'entrée porte `atelier.projets`) ; dans la liste d'un projet en profil `code` avec un slug, l'entrée de chacun de ces connecteurs porte `headers["X-Atelier-Projet"] = slug`.

- [ ] **Step 1: Tests qui échouent** — en suivant l'installation de `tests/test_profils_surfaces.py` : `test_entete_projet_pour_un_connecteur_declarant` (entrée `blender` avec `atelier.projets` → `compute_binding_merged(..., kind=code, cwd=<projet bati-3d>)["blender"]["headers"]["X-Atelier-Projet"] == "bati-3d"`), `test_pas_d_entete_sans_declaration` (même entrée sans `atelier.projets` → entrée identique à celle du pool), `test_pas_d_entete_pour_l_assistant` (profil assistant → pas d'en-tête), `test_la_cle_atelier_n_est_jamais_ecrite` (aucune entrée produite ne contient `atelier`).
- [ ] **Step 2: Les lancer** — `python -m pytest -q -p no:cacheprovider tests/test_entete_projet_des_connecteurs.py` ; attendu : échec sur l'en-tête absent.
- [ ] **Step 3: Implémenter** — `connecteurs_par_projet` lit le registre comme `enabled_mcp_servers` avant le retrait de `atelier` ; `compute_binding_merged` ajoute l'en-tête dans la boucle finale, en copiant `headers` (ne jamais muter l'entrée du pool).
- [ ] **Step 4: Relancer** ce fichier, puis `tests/test_profils_surfaces.py tests/test_atelier_partout.py tests/test_contexte_onyxia.py` ; attendu : tout passe.
- [ ] **Step 5: Commit** — `git commit -m "Le projet passé en en-tête aux connecteurs qui travaillent par projet"` (fichiers de la tâche).

### Task 3: L'échange de fichiers et la synchro par différence

**Files:**
- Create: `atelier-src/mcp_gateway/atelier/apps/echange.py`
- Test: `atelier-src/tests/test_echange_des_apps.py`

**Interfaces:**
- Consumes: `ServiceParProjet` (tâche 1).
- Produces:
  - `class CheminRefuse(ValueError)` ; `chemin_sur(chemin: str) -> str` (relatif, `/`, sans `..`, sans vide, sans absolu ; rend la forme normalisée).
  - `@dataclass FichierDistant: chemin: str, taille: int, sha256: str`
  - `class ClientEchange` : `__init__(self, service: ServiceParProjet, jeton: str, *, transport: httpx.BaseTransport | None = None, delai_s: float = 30.0)` ; `lister(self, slug: str) -> list[FichierDistant]` ; `telecharger(self, slug: str, chemin: str, cible: Path) -> str` (écrit en flux dans un fichier provisoire voisin, vérifie le sha256 annoncé, remplace ; rend le sha256) ; `envoyer(self, slug: str, source: Path, chemin: str) -> None` (en flux, en-tête `X-Sha256`).
  - `@dataclass BilanSynchro: copies: list[str], inchanges: list[str], laisses: list[dict[str, int | str]], refuses: list[str], erreur: str = ""` ; `as_dict() -> dict[str, Any]`.
  - `rapatrier(client: ClientEchange, slug: str, dossier_projet: Path, connecteur: str, *, demandes: list[str] | None = None) -> BilanSynchro` — cible `dossier_projet / "apps" / connecteur` ; compare le sha256 local (calculé) au distant ; au-delà de `lourds_au_dela_octets`, ne télécharge que si le chemin est dans `demandes` ; ajoute `apps/` au `.gitignore` du projet s'il n'y est pas.
  - `deposer(client: ClientEchange, slug: str, dossier_projet: Path, fichiers: list[str]) -> BilanSynchro` — chemins relatifs au dossier du projet, qui doivent y rester (résolution réelle, liens symboliques compris) ; envoyés sous le même chemin chez le service.

- [ ] **Step 1: Tests qui échouent** — un faux service en mémoire derrière `httpx.MockTransport` (dictionnaire `chemin -> octets`, vérifie l'en-tête d'autorisation, refuse un `PUT` dont `X-Sha256` ne correspond pas) :
  `test_rapatrie_puis_rien_a_faire` (1er appel : `copies == ["rendus/a.png"]` ; 2e : `inchanges == ["rendus/a.png"]`, aucun `GET` de contenu) ;
  `test_le_service_gagne` (fichier local modifié dans `apps/blender/` → écrasé, listé dans `copies`) ;
  `test_lourd_laisse_puis_demande` (fichier de taille > seuil → `laisses == [{"chemin": ..., "taille": ...}]` ; avec `demandes=[chemin]` → copié) ;
  `test_chemins_hostiles_refuses` (paramétré : `../x`, `/etc/x`, `a/../../b`, `""` → dans `refuses`, aucun fichier hors de `apps/blender/`) ;
  `test_sha_faux_rien_ecrit` (contenu ne correspondant pas au sha256 annoncé → erreur, aucun fichier final ni provisoire) ;
  `test_deposer_hors_du_projet_refuse` (`../autre/x` et lien symbolique sortant → `refuses`) ;
  `test_gitignore_complete_une_fois` ;
  `test_jeton_absent_du_bilan_et_des_erreurs` (service en 401 → `erreur` non vide, ne contient pas le jeton).
- [ ] **Step 2: Les lancer** — `python -m pytest -q -p no:cacheprovider tests/test_echange_des_apps.py` ; attendu : échec à l'import.
- [ ] **Step 3: Implémenter `echange.py`** — `httpx.Client.stream` pour lire et un générateur de morceaux pour écrire ; jamais tout le fichier en mémoire.
- [ ] **Step 4: Relancer** ; attendu : tout passe.
- [ ] **Step 5: Commit** — `git commit -m "Échange de fichiers avec un service de bureau : en flux, par différence, borné au projet"`

### Task 4: Les commandes de l'agent

**Files:**
- Create: `atelier-src/mcp_gateway/atelier/commandes/apps_projets.py`
- Modify: `atelier-src/mcp_gateway/atelier/commandes/__init__.py` (inscription), `atelier-src/mcp_gateway/atelier/commandes/profils.py` (`OUTILS_DU_PROFIL_CODE`), `atelier-src/mcp_gateway/atelier/apps/bureaux.py` (extraire la lecture du jeton d'une entrée en fonction réutilisable)
- Test: `atelier-src/tests/test_commandes_apps_projets.py`

**Interfaces:**
- Consumes: `services_par_projet` (t. 1), `ClientEchange`, `rapatrier`, `deposer`, `BilanSynchro` (t. 3), `projet_de_la_conversation` (`commandes/profils.py`).
- Produces:
  - `jeton_de_l_entree(entree: dict[str, Any], jeton: Jeton, dossier_secrets: Path, variables: dict[str, str]) -> str` dans `bureaux.py`, utilisée aussi par `Bureaux.valeur_du_jeton` (comportement inchangé).
  - `inscrire_l_echange_des_apps(app: Any, catalogue: Catalogue) -> None` ; commandes `atelier_app_rapatrier` (arguments : `connecteur`, `demandes?: list[str]`) et `atelier_app_deposer` (arguments : `connecteur`, `fichiers: list[str]`), classe `REVERSIBLE`, objet `projet`, projet pris de la conversation appelante (jamais d'un argument), réponse = `BilanSynchro.as_dict()` plus `dossier` (`apps/<connecteur>/`).
  - `client_pour(app: Any, connecteur: str) -> ClientEchange` (lève `Refus` si le connecteur ne déclare pas `atelier.projets`).

- [ ] **Step 1: Tests qui échouent** — avec le catalogue et le pool de test existants (voir `tests/test_commandes_catalogue.py` pour l'installation) et le faux service de la tâche 3 : `test_rapatrier_dans_le_projet_de_la_conversation`, `test_refus_sans_projet` (aucun appel au service), `test_refus_connecteur_sans_declaration`, `test_deposer_puis_rapatrier_aller_retour`, `test_outils_dans_le_profil_code`, `test_valeur_du_jeton_des_bureaux_inchangee` (les tests existants de `test_bureaux.py` passent toujours).
- [ ] **Step 2: Les lancer** ; attendu : échec à l'inscription.
- [ ] **Step 3: Implémenter** — description des commandes en français, une phrase sur le miroir (« le service gagne dans apps/<connecteur>/ »).
- [ ] **Step 4: Relancer** ce fichier, `tests/test_bureaux.py`, `tests/test_commandes_catalogue.py` ; attendu : tout passe.
- [ ] **Step 5: Commit** — `git commit -m "Commandes atelier_app_rapatrier et atelier_app_deposer pour l'agent d'un projet"`

### Task 5: Le rapatriement automatique en fin de tour

**Files:**
- Create: `atelier-src/mcp_gateway/atelier/apps/synchro_fin_de_tour.py`
- Modify: `atelier-src/mcp_gateway/atelier/sessions.py` (`_ecrire_le_sort_du_tour` appelle le déclencheur)
- Test: `atelier-src/tests/test_synchro_fin_de_tour.py`

**Interfaces:**
- Consumes: `client_pour` (t. 4), `rapatrier` (t. 3), `IntegratedMcpStore.connecteurs_par_projet` (t. 2).
- Produces: `class SynchroFinDeTour` : `__init__(self, fabrique_client: Callable[[str], ClientEchange], connecteurs: Callable[[], set[str]], *, lancer: Callable[[Callable[[], None]], None] = <fil démon>)` ; `apres_le_tour(self, slug: str, dossier_projet: Path, connecteurs_du_projet: set[str]) -> None` — pour chaque connecteur du projet qui déclare `atelier.projets`, un `rapatrier` sans `demandes`, hors du fil du tour ; un seul rapatriement à la fois par (projet, connecteur) ; toute exception journalisée en une ligne, jamais propagée.

- [ ] **Step 1: Tests qui échouent** — `lancer` remplacé par un appel direct : `test_rapatrie_les_connecteurs_declarants_du_projet`, `test_ignore_les_autres`, `test_service_en_panne_ne_leve_pas` (transport qui lève `httpx.ConnectError` → aucune exception, une ligne de journal sans jeton, vérifiée avec `caplog`), `test_pas_deux_a_la_fois` (deux appels pendant qu'un tourne → un seul `lister`), `test_sans_projet_rien`.
- [ ] **Step 2: Les lancer** ; attendu : échec à l'import.
- [ ] **Step 3: Implémenter**, puis brancher dans `sessions.py` : ne rien faire si la conversation n'a pas de projet ou si l'objet n'est pas installé (harnais de test).
- [ ] **Step 4: Relancer** ce fichier et `tests/test_sessions*.py` ; attendu : tout passe.
- [ ] **Step 5: Commit** — `git commit -m "Rapatrier en fin de tour ce que les services de bureau ont produit pour le projet"`

### Task 6: Le bureau du projet

**Files:**
- Modify: `atelier-src/mcp_gateway/atelier/apps/bureaux.py` (`VueService.adresse_accueil(slug: str = "")`, `chemin_amont`, `Bureaux.vue_du_chemin`)
- Modify: `atelier-src/mcp_gateway/atelier/apps/routes.py` (`bureaux_ouvrir` accepte `?projet=<slug>`)
- Modify: `atelier-src/mcp_gateway/atelier/web/js/views/panneau.js` (passer le projet de la conversation affichée)
- Test: `atelier-src/tests/test_bureaux.py` (ajouts), `atelier-src/tests/js/bureau-du-projet.suite.mjs` (et son inscription dans `tests/test_interface_js.py` si les suites y sont listées)

**Interfaces:**
- Consumes: `VueService.par_projet` (t. 1).
- Produces: pour une vue `par_projet`, `adresse_accueil("bati-3d")` = `/_services/blender/bureau/p/bati-3d/vnc.html?…&path=_services%2Fblender%2Fbureau%2Fp%2Fbati-3d%2Fwebsockify` ; `chemin_amont("/_services/blender/bureau/p/bati-3d/websockify") == "/projets/bati-3d/websockify"` ; sans slug, ou vue sans `par_projet` : adresses d'aujourd'hui. Slug validé (`^[a-z0-9][a-z0-9-]{0,99}$`), sinon refus 400.

- [ ] **Step 1: Tests qui échouent** — `test_accueil_du_bureau_du_projet`, `test_chemin_amont_du_projet`, `test_vue_sans_par_projet_ignore_le_projet`, `test_slug_invalide_refuse` (`../x`, `A B`), `test_route_ouvrir_avec_projet` (redirection vers l'adresse du projet) ; suite JS : `panneau.js` construit `/v1/bureaux/blender/bureau/ouvrir?projet=bati-3d` quand la conversation affichée est dans `bati-3d`, et l'adresse sans `projet` hors projet.
- [ ] **Step 2: Les lancer** — `python -m pytest -q -p no:cacheprovider tests/test_bureaux.py tests/test_interface_js.py` ; attendu : échec sur les nouveaux cas.
- [ ] **Step 3: Implémenter.**
- [ ] **Step 4: Relancer** ; attendu : tout passe.
- [ ] **Step 5: Commit** — `git commit -m "Le bureau d'un service ouvert sur le projet de la conversation"`

### Task 7: Vérification d'ensemble et livraison

- [ ] **Step 1:** suite complète détachée (`python -m pytest -q -p no:cacheprovider`, ~16 min) ; attendu : aucun échec en plus de la liste connue (26, propres à Windows).
- [ ] **Step 2:** `python3 scripts/verifier-zones.py origin/main HEAD` ; attendu : 0 protégé.
- [ ] **Step 3:** PR, CI verte, fusion (délégation : mes PR, 0 protégé), image, redémarrage d'`atelier-0` sans tour en cours.
- [ ] **Step 4:** sur le pod, vérifier qu'avec le pool actuel (aucun service déclarant) rien n'a changé : `.mcp.json` de `bati-3d` identique à avant, bureau Blender qui s'ouvre comme avant. C'est la seule preuve possible tant qu'aucun service n'implémente le contrat ; le dire tel quel.
- [ ] **Step 5:** proposer à Nicolas la suite côté Blender (dans son pod, puis branche dédiée) : qui la fait, moi ou l'agent du service.
