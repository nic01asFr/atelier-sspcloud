# Ce que reçoit un agent, et comment l'Atelier le pilote : trois briques, cinq couches, un profil

> **État au 02/12/2026. Conception, rien n'est implémenté par ce document.** Elle articule ce qui existe :
> les outils, les profils d'outils, les profils d'agents, la mémoire, les consignes, les skills, les hooks,
> les contextes et les sessions. Elle s'appuie sur une lecture du code qui assemble un tour (`harness.py`
> et ses voisins) et sur `outils-profils-et-auto-evolution.md`, `kit-atelier.md`, `cadrage-des-agents.md` et
> `plan-de-finition.md` §0 bis. Elle complète [`atelier-par-domaine.md`](atelier-par-domaine.md).
>
> **À lire avec [`rapprochement-avec-l-existant.md`](rapprochement-avec-l-existant.md)** : ce document a été écrit avant
> d'avoir relu `acteurs-et-acces.md`, `cible.md` §1.4 et `outils-profils-…` §4, qui posent déjà les acteurs, les cas, les
> préréglages et les rôles nommés. Quand un nom ou une structure y figure, **celui-là fait foi**.
>
> Marques : **[lu]** (code ou document, chemin cité), **[déduit]**, **[à vérifier sur le pod]**.
> `A/` = `atelier-src/mcp_gateway/atelier/`. Le dépôt de **wikichat n'est pas ici** : il est épinglé dans l'image, et **a été lu
> le 02/12 au commit épinglé** (`818e940`). Ses chemins sont notés `W/` dans ce document ; ses données sont sous `~/.wikichat/`.

## 1. Le principe, en quatre phrases

1. **Trois briques de base** possèdent chacune un morceau de ce que reçoit un agent : la **gestion de Claude
   Code** (le harnais), la **passerelle**, **wikichat**. L'Atelier est la couche qui les pilote et les présente à
   une personne ; il ne réimplémente pas ce qu'elles font.
2. **Un agent = un profil (qui il est) + un contexte (où il est) + un budget (combien il peut).** Le profil est
   une donnée ; le contexte est généré ; le budget est borné.
3. **Chaque réglage a un propriétaire et un seul mécanisme natif.** L'Atelier n'écrit du code que pour ce que
   le natif ne fait pas (principe 2 ter du registre, `plan-de-finition.md` §0 bis).
4. **On part toujours de la personne.** Tout ce qui suit est invisible, sauf ce qu'elle peut comprendre et
   décider ; ce qu'elle décide s'exprime en un mot simple, avec un défaut sûr, une conséquence dite avant l'acte
   et un retour en un geste (§ 7 bis). Une couche qu'une personne ne peut pas évaluer est **générée, pas
   demandée**.

## 2. Qui possède quoi

