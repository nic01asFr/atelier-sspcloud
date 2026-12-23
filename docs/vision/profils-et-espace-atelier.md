# Un profil, un espace : comment l'Atelier configure ses agents, et se modifie lui-même

> **État au 21/12/2026. Proposition de conception, rien n'est implémenté par ce document.** Il est demandé par
> Nicolas, qui a posé trois principes dans l'échange : (1) « tout est basé sur les principes de configuration d'une
> session Claude Code » ; (2) les fonctions dédiées à l'Atelier sont des **outils spécialisés et personnalisés, des
> compositions, des consignes et du savoir, réunis dans un profil de la passerelle**, associé à **un espace projet
> dédié**, et c'est l'espace qui dit si l'on y agit en Assistant, en agent code ou en agent lancé ; (3) il faut **un
> projet dédié, identifié dans l'interface**, où un assistant peut modifier l'Atelier lui-même, distinct de
> `wikichat-memory` (projet par défaut de l'Assistant, racine des agents, mémoire de l'Atelier).
>
> Marques : **[lu]** (code ou document, chemin cité), **[déduit]**, **[non vérifié]** (à éprouver avant de s'y
> appuyer). `A/` = `atelier-src/mcp_gateway/atelier/`, `MG/` = `atelier-src/mcp_gateway/`.
>
> **Ce document ne remplace rien : il réalise.** Le lot 3 « Un rôle, une définition » et le lot 3 bis de
> [`plan-de-finition.md`](plan-de-finition.md), le cadre cible de
> [`outils-profils-et-auto-evolution.md`](outils-profils-et-auto-evolution.md) § 4 (profils nommés, dont `mainteneur`),
> [`couches-d-un-agent.md`](couches-d-un-agent.md) (un agent = un profil + un contexte + un budget),
> [`acteurs-et-acces.md`](acteurs-et-acces.md), [`profils-acces.md`](profils-acces.md),
> [`projet-atelier.md`](projet-atelier.md) et [`instance-versionnee.md`](instance-versionnee.md) font foi quand ils disent
> quelque chose ; celui-ci ne dit que ce qui manquait pour les faire tenir ensemble, et le dit en renvoyant.
>
> **Base du code lu.** Les chemins du backend sont ceux de `main`. Les chemins de l'interface qui citent la carte de départ,
> « Lancer un agent », « À traiter » ou la fiche de projet (`W/js/ui/structures-de-depart.js`, `W/js/ui/fiche-projet.js`,
> `W/js/controllers/lancer-agent.js`) n'existent que sur la pile de PR de refonte de l'interface, **non fusionnée** : sur `main`,
> le libellé est encore « À valider ». Les lots qui les touchent s'appuient sur cette pile (voir le plan, « Bases »).

## 1. En une phrase

> **Un profil de la passerelle est la recette d'une session Claude Code ; un projet est l'espace où elle s'exécute ;
> l'Atelier les compile en fichiers Claude Code ordinaires. Les fonctions de l'Atelier (structurer, déposer une
> application, lier un pod, régler l'instance) n'ont pas de concept à elles : ce sont des outils cadrés et des
> compositions de ce profil, avec leurs consignes. Un projet « Atelier », dédié et repérable, porte le profil qui
> permet à un assistant de modifier l'Atelier lui-même.**

## 2. Le problème

1. **Un agent ne sait pas ce que l'Atelier sait faire.** Un agent code reçoit pour tout l'Atelier dix outils
   (créations, montrer, navigateur, mémoire du projet) et un contexte qui parle d'artefacts et d'Onyxia. Ni les
   structures de départ, ni les bureaux, ni les applications déposées, ni les pods liés, ni le déploiement ne lui sont
   dits **[lu]** (`A/commandes/profils.py` `OUTILS_DU_PROFIL_CODE` ; `A/project_context.py` `bloc_contexte`). L'Assistant les
   a à moitié : son prompt cite `atelier_projet_creer`, `atelier_projets_lier`, `atelier_agent_creer`, pas les
   structures, et il lui interdit le mot « gabarit » (`A/assistant.py` `texte_des_consignes`).
2. **Rien ne désigne l'endroit où l'on modifie l'Atelier lui-même.** Le cadre existe (zones, `atelier_proposer_changement`,
   `atelier_suivi_atelier`, instance versionnée) mais aucun projet n'en est le porteur : sur le pod de Nicolas on trouve
   deux clones du dépôt (`atelier-sspcloud`, `atelier-sspcloud-2`) et aucun projet `atelier` ni `atelier-gardiens`
   **[lu, via `atelier_projets` le 21/12]**, alors que ces deux slugs sont déjà réservés comme projets système dans le code
   (`A/projects.py` `PROJETS_SYSTEME`) ; la liste ne dit pas si l'un des clones est marqué `systeme` **[non vérifié]**. Et rien n'est
   prévu pour **configurer** une instance, seulement pour développer le code.
3. **Les profils ne sont liés à rien.** Un profil de la passerelle se lie à une session MCP, ou à un agent du Pilote
   (`MG/profiles.py` `resolve_profile_for_session` ; `A/api.py` `pilote-bindings`). Les conversations de l'Atelier n'ont
   que deux profils d'accès figés dans le code, `code` et `assistant`, qui filtrent les commandes `atelier_*` sans passer par
   la passerelle **[lu]** (`A/mcp_sync.py` `profil_du_type` ; `A/commandes/profils.py` `profil_effectif` ; `MG/mcp/gateway.py` `_restreint`).
4. **Trois mots « profil ».** Profil d'accès (`code`, `assistant`), profil de la passerelle (outils, compositions,
   consignes), profil wikichat (niveau de mémoire). Déjà relevés par `acteurs-et-acces.md` § 1 ; Q5 de
   `couches-d-un-agent.md` § 9 attend une décision.

## 3. Le principe : un profil se compile en configuration Claude Code

Une session Claude Code se configure par cinq choses. Chacune a déjà sa source dans l'Atelier **[lu]** :

| Ce que configure Claude Code | Ce que c'est ici | Source aujourd'hui |
|---|---|---|
| `CLAUDE.md` (socle du dossier parent, projet, `.atelier/contexte.md`) | les **consignes et le savoir** | `A/consignes/socle.md`, `A/project_context.py`, `A/assistant.py` |
| Serveurs MCP (`.mcp.json`, `--mcp-config`) | les **outils** : `atelier_*`, passerelle, Onyxia borné, connecteurs choisis | `A/mcp_sync.py` `configuration_du_profil` |
| `settings.json`, `--settings` (permissions, mode, hooks, env) | les **droits** | `A/assistant.py` `reglages_du_profil`, `A/harness.py`, `A/modes_permission.py` |
| Skills, commandes, sous-agents (`.claude/…`) | les **recettes guidées** | rien n'est livré par l'Atelier (`kit-atelier.md`) |
| Le dossier de travail | l'**espace projet** | `projects/<slug>/`, la copie `agent/…` d'un lancement |

