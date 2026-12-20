# L'Atelier domaine par domaine : structure actuelle, personnalisation, cohérence d'ensemble

> **État au 02/12/2026. Référence de conception, rien n'est implémenté par ce document.** Il détaille
> **30 domaines** selon une même grille, puis dit comment ils se tiennent. Il complète
> [`modes-et-personnalisation.md`](modes-et-personnalisation.md) (les quatre choix, les parcours,
> les canaux) et reprend ses lots en les ordonnant par dépendance réelle (§ 4).
>
> **D'où viennent les faits.** Trois lectures en parallèle du dépôt, une par groupe de domaines, rendues
> sous la même grille. Chaque fait porte **[lu]** (vu dans le code ou un document, chemin cité) ou
> **[déduit]**. **Je n'ai pas revérifié chaque ligne moi-même** ; j'ai vérifié par un grep ou une capture
> le défaut de la phrase en double dans Réglages, le contenu de `zones.json` et de `modes_permission.py`,
> l'absence de `CODEOWNERS`, et l'état de l'interface lancée en local. Les numéros D-xx viennent du
> registre ; les numérotations « J » sont ambiguës (§ 3, point 9).
>
> **Rapprochement : [`rapprochement-avec-l-existant.md`](rapprochement-avec-l-existant.md).** Ce document **complète**
> [`docs/fonctionnalites.md`](../fonctionnalites.md) (l'inventaire et le statut des fonctionnalités, que je n'ai pas relu en
> entier) : il y ajoute la grille d'usage et les points d'extension. En cas de divergence, `fonctionnalites.md` et
> `acteurs-et-acces.md` font foi.
>
> Abréviations de chemins : `A/` = `atelier-src/mcp_gateway/atelier/`, `W/` = `A/web/`, `V/` =
> `docs/vision/`, `D/` = `docs/`, `MG/` = `atelier-src/mcp_gateway/`.

## 0. La grille de chaque fiche