| Brique | Elle possède | Mécanismes natifs qu'elle porte |
|---|---|---|
| **Gestion de Claude Code** (`A/harness.py`, `claude_home.py`, `modes_permission.py`, `sessions.py`) | le cycle d'un tour, ses arguments, les permissions et leurs modes, le modèle et l'effort, les hooks, la reprise (`--resume`), la chaîne des `CLAUDE.md`, les commandes, skills et sous-agents du CLI | `--settings`, `--permission-mode`, `--model`, `--effort`, `--resume`, `~/.claude/settings.json`, `CLAUDE.md` |
| **Passerelle** (`A/mcp_endpoint.py`, `commandes/profils.py`, `mcp_sync.py`, `MG/`) | les connecteurs et leur pool, ce que chaque profil d'outils donne, les compositions et leurs pauses `elicit`, les secrets par référence, les commandes `atelier_*` | `--mcp-config` avec `--strict-mcp-config`, en-têtes `X-Atelier-*` |
| **Wikichat** (dépôt séparé, **lu au commit épinglé `818e940`**) | **53 outils MCP**, la **mémoire** (fiches de conversation, mémoire de la personne, connaissance, sous `~/.wikichat/`), la **coordination** (canaux, fils, courrier), le **Pilote** (triggers cron qui lancent des sessions, routines, file d'approbation), le registre de projets | le serveur MCP `wikichat` (profils `code` : 26 outils, `assistant` : 10), le script de hooks unique `scripts/wikichat-hook.mjs` (`SessionStart`, `UserPromptSubmit`, `Stop`, `SessionEnd`, guetteur) |
| **Atelier** (le reste) | la personne et ses projets, le panneau, les créations, « À valider », le journal, les préférences | rien de natif : il **compile** des choix simples vers les trois briques |

## 2 bis. Code, Assistant, Agent : un regroupement d'usage des acteurs qui existent déjà

« Code », « Assistant » et « Agent » sont les trois entrées que la personne voit (trois onglets). Ils **ne redéfinissent
pas** les acteurs : ils les regroupent. **La source de vérité est [`acteurs-et-acces.md`](acteurs-et-acces.md)** (dix
acteurs, accès par service, caractéristiques de chaque rôle, relevé du 16/10), complétée par [`cible.md`](cible.md) §1.4
(les cas A à F) et `cadrage-des-agents.md` §2.1 (les espaces par type).

| Ce que la personne voit | Acteur(s) documenté(s) (`acteurs-et-acces.md` §1) | Cas (`cible.md` §1.4) | En une phrase |
|---|---|---|---|
| **Code** | n° 3 *agent de projet* (`kind=code`, profil `code`) ; n° 7 sous-agent natif | A, B | interactif : la personne parle et répond |
| **Assistant** | n° 2 (`kind=assistant`, profil `assistant`) | C | orchestrateur : il pilote l'Atelier et délègue |
| **Agent** | n° 4 *agent lancé*, n° 5 *agent déclaré (Pilote)*, n° 6 *réparateur* ; le n° 8 *gardien* est du code sans modèle, dans la même vue | D, E, F | autonome et borné : la personne valide après coup |

**Les droits, les outils et les accès de chaque rôle ne sont pas recopiés ici** : `acteurs-et-acces.md` §3 et §4 font foi.
Les chiffres divergent d'un document à l'autre (l'Assistant a « 41 outils déclarés » dans `outils-profils-…` §2 et « 52 outils
(43 + 7) » dans `acteurs-et-acces.md` §8) : **on relit à la source**.

Ce que la lecture du code d'aujourd'hui confirme, sans rien redéfinir **[lu]** : le profil se déduit du type de conversation
(`profil_effectif`) ; une permission non accordée à un agent lancé est refusée, sauf s'il est supervisé (la demande revient
alors au lanceur) ; l'activation d'un agent planifié est réservée à la personne ; l'Assistant peut refuser dans « À valider »
mais pas accepter ; un agent sur branche ne pousse ni ne fusionne.

**Le passage d'un type à l'autre est un geste d'usage** : Assistant → Agent (« confier »), Code → Agent (« demander au
lanceur »), Agent → Code (ouvrir la conversation du résultat), tout type → VS Code ou téléphone (même conversation, `--resume`).
Une personne ne choisit pas un « type » : elle choisit une **intention**, qui désigne un cas et un gabarit existants (§ 7 bis).

## 3. Ce qu'un tour reçoit réellement

D'après le code (`A/harness.py`, `run_turn`). **[lu]**

| Couche | Brique | Mécanisme | Écrit par | Modifiable par la personne |
|---|---|---|---|---|
| **Consignes** : socle | CC | `CLAUDE.md` parent (`~/work/projects/`) | **généré** (`socle.py` depuis `consignes/socle.md`) | non : écrasé, copie datée gardée |
| **Consignes** : projet | CC | `CLAUDE.md` du projet | **saisi** (gabarit initial, puis la personne ou un agent) | oui, librement |
| **Consignes** : contexte | CC | `.atelier/contexte.md` ou section `atelier:contexte` | **généré à chaque tour** (`project_context.py`) | non : réécrit |
| **Consignes** : Assistant | CC | `CLAUDE.md` + imports `@atelier/*.md` | **généré** (`assistant.py`), jamais saisi | seulement par « À valider » |
| **Consigne de lancement** | CC | premier message du tour | saisi par la personne ou l'agent lanceur | oui, au lancement |
| **Réglages et permissions** | CC | `--settings` : `allow`, `deny`, `env` | généré : règles accordées, refus imposés (WebSearch, `.secrets`, branches) | via les accords et le mode |
| **Mode de permission** | CC | `--permission-mode` | conversation → projet → service (`mode_resolu`) | oui, dans l'interface |
| **Modèle, effort** | CC | `--model`, `--effort` | la fiche de la conversation | oui |
| **Outils MCP** | passerelle | `--mcp-config` + `--strict-mcp-config` | **généré** (`mcp_sync.materialize_session_mcp`) | par le choix des connecteurs |
| **Profil d'outils** | passerelle | côté serveur, d'après la fiche de la conversation | **déduit** du type (`code` ou `assistant`) | non : fixé par le code |
| **Hooks** | CC | `~/.claude/settings.json` **global** | posés par l'Atelier (`garde_bash`, `garde_navigation`) et par wikichat | non, hors du code |
| **Skills, commandes, sous-agents** | CC | `~/.claude/{skills,commands}` | **rien n'est livré par l'Atelier** | à la main |
| **Mémoire** | wikichat | MCP `wikichat` + hooks de session | wikichat | « Ma mémoire », « À valider » |
| **Identité** | CC + passerelle | `ATELIER_SESSION`, `WIKICHAT_AGENT`, en-têtes `X-Atelier-*` | généré | non |