`configuration_du_profil(settings, profil, cwd)` est **déjà** le générateur unique : son résultat est ce qu'écrit le
`.mcp.json` du dossier (VS Code, terminal) et ce que reprend le fichier effectif d'un tour de l'Atelier. C'est pourquoi un
profil est identique sur toutes les surfaces : l'Atelier n'a rien de spécial à faire à l'exécution, il écrit des fichiers
que Claude Code lit.

**Conséquence de conception : on n'ajoute aucun concept.** Un profil de la passerelle porte déjà une liste d'outils
(`tool_allowlist`), des services, des compositions et des agents (`_ALLOWLIST_KINDS`), des méta-outils et des
consignes (`mcp_instructions`) **[lu]** (`MG/profiles.py`, `MG/mcp/instructions.py`). Il lui manque d'être **choisi par
l'espace** et de pouvoir contenir des commandes `atelier_*`.

## 3 bis. Configurer, pas construire : ce qui est donnée, ce qui est jointure

Les concepts et les briques existent tous. Ce qui reste est de **paramétrer l'ensemble** pour obtenir les comportements voulus, et de
**poser le moins de code possible**, seulement là où une jointure manque. Le partage :

| C'est de la **configuration** (donnée livrée avec l'Atelier, aucun mécanisme neuf) | Où elle vit |
|---|---|
| Les **profils** : libellé, consignes (`mcp_instructions`), méthode d'exposition (`tool_exposure`), méta-outils, services | `atelier-src/mcp/catalog.yaml` (`bundles:`, aujourd'hui un seul, « Atelier ») ; profils personnels en base |
| Les **variantes** d'outils (un gabarit fixé, un argument caché) | base de la passerelle, par les outils de variantes existants |
| Les **compositions** : les structures de départ et les recettes (avec étapes `approval`) | base de la passerelle |
| Les **consignes et le savoir** | `mcp_instructions` des profils, `consignes/socle.md`, section de contexte générée |
| Le **projet** : profil, pod lié (`deploiement`), connecteurs choisis, drapeau `systeme` | `.atelier/projet.json`, `connecteurs-choisis.json` |
| Les **droits et modes** par nature de session | `--settings`, `modes_permission.py` (existants) |
| Les **agents planifiés** | définitions du Pilote et `A/agents_parametres.py` |

| C'est de la **jointure** (le code strictement nécessaire, listé au § 13) | Pourquoi |
|---|---|
| un projet désigne un profil, et `profil_effectif` le lit ; le nom entre dans l'empreinte | aujourd'hui seuls `code` et `assistant` existent, figés |
| des commandes `atelier_*` et des compositions dans la liste d'un profil restreint | `_restreint` les refuse toutes |
| la mémorisation du profil dans un run de composition (R1) | une approbation fait perdre le profil |
| l'octroi Onyxia de niveau 3 | un régime qui n'existe pas |
| la livraison et l'export (compositions, profils) | les compositions n'ont pas de livraison ; l'instance ne les versionne pas |

**« Conforme » se vérifie par un test, pas par une relecture.** Un **test de conformité** relit la configuration livrée (profils,
compositions, consignes, projet « Atelier ») et échoue si : un outil nommé n'existe pas ; une commande est utilisée hors de sa classe ;
un secret ou un motif de jeton y figure ; un profil plus étroit élargit celui dont il hérite ; le socle dépasse 1 300 mots ; un mot de
l'écran est contredit (le prompt interdit « gabarit » qu'il doit employer) ; une zone protégée est visée par une recette d'agent.
C'est la garantie que la configuration reste fidèle quand l'Atelier évolue.

## 3 ter. Le concept à poser : le profil de la passerelle, repris proprement

La passerelle et ses profils sont le concept à travailler, parce que les compositions et la personnalisation d'outils sont arrivées après
lui. Aujourd'hui le profil est un **filtre par noms** sur un catalogue d'outils, **attaché** à une session MCP volatile, et les profils d'accès
`code` et `assistant` vivent **à côté**, figés dans le code. Le modèle ci-dessous garde ce qui existe et corrige ce qui ne tient plus.

**Ce que l'Atelier a déjà [lu].** Un catalogue unique d'éléments exposables (`MG/tools_exposure.py` : outils amont, outils du registre,
compositions de production dont les **variantes**, agents exposés, méta-outils) ; un profil qui le filtre (`MG/profiles.py`
`ResolvedProfile`, `apply_tool_allowlist`, `_ALLOWLIST_KINDS`) ; des profils livrés (`catalog.yaml`) et personnels (`user_profiles`) ; des
attachements épars : session MCP (`bundles.get(session_id)`), profil de l'interface (`web-ui`), liaisons du Pilote (`pilote-bindings`), jetons
`agent:<id>` (`MG/jetons_agents.py`), et les deux profils d'accès figés (`A/commandes/profils.py`).

**Ce que la référence que nous avions étudiée fait mieux, et que nous reprenons.** Un groupe d'outils y est un objet de premier rang :
des **éléments référencés par identifiant** (un outil ou une composition, avec un ordre et un réglage propre), une visibilité, un état actif,
et il s'attache à **ce qui s'authentifie** (une clé d'accès porte son groupe ; la liste d'outils la respecte). Chez nous les éléments sont
des **noms** (chaînes) et l'attachement est volatil.

**Le concept, en cinq éléments.**