**Rôle** (pour la personne) · **Structure** (modules, données, commandes `atelier_*` et leur classe,
routes, vues) · **Réglable** (aujourd'hui : interface, commande, ou seulement un fichier) · **Prévu**
(documents, lots, statut) · **Défauts** (D-xx) · **Liens** (qui appelle, qui est appelé) · **Extension**
(où brancher une préférence, un préréglage, un mode).

Classes de commandes, partout les mêmes : **lecture**, **réversible**, **engageante** (aperçu, jeton, accord
de la personne), **réservée** (la personne seule, jamais la clé d'un agent).

---

## 1. Créer et montrer

### 1.1 Projets et leur structure
- **Rôle** : un projet cadré (dossier, dépôt git, état, décisions) que les agents retrouvent d'une conversation à l'autre.
- **Structure** : `A/projects.py`, `A/commandes/structure.py` (schéma strict de `.atelier/projet.json` : slug, titre, description, `famille`, `gabarit`, fichiers, commandes, `chemins_proteges`, `vues_epinglees`, `creation`, `deploiement`), `A/project_context.py`, `A/env_projet.py`. Commandes `atelier_projet_creer / _modifier / _ranger / _ressortir / _structurer / _destructurer`, `atelier_projets`, `atelier_projets_lier`. Routes `/v1/projects…`, `/v1/projets/{slug}/mode`. **[lu]**
- **Réglable** : titre, objectif, gabarit à la création ; mode de permission du projet. `commandes`, `chemins_proteges`, `famille` : en éditant `projet.json`. **[lu, déduit]**
- **Prévu** : `D/structure-projet.md` (structure type en service ; `/reprendre`, `/verifier`, `/fin-de-lot`, `/proposer` à faire). Renommage avec alias : non fait. **[lu]**
- **Défauts** : D-37, D-38, D-39, D-40 (projets fantômes ou mal rangés, `ETAT.md` périmé).
- **Liens** : appelé par presque tous ; appelle GitHub (1.2) et déploiement (1.3) ; `vues_epinglees` lu et écrit par le panneau (1.6).
- **Extension** : `gabarit` (liste fermée de cinq, **contenu en dur** dans `poser_le_gabarit`), **`famille` (champ libre que personne ne lit)**, `commandes`. Un parcours se loge ici.

### 1.2 Projets depuis GitHub
- **Rôle** : connecter son compte, voir ses dépôts, en ouvrir un comme projet, publier un projet.
- **Structure** : `A/git_repos.py`, `A/github_compte.py`, jeton dans `~/work/.secrets/github_token` (0600, par `GIT_ASKPASS`, jamais dans l'URL). Commandes `atelier_github_depots`, `atelier_projet_depuis_github`. Routes `/v1/github…`, `/v1/projects/{slug}/git/publish`. Vue `W/js/views/github.js`. **[lu]**
- **Réglable** : la connexion et le dépôt à ouvrir, dans l'interface ; la publication est un geste par projet. Aucun réglage de dépôt ou de visibilité par défaut. **[lu, déduit]**
- **Prévu** : D-71 (phase 1 faite le 13/10, « à vérifier sur le pod » ; reste `pull`, push limité à `agent/*`, jeton jamais exposé aux agents). **[lu]**
- **Défauts** : D-08 (GitHub hérité par « tous » les connecteurs), D-71.
- **Liens** : crée le dépôt local du projet (1.1) ; non lié aux artefacts. **[déduit]**
- **Extension** : `publier()` (nom, description, organisation).

### 1.3 Projets Onyxia et GPU
- **Rôle** : lier un projet à un pod ou service Onyxia, ou à son seul GPU, et borner ce que ses agents y font.
- **Structure** : `A/onyxia_projet.py` (mandataire, `filtrer_appel`), `A/commandes/deploiement.py` (`atelier_projet_deployer_declarer`), bloc `deploiement` de `projet.json` (pod **ou** service, namespace, gpu, commande, port). Entrée `/mcp/onyxia/projet/<slug>`. **Aucune vue dédiée.** **[lu]**
- **Réglable** : seulement par la commande de déclaration ou en éditant `projet.json`. Rien dans l'interface. **[déduit]**
- **Prévu** : `D/onyxia-projet.md` §7 (7 questions ouvertes) ; `V/gpu-arbitrage.md` (non lu).
- **Défauts** : D-30, D-31, D-32, D-33, D-72.
- **Liens** : lit `projet.json` (1.1) ; filtre les outils des agents code (5.5). **[déduit]**
- **Extension** : `Deploiement.gpu`, `regles_code(borne)`. Le mode shell reste un geste de la personne (`filtrer_appel`).

### 1.4 Créations (les « artefacts » du code)
- **Rôle** : ce qu'un agent produit pour être vu (page, service) est servi derrière l'Atelier.
- **Structure** : `A/artifacts.py`, `A/artefacts_servis.py`, `A/apps/manifeste.py` (`artefact.json` : type statique ou service, commande, `edition`, `secrets` en références, `acces` = `proprietaire` seulement). Commandes `atelier_artefacts / _creer / _demarrer / _arreter / _journal / _verifier`, `atelier_montrer`. Vue `W/js/views/applications.js`. **[lu]**
- **Réglable** : en éditant `artefact.json` ; démarrer et arrêter dans l'interface. **[déduit]**
- **Prévu** : brouillon, production, retour arrière, partage, registre (`D/atelier-hebergement.md` §2, J8) : **pas fait**. **[lu]**
- **Défauts** : D-26, D-27, D-28 (`montrer` affiche un service arrêté), D-29, D-15.
- **Liens** : appelle les applications (1.5) et le panneau par « Montrer » (1.6).
- **Extension** : `acces` (champ à valeur unique : le partage s'y logerait), type `statique`.

### 1.5 Applications
- **Rôle** : exposer un service d'un projet sur une seconde origine sûre.
- **Structure** : `A/apps/` (`superviseur.py` seul lanceur et attributeur de ports, `serveur.py` hôte sur 8788, `proxy.py`, `passage.py` code → cookie `__Host-atelier_apps`, `secrets.py`, `verification.py`). Routes `/v1/apps…`. **[lu]**
- **Réglable** : variables par `.atelier/env.json`, secrets de `artefact.json` (fichiers de `~/work/.secrets/apps/`) ; interface : Réglages > Secrets, rangement « Bureaux et applications » (fichiers de `apps/`, ajoutée le 20/12 après un essai où le secret d'un bureau écrit à la racine restait introuvable). **[lu]**
- **Prévu** : lots 1 à 5 faits au 24/09 ; lot 6 (liens de partage, interface des secrets, hôtes par application) **non fait**. **[lu]**
- **Défauts** : plafond de mémoire mesuré mais non imposé.
- **Liens** : appelé par artefacts, panneau, bureaux, navigateur (l'écran est servi sur cet hôte).
- **Extension** : lot 6 ; `acces` ; `capacites` annoncé dans `structure-projet.md`.

### 1.6 Panneau
- **Rôle** : voir et manipuler à côté de la conversation (créations, bureaux, navigateur de l'agent).
- **Structure** : `A/panneau.py` ; descripteur {id, genre, projet, nom, chemin, titre, `epingle` conversation|projet, par, le}, 12 vues au plus, dans `<work>/panneau/<conversation>.json` ou `vues_epinglees` de `projet.json`. Routes `/v1/panneau/{session}`, `PUT …/vues`. Commande `atelier_montrer`. Vue `W/js/views/panneau.js` (696 lignes). **[lu]**
- **Réglable** : le « + », épingler au projet, replier. **Pas de réglage d'ouverture automatique.** **[lu, déduit]**
- **Prévu** : `V/panneau.md` (vagues 1 à 3 faites ; reste l'hôte MCP Apps, « Montrer » de la personne vers l'agent (J5), vignettes) ; décisions J-d, J-e, J-f, J-f2, J-f3. **[lu]**
- **Défauts** : « Montrer » ouvre le panneau **sans geste** de la personne (J-f) ; `/chrome/view` et `/chrome/novnc` encore dans l'origine de l'Atelier.
- **Liens** : appelle projets (épingles), artefacts, applications, bureaux, navigateur.
- **Extension** : `epingle`, `genre`, `decisionDuNavigateur` (`W/js/views/panneau.js` l. 88) pour une préférence d'ouverture.

### 1.7 Bureaux intégrés
- **Rôle** : montrer Blender, QGIS, n8n dans le panneau.
- **Structure** : `A/apps/bureaux.py` ; clé `atelier.vues` d'une entrée du pool {nom, genre bureau|application, amont, vnc, accueil, titre, jeton}. Routes `/v1/bureaux…`, relais `/_services/<connecteur>/<vue>/`. **[lu]**
- **Réglable** : par la clé `atelier.vues` de l'entrée du pool, **posée seulement par la personne** (`fonctionnalites.md` §7.3) ; `panneau.md` parle d'un script de déclaration. Aucune interface de déclaration trouvée **[non vérifié]**.
- **Prévu** : « à poser sur le pod » ; vérifié en local, **non vérifié sur le pod**. **[lu]**
- **Défauts** : trames WebSocket non caviardées ; `atelier_connecteur_ajouter` devrait refuser `atelier.vues` venu d'un agent ; règles réseau 6080 et 8080.
- **Liens** : appelle les applications (1.5) et les connecteurs (2.1).
- **Extension** : `atelier.vues` (bonne structure déclarative, extensible par le pool).

### 1.8 Navigateur de l'agent
- **Rôle** : l'agent navigue ; la personne le regarde en direct et peut « Prendre la main ».
- **Structure** : `A/navigateur.py`, `A/chrome_ensure.py`, `A/ecran.py` (CDP local, screencast), `A/navigateur_routes.py`, `atelier-src/bin/atelier-chrome*`. Routes `/v1/ecran/{conv}`, `…/main`. Commande `atelier_navigateur_ouvrir`. **[lu]**
- **Réglable** : `ATELIER_NAVIGATEUR=0`, plafonds de navigateurs et d'onglets par variables d'environnement ; « Prendre la main » dans l'interface. **[lu]**
- **Prévu** : `D/navigateur-atelier.md` §8 (boîtes de dialogue, deux flux au plus) ; non vérifié sur le pod.
- **Défauts** : D-64 (corrigé le 12/10, garde-fou et non frontière).
- **Liens** : apps/passage (1.5), panneau (1.6).
- **Extension** : variables de plafond, `OUTILS_EN_LECTURE`.

### 1.9 VS Code et terminal
- **Rôle** : continuer la même conversation dans code-server ou au terminal.
- **Structure** : `A/vscode_handoff.py`, `A/vscode_bridge.py`, `A/vscode_proxy.py`, `atelier-src/bin/atelier-claude-vscode`, extension `atelier-src/vscode-extension/`, `.atelier/session.json`. Route `GET /v1/vscode/open`. **[lu]**
- **Réglable** : URL de VS Code (`ui.json`), mode de permission du projet ; le reste en éditant des fichiers. **[lu, déduit]**
- **Prévu** : `D/atelier-vscode-passage-de-main.md` §6 (limites). **Défauts** : aucun D-xx trouvé.
- **Liens** : dossier du projet (1.1) ; mode partagé avec le fil (4.4). **Surface qui passe encore par SSPCloud** (pas par le compte Claude).
- **Extension** : `WORKBENCH_LAYOUT_SETTINGS`, `write_user_code_server_settings`.

---

## 2. Outils et agir

### 2.1 Connecteurs MCP et pool
- **Rôle** : choisir et brancher les outils externes que les agents verront.
- **Structure** : `A/mcp_registry.py`, `A/mcp_sync.py` (1 581 lignes ; écrit `.mcp.json`, `~/.claude.json`, `.claude/settings.local.json`), `A/mcp_secrets.py`, `atelier-src/mcp/catalog.yaml` (bundle « tout »). Sélection par projet : `.atelier/connecteurs-choisis.json`. Commandes `atelier_connecteur_ajouter` (engageante), `_retirer` et `_choisir` (réversibles), `_accorder`, `_renouveler`, `_modifier` (réservées). **[lu]**
- **Réglable** : choisir les connecteurs d'un projet ou d'une conversation, ajouter, retirer ; le catalogue YAML seulement par fichier. **[lu, déduit]**
- **Prévu** : lot 3 bis (un registre, une surcharge par connecteur, des classes pour tout outil), « plan, rien exécuté ». **[lu]**
- **Défauts** : D-08 (8 projets sur 16 héritent de « tous » les connecteurs) ; **trois sources de connecteurs** (YAML vide, SQLite, `mcp_registry`).
- **Liens** : appelle les secrets (2.11) ; appelé par les lancements (le `.mcp.json` de la copie) et la passerelle (2.2).
- **Extension** : la sélection par projet et le bundle par défaut : **c'est le lieu d'un jeu de connecteurs nommé**, qui n'existe pas. **[déduit]**

### 2.2 Passerelle, profils d'accès et d'outils
- **Rôle** : décider quels outils chaque agent reçoit (un agent code ne voit que ceux de son projet ; l'Assistant voit tout).
- **Structure** : `A/mcp_endpoint.py`, `A/commandes/profils.py` (`profil_effectif`, profils `code` et `assistant`, **liste fermée** `PROFILS`), `MG/profiles.py` (profils perso en SQLite), `MG/bundles.py`. Routes `/v1/mcp/profiles…`. **[lu]**
- **Réglable** : profils perso créables dans l'interface ; les profils `code` et `assistant` sont fixés par le code. **[lu]**
- **Prévu** : `V/profils-acces.md` ; `V/outils-profils-et-auto-evolution.md` §4 (profils nommés `local`, `code`, `code-onyxia`, `lecteur`, `mainteneur`, `superviseur`) : **rien livré**. **[lu]**
- **Défauts** : limite écrite dans le code : **la clé propriétaire est lisible par tous les agents**, qui peuvent omettre l'en-tête pour garder l'accès complet.
- **Liens** : consommé par agents (2.4) et lancements (2.5) ; lit la fiche de conversation.
- **Extension** : `profil_effectif`, `definitions_du_profil`, la liste `PROFILS`.

### 2.3 Compositions et étapes `elicit`
- **Rôle** : enchaîner des outils en une recette réutilisable, avec des pauses où l'on demande une valeur ou un accord.
- **Structure** : `MG/compositions/{executor,service,validate,refs}.py` ; étapes durables `tool`, `elicit`, `wait_until`, `approval` ; compositions promues exposées en `composition_*`. Routes `/v1/compositions…`. Vue `W/js/views/composition-builder.js`. **[lu]**
- **Réglable** : par l'interface (fabrique, promotion en production) et par les méta-outils. **[lu]**
- **Prévu** : brouillon / production (lot 5) ; **l'écran ne peut pas créer d'étape `elicit` pour l'instant** (`V/outils-profils-et-auto-evolution.md` §3, D5). **[lu]**
- **Défauts** : couverture de tests faible sur `MG/compositions`. **Liens** : appelle les outils du pool via la passerelle ; `elicit` n'utilise **pas** la file « À valider ». **[déduit, non vérifié]**
- **Extension** : un nouveau type d'étape dans `executor.py` ; la promotion comme « mode » de publication.

### 2.4 Agents : catalogue, planifiés, budget
- **Rôle** : créer des agents qui travaillent seuls dans une limite fixée.
- **Structure** : `A/commandes/agents.py` ; l'agent vit dans le Pilote de wikichat (trigger cron + `spawn_session`, « à la demande » = `0 0 31 2 *`). Budget {tours 1-100, par_jour 1-24, pause_s ≥ 60}, outils, modèle. Commandes `atelier_agent_creer / _modifier / _supprimer / _desactiver` (réversibles), `atelier_agent_activer` (**réservée**). Vue `W/js/views/agent.js`. **[lu]**
- **Réglable** : tout, par le formulaire de la vue Agents ou par commande. Un agent **naît désactivé** ; un modèle ne peut que désactiver (J-b2). **[lu]**
- **Prévu** : lot 3 septies (types d'agents), lot 3 sexies (API d'agents extérieure), `V/cadrage-des-agents.md` (« cinq niveaux » : docs seulement). **Zéro agent déclaré en production** (`V/acteurs-et-acces.md` §7). **[lu]**
- **Défauts** : D-19, D-44 (pas de plafond contre les boucles).
- **Liens** : appelle le Pilote de wikichat ; déclenche les lancements (2.5) ; ses propositions vont dans « À valider » (2.7).
- **Extension** : les « profils d'agents » (`/mcp/profiles/…/pilote-bindings`) ne servent qu'à pré-remplir les outils : **lieu naturel d'un préréglage d'agent**.

### 2.5 Lancements d'agents
- **Rôle** : faire tourner un agent dans un projet ou sur une branche, sans toucher au dossier de la personne.
- **Structure** : `A/lancements.py` (1 716 lignes), `lc-*.json` ; champ `fin` (raison de fin, mesures, refus : lots 1 et 1 bis, **déployés**). Branches `gardien/` et `agent/` ; copie `git worktree` sous `<projet>/.atelier/reparations/<id>` ; **aucun push** ; fusion `atelier_reparation_fusionner` réservée à la personne. Commande `atelier_lancer_agent` (engageante). **[lu]**
- **Réglable** : **par variables d'environnement seulement** (`ATELIER_LANCEMENTS_PAR_JOUR`, `_DUREE_S`, `_DUREE_MAX_S`, `ATELIER_REPARATIONS_PAR_JOUR`). **[lu]**
- **Prévu** : lot 4 (états qui disent vrai). **Défauts** : D-09 (corrigé en partie), D-15 à D-18, D-20, D-21, D-22.
- **Liens** : appelé par agents, automates, gardiens, wikichat ; appelle profils, modes de permission, `mcp_sync`, journal, notifications ; dépose dans « À valider ».
- **Extension** : le dict `plafonds` du lancement et `mode_de_la_definition` (J-b3).

### 2.6 Automatismes et gardiens
- **Rôle** : ce qui agit seul (contrôles de santé et de sécurité, tâches planifiées), visible et pilotable.
- **Structure** : `A/automates.py` ; `MG/gardiens/` (exécuteur séparé, contrôles en code, **aucun appel de modèle**, gestes en liste fermée) ; déclaration `MG/gardiens/gardiens.json`. Routes `/v1/gardiens`, `/v1/automates`. Vue `W/js/views/gardiens.js`. **[lu]**
- **Réglable** : lancer, couper, réactiver depuis la vue Agents ; **seuils et rythmes seulement en éditant `gardiens.json`**. **[lu]**
- **Prévu** : `V/gardiens.md` ; lot 2 (hooks managés). **Défauts** : D-07, D-24 (alertes qui clignotent), D-25, D-26.
- **Liens** : appelle lancements (réparations), journal, « À valider ». **Extension** : `gardiens.json` (contrôle déclaratif) et la liste de gestes.

### 2.7 « À valider », décisions et permissions
- **Rôle** : tout ce qui attend l'accord de la personne, au même endroit ; une permission sans réponse attend, elle ne se refuse pas.
- **Structure** : `A/commandes/a_valider.py` (un JSON par proposition ; sources gardien, agent, creation, memoire, assistant, pilote), `A/decisions.py` (questions de tour, règles par conversation, veille après 3 600 s), `A/modes_permission.py` (préséance conversation → projet → service). Routes `/v1/a-valider`, `/v1/decisions`, `/v1/projets/{slug}/mode`. **[lu]**
- **Réglable** : mode par projet et par conversation dans l'interface ; durée d'attente en code. **Aucune règle au niveau projet ou compte** : une règle « toujours » vaut pour une conversation. **[lu]**
- **Prévu** : `V/attendre-sans-refuser.md`. **Défauts** : D-02 (jeton de confirmation contournable), D-04 (la règle « toujours » ne tient pas), D-34 (la file ne se vide pas).
- **Liens** : alimenté par gardiens, agents, mémoire, créations ; écrit au journal (`permission.reglee`, lot 2) ; appelle les notifications.
- **Extension** : `mode_resolu()` (insérer un niveau), `FileAValider.deposer` (point d'entrée unique).

### 2.8 Notifications Web Push
- **Rôle** : prévenir sur le téléphone ou le poste quand un agent attend, a fini ou est bloqué, et répondre depuis la notification.
- **Structure** : `A/push.py` (préférences dans `~/work/.atelier/notifications.json` : catégories decision, question, fini, bloque, alerte ; `calme` ; `fuseau` ; `detail`), `A/push_routes.py`, `W/sw.js`, `W/js/controllers/notifications.js`. **[lu]**
- **Réglable** : cases par catégorie, heures calmes, détail sur écran verrouillé, essai, appareils : dans l'interface. **[lu]**
- **Prévu** : « canal hors Atelier » : plus tard (decisions.md). **Défauts** : aucun D-xx nommé.
- **Liens** : appelé par décisions, lancements, gardiens ; appelle `decisions` pour répondre.
- **Extension** : **`push.py` est le meilleur patron de préférences** (défauts en code, validation tolérante, écriture atomique, patch partiel) ; `CATEGORIES` est extensible.

### 2.9 Mémoire et « Ma mémoire »
- **Rôle** : ce que l'Atelier retient de la personne, qu'elle peut corriger ou faire oublier.
- **Structure** : `A/memoire.py`, `A/memoire_modele.py` (résumé et vecteurs : modèles et plafonds **en dur**), `A/commandes/rappel.py` (`atelier_memoire_retenir / _corriger / _oublier` réservées), wikichat tient la mémoire. Vue `W/js/views/memoire.js`. **[lu]**
- **Réglable** : accepter ou refuser les propositions, corriger, oublier ; routine de nuit désactivée par défaut. **Pas de choix du modèle ni des plafonds.** **[lu]**
- **Prévu** : A-7, A-9. **Défauts** : D-14.
- **Liens** : appelle wikichat ; dépose dans « À valider ». **Extension** : les propositions de préférence passent déjà par « À valider » : **une préférence personnelle peut s'y loger**. **[déduit]**

### 2.10 Journal unique et mesures
- **Rôle** : trace lisible de ce qui a été fait, par qui, avec quel effet.
- **Structure** : `A/commandes/journal.py` (`~/work/.atelier-etat/journal/AAAA-MM.jsonl` : id, quand, source, acteur, objet, action{avant, apres}, resultat, cout, empreinte ; valeurs secrètes remplacées). Commandes `atelier_journal`, `atelier_annuler`. Route `GET /v1/journal`. Vue `W/js/views/journal.js`. Lots récents : champ `fin` des lancements, ligne `permission.reglee`. **[lu]**
- **Réglable** : filtrer dans la vue ; rien d'autre. **Prévu** : étape 1 d'`V/auto-amelioration.md`. **Défauts** : D-36 (`atelier_journal` dépasse la limite de taille ; confirmé par l'agent de l'Atelier : 77 000 et 106 000 caractères).
- **Liens** : écrit par presque tous. **Extension** : le champ `source` et le filtre `commande` ; **un changement de préférence peut s'y inscrire**. **[déduit]**

### 2.11 Secrets et coffre
- **Rôle** : confier une valeur secrète à l'Atelier sans qu'un agent la voie.
- **Structure** : `A/accords.py` (`/v1/secrets`, fichiers 0600 dans `~/work/.secrets/`, la clé propriétaire reçoit 403), `A/mcp_secrets.py` (valeur → référence), `A/env_secrets.py`. Vue `W/js/views/secrets.js`. **[lu]**
- **Réglable** : écrire, remplacer, supprimer un secret dans l'interface. **Prévu** : lot 2 bis (objet `secret`, références `secret://id`, chiffrement au repos, accords par durée) : **proposition, rien exécuté**. **[lu]**
- **Défauts** : D-06 ; valeurs en clair dans `gateway.db` et clé propriétaire dans l'environnement de chaque agent.
- **Liens** : appelé par connecteurs et `mcp_sync` ; filtré par le journal ; surveillé par le gardien `securite.secrets-en-clair`. **Extension** : aucune structure de préférence ; l'objet « accord » du lot 2 bis.

---

## 3. Parler et interface

### 3.1 Coque : navigation, vues, thème, langue
- **Rôle** : se repérer, voir ses vues, choisir un affichage confortable.
- **Structure** : huit onglets en dur dans `W/index.html` ; aiguillage `W/js/views/shell.js` ; thème `W/js/controllers/theme.js` + `theme-initial.js` ; données `~/work/.atelier/ui.json` par `A/ui_settings.py` (theme, langue, fil_raisonnement, fil_actions, accueil_assistant, vscode_url). Route `GET/PUT /v1/meta`. **[lu]**
- **Réglable** : thème système / clair / sombre, deux cases « détails techniques ». **[lu]**
- **Langue : il n'existe aucune infrastructure de traduction.** `langue` (fr, en, es, de) est acceptée par l'API mais lue **seulement côté serveur**, pour faire rédiger les descriptions de connecteurs. Le JavaScript n'a aucune occurrence ; `<html lang="fr">` et tous les libellés sont en dur. **[lu]**
- **Prévu** : Affichage Simple / Standard / Expert, navigation à quatre (lots D, F, G de `modes-et-personnalisation.md`). **Aucun document ne parle d'un choix de langue.**
- **Défauts** : audit `D/ui/audit.md` (contrastes, B9 navigation mobile).
- **Extension** : `save_ui_settings` accepte toute clé (patch générique) ; il manque le champ dans `MetaPatchBody` et le JS. **[lu, déduit]**

### 3.2 Réglages
- **Rôle** : brancher fournisseurs de modèles, abonnement Claude, GitHub, secrets.
- **Structure** : `W/js/views/reglages.js` + `abonnement.js`, `github.js`, `secrets.js` ; `A/fournisseurs_gestion.py`, `A/abonnement*.py`, `A/github_compte.py`. Routes `/v1/fournisseurs`, `/v1/abonnement`, `/v1/github`, `/v1/secrets`, `/v1/push/*`. Écriture réservée à la session de la personne (403 pour la clé), journal sans secret. **[lu]**
- **Réglable** : tout ce qui précède. **Le thème n'y est pas** (il est dans l'en-tête). **[lu, déduit]**
- **Prévu** : lot G (réorganisation), « Réglages › Canaux ». **Défauts** : une phrase affichée en double (`W/js/views/reglages.js` l. 146 et `A/fournisseurs_gestion.py` l. 265) ; page longue sans navigation interne **[vu à l'écran]**.
- **Extension** : un registre de sections de Réglages.

### 3.3 L'Assistant
- **Rôle** : porte d'entrée en langage courant, qui délègue aux agents.
- **Structure** : `A/assistant.py` (dossier `wikichat-memory`, `consignes.md`, `outils.md`, `carte.md`, `a-valider.md`, **consigne générée par le code, jamais saisie**), `A/consignes/socle.md`, `A/carte.py`. Routes `/v1/assistant`, `PUT /v1/assistant/reglages`. Vue `W/js/views/assistant.js`. **[lu]**
- **Réglable** : en faire l'accueil (`accueil_assistant`, faux par défaut). **Pas de consigne personnelle.** **[lu, déduit]**
- **Prévu** : A-1 à A-9, étapes A0 à A5 d'`V/assistant-role.md` ; A-3 : accueil = fil de l'Assistant, « Code » devient « Projets ».
- **Liens** : la carte lit projets, pool de connecteurs, « À valider ». **Extension** : le socle est **unique pour tous les projets**, sans variante. **[lu]**

### 3.4 Fil et composeur
- **Rôle** : parler à l'agent, choisir le modèle et le niveau de garde.
- **Structure** : `W/js/views/code-chat.js`, `controllers/chat.js`, `composer-input.js`, `composer-mcp.js`, `ui/choix-du-modele.js` ; `A/modes_permission.py`, `A/modes_routes.py`. Le composeur porte deux listes (modèle, mode : Défaut du projet, Plan, Demande, Édite, Sans garde-fou) et « Retenir pour le projet ». **[lu]**
- **Réglable** : modèle et mode par fil, défaut du projet, pièces jointes, connecteurs par fil. **[lu]**
- **Prévu** : « composeur à un résumé » (lot B) ; **emplacement du micro réservé** (`index.html` l. 135). **Défauts** : D-01, D-42 (fenêtre 40 000 contre 131 072).
- **Liens** : mode partagé avec VS Code et le terminal. **Extension** : alias de modes, défaut du projet dans `.claude/settings.local.json`.

### 3.5 Application mobile (PWA)
- **Rôle** : installer l'Atelier sur le téléphone et y recevoir les notifications.
- **Structure** : `W/manifest.webmanifest` (standalone, trois icônes dont maskable), `W/sw.js` (130 lignes : push, boutons Autoriser / Refuser ; **aucun cache, aucun hors ligne**, et le fichier le dit), `controllers/notifications.js`, 15 `@media` dans `app.css`. **[lu]**
- **Réglable** : activer les notifications par appareil. **[lu]**
- **Prévu** : lot I (saisie à l'arrivée, barre du bas, raccourcis du manifeste). **Défauts** : B9 (navigation mobile qui se chevauche). **[vu à l'écran : onglets coupés, aucun champ de saisie à l'arrivée sur mobile]**
- **Liens** : porte les notifications (2.8) et, plus tard, le micro (3.6). **Extension** : le manifeste (`shortcuts`).

### 3.6 Voix (STT, TTS)
- **Rôle** : dicter, écouter, parler à l'Assistant.
- **Existant** : `fonctionnalites.md` §15 dit « pas intégrée ». Un service sur le pod, **hors dépôt de l'Atelier, lancé à la main** (`start.sh`, port 18920, faster-whisper `small` et Kokoro, tout en local), jeton `~/work/.secrets/voice_token` posé dans l'environnement des sessions. **Aucun code de voix dans le dépôt.** `A/voice/` sur le pod : abandonné. **[lu]**
- **Prévu** : `V/voix.md` V0 à V6 ; décisions V-1 à V-9 « à soumettre » ; A-8 (aucun audio conservé, aucun accord à l'oral). **[lu]**
- **Défauts** : **le jeton est visible de tous les agents** (lot 3 quinquies). Mesuré le 26/09 : STT environ 1,1 s par énoncé, TTS 0,4 à 0,8 s par phrase. **[lu]**
- **Liens** : composeur (V2), panneau (visio). **Extension** : routes `/v1/voix/…` à l'origine de l'Atelier.

### 3.7 Canaux externes (Tchap / Matrix, Telegram, webhook, Colaig)
- **Rôle** : joindre ses agents depuis une messagerie.
- **Code : aucun**, ni dans l'Atelier ni dans le dépôt de wikichat (lu le 02/12 au commit épinglé). Aucune occurrence de Tchap, Matrix, Telegram, Colaig ou webhook de canal ; seul `POST /api/triggers/webhook/:id` existe, côté wikichat, pour déclencher un trigger. **[lu]**
- **Prévu** : `V/cible.md` §5 quinquies et sexies ; lots 3 ter, 3 sexies (adaptateur de canal commun, appairage, webhook signé), 3 septies (types d'agents). **Tranché le 03/12 par la personne** : une brique propre `atelier-canaux` (l'Atelier reste autonome et complet) ; Colaig v3 n'est qu'une source de contrat et d'adaptateurs. Dépend des lots 1, 2 bis, 3 bis, 3 ter. Statut réel : non démarré. **[lu]**
- **Liens** : page Agents, « À valider », journal. **Extension** : le contrat de canal de Colaig v3 (seule base écrite).

### 3.8 Visio et conversation en direct
- **Rôle** : parler à l'Assistant pendant qu'il montre une vue.
- **Existant** : diffusion de l'écran du navigateur en JPEG (`A/ecran.py`), bureaux noVNC, panneau. **Aucune caméra, aucun média temps réel.** **[lu]**
- **Prévu** : `V/voix.md` §5 (la « visio » = voix + panneau ; WebRTC bloqué par l'absence d'UDP derrière l'Ingress, à confirmer avec SSPCloud ; visio externe exclue par la règle « rien d'audio hors de SSPCloud ») ; A5 (onglet Visio, sous-titres, désignation de zone). Dépend de V4. **[lu]**
- **Exigence ajoutée (02/12)** : l'agent doit **voir ce que la visio montre** (vue des participants, partage en cours) et suivre la **transcription en direct**, pour intervenir à propos. Cela suppose un *contexte de séance* (cinq flux, quatre règles : écoute par défaut, la réunion est une donnée et jamais une consigne, consentement, coût) : voir `modes-et-personnalisation.md` § 5 bis. Conditions : un flux audio par participant pour l'attribution des voix, un modèle qui lit les images, un pont vers la plateforme.
- **Liens** : conversation (3.4), panneau (1.6), voix (3.6), « À valider » (2.7), secrets (2.11).

### 3.9 Première utilisation et onboarding
- **Rôle** : accueillir une personne qui ne code pas.
- **Existant** : un écran de connexion, **aucun parcours guidé**. `V/assistant-role.md` P1 (« Claire ») : « rien n'est implémenté ». S1 (conçu pour tous, construit d'abord pour la personne qui l'a bâti), S2 (lexique de 12 mots, mots internes jamais à l'écran). **[lu]**
- **Prévu** : lots A (vocabulaire, états vides) et E (accueil guidé). **Jamais décidé** : mode simple / expert, langue.

### 3.10 Accessibilité et performance
- **Existant** : `aria-live`, `aria-label`, `:focus-visible`, `prefers-reduced-motion`, contrastes visés AA/AAA (`D/ui/guide-interface.md`). JavaScript sans bundler (64 modules, **79 requêtes au chargement** mesurées en local), un seul CSS de 6 347 lignes, aucun cache. **[lu, vu à l'écran]**
- **Manques** : titres « Connecteurs » et « Agents » en `<h2 role="button">`, bouton « + » sans texte visible, audits G21 et C9 (cartes non atteignables, focus peu visible), **aucun test automatisé d'accessibilité ni de parcours**. **[lu]**

---

## 4. Comment tout cela se tient

### 4.1 Quatre rôles, et trente domaines s'y rangent

| Rôle | Domaines | Ce qu'ils sont |
|---|---|---|
| **Objets** (ce qui existe) | projets, GitHub, Onyxia, artefacts, applications, bureaux, navigateur, mémoire, agents | des données à schéma, dans un dossier ou un fichier |
| **Surfaces** (comment on les atteint) | coque, Réglages, Assistant, fil et composeur, PWA, VS Code et terminal, voix, canaux externes, visio, notifications | des transports vers **la même conversation** |
| **Capacités** (ce que les agents peuvent utiliser) | connecteurs, passerelle et profils, compositions et `elicit`, secrets | ce qu'un agent reçoit, par un profil |
| **Garde-fous et mesure** | « À valider » et permissions, lancements, automatismes et gardiens, journal, accessibilité et performance | la porte humaine, la borne, la trace |

Une personnalisation est **toujours** l'un de ces quatre gestes : changer un objet, choisir une surface,
ouvrir ou fermer une capacité, déplacer un garde-fou. Elle ne crée pas un cinquième type de chose.

### 4.2 Règles communes à tous les domaines

1. **Où vit une préférence.** Quatre niveaux, du plus général au plus précis, le plus précis l'emporte :
   service (variables d'environnement) → compte (`ui.json`, `notifications.json` : préférences d'affichage) → projet
   (le préréglage du cas, `cible.md` §1.4, et `projet.json`) → conversation ou lancement (fiche de session).
   Un seul patron d'écriture, celui de `push.py` : défauts en code, validation tolérante, écriture atomique, patch partiel.
2. **Les quatre classes d'action s'appliquent aux préférences.** Changer le thème est réversible ;
   élargir une permission est engageant (« À valider ») ; un secret, un jeton, l'activation d'un agent,
   une fusion sont **réservés**. Règle de l'existant : **resserrer est libre, élargir est engageant.**
3. **Une trace par changement.** Chaque changement de préférence ou de parcours laisse une ligne au journal
   unique (source, acteur, avant / après), sans secret.
4. **Une seule conversation, plusieurs transports.** Ce qui arrive par un canal est une entrée à autorité
   limitée : **il ne confirme jamais** une action engageante.
5. **Les mots.** En surface, le lexique S2 ; en interne, `famille`, `gabarit`, `connecteur`. Les quatre choix
   (Parcours, Affichage, Autonomie, Canaux) sont les seuls mots nouveaux.
6. **Un domaine complet a quatre pieds** : une vue, une commande, une route, un test. Voir le tableau ci-dessous.
7. **Toujours partir de l'usage.** Pour chaque domaine, on doit pouvoir dire : qui s'en sert, dans quelle
   situation, ce qu'il voit et fait, en quels mots, avec quel défaut sûr (§ 4.8). Un domaine dont on ne peut pas
   le dire est d'abord un défaut de conception, pas un défaut d'interface.

### 4.3 Où chaque domaine n'a pas encore ses quatre pieds

| Domaine | Interface de réglage | Commande | Test | Constat |
|---|---|---|---|---|
| Onyxia et GPU (1.3) | non | oui (déclarer) | — | tout par `projet.json` |
| Bureaux (1.7) | non | non | — | script Python seulement |
| Artefacts (1.4) | non | partielle | — | `artefact.json` à la main |
| Secrets d'applications (1.5) | non | non | — | lot 6 non fait |
| Plafonds de lancement (2.5) | non | non | — | variables d'environnement |
| Seuils des gardiens (2.6) | non | non | — | `gardiens.json` |
| Étape `elicit` (2.3) | non (l'écran ne sait pas la créer) | méta-outil | faible | moteur sans écran |
| Mémoire : modèles et plafonds (2.9) | non | non | — | constantes |
| Langue (3.1) | non | — | — | pas d'infrastructure |
| Canaux (3.7) | non | non | non | **aucun code** |
| Voix (3.6) | non | non | non | **aucun code dans le dépôt** |

### 4.4 Les cinq chaînes qui traversent les domaines

- **Montrer** : agent → `atelier_montrer` → panneau → (artefact | application | bureau | navigateur) → hôte des applications → cookie de passage. *Fragile tant que `atelier_montrer` et « ouvre sans geste » (J-f) ne sont pas réglés.*
- **Agir seul** : agent (Pilote) → lancement → profil et outils (passerelle + connecteurs) → copie sur branche → permissions et « À valider » → notification → journal.
- **Être joint** : canal → conversation → profil et autonomie → décision → notification.
- **Personnaliser** : parcours → gabarit et `projet.json` → connecteurs choisis → mode de permission → vues épinglées → notifications.
- **Mesurer** : lancement (`fin`) + permission (`permission.reglee`) → journal → tableau de mesure (étape 1).

Les cinq se **recoupent en quatre endroits seulement** : `projet.json`, le descripteur du panneau, la file
« À valider » et le journal. Ce sont les points à tenir stables ; tout le reste peut évoluer autour.

### 4.4 bis L'usage de chaque domaine, en une ligne

Pour chaque domaine : ce que la personne fait **aujourd'hui** (d'après les fiches), et ce qu'on **vise** (proposition).

| Domaine | Aujourd'hui | À viser |
|---|---|---|
| 1.1 Projets | donne un nom (ou écrit un premier message : un projet « sans nom » est créé) ; le gabarit se choisit par commande | choisir **ce qu'elle veut faire** à la création, sans nom obligatoire |
| 1.2 GitHub | colle un jeton dans Réglages, voit ses dépôts, en ouvre un comme projet | « Ouvrir mon dépôt » depuis l'accueil, le jeton expliqué en une étape |
| 1.3 Onyxia et GPU | **rien à l'écran** ; passe par l'Assistant ou un fichier | une case « ce projet tourne sur SSPCloud » et son état (démarré, arrêté, GPU) |
| 1.4 Artefacts | voit ce que l'agent crée dans le panneau ; le partage n'existe pas | « Mes créations », avec un bouton *Partager* (J8) |
| 1.5 Applications | ouvre, démarre, arrête, copie l'adresse | *Ouvrir* et *Arrêter* seulement ; un champ sécurisé pour les secrets (lot 6) |
| 1.6 Panneau | voit des onglets ; l'agent montre une vue | la vue s'ouvre quand l'agent dit « regardez », avec un geste pour la garder ou la fermer (J-f) |
| 1.7 Bureaux | les ouvre depuis le « + » ; **ne peut pas en déclarer** | « Ouvrir QGIS » comme une application ; un bouton *Ajouter un bureau* |
| 1.8 Navigateur de l'agent | regarde en direct, « Prendre la main » | s'ouvre seul quand l'agent navigue ; *Reprendre la main* toujours visible |
| 1.9 VS Code, terminal | suit un lien pour ouvrir la conversation | *Continuer dans VS Code*, sans explication |
| 2.1 Connecteurs | choisit par projet ou par conversation ; le mot est technique | des **services nommés par leur usage**, avec les défauts du parcours |
| 2.2 Profils d'outils | ne les voit pas, ils sont fixés | **Lecture seule · Normal · Étendu**, rien d'autre |
| 2.3 Compositions | fabrique dans la vue Agents ; **ne peut pas créer de question** | « Mes recettes », avec des questions guidées |
| 2.4 Agents | remplit un formulaire (consigne, horaire, budget, outils) ; l'agent naît désactivé | partir d'**un modèle** (« une veille quotidienne ») ; activer reste son geste |
| 2.5 Lancements | demande à l'Assistant ; aperçu puis « Oui » | une carte *Confier à un agent* : ce qu'il fait, ce qu'il ne touche pas |
| 2.6 Automatismes, gardiens | voit une liste de ce qui agit seul ; coupe ou réactive | « Tout va bien », ou « 2 choses à regarder » ; les seuils restent cachés |
| 2.7 « À valider » | une file de cartes, accepter ou refuser | une file courte ; **chaque carte dit ce qui arrivera** |
| 2.8 Notifications | une cloche, des cases par type, des heures calmes | **Discret · Normal · Tout** |
| 2.9 Mémoire | voit, corrige, oublie | « Ce que je sais de vous », en phrases |
| 2.10 Journal | filtre une liste technique | « Ce qui s'est passé aujourd'hui », lisible |
| 2.11 Secrets | un champ sécurisé, la valeur ne revient jamais | « Confier un mot de passe », sans noms de variables |
| 3.1 Coque | huit onglets, un thème | quatre onglets et « Plus » |
| 3.2 Réglages | une longue page de quatre sections | regroupés par intention : modèles, comptes, sécurité, notifications |
| 3.3 Assistant | converse ; accueil en option | l'Assistant **comme accueil** : « Que voulez-vous faire ? » |
| 3.4 Fil et composeur | deux listes énigmatiques, connecteurs, mode | un champ et **un résumé cliquable** |
| 3.5 Mobile (PWA) | installe, active les notifications ; **pas de champ de saisie à l'arrivée** | « Installer sur mon téléphone » au bon moment ; saisie dès l'arrivée |
| 3.6 Voix | **rien** | un micro dans le composeur ; « Parler » en mains libres ; lecture au choix |
| 3.7 Canaux | **rien** | « Lier ma messagerie » par un code ; l'état et la confiance en mots |
| 3.8 Visio | **rien** | « Parler avec l'Assistant » : la voix, le panneau et des sous-titres |
| 3.9 Première utilisation | se connecte avec une « clé propriétaire » | une première minute guidée en trois cartes |
| 3.10 Accessibilité, vitesse | clavier et lecteurs d'écran partiels ; 79 requêtes au chargement | tout au clavier, des contrastes mesurés, un chargement léger |

### 4.5 Les incohérences à lever avant d'ajouter quoi que ce soit

1. **Trois choses s'appellent « profil »** *(déjà relevé par `acteurs-et-acces.md` §1)* : les profils d'accès (`code`, `assistant`), les profils de la
   passerelle (SQLite, composables) et les « profils d'agents » (pré-remplissage d'outils). Ajouter des profils
   nommés sans trancher aggraverait la confusion.
2. **Plusieurs choses s'appellent « mode »** : mode de permission, mode d'un lancement, mode d'une création
   (serveur ou statique), et le « mode simple / expert » à venir. On réserve « mode » au mode de permission.
3. **Trois sources de connecteurs** (YAML vide, SQLite, `mcp_registry`) : un jeu de connecteurs nommé doit
   attendre le lot 3 bis.
4. **Les gabarits existent en trois versions** (`cible.md` §3.1, `ecosysteme.md`, `cadrage-des-agents.md`) et
   le dossier `gabarits/` n'existe pas.
5. **La clé propriétaire et le jeton de la voix sont lisibles par tous les agents.** Aucun canal ni aucune
   voix ne doit s'ouvrir avant que les secrets passent par le coffre (lot 2 bis).
6. **La règle « rien d'audio hors de SSPCloud »** contredit le branchement de messageries ou de visio tierces.
7. **La langue** : le réglage existe, rien ne l'applique.
8. **Le panneau ouvre une vue sans geste** (J-f) et `atelier_montrer` a un passé d'échecs : à régler avant la visio.
9. **Les numérotations « J » sont ambiguës** : J-a à J-i dans `decisions.md`, J1 à J11 ailleurs
   (`assistant-role.md`, `cible.md`, `fonctionnalites.md`), J-f2 et J-f3 dans `panneau.md`. Citer le
   fichier avec le numéro.
10. **`atelier-gardiens` est « le projet système »** (J-g), et `projet-atelier.md` en fait un autre pour
    l'Atelier lui-même : un projet système ou deux ?

### 4.6 L'ordre réel des travaux, par dépendance

Les lots A à M de `modes-et-personnalisation.md` restent valables. Voici ce qui les ordonne.

**Préalables hors code** (à vous) : protection de `main` ; clone unique ; une seconde identité GitHub pour les agents.

| Piste | Lots, dans l'ordre | Ce qui la bloque |
|---|---|---|
| **Interface** | C (test de parcours) → A (vocabulaire, états vides, phrase en double, accessibilité) → B (composeur) → D (les quatre choix, **zone protégée**) → E (accueil et parcours) → F (affichage Simple) → I (mobile) → G (Réglages) | D attend vos réponses sur les gabarits et le défaut « Simple » |
| **Mesure** | lots 1, 1 bis, 2 (déployés) → **étape 1** (tableau) → étape 2 (épreuve) | quelques jours de données réelles |
| **Montrer** | fiabiliser `atelier_montrer` et J-f → sous-titres → contexte de la vue → « montrer du doigt » (J5) | rien |
| **Voix** | V0 (versionner et superviser le service, **retirer le jeton des agents**) → V1 → V2, V3 → V4 → « Visio Atelier » | décision sur l'audio externe ; secrets (lot 2 bis) |
| **Canaux** | secrets (lot 2 bis) → identité signée (lot 1) → 3 bis → 3 ter → 3 sexies → adaptateurs | brique `atelier-canaux` ou Colaig ; décision sur l'audio externe |
| **Langue** | infrastructure de traduction (nouveau chantier) | à décider : en veut-on ? |

Deux pistes (Interface, Mesure) peuvent avancer **tout de suite**, sans décision. Les pistes Voix et Canaux
sont **bloquées par les secrets** : c'est le préalable de sécurité qui porte le plus de choses.

### 4.7 Ce que ce document ne dit pas

- Rien n'a été essayé avec de vraies personnes, et le « grand public » n'est défini dans aucun document.
- Les captures viennent d'une instance factice et vide ; une instance réelle a plus de contenu.
- Les domaines 1.3 (Onyxia) et `V/gpu-arbitrage.md` n'ont été lus que par leurs sections nommées.
- Le statut « en service » ou « intégré » de chaque lot n'existe pas sous une forme unique dans les
  documents : j'ai repris les mots de chaque source.