**Trois constats sur ce tableau**
- **Les outils natifs de Claude Code ne sont restreints par aucun argument** (pas de `--tools` ni de
  `--allowedTools` dans `harness.py`) : seuls les `allow` et `deny` de `--settings` les touchent. **[lu]**
- **Les hooks sont globaux** : aucun hook n'est passé par `--settings` ni posé par projet. Un tour de l'Atelier
  dépend donc du `~/.claude/settings.json` du pod pour ses gardes, qui n'y sont posées que si le service des
  gardiens a tourné. **[lu, déduit]**
- **L'Atelier ne livre ni commande, ni skill, ni sous-agent** (`kit-atelier.md` §1) ; les sous-agents ne sont
  même pas dans la liste de synchronisation (`_SYNC_DIRS` de `claude_home.py`). **[lu]**

## 4. Qui l'emporte en cas de conflit

Ce que le code tranche, du plus fort au plus faible. **[lu]**
1. Un **`deny` de `--settings`** l'emporte sur tout mode, bypass compris : refus sur branche, WebSearch, lecture
   de `.secrets`, `deny` de l'Assistant.
2. **`--settings` prime sur `~/.claude/settings.json` pour `env`** (mesuré sur le pod).
3. **Le mode** : choix de la conversation, puis projet (`settings.local.json`), puis défaut du service (`acceptEdits`).
4. **Le fichier MCP effectif** : `--strict-mcp-config` fait que le `.mcp.json` du dossier et `~/.claude.json`
   **ne comptent pas** pour un tour de l'Atelier (ils servent à VS Code et au terminal).

Ce que le code **ne tranche pas** : l'arbitrage exact entre `--settings`, les réglages du projet et le global pour
les `allow` et `deny` ; l'ordre de poids des `CLAUDE.md` dans le contexte du modèle. **[à vérifier sur le pod]**

## 5. Ce qui est dit deux ou trois fois

À ranger avant d'ajouter une couche, parce que chaque doublon est un endroit où deux valeurs peuvent diverger. **[lu]**

| Quoi | Où c'est dit | Risque |
|---|---|---|
| **Le mode de permission** | `--permission-mode`, `settings.local.json:defaultMode`, le magasin de VS Code | un défaut posé à la liaison du projet contredit un choix de service ultérieur **[déduit]** |
| **L'effort** | `--effort`, `CLAUDE_CODE_EFFORT_LEVEL`, `effortLevel` du fichier global | trois sources |
| **L'identité wikichat** | `?agent=` dans l'URL, `WIKICHAT_AGENT` dans l'environnement | deux écritures |
| **L'outillage `atelier_*`** | `consignes/socle.md` et `bloc_contexte` | le socle renvoie au contexte comme « faisant foi » |
| **Les connecteurs** | `.mcp.json` du dossier et le fichier effectif | même source, résolution de variables différente |
| **Les gardes d'un agent sur branche** | `deny` du CLI, `core.hooksPath` et `pushInsteadOf` de git, vérification de fin de tour | trois ceintures qui se recoupent, voulues |

## 6. Les profils : ce qui est déjà posé, et ce que ce document ajoute