1. **Élément** : l'unité qu'un profil contient, désignée par un **identifiant stable** (pas par un nom d'affichage). Cinq sortes :
   outil amont, outil du registre, **commande de l'Atelier** (`atelier_*`, avec sa classe), **composition** (variantes comprises), agent exposé.
   La commande de l'Atelier est **ajoutée au catalogue unique** : elle n'est plus à côté, hors des profils.
2. **Profil** : une **sélection nommée et ordonnée d'éléments**, plus ses **consignes** (ce que l'agent croit = ce qu'il a), plus son
   **enveloppe** (niveau d'accès Onyxia, mode de permission par défaut, refus des outils natifs), plus un **parent** (`etend`) dont il ne peut
   que **restreindre**. Une visibilité et un état actif. Deux sources, **un seul modèle** : livrés (`catalog.yaml`, en lecture seule) et
   personnels (base), versionnés dans l'instance.
3. **Personnalisation d'un outil = une variante**, c'est-à-dire un élément à part entière, nommé, validé, réutilisable (état actuel des
   compositions). Un profil **référence** la variante ; il ne porte pas de seconde mécanique de surcharge. Une même commande cadrée
   différemment dans deux profils, ce sont **deux variantes**.
4. **Attachement** : la relation « ce sujet reçoit ce profil ». Les sujets : un **projet** (le profil de son espace), une **nature de
   session** (défaut : code, Assistant, lancé), un **agent planifié**, un **lancement** (une surcharge qui ne fait que restreindre), un
   **jeton ou une clé** (`agent:<id>`, client distant), une **session MCP** (client distant, `gateway_use_profile`). Une seule
   table d'attachements remplace les attachements épars.
5. **Résolution unique** : une fonction qui, pour un appel, rend **le profil effectif** : le plus précis des attachements applicables
   (lancement, projet, nature), **intersecté avec le plafond de la nature de session**, **mémorisé** dans la session et dans le run
   d'une composition (R1). Le **même résolveur** sert `tools/list`, `tools/call`, la recherche d'outils, l'exécution des compositions, la génération
   de `.mcp.json`/`--settings`, le contexte de l'agent et la vue « Ce que cet agent peut faire ».

**Les corrections, ici et là** (et rien de plus) :

| # | Correction | Pourquoi |
|---|---|---|
| 1 | éléments par identifiant, et la **commande de l'Atelier** comme cinquième sorte | l'allowlist par nom est fragile ; les commandes échappent aux profils |
| 2 | **table d'attachements** ; la session MCP n'est plus l'unique attache | un agent code n'a pas de session-profil |
| 3 | le profil personnel gagne **consignes** et **enveloppe**, et un **parent** restreignant | « un profil personnel n'a pas de consignes » (`MG/profiles.py`) ; pas d'héritage |
| 4 | **résolveur unique** appliqué partout, **mémorisé** dans le run | R1 ; aujourd'hui chaque porte décide à sa façon |
| 5 | les profils d'accès `code`/`assistant` deviennent des **profils ordinaires** livrés, sans changer leur comportement | deux taxonomies sans pont (lot 3 de `plan-de-finition.md`) |
| 6 | les compositions de production deviennent **visibles par profil**, plus par tous | aujourd'hui une composition promue est exposée à qui la voit |

Ce modèle **n'ajoute pas** de concept : élément, profil, variante, composition, attachement existent déjà sous une forme ou une autre ;
il les **range** et en fait un seul chemin. Les jointures du § 3 bis en sont la réalisation.

## 3 quater. S'appuyer sur Claude Code : compiler vers le natif

L'Atelier est structuré sur **Claude Code et ses sessions** ; ses mécanismes sont la base, pas une couche à contourner. Quatre règles pour tout
ce qui suit : (1) **chaque morceau de profil se compile vers le mécanisme natif qui le porte** ; (2) l'Atelier n'écrit du code **que pour ce que
le natif ne fait pas** (principe 2 ter de `plan-de-finition.md` § 0 bis) ; (3) **les contraintes du natif, mesurées sur le pod, bornent la
conception** ; (4) **la preuve vient du natif aussi** : l'événement `system/init` d'un vrai lancement liste ce que l'agent a réellement.

| Levier natif de Claude Code | Emploi par l'Atelier aujourd'hui | Ce que le profil en fait |
|---|---|---|
| `CLAUDE.md` et ses imports (`@…`) | **oui** : socle du dossier parent, contexte du projet, imports de l'Assistant | **seul canal fiable des consignes** : `--append-system-prompt` est accepté mais **sans effet** sur le modèle servi par la passerelle LLM (mesuré sur le pod, `A/harness.py`) ; les consignes et le savoir du profil se compilent donc en `CLAUDE.md` |
| `--settings`, `settings.json` : `permissions` (`allow`, `deny`, `ask`), `defaultMode`, `env`, hooks | **oui** : règles accordées, refus, environnement imposé ; hooks **globaux** seulement | les **droits** et le **mode** du profil ; la liste d'outils du profil s'y compile **aussi** en règles sur les noms `mcp__<serveur>__<outil>` : le serveur filtre, le CLI refuse (**défense en profondeur**) ; des hooks **par session** par `--settings` (non employés) |
| `--mcp-config` + `--strict-mcp-config` | **oui** | les **outils** : la sortie de `configuration_du_profil` |
| `--permission-prompt-tool` | **oui** (canal d'autorisation) | inchangé : c'est la porte « Oui » des commandes engageantes |
| `--tools`, `--disallowedTools` (jeu d'outils natifs) | **non** : les natifs ne sont restreints que par les `deny` de `--settings` | la **liste des natifs** du profil, au plus près du natif (à confirmer sur le pod) |
| `--agents`, `.claude/agents/` (sous-agents) | **non** : non livrés, absents de `_SYNC_DIRS` | des **rôles de sous-agents** propres au profil (relecteur, vérificateur) |
| Skills, commandes (`.claude/skills`, `.claude/commands`) | **non livrés** (le kit n'est pas posé) | les **recettes guidées** du profil |
| Plugins (`--plugin-dir`) : skills + commandes + agents + hooks + MCP ensemble | **non** | une **façon de livrer un profil en un paquet** versionné, à étudier (lot P7) |
| Réglages gérés (couche haute, non écrasable) | **non** | l'emplacement naturel du **plafond** de la nature de session (lots 1 et 2) ; leur effet en mode `-p` est **à confirmer sur le pod** |
| `--resume`, `--model`, `--effort`, `--permission-mode`, `stream-json`, `system/init` | **oui** | la continuité d'une session, et **la preuve** : `A/coherence.py` `lire_init` lit déjà `system/init` d'un vrai lancement |

**Conséquences pour la conception.**
- Un profil **n'est pas exécuté** par l'Atelier : il est **compilé** en `CLAUDE.md`, `.mcp.json`, `--settings` (permissions, mode, env), et, plus tard, en
  skills, sous-agents et plugin. L'exécution reste celle de Claude Code, sur toutes les surfaces.
- La **preuve de conformité** (C0) ne se contente pas de lire la configuration livrée : elle compare **ce que le profil promet** à **ce que
  `system/init` d'un lancement réel (ou du faux CLI des tests) déclare**, outil par outil.
- Les leviers non employés sont **le champ à explorer avant d'écrire du code** : chaque fois qu'un besoin du profil se laisse dire par un
  levier natif, on l'y met. P0 les mesure (R4, R5) sur le pod.

## 4. Ce qui est déjà décidé ailleurs, et que ce document reprend sans le redire

| Décision | Où | Statut |
|---|---|---|
| Un agent = un profil + un contexte + un budget ; le profil est une donnée, le contexte est généré | `couches-d-un-agent.md` § 1 | posé |
| Trois niveaux : famille (plafond) → défauts du projet → surcharge de session ; **le plus précis ne fait que restreindre** | `plan-de-finition.md` lot 3 ; `outils-profils-…` § 4 | posé, **non construit** |
| Profils nommés `local`, `code`, `code-onyxia`, `lecteur`, **`mainteneur`** (modifier l'Atelier, sur branche), `superviseur` ; choisis par `.atelier/projet.json › profil` | `outils-profils-…` § 4 | proposé, non construit |
| Le profil entre dans l'**empreinte** du harnais ; changer de profil agit au tour suivant, jamais en arrière | `couches-d-un-agent.md` § 6, § 7 | proposé |
| **Resserrer est libre, élargir est engageant** (« À valider ») ; une ligne au journal par changement | `couches-d-un-agent.md` § 7 | proposé |
| Le profil est **décidé par le serveur** d'après la fiche de la conversation ; l'en-tête ne peut que restreindre | `A/commandes/profils.py` `profil_effectif` | **en code** |
| Ce que l'agent croit = ce qu'il a : le contexte est généré de la configuration effective | `outils-profils-…` § 4 principe 4 | posé |
| « Ce que cet agent peut faire », une vue en phrases tirée de la configuration réelle | `couches-d-un-agent.md` § 7 bis, lot Q1 | proposé |
| Le projet de l'Atelier est un **projet système**, sous git, cadré par `zones.json` | `projet-atelier.md`, `A/projects.py` `PROJETS_SYSTEME` | **en code**, non désigné sur le pod |
| La configuration d'une instance est un dépôt git local, avec historique et retour en arrière | `instance-versionnee.md` | **en code** |
| Onyxia à trois niveaux : borné par projet, général cadré pour l'Assistant, accès général accordé par la personne | `plan-de-finition.md` lot 3 bis (8) ; `A/onyxia_projet.py` | partiel : projet et Assistant en code |

**Le vocabulaire retenu.** « Profil » seul désigne le **profil de la passerelle**. L'ancien profil d'accès devient « le
plafond de la nature de session » (code, Assistant, lancé) : ce n'est plus un profil, c'est l'enveloppe qui dit quelles
classes de commandes s'appliquent. Dans l'interface, le mot reste « profil d'outils » (déjà employé dans Connecteurs) et la
vue « Ce que cet agent peut faire » le rend en phrases ; « MCP », « hook » et « empreinte » restent réservés à l'affichage
Expert. Le renommage est un **vocabulaire d'écran et de documentation** : les noms du code (`X-Atelier-Profil`, `PROFIL_APPELANT`,
`profil_effectif`, `WIKICHAT_PROFIL`) ne changent pas, aucun lot ne les renomme. **À trancher par la personne** (§ 14, question 3).

## 5. Le modèle

```
 nature de session  ── plafond (classes de commandes, deny, mode) ──────────────┐
 (Assistant, code, agent lancé)                                                 │ fixé par l'Atelier,
                                                                                │ jamais élargi par l'agent
 espace projet ── profil de la passerelle ── outils (atelier_*, pool, Onyxia borné) + variantes
 (dossier, dépôt,        │                    compositions (recettes)
  déploiement, mode)     │                    consignes + savoir (mcp_instructions)
                         └─ surcharge de session ou de lancement : ne fait que RESTREINDRE
```

- **Le profil dit ce que l'agent peut et sait.** **L'espace dit où et pour qui.** **La nature de la session dit
  avec quel plafond.** Les trois sont indépendants : un même profil sert dans plusieurs espaces, un même espace reçoit
  l'Assistant (qui délègue), un agent code (qui travaille) et un agent lancé (borné, sur branche).
- **Ce que contient un profil** (cible) : (a) outils : commandes `atelier_*` et leurs **variantes** (un gabarit fixé, un
  argument caché), outils du pool, et un **niveau d'accès Onyxia** (§ 7 bis) ; (b) compositions promises comme outils `composition_*` ; (c) consignes et
  savoir (`mcp_instructions`, compilés dans le `CLAUDE.md` et la section de contexte) ; (d) droits : le `deny`/`allow` et le
  mode par défaut, compilés dans `--settings`.
- **Les compositions sont les recettes déterministes** (créer, structurer, déclarer le déploiement, avec étapes
  `approval` pour ce qui revient à la personne). **Les skills sont les recettes guidées** (le modèle les lit et les suit).
  Règle : composition pour ce qui **engage**, skill pour ce qui **guide**. Les skills ne sont pas livrés aujourd'hui.
- **L'Assistant n'écrit pas de fichiers dans les projets** : il délègue à un agent de l'espace par `atelier_lancer_agent` (aperçu,
  « Oui », suivi), comme aujourd'hui. Il **règle déjà l'Atelier par les commandes `atelier_*`** (c'est son rôle, `assistant-role.md`), avec
  leurs classes : ce que le projet « Atelier » apporte n'est pas un droit de plus pour lui, c'est un **lieu et un agent de travail** pour
  ce qui demande des fichiers.

## 5 bis. Comment un profil atteint un agent code, et qui le modifie

**Le chemin.** Les agents code se connectent au serveur `atelier` de la passerelle (`/mcp`) avec leurs en-têtes
(`X-Atelier-Projet`, conversation). Ils n'ont **pas** de session-profil de la passerelle : ils passent par `_restreint`, qui
ne leur laisse que les outils locaux de leur profil d'accès **[lu]** (`MG/mcp/gateway.py`). La jointure se fait donc **côté
serveur** : `profil_effectif` lit le projet de la conversation, y trouve l'**identifiant d'un profil de la passerelle**
(`projet.json › profil`), et le chemin restreint calcule `outils permis = plafond de la nature de session ∩ liste du profil`.
Un profil plus riche que le plafond ne l'élargit jamais ; un profil plus étroit le resserre. **[déduit : choix de
conception, à éprouver en P1/P2.]**

**La valeur pour un agent lancé.** Un lancement **hérite du profil de son projet** et peut en choisir un plus étroit (jamais un
plus large). C'est le « profil du lancement » de `couches-d-un-agent.md` § 7.

**Qui modifie un profil.** Aujourd'hui, la personne par les routes `/v1/mcp/profiles/custom` (clé propriétaire) ; et le méta-outil
`gateway_update_profile` hors des classes de commandes **[lu]**. Pour tenir « élargir est engageant », la modification d'un profil
passe par une **commande `atelier_*` classée** (réversible quand elle resserre, engageante quand elle élargit, au moyen du champ
`allegement` des commandes, comme `atelier_projet_structurer`), et les méta-outils de profil restent refusés aux agents code.

**Comment un agent code lance une composition.** Pas par `gateway_run_composition` en général : une **liste explicite** est
dérivée du profil (les compositions du profil sont les seules visibles, sous forme d'outils `composition_*`, et le lancement
refuse tout identifiant hors de cette liste). Le pool et les méta-outils de recherche restent fermés.

## 6. Ce que le code confirme, et ce qu'il laisse ouvert

**Confirmé [lu]**

- Les commandes `atelier_*` sont des **outils locaux** de la passerelle : `tools_call` les sert avant toute résolution de
  profil, par le catalogue de commandes, qui applique la classe et journalise (`MG/mcp/gateway.py` `tools_call`). Une étape de
  composition appelle `tools_call` (`A/gateway_runtime.py` `composition_tool_call`) : **une composition peut donc appeler
  une commande `atelier_*`**.
- Le profil d'accès est **décidé par le serveur** d'après la fiche de la conversation (`profil_effectif`) : c'est le point
  d'accrochage naturel d'un profil de projet.
- Onyxia est **déjà borné par projet** : `/mcp/onyxia/projet/<slug>` n'expose que les outils du bloc `deploiement` de
  `projet.json`, avec arguments imposés ; le shell, le pilotage du cluster par `exec` et le mode shell sur `atelier-0` sont
  refusés (`A/onyxia_projet.py`).
- `projet.json` est strict (`_Strict`) : il n'a **aucun champ de profil** (`A/commandes/structure.py`).
- Les gabarits de projet du serveur sont cinq : `application`, `donnees`, `service-mcp`, `document`, `vide`
  (`structure.GABARITS`). Les six structures de l'accueil (`web/js/ui/structures-de-depart.js`) ne sont qu'une liste d'interface :
  Grist, QGIS, Blender n'ont pas de gabarit serveur.

**Ouvert [non vérifié], à éprouver en premier**

- **R1 — le profil d'une étape de composition qui appelle `atelier_*`, après une approbation.** Le profil restreint des outils
  locaux se lit dans la variable de contexte `PROFIL_APPELANT`, posée **par requête** (`A/mcp_endpoint.py`, `A/commandes/routes.py`),
  pas dans la session. Une étape lancée dans la requête du lanceur en hérite. Mais le moteur ne mémorise que la **session** du
  lanceur, et seulement pour les attentes qu'il conduit seul (`agent`, `poll`, `ressource`, `subcomposition` : `_SESSION`,
  `_ATTENTES_SANS_PERSONNE`, `MG/compositions/service.py`). Après une attente **`approval`**, une reprise par la personne, par le
  planificateur ou après un redémarrage (`reprendre_apres_redemarrage`), les étapes suivantes s'exécutent sous le contexte de **qui
  reprend** : profil vide (« comportement d'avant les profils », non restreint) ou celui de la personne. **[lu pour le mécanisme ;
  l'effet exact est non vérifié.]** Les recettes de structures de la note utilisent justement `approval` (§ 8), donc c'est le
  cas exposé. Correction visée : **mémoriser dans le run le profil, l'acteur et la conversation du lanceur** et les rétablir à la
  reprise. Tant que cela n'est pas fait et mesuré, on n'ouvre **aucune** composition aux agents code, et aucune étape `approval`
  ne précède une commande `atelier_*` d'une recette livrée.
- **R2 — la frontière est encore déclarative.** Le profil est déclaré par en-tête, la clé propriétaire était lisible des agents
  (A1, A2 de `outils-profils-…` § 3, D-86), et le jeton par conversation n'est pas construit. Rien dans cette note ne ferme
  cet écart ; elle n'en dépend pas pour la sécurité, qui repose sur les **classes de commandes**, « À traiter » et les zones.
  Mais donner à un agent les commandes qui règlent l'instance suppose de **relire l'état réel d'A1, A2, A3 et A8 avant**
  ([non vérifié]). `outils-profils-…` § 5-6 pose d'ailleurs ce préalable : fermer d'abord ces écarts avant le profil `mainteneur`. **Condition d'arrêt**
  (P5) : si A1/A2 sont encore ouverts, le projet « Atelier » est livré **en lecture et en proposition seulement** (aucune écriture de l'instance
  par un agent) jusqu'à la fermeture du lot 1.
- **R3 — le profil d'un projet dans l'empreinte du harnais.** `_empreinte` (`A/harness.py`) contient déjà le **contenu** du fichier MCP
  (`mcp_cfg`), mais la jointure se fait côté serveur (`profil_effectif`) : elle ne change pas ce fichier. P1 **ajoute explicitement le
  nom du profil à l'empreinte** ; un changement relance le processus avec `--resume`, ce qui relit `tools/list` (pas besoin de
  `list_changed`). Un test le prouve.
- **R4 — les skills de projet sur les trois surfaces** (`_SYNC_DIRS` de `claude_home.py` synchronise `skills` et `commands`
  vers un répertoire, mais l'Atelier n'en pose pas ; l'effet de `--strict-mcp-config` sur les sous-agents est « non mesuré »).
- **R5 — le réglage `settings.json` d'un agent code** : `reglages_du_profil` ne s'applique qu'à l'Assistant ; les agents code
  dépendent du `~/work/.claude/settings.json` global pour leurs gardes (`couches-d-un-agent.md` § 3).
- **R6 — Onyxia pour le pod de l'Atelier lui-même.** Le bloc `deploiement` d'un projet donne à l'agent `exec`, `write_file`,
  `project_bind` et les outils de service, **bornés à ce pod** (`A/onyxia_projet.py` `regles_code`) : c'est ce qu'il faut pour un projet
  qui a un pod lié. Le déclarer pour le pod de l'Atelier lui-même est le cas à part : l'agent y opère dans le pod qui porte la clé
  propriétaire, les secrets et la base de la passerelle (A4 de `outils-profils-…`), et `outils-profils-…` § 5 pose qu'**aucun projet ne
  déclare ce pod**. Il faut donc un régime à part, **explicite et révocable** (§ 7 bis), et non le `deploiement` ordinaire.

## 7. Le projet « Atelier » : l'espace dédié

**Ce qu'il est.** Un projet comme les autres, créé par l'Atelier lui-même (commande, au démarrage ou à la demande), marqué
`systeme`, **distinct de `wikichat-memory`** qui reste le projet de l'Assistant et la mémoire (renommée « Mémoire » dans
l'interface pour qu'on ne les confonde pas). Le modèle choisi : **un seul projet** qui porte les deux métiers, **configurer** et
**faire évoluer**, parce que `zones.json` sépare déjà le protégé du reste et que Nicolas parle d'un endroit unique.

| Métier | Ce que l'agent y fait | Où ça s'écrit | Porte humaine |
|---|---|---|---|
| **Configurer l'instance** | profils d'outils, consignes de projet, agents planifiés (définitions), connecteurs, structures de départ personnelles, réglages | données de l'instance (`instance-versionnee.md`) par les commandes existantes | classes : réversible direct, engageant par aperçu, réservé à la personne |
| **Faire évoluer le noyau** | code, tests, documentation, sur une branche `agent/<sujet>` | le dépôt, par `atelier_proposer_changement` | zones, CI « Zones », PR relue, fusion et redémarrage à la personne |

**Son profil** : le profil nommé **`mainteneur`** de `outils-profils-…` § 4 (« modifier l'Atelier, sur branche »), élargi aux
commandes qui règlent l'instance (en variantes cadrées) et aux compositions de structures. Son **espace** : le dépôt de
l'Atelier en clone unique ; le slug est **`atelier`**, celui que le code réserve déjà aux projets système. Les deux clones
`atelier-sspcloud*` du pod restent des projets ordinaires, que la personne range ou garde.

**Onyxia, pour modifier l'Atelier.** Le projet « Atelier » doit pouvoir **opérer** sur le pod de l'Atelier, pas seulement le lire :
c'est le niveau 3 d'Onyxia du § 7 bis, un octroi explicite de la personne, avec ses garde-fous.

**Ce que « configurer l'instance » couvre réellement.** L'instance versionnée (`A/instance_git.py`) ne garde que `reglages/ui.json`,
`projets/index.json`, `connecteurs/pool.json` et `fournisseurs/fournisseurs.json` ; `RESTAURABLES` = UI et projets. Les **profils
d'outils, les compositions et les agents planifiés** sont en base (SQLite) : ni historique, ni retour en arrière aujourd'hui. Le lot P6
les exporte dans l'instance (champs en liste blanche, jamais un secret) pour que « configurer l'Atelier » soit réversible.

**Comment l'Assistant s'en sert.** « Change ça dans l'Atelier » → `atelier_lancer_agent(projet="atelier", …)` avec aperçu
(« Ce lancement modifie l'Atelier lui-même »), « Oui », suivi par `atelier_lancements`, branche `agent/…` imposée pour le
noyau.

**Ce qu'il ne fait jamais** : toucher les zones protégées (l'agent décrit le changement, la personne le fait), accorder un
secret, fusionner, redémarrer le pod sans accord, lire ou écrire `~/work/.secrets/`.

**Repérage dans l'interface, sans concept de plus** (le drapeau `systeme` existe déjà : « · Atelier » dans l'arbre,
« Projet de l'Atelier » dans la fiche, bloc de suivi sous l'arbre) :
- épinglé sous la Mémoire, icône et libellé « Atelier » distincts d'un projet ordinaire ;
- bandeau permanent dans ses conversations : « Ici, vos demandes changent l'Atelier lui-même », avec le lien vers
  « Historique de ma configuration » et « Revenir à cet état » ;
- la fenêtre « Lancer un agent » prévient quand la cible est ce projet ;
- dans « À traiter », les propositions de ce projet portent la marque « Modifie l'Atelier » ;
- la fiche de projet montre le **profil d'outils** de l'espace, en phrases (« Ce que cet agent peut faire »).

## 7 bis. Onyxia : un niveau d'accès par profil, selon ce qu'on veut faire

L'accès à Onyxia n'est ni toujours ouvert ni toujours en lecture : le **profil** en porte le **niveau**, et l'espace le **périmètre**. C'est
le modèle « à trois niveaux » déjà décidé (`plan-de-finition.md` lot 3 bis, point 8 ; `cible.md` § 4.3), que cette note reprend et applique :

| Niveau | Pour quoi faire | Périmètre | Ce qui l'accorde | Où c'est |
|---|---|---|---|---|
| **0 · aucun** | projet sans pod | rien | défaut | en code |
| **1 · opérer son service sur son pod** | un projet à **pod lié** : déployer, exécuter, lire et écrire des fichiers, GPU, préchauffer le service, **pour notre service sur ce pod** | le pod, le service, le GPU **déclarés dans le `deploiement` du projet** ; arguments imposés (`regles_code`) | la déclaration du projet (`atelier_projet_deployer_declarer`, engageante) | **en code** |
| **2 · général cadré** | l'Assistant, qui pilote | tous les outils sauf les réservés (`expose_public`) | sa nature de session | en code |
| **3 · octroi explicite** | **le projet « Atelier » qui modifie l'Atelier lui-même** (son pod, ses fichiers, son redémarrage) | le pod de l'Atelier, et lui seul | **un octroi de la personne, daté et révocable**, mêmes arguments imposés, chaque outil classé (défaut engageante), journal | **à construire** (P5) |

- **Un projet ordinaire à pod lié (niveau 1)** est le cas courant et **il n'a besoin de rien de plus** : le profil laisse passer l'entrée
  Onyxia bornée du projet, exactement comme aujourd'hui, et la recette « pod lié » (§ 8) ne fait que **déclarer** ce pod.
- **Le projet « Atelier » (niveau 3)** opère sur le pod de l'Atelier. Ce qui est **permis** : exécuter, lire, écrire, lister des fichiers,
  lire l'état et le journal, et **redémarrer** le pod, chacun **classé** (l'écriture, `exec` et le redémarrage sont engageants : aperçu et
  « Oui » de la personne) ; les modifications sont d'abord **versionnées** (branche, puis PR) quand elles touchent le code. Ce qui reste
  **refusé** même octroyé : le mode shell, `kubectl`/`helm` qui modifient le cluster par `exec`, l'exposition publique, la lecture de
  `~/work/.secrets/`.
- **Pourquoi un octroi, et pas le `deploiement` ordinaire** : ce pod porte la clé propriétaire (R6). L'octroi est la façon d'accorder cet
  accès **en le sachant** : daté, révocable depuis « Historique de ma configuration », visible dans le bandeau du projet.
- **Condition** : tant que A1/A2 ne sont pas fermés (R2), l'octroi de niveau 3 n'est **pas** livré ; le projet « Atelier » reste en lecture et
  en proposition. Le niveau 3 en dépend, pas le niveau 1.

## 8. Les structures de départ : des compositions, pas un catalogue

Les six cartes de l'accueil (Onyxia, application, artefact, Grist, QGIS, Blender) deviennent des **compositions** de la passerelle,
avec des **variantes** qui fixent le gabarit et les connecteurs. Une composition type « Projet Blender » enchaîne :
`atelier_projet_creer(gabarit="vide")` → `atelier_projet_structurer` (qui **migre un dossier existant**, ce n'est pas un gabarit) → déclaration du
bureau → (approbation) `atelier_projet_deployer_declarer`. Les classes réelles : `atelier_projet_creer` et `atelier_app_deposer` réversibles,
`atelier_projet_structurer` et `atelier_projet_deployer_declarer` engageantes (`A/commandes/*.py`).
- L'accueil liste les compositions étiquetées « structure de départ » ; l'Assistant et les agents les trouvent par
  `gateway_find_tools` ; il n'y a **pas** de second catalogue à tenir.
- **Où elles vivent** : les compositions sont en base de la passerelle. Il faut les **livrer** avec l'Atelier pour qu'une
  instance neuve les ait. Le mécanisme de livraison (`charger_le_catalogue` ajoute les méta-outils du catalogue livré sans
  réécrire l'existant) est le modèle à suivre ; son pendant pour les compositions n'existe pas **[non vérifié]**. Elles sont en base
  (SQLite) : la livraison est **idempotente au démarrage**, et elles sont exportées dans l'instance par P6 pour survivre à une restauration.
- Ce que le serveur ne sait pas encore faire (gabarits Grist, QGIS, Blender) est **dit** dans la composition (étape qui
  l'écrit en `vide` + consigne) plutôt que simulé.

## 9. Les droits des agents code

Un agent code reçoit, **bornées à son projet**, les commandes de structure, de dépôt d'application et de déclaration de déploiement
(`atelier_projet_structurer`, `atelier_app_deposer`, `atelier_projet_deployer_declarer`) et les compositions **de son profil**,
rien d'autre. Ce qui est engageant (`atelier_projet_structurer`, `atelier_projet_deployer_declarer`) passe par l'aperçu et le « Oui » de la
personne (`atelier_demander_au_lanceur` existe pour qu'un agent demande) ; `atelier_app_deposer` est réversible (carte d'action et « Annuler ») ; ce qui est réservé (lier un pod, accorder un secret, fusionner, exposer) reste à la personne. Cela
suppose de lever la restriction « ni méta-outils, ni compositions, ni pool » du profil code (`_restreint`), **après R1**.

## 10. Invariants de sécurité

1. **Le profil est décidé par le serveur**, jamais par l'agent. Un changement de profil ou de plafond ne s'élargit pas en cours de
   conversation sans aperçu et « Oui ». 2. **Resserrer est libre, élargir est engageant.** 3. **Les classes de commandes
   tiennent les portes**, dans la passerelle et dans les outils locaux, y compris pour une étape de composition (R1).
4. **Aucun secret** dans un profil, une composition, un contexte, un journal, un commit : des noms seulement.
5. **Les zones protégées** restent hors d'atteinte d'une branche `agent/*` (CI). Les lots qui touchent
   `commandes/profils.py`, `harness.py`, `assistant.py`, `onyxia_projet.py`, `mcp_endpoint.py`, `consignes/socle.md` ou
   `test_profils_*.py` sont des **branches de personne**, relues avec attention.
6. **L'Atelier ne se redémarre pas seul.** 7. **Une ligne de journal par changement de configuration**, en mots.

## 11. Approches envisagées

- **A — un profil de la passerelle lié à l'espace, tout compilé en configuration Claude Code (retenue).** Aucun concept
  nouveau, la source de vérité est unique, les trois surfaces en profitent. Coût : une jointure à poser dans une zone protégée.
- **B — des consignes écrites dans les prompts.** Rapide, mais le texte dérive du code ; le registre des défauts dit de corriger
  par la mécanique, pas par une ligne de plus dans une consigne.
- **C — un agent « Atelier » unique qui fait tout et auquel les autres délèguent.** Simple, mais contredit « un profil identique
  sur toutes les surfaces, borné à son projet » et crée un goulot.

## 12. Objectifs, hors objectifs, contre-objectifs

- **Objectifs** : tout agent sait et peut ce que son profil dit, rien de plus ; les structures de départ ont une source unique ;
  l'Atelier se modifie dans un projet dédié, repérable, avec les portes humaines intactes ; trois surfaces identiques.
- **Hors objectifs** : refaire le jeton par conversation (lot 1), réécrire wikichat, construire le moteur complet de rôles du lot 3
  en une fois, livrer des gabarits serveur Grist/QGIS/Blender.
- **Contre-objectifs** (un échec même si « ça marche ») : un agent qui s'élargit seul ; un profil qui promet ce que l'agent n'a pas ;
  une composition qui contourne la classe d'une commande ; un secret copié dans une recette ; un second catalogue qui dérive.

## 13. Les lots, dans l'ordre

Détail, fichiers et preuves : [`../superpowers/plans/2026-12-21-profils-espaces-atelier.md`](../superpowers/plans/2026-12-21-profils-espaces-atelier.md).

| Lot | Contenu | Zone | Ce que la personne voit |
|---|---|---|---|
| **P0** | **Mesures, sans rien changer** : R1 (identité d'une étape qui appelle `atelier_*`), R2 (état d'A1/A2), R4, R5, R6 ; tests de caractérisation | cadrée | rien |
| **P1** | **La jointure** : un projet porte l'identifiant d'un profil (`projet.json › profil`, par une commande à classe dynamique : réversible si elle resserre, engageante si elle élargit) ; `profil_effectif` le lit ; il entre dans l'empreinte ; les profils `code`/`assistant` deviennent des profils ordinaires **sans changement de comportement** | **protégée** | le profil d'outils dans la fiche de projet |
| **P2** | Des commandes `atelier_*` dans la liste d'un profil ; **ouverture des compositions du profil** à un agent code (après R1) | **protégée** | « Ce que cet agent peut faire » |
| **P3** | Les structures en compositions + leur livraison avec l'Atelier ; l'accueil les lit | cadrée | les mêmes cartes, d'une source unique |
| **P4** | Consignes et savoir générés depuis le profil, pour l'Assistant et les agents code (la source unique du § 3) | **protégée** (`assistant.py`) | des agents qui savent proposer les bonnes structures |
| **P5** | **Le projet « Atelier »** : création (slug `atelier`), profil `mainteneur`, **octroi Onyxia de niveau 3** sur le pod de l'Atelier (§ 7 bis), repérage, délégation de l'Assistant, avertissement au lancement ; **condition d'arrêt R2** | **protégée** + cadrée | l'espace dédié |
| **P6** | **Configurer l'instance, réversiblement** : profils d'outils, compositions et agents planifiés exportés dans l'instance versionnée ; commande classée de modification d'un profil | cadrée | « Historique de ma configuration » couvre aussi les profils |
| **P7** | **Livrer les recettes guidées en natif** : skills, commandes, sous-agents, éventuellement plugin, générés du profil ; leviers `--tools`/`--disallowedTools` pour les natifs | cadrée | des agents qui savent faire, sans prompt de plus |
| **S** | **Style, de front** : les travaux de design (défauts notés, fiche de projet, audit) ; puis l'habillage du § 7 | cadrée | une interface plus nette |

**P0 puis P1 d'abord** : tout le reste en dépend. **P6 précède l'écriture de l'instance par un agent** dans P5. **S** ne dépend d'aucun lot et avance en parallèle.

## 14. Questions pour la personne

1. **Un seul projet « Atelier »** pour configurer et pour faire évoluer (recommandé), ou deux ?
2. **Le nom du profil** : reprendre `mainteneur` (déjà dans `outils-profils-…`), ou un nom plus parlant pour la personne ?
3. **Le vocabulaire** : « profil d'outils » pour le profil de la passerelle, et l'ancien profil d'accès rebaptisé « plafond de la nature
   de session » (§ 4). Convient-il ?
4. **L'octroi Onyxia du projet « Atelier » (niveau 3)** : exécuter, écrire, lire **et redémarrer** le pod de l'Atelier, **chacun derrière
   aperçu et « Oui »**, sans pouvoir toucher aux secrets, au mode shell ni au pilotage du cluster : est-ce la bonne étendue ?
5. **Passage d'un profil à un plus large** en cours de conversation : « À valider » (recommandé) ou nouvelle conversation ?

**Sans réponse, le plan retient** : un seul projet ; le nom `mainteneur` ; le vocabulaire proposé ; l'octroi Onyxia de niveau 3 tel que décrit au § 7 bis, **livré seulement quand R2 est levé** ; élargir passe par « À valider ».

## 15. Ce que ce document ne dit pas

- Rien n'a été **exécuté** : ni une étape de composition qui appelle `atelier_*`, ni une conversation liée à un profil.
- Le **dépôt de wikichat** n'est pas relu ; le profil wikichat (niveau de mémoire) est cité d'après `couches-d-un-agent.md`.
- L'**état actuel d'A1/A2/D-86** n'a pas été relu depuis l'audit d'octobre.
- La **priorité exacte des `allow`/`deny`** entre `--settings`, projet et global reste à vérifier sur le pod
  (`couches-d-un-agent.md` § 4).
- Rien n'a été essayé avec de vraies personnes.

## 16. Mesures du 21/12 (lot P0, PR 159)

Relevé complet : `docs/vision/profils-mesures-p0.md`, sur la branche `profils-p0-mesures`. Ce qui change dans ce document :

- **R1 est confirmé.** Une composition lancée sous le profil `code` perd ce profil après une approbation reprise depuis une
  autre requête, après un redémarrage et après une reprise du planificateur. Le correctif (mémoriser profil, conversation et
  acteur dans le run, les rétablir à chaque reprise, n'autoriser qu'un abaissement) devient une **condition de P2**, avant
  toute commande `atelier_*` dans un profil restreint.
- **R5 : la nature de session n'apparaît ni dans les arguments du CLI ni dans `--settings`.** Un tour `code` et un tour
  `assistant` partent identiques ; seul le fichier MCP les distingue. Un profil devra donc écrire ces emplacements
  (`permissions.allow`/`deny`, éventuellement `--tools`), aujourd'hui vides pour les outils natifs.
- **R2 : A1 partiel, A2 et A8 ouverts.** La fermeture d'A1 passe par le retrait des variables du tour (clé propriétaire, clé du
  modèle, clé MCP), pas par un refus de plus. La condition d'arrêt de P5 tient, et A8 devient un préalable de `mainteneur`.
- **R4 : `agents` et `plugins` ne survivent pas à un redémarrage du pod.** Préalable de P7 si les sous-agents sont livrés par
  fichier ; sinon `--agents`, à mesurer.
- **R6 / § 7 bis : l'octroi de niveau 3 a deux préalables de plus** en plus de R2 : un filtre de chemins et de commandes sur le
  pod de l'Atelier (inexistant), et un moyen d'exécuter dans ce pod (`exec` y répond `NOT_A_JUPYTER_POD`, le mode shell est
  refusé). Cette seconde condition engage la surface du pod qui porte la clé : elle revient à la personne.
- **Leviers natifs** : seul `--disallowedTools` a un effet prouvé sur le pod parmi ceux qui ne sont pas employés ; `--tools`,
  `--agents`, `--plugin-dir`, `--setting-sources`, les hooks par `--settings` et les réglages gérés restent à mesurer sur le
  pod. La version du CLI du pod n'a pas pu être lue.
- **C0 est livré** (`test_conformite_configuration.py`) et relève trois défauts de configuration à trancher : les outils du
  suivi cités au projet Atelier, la classe de « supprimer », sept commandes réversibles sans inverse.

## 17. Le profil d'un agent : mise en œuvre sur l'existant (22/12)

Le profil est d'abord **le rôle d'un agent**. Ce paragraphe dit comment l'appliquer sans objet neuf, et dans quel ordre.

**Constat (lu dans le code).** Aucun agent ne passe par les profils de la passerelle : une conversation code reçoit les connecteurs
de son projet en direct (`configuration_du_profil`), un agent lancé reçoit en plus sa liste d'outils en `permissions.allow`, un
agent planifié passe par le même lancement. Le choix se fait par **connecteur entier**, et une autorisation ne retire rien. Une
session cliente peut se lier à un profil (`gateway_use_profile`), mais le préréglage livré n'expose pas cet outil : en production,
ce chemin ne sert pas.

**Mesuré (Claude Code 2.1.86, poste local, faux serveur à deux outils, lu dans `system/init` ; à rejouer sur le pod).**

| Règle | Outils vus par le modèle |
|---|---|
| aucune | les deux |
| `permissions.deny` : `mcp__faux__supprimer` | `lire` seul |
| `permissions.deny` : `mcp__faux` | aucun |
| `--allowedTools mcp__faux__lire` | les deux |

**Le principe.** Un profil (l'objet existant : services, outils un par un, compositions) se **compile en refus** au lancement :
un connecteur hors du profil est refusé en entier, un outil écarté est refusé par son nom. La liste est recalculée à chaque
lancement, d'après les outils connus ; un connecteur dont les outils sont inconnus et que le profil limite est refusé en entier.
Ni la passerelle ni les connecteurs ne changent. La preuve est `system/init`, comme ailleurs (§ 3 quater).

**Les rôles.**

- **La définition d'un agent** porte son ou ses profils ; plusieurs profils s'additionnent (les « boîtes à outils » : Onyxia,
  cartographie, 3D). **Le projet** en donne la valeur par défaut. **Un lancement** peut réduire, jamais élargir.
- **Sans profil, rien ne change.** Retirer des outils est libre ; en ajouter au-delà de ce que permet le projet passe par
  « À valider » (classes de commandes existantes).
- Un profil ajouté en cours de conversation prend effet **au tour suivant** (l'empreinte relance avec `--resume`).

**Les lots.**

| Lot | Contenu | Point d'accroche | Zones |
|---|---|---|---|
| **A** | Profil sur la définition d'un agent, compilé en refus pour les agents lancés et planifiés ; `atelier_agent_creer` et `atelier_agent_modifier` le posent | `agents_lancement.lancer_l_agent`, `lancements` (`regles["deny"]`, déjà transmis au harnais), `commandes/agents.py`, un module de compilation | aucune protégée |
| **B** | Défaut du projet (`projet.json`), posé par `atelier_projet_creer` ; conversations code ; VS Code et terminal | `commandes/structure.py`, puis une jointure dans `harness.py` | protégée (`harness.py`) |
| **C** | Charger un profil en cours de conversation ; capacité du projet qui apporte le sien (déploiement : Onyxia) | commande `atelier_*` | à mesurer |
| **D** | Compositions dans le profil d'un agent code | après la correction de R1 (§ 16) | protégée |

**Limites.** C'est un cadrage, pas une barrière : tant qu'A1 et A2 sont ouverts (§ 16), un agent qui a `Bash` peut lire les
accès et appeler un connecteur sans passer par ses outils. Les noms d'outils de la passerelle et ceux que voit Claude Code
(`mcp__<serveur>__<outil>`) doivent être mis en correspondance : c'est le premier test du lot A.

**Lot A, réalisé le 22/12.** Le champ `profils` d'un agent est rangé côté Atelier (le Pilote le perdrait) ; la traduction
est dans `atelier/outils_d_agent.py`, appliquée à chaque tour d'un lancement. Un connecteur porte le nom du service de la
passerelle : la correspondance est directe. Les outils `gateway_*` du connecteur de l'Atelier sont retirés sauf si le profil
les donne, sans quoi `gateway_call_tool` appellerait n'importe quel service. Un profil supprimé ne laisse aucun connecteur.

**Lot B, réalisé le 23/12, sauf VS Code et le terminal.** Le profil du projet se choisit sur sa page ; il est rangé côté
Atelier (un agent écrit dans le dossier du projet) et seule la session de la personne le pose. La jointure est dans
`sessions.py` (conversations) et `lancements.py` (agents), sans toucher `harness.py` : les refus du projet et de l'agent
s'additionnent, les accords viennent des profils de l'agent s'il en a, de ceux du projet sinon.

Ce qui n'est pas couvert (lot A seul) : une conversation d'agent que la personne poursuit elle-même n'est pas limitée
tant que son projet n'a pas de profil ; un agent limité qui
garde `atelier_lancer_agent` peut lancer un agent sans profil ; le formulaire de la vue Agents n'a pas encore le champ ; la
preuve par `system/init` reste à faire sur le pod.