**Ce qui existe et fait foi**
- **Un préréglage est un fichier** (profil de projet, définition d'agent), versionné, que l'Atelier compile vers les mécanismes
  natifs ; tableau cas A à F × services (dossier, wikichat, passerelle et outils, navigateur, créations, Onyxia, mémoire,
  garde, budget, envoi externe) : `cible.md` §1.4. Aujourd'hui seuls A et C existent (les profils `code` et `assistant`).
- **Les profils nommés** (`local`, `code`, `code-onyxia`, `lecteur`, `mainteneur`, `superviseur`), choisis par
  `.atelier/projet.json › profil`, avec `outils` qui ne font que restreindre : `outils-profils-et-auto-evolution.md` §4.
- **Les rôles nommés des agents lancés** (lecteur, rédacteur, déployeur, automate, réparateur), la matrice acteur × service ×
  niveau et les capacités courtes : `acteurs-et-acces.md` §8.
- **Les trois sens du mot « profil »** (profil d'accès, profil de la passerelle, profil wikichat) : déjà relevés par
  `acteurs-et-acces.md` §1.
- **Trois niveaux de définition** (service → projet → agent ou lancement) ; le plus précis **ne fait que restreindre**.

**Ce que ce document n'invente pas** : pas de nouveau format de profil, pas de nouveau lieu de stockage (les profils
personnels de la passerelle existent déjà : `MG/profiles.py`, table `user_profiles`).

**Ce qu'il ajoute : trois points seulement**
1. **Le champ de profil doit entrer dans l'empreinte du harnais** (§ 7) : sans cela, un profil changé ne relance pas le
   processus gardé. C'est la condition pour que `projet.json › profil`, déjà proposé, s'applique à la conversation en cours
   sans la perdre.
2. **Ce que le préréglage d'un cas ne dit pas encore** : la perception d'une séance en visio et le niveau de parole
   (`modes-et-personnalisation.md` § 5 bis).
3. **La règle « ce que l'agent croit = ce qu'il a »** est déjà le principe 4 d'`outils-profils-…` ; `bloc_contexte`
   (`project_context.py`) la tient pour les outils. On la généralise aux limites et au budget, et on la **rend à la personne**
   dans « Ce que cet agent peut faire » (§ 7 bis), avec la même source.

## 7. Opérer : les gestes, et quand ils s'appliquent

Le mécanisme existe. **[lu]** Une conversation porte sa configuration dans sa fiche (`SessionRecord` : modèle,
mode, effort, connecteurs propres, dossier, type). Le harnais calcule une **empreinte** de ce qui configure le
processus (dossier, modèle, mode, effort, agent, **contenu** du fichier de connecteurs, secrets du projet) : quand
elle change, le processus gardé est éteint et **le tour suivant le relance avec `--resume`**. La conversation
continue, rien n'est perdu. Le mode peut même changer en plein tour (`set_permission_mode`).

| Geste | Champ écrit | Effet | S'applique | État |
|---|---|---|---|---|
| Changer de modèle ou d'effort | fiche de la conversation | relance avec `--resume` | tour suivant | **existe** |
| Changer l'autonomie (mode) | fiche, ou défaut du projet | `set_permission_mode` en plein tour, sinon relance | **immédiat** en plein tour | **existe** |
| Brancher ou débrancher un connecteur | `connecteurs-choisis.json` / fiche | contenu du fichier MCP dans l'empreinte → relance | tour suivant | **existe** |
| Changer de contexte (projet, vue du panneau) | contexte regénéré | `ecrire_contexte` à chaque tour | tour suivant | **existe** |
| Lancer un agent | `atelier_lancer_agent` | un lancement borné | immédiat | **existe** |
| Créer, activer un agent planifié | `atelier_agent_*` (activer : réservé) | trigger du Pilote | à l'activation | **existe** |
| **Changer de profil** | `profil` de la fiche ; `projet.json › profil` est **déjà proposé** (`outils-profils-…` §4) | doit **entrer dans l'empreinte** → relance | tour suivant | **à construire** |
| **Choisir un profil à un lancement** | `profil` du lancement (**nouveau**) | fichier MCP et `deny` propres au lancement | au lancement | **à construire** |
| **Reprendre sur un autre canal** | même identifiant, avec verrou | `--resume` | à l'ouverture | verrou **à construire** (lot 3 septies) |
| **Monter le niveau de parole** en visio | `niveau_de_parole` de la fiche (**nouveau**) | consigne et outils de parole | tour suivant | **à construire** |

**Règles communes à tous ces gestes**
1. **Un changement agit au tour suivant, jamais en arrière.** Ce qui est déjà écrit l'a été sous l'ancienne
   configuration (`sessions.py`). Seul le mode se change en plein tour.
2. **Resserrer est libre, élargir est engageant** (« À valider »). Passer à un profil plus étroit est réversible ;
   passer à un profil plus large, ou activer un agent, ne l'est pas.
3. **Une ligne au journal** par changement (qui, quoi, avant, après), sans secret.
4. **Un seul point d'entrée** : une commande `atelier_conversation_regler` (nom proposé), qui écrit ces champs avec
   leur classe. Aujourd'hui l'interface passe par `PATCH /v1/sessions/{id}` et une commande par réglage.

**Une limite à tenir pour le profil.** Le type de conversation (`code` ou `assistant`) fixe aujourd'hui le profil et
l'en-tête envoyé à la passerelle. Changer de profil **à l'intérieur** d'une conversation se limite d'abord aux
variantes du profil `code` (par exemple `code` → `lecteur` pour travailler en lecture seule) ; passer de `code` à
`assistant` reste une autre conversation.

## 7 bis. Du point de vue de la personne

**La règle.** Les couches des § 3 à 7 ne sont **pas** des écrans. Le socle, les hooks, l'empreinte, les
arguments du CLI : la personne ne les voit pas, ne les règle pas, n'a pas à les comprendre. Elle voit des
**intentions** (ce qu'elle veut faire), des **niveaux** (jusqu'où l'agent agit seul) et des **conséquences**
(ce qui va se passer). Une seule vue rend le reste lisible en cas de doute : « Ce que cet agent peut faire ».

### Ce qu'elle veut, ce qu'elle voit, ce qui se passe

| Elle veut… | Elle voit et choisit | Où | Ce qui se passe derrière | Elle sait que… |
|---|---|---|---|---|
| Plus de prudence, ou plus d'autonomie | **les modes du composeur, tels qu'ils sont libellés** : Plan · ne modifie rien · Demande · chaque geste · Édite · demande le reste · Sans garde-fou (audit G14) | liste du composeur (que le lot B résume en une pastille), ou à la voix | mode de permission (`modes_permission.py`), et budget pour un agent | « c'est appliqué tout de suite » ; **monter** d'un niveau demande son accord |
| Que l'agent ne fasse que lire | **Lecture seule** | même menu | profil `lecteur` | « au prochain message », réversible |
| Qu'il utilise un service | une liste de services **nommés par ce qu'ils font** (« Cartes », « Mon dépôt GitHub »), avec une case | « + » du composeur, Réglages | connecteurs choisis | « au prochain message » |
| Savoir ce qu'il peut faire | **« Ce que cet agent peut faire »** (voir ci-dessous) | lien sous le composeur, dans le fil | `atelier_couches` rendu en phrases | exact, car généré de la configuration réelle |
| Confier un travail en tâche de fond | **« Confier à un agent »** : ce qu'il fera, pour combien de temps, ce qu'il ne touchera pas ; boutons *Lancer* et *Annuler* | le fil, « À valider » | `atelier_lancer_agent` : aperçu, puis accord | le résultat arrive dans « À valider », avec une notification |
| Continuer ailleurs (téléphone, voix) | **la même conversation**, avec une pastille « continuée sur téléphone » | PWA, voix | `--resume`, même identifiant | « c'est le même fil » |
| Régler la parole en visio | **Écoute · Répond si je l'appelle · Participe** | pastille de la visio | niveau de parole de la fiche | monter d'un niveau demande son accord |

### Pour chaque type, une phrase d'usage

- **Code** : « *Je travaille avec lui sur ce projet.* » Il me demande mon accord, je vois ce qu'il fabrique à côté.
- **Assistant** : « *Je lui dis ce que je veux, il s'occupe de l'Atelier.* » Il organise, propose et confie ; il ne décide pas à ma place.
- **Agent** : « *Je lui confie un travail et je reviens.* » Il me prévient quand il a fini ou qu'il attend, et je valide.

La personne n'a pas à connaître ces mots : l'accueil lui propose des **intentions** (« Faire une carte », « Surveiller un
sujet », « Travailler sur mon dépôt »), qui ouvrent le bon type avec le bon profil.

### « Ce que cet agent peut faire », en phrases

Cette vue est le bout visible de `atelier_couches`. Elle ne montre ni profil, ni hook, ni MCP, ni empreinte :

> **Il peut** lire et modifier les fichiers de ce projet, fabriquer et montrer des pages, chercher sur le web.
> **Il ne peut pas** publier ni supprimer sans votre accord, ni toucher à vos mots de passe.
> **Il se souvient** de ce que vous lui avez demandé de retenir (Ma mémoire).
> **Il travaille dans** le projet « Carte des parcelles », sur ce modèle, en mode « Édite : demande le reste ».
> **Il s'arrête** après 40 échanges. *[Voir les détails]*

Le bouton « Voir les détails » ouvre la vue technique, réservée à l'affichage Expert. **Chaque phrase est tirée de la
configuration effective** (principe 4 d'`outils-profils-…`) : ce que l'écran promet est ce que l'agent a.

### Les huit règles d'interaction, valables dans tous les cas

1. **Un défaut sûr.** Une personne qui n'a rien choisi a un agent utile et prudent. On ne pose pas une question
   dont la réponse n'importe pas.
2. **Un mot par choix**, les mots du lexique S2 ; « profil », « MCP », « hook », « empreinte » ne paraissent qu'en Expert.
3. **La conséquence avant l'acte quand il engage** (un aperçu, puis son accord) ; **après l'acte quand il est
   réversible** (un « Annuler » en un geste, que `atelier_annuler` permet déjà).
4. **Un changement dit quand il agit** : « tout de suite », ou « au prochain message ». Jamais en arrière (§ 7).
5. **Ce que l'agent demande** (une permission, une question, une étape `elicit`) est **une carte courte avec des
   boutons**, pas un champ libre quand deux ou trois choix suffisent. La **même carte** vaut sur l'écran, dans la
   notification et à la voix (lue, avec la réponse dite ou touchée).
6. **Une erreur dit quoi faire ensuite** (principe 6 d'`outils-profils-…`).
7. **Le même geste sur chaque surface** : écran, téléphone, voix, messagerie. Ce qui vient d'un canal externe reste
   **à autorité limitée** et ne confirme jamais une action engageante.
8. **Rien ne se règle seul en silence.** Tout changement de configuration laisse une ligne lisible dans « Ce qui
   s'est passé » (le journal, en mots).

### Ce que cela change dans les lots

Chaque lot du § 9 a, dans sa description de PR, **une ligne « Ce que la personne voit »**, ou « rien : invisible
pour la personne ». Un changement qu'une personne ne peut ni comprendre ni défaire n'est pas terminé.

## 8. Ce que chaque brique doit promettre

Pour que le profil se compile sans surprise, un contrat par brique, testable des deux côtés. **[déduit]**

| Brique | Elle promet | Aujourd'hui |
|---|---|---|
| Gestion de Claude Code | un champ de la fiche donne un argument ou une variable, **et entre dans l'empreinte** ; rien n'est appliqué qui ne soit lisible dans la fiche | vrai pour le modèle, le mode, l'effort, les connecteurs ; **pas pour un profil** |
| Passerelle | un profil donne **exactement** une liste d'outils, vérifiée par un **jeton par conversation** et non par un en-tête que l'agent peut omettre | **faux** : la clé propriétaire est lisible par les agents (limite écrite dans `commandes/profils.py`) |
| Wikichat | une identité, un niveau de mémoire, un budget de Pilote, lus **dans le jeton** | **lu le 02/12** : l'identité se règle par `?agent=` ou un jeton lié à un nom ; la porte REST et SSE **n'authentifie pas** (garde `Host` seulement) ; sans profil, **53 outils** ; D-86 |

**Le contrat de wikichat est maintenant lu** (dépôt cloné au commit épinglé `818e940`). L'injection dans un tour se fait par son
script de hooks unique (2 500 caractères au démarrage, 2 000 par message, 3 000 à l'arrêt), qui identifie la session par
`WIKICHAT_AGENT`, puis la conversation connue, puis `<slug>-<ATELIER_SESSION[:6]>`. Il envoie une requête HTTP locale **sans jeton**.
Le contrat est bidirectionnel (voir `rapprochement-avec-l-existant.md` § 4 bis). **Trois constats de sécurité sont consignés en D-86** :
ce sont les premiers à traiter avant de donner à un agent de nouvelles capacités.

## 9. Lots, dans l'ordre

| Lot | Contenu | Zone | Pourquoi dans cet ordre |
|---|---|---|---|
| **Q1** | **« Ce que cet agent peut faire »** : une vue **en phrases** (§ 7 bis) qui **réutilise `bloc_contexte`** comme source (le texte que l'agent reçoit déjà), avec la vue technique du § 3 pour l'affichage Expert ; une commande de lecture seulement si la vue en a besoin | cadrée | rend tout lisible sans rien changer ; c'est le test de ce document |
| **Q1 bis** | La vue « Ce que cet agent peut faire » **adaptée à chaque type** (Code, Assistant, Agent) : mêmes phrases, mêmes mots, droits différents | cadrée | Q1 |
| **Q2** | Tests de caractérisation de l'assemblage d'un tour (les arguments, leur origine, l'empreinte) | cadrée (touche des tests de zone protégée) | fige l'existant avant de le changer |
| **Q3** | Le champ de profil **dans l'empreinte** du harnais (le champ `projet.json › profil` est déjà proposé : lot 3 de `plan-de-finition.md`) | **protégée** (`harness.py`, `commandes/profils.py`) | le geste « changer de profil » |
| **Q4** | **Renvoi** : profils nommés = lot 3 de `plan-de-finition.md` et `outils-profils-…` § 4 ; rôles nommés des agents lancés = `acteurs-et-acces.md` § 8 | **protégée** | rien à redéfinir ici |
| **Q5** | Lever les trois sens de « profil » déjà relevés (`acteurs-et-acces.md` § 1) : **décision à prendre** sur le renommage de « profil de la passerelle » | cadrée | question ouverte, pas une décision |
| **Q6** | *(retiré)* `PATCH /v1/sessions/{id}`, `/v1/projets/{slug}/mode` et `atelier_projet_modifier` existent ; à reconsidérer si un geste unique manque vraiment | — | — |
| **Q7** | **Renvoi** : kit K1 et K2 (`kit-atelier.md`) | cadrée | déjà spécifié |
| **Q8** | **Renvoi** : capacités courtes par conversation (`acteurs-et-acces.md` § 8, principe 3 ; lots 1 et 2 bis) | **protégée** | précondition de la voix et des canaux |

Q1 et Q2 peuvent partir **sans aucune décision** : ils ne changent rien au comportement.

## 10. Questions pour la personne

1. **Les préréglages** (`cible.md` §1.4) : dans le dépôt, ou dans le dossier de l'instance (`~/work/.atelier-etat/`) pour qu'une
   personne puisse en ajouter sans passer par le dépôt ? (Les profils personnels de la passerelle existent déjà en base.)
2. **Changer de profil en cours de conversation** : seulement vers plus étroit (libre), ou aussi vers plus large
   (« À valider ») ?
3. **Les constats D-86** (un agent peut déclencher un trigger désactivé ; le Pilote accepte un `permission_mode` brut sur une porte sans authentification) : à traiter **avant** Q3 et Q8 ? C'est un changement dans le dépôt de wikichat, que cette session ne peut pas pousser.
4. **Les sous-agents** (`relecteur`, `verificateur`) : à livrer avec le kit, ou après l'essai d'héritage MCP, non mesuré ?
5. **Q1 d'abord ?** C'est le plus petit pas, et il vous donne une vue en phrases pour juger tout le reste.
6. **Les libellés des modes du composeur** (« Plan · ne modifie rien », « Demande · chaque geste », « Édite · demande le reste », « Sans garde-fou », posés par l'audit G14) suffisent-ils à une personne qui n'a jamais codé, ou faut-il une phrase de plus ?

## 11. Ce que ce document ne dit pas

- Le dépôt de wikichat a été lu **par un agent d'exploration, au commit épinglé** ; j'ai vérifié moi-même `fireTrigger` et la création
  du Pilote, pas le reste. Ses affirmations sur les docs de wikichat (délai de 20 s, mesures de latence des hooks) ne sont pas revérifiées.
- L'arbitrage exact des `allow` et `deny` entre `--settings`, projet et global, et le poids des `CLAUDE.md`
  dans le contexte du modèle, restent **à vérifier sur le pod**.
- L'effet de `--strict-mcp-config` sur les sous-agents est « non mesuré » (`kit-atelier.md`).
- Rien n'a été essayé avec de vraies personnes.
