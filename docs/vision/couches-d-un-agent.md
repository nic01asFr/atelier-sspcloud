# Ce que reçoit un agent, et comment l'Atelier le pilote : trois briques, cinq couches, un profil

> **État au 02/12/2026. Conception, rien n'est implémenté par ce document.** Elle articule ce qui existe :
> les outils, les profils d'outils, les profils d'agents, la mémoire, les consignes, les skills, les hooks,
> les contextes et les sessions. Elle s'appuie sur une lecture du code qui assemble un tour (`harness.py`
> et ses voisins) et sur `outils-profils-et-auto-evolution.md`, `kit-atelier.md`, `cadrage-des-agents.md` et
> `plan-de-finition.md` §0 bis. Elle complète [`atelier-par-domaine.md`](atelier-par-domaine.md).
>
> Marques : **[lu]** (code ou document, chemin cité), **[déduit]**, **[à vérifier sur le pod]**.
> `A/` = `atelier-src/mcp_gateway/atelier/`. Le dépôt de **wikichat n'est pas ici** : il est épinglé dans
> l'image. Ce qu'il pose (hooks de session, injection de la mémoire) n'est connu que par les documents.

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
| **Wikichat** (dépôt séparé) | la **mémoire**, la **coordination** (canaux, fils, courrier), le **Pilote** (agents planifiés et leurs déclencheurs), le registre des conversations | le serveur MCP `wikichat`, les hooks de session (`SessionStart`, `UserPromptSubmit`, `Stop`, `SessionEnd`) |
| **Atelier** (le reste) | la personne et ses projets, le panneau, les créations, « À valider », le journal, les préférences | rien de natif : il **compile** des choix simples vers les trois briques |

## 2 bis. Les trois types sur lesquels tout s'appuie : Code, Assistant, Agent

Tout ce qui parle dans l'Atelier est **une session de Claude Code, lancée par le même harnais** (`A/harness.py`,
`run_turn`). Ce qui les distingue n'est pas le moteur, c'est **qui prend l'initiative, qui répond aux
questions, et ce que chacun a le droit de faire**. Trois types, dans trois onglets de l'interface :

| Type | La personne le fait en disant… | Qui initie, qui répond | Où elle le voit |
|---|---|---|---|
| **Code** | « Je travaille sur ce projet avec un agent » | **elle** parle et **répond** aux permissions, en direct | l'onglet *Code* (projets et conversations), le panneau, VS Code, le terminal |
| **Assistant** | « Je demande à l'Atelier de faire ou d'organiser » | **elle** parle ; l'Assistant **pilote l'Atelier** et délègue | l'onglet *Assistant* (ou l'accueil) ; la voix et la visio lui sont destinées |
| **Agent** | « Je confie un travail qui tourne sans moi » | **l'Atelier** lance ; elle **valide après coup** | l'onglet *Agents*, « À valider », les notifications |

Autrement dit : **Code est interactif, Assistant est orchestrateur, Agent est autonome et borné.**

### Les droits, les outils et la configuration de chacun

D'après le code. **[lu]** sauf mention. « Non établi » veut dire que cette lecture ne l'a pas trouvé.

| | **Code** | **Assistant** | **Agent lancé** | **Agent planifié** | **Gardien** |
|---|---|---|---|---|---|
| **Type dans la fiche** | `kind=code` | `kind=assistant` | conversation de projet + un `lancement` | un trigger du Pilote de wikichat | exécuteur séparé, **sans modèle** |
| **Dossier** | le projet | `wikichat-memory/assistant/sessions/<id>/` | le projet, ou une **copie** sur branche `agent/…` | un projet système ou un projet | le dépôt de l'Atelier (réparations sur `gardien/…`) |
| **Profil d'outils** | `code` : 10 outils `atelier_*` (créations, montrer, ouvrir le navigateur, demander au lanceur, rappel, fiche), **bornés au projet** | `assistant` : 41 déclarés + méta-outils de la passerelle | celui de la conversation, **plus étroit** si `outils` est donné | liste fermée (défaut `Read`, `Glob`, `Grep`) | aucun outil de modèle |
| **Outils natifs** | tous sauf `WebSearch` | **19 refusés**, écriture limitée à `notes/` | tous, mais `deny` de `git push`, `merge`, `rebase`, `reset --hard`, `gh pr merge` | ceux de sa liste | — |
| **Connecteurs** | `atelier`, `chrome`, `github`, `wikichat`, `filesystem`, + les choisis ; Onyxia **seulement si** le projet déclare un `deploiement` | `atelier`, `chrome`, `wikichat`, **Onyxia complet** | copiés du projet | non établi | — |
| **Mode de permission** | conversation → projet → service (`acceptEdits`) | profil `assistant` | **hérite** du projet ; `bypass` seulement avec une définition persistée et un projet qui l'accorde | par définition | **jamais** de bypass |
| **Permission non accordée** | **elle attend la personne** (veille après 3 600 s, jamais refusée d'office) | idem | **refusée**, sauf si le lancement est **supervisé** : la demande revient alors au lanceur | non établi | — |
| **Peut lancer d'autres agents ?** | non directement (il **demande** au lanceur) | **oui** (`atelier_lancer_agent`, après aperçu et accord) | non | non | une réparation, sous plafond |
| **Peut accepter dans « À valider » ?** | non | **refuser oui, accepter jamais** | non | non | non |
| **Peut pousser ou fusionner ?** | selon les gardes du projet | non | **non** (trois ceintures) | non | **non** |
| **Consignes** | socle + `CLAUDE.md` du projet + contexte **généré** | `CLAUDE.md` et `atelier/*.md` **générés**, jamais saisis | la consigne du lancement (premier message) | sa consigne | — |
| **Mémoire** | wikichat (briefing et courrier au démarrage et à chaque message) | wikichat, plus « Ma mémoire » | wikichat, identité propre | wikichat | — |
| **Budget** | le service | le service (modèle et effort fixés par la décision A-1) | durée (15 min, 30 au plus), 100 par jour, 24 par origine, 3 simultanés | tours 1 à 100, 1 à 24 par jour, pause ≥ 60 s | plafonds et « homme mort » |
| **Naît** | à la demande de la personne | à la demande de la personne | sur **aperçu puis accord** | **désactivé** ; l'activer est réservé à la personne | déclaré dans `gardiens.json` |

### Ce que cela fonde

1. **Les trois profils de base existent déjà** : `code` et `assistant` sont dans le code ; **Agent** est une
   famille (lancé, planifié, gardien) dont les variantes plus étroites sont les profils nommés de
   `outils-profils-et-auto-evolution.md` §4 (`lecteur`, `mainteneur`, `local`…). Un nouveau profil est
   **toujours une restriction d'un de ces trois**.
2. **Les droits montent de gauche à droite en autonomie et descendent en pouvoir.** L'Assistant a le plus
   d'outils mais n'écrit presque nulle part et ne peut pas accepter ; l'agent a le moins de pouvoir et ne
   peut rien engager seul ; Code a la main sur son projet, sous le regard de la personne.
3. **Chaque type a sa manière de demander.** Code et Assistant attendent la personne ; un agent lancé dépose
   dans « À valider » et la prévient (notification). C'est cette différence, pas une option, qui décide si
   la personne doit être présente.
4. **Les passages entre types sont des gestes d'usage** : Assistant → Agent (« confier »), Code → Agent
   (« demander au lanceur »), Agent → Code (ouvrir la conversation du résultat), tout type → VS Code ou
   téléphone (même conversation, `--resume`). **Une personne ne devrait jamais avoir à choisir un « type »** :
   elle choisit une **intention**, et l'Atelier lui donne le bon type (§ 7 bis).
5. **La voix et la visio sont d'abord celles de l'Assistant.** Un agent lancé ne converse pas : il rend un résultat.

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

## 6. Un seul objet : le profil d'agent

### Ce qui est confus aujourd'hui

Trois choses s'appellent « profil » (`atelier-par-domaine.md` § 4.5) : le profil d'accès (`code`, `assistant`, déduit
du type de conversation), le profil de la passerelle (SQLite, composable) et le « profil d'agent » (qui ne sert
qu'à pré-remplir une liste d'outils). Et `outils-profils-et-auto-evolution.md` §4 propose des profils nommés
(`local`, `code`, `code-onyxia`, `lecteur`, `mainteneur`, `superviseur`) dont **aucun n'est livré**.

### La proposition

**Un profil est un fichier de données** (`profils/<nom>.json`, versionné dans le dépôt), qui se **compile** vers
les trois briques. Il a cinq sections, chacune lue par **une** brique :

| Section | Dit | Compilé vers | Brique |
|---|---|---|---|
| `reglages` | mode de permission, modèle, effort, `allow` et `deny`, variables | `--permission-mode`, `--model`, `--effort`, `--settings` | gestion de Claude Code |
| `outils` | l'ensemble d'outils de l'Atelier, les connecteurs, les natifs refusés, l'accès Onyxia | `--mcp-config`, profil côté passerelle, `deny` | passerelle |
| `memoire` | niveau de mémoire, canaux, identité | `?agent=`, `WIKICHAT_*`, hooks | wikichat |
| `consignes` | rôle et forme de réponse ; **le reste est généré depuis la configuration effective** | `CLAUDE.md`, `contexte.md` | gestion de Claude Code |
| `budget` | tours, par jour, pause, durée | plafonds du lancement, budget du Pilote | Atelier + wikichat |

**Trois niveaux de définition, du plus général au plus précis** (principe 2 d'`outils-profils-…`) : service → projet →
agent ou lancement. **Le plus précis ne peut que restreindre.**

**Un profil part toujours d'un des trois types** (§ 2 bis : Code, Assistant, Agent) et ne fait que le restreindre ou le
spécialiser. Il n'y a pas de quatrième type.

**Trois mots, un sens chacun** (à retenir) :
- **Profil** : la définition complète d'un rôle (ci-dessus).
- **Jeu d'outils** : la section `outils` d'un profil. C'est ce que la passerelle appelle aujourd'hui « profil ».
- **Parcours** : ce qu'une personne choisit au départ d'un projet. Il **compose** un profil par défaut, un gabarit,
  un affichage et une autonomie (`modes-et-personnalisation.md`).

L'**Autonomie** est un choix de la personne qui règle deux sections du profil : le mode de permission (`reglages`)
et le budget (`budget`).

### La règle « ce que l'agent croit = ce qu'il a »

Le contexte généré à chaque tour (`project_context.py`, appelé avant chaque tour) est **déjà** produit depuis la
configuration. Le profil l'étend : la liste d'outils annoncée à l'agent vient de la même source que celle que la
passerelle applique (`_outils_du_profil_code`). **[lu]** C'est ce qui évite qu'une consigne promette ce qu'une
frontière refuse.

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
| **Changer de profil** | `profil` de la fiche (**nouveau**) | entre dans l'empreinte → relance | tour suivant | **à construire** |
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
| Plus de prudence, ou plus d'autonomie | **Prudent · Équilibré · Autonome** | résumé du composeur (« Claude · Équilibré ▾ »), ou à la voix | mode de permission (et budget) | « c'est appliqué tout de suite » ; **monter** d'un niveau demande son accord |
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
> **Il travaille dans** le projet « Carte des parcelles », sur ce modèle, en mode Équilibré.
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
| Wikichat | une identité, un niveau de mémoire, un budget de Pilote, lus **dans le jeton** | **non établi** : le code est hors dépôt ; la porte REST n'authentifie pas (`outils-profils-…` § 3.F) |

Le contrat de wikichat est le moins connu : le **dépôt n'est pas ici**, son injection de la mémoire dans un tour
n'est pas lue dans l'Atelier, et ses hooks sont posés « à son démarrage ». Définir ce contrat suppose de lire
son dépôt (`nic01asFr/Wikichat`), ce que cette lecture n'a pas fait.

## 9. Lots, dans l'ordre

| Lot | Contenu | Zone | Pourquoi dans cet ordre |
|---|---|---|---|
| **Q1** | **« Ce que cet agent peut faire »** : une commande de **lecture** (`atelier_couches`) et une vue **en phrases** (§ 7 bis), tirées de la configuration effective ; la vue technique du § 3 reste pour l'affichage Expert | cadrée | rend tout lisible sans rien changer ; c'est le test de ce document |
| **Q1 bis** | La vue « Ce que cet agent peut faire » **adaptée à chaque type** (Code, Assistant, Agent) : mêmes phrases, mêmes mots, droits différents | cadrée | Q1 |
| **Q2** | Tests de caractérisation de l'assemblage d'un tour (les arguments, leur origine, l'empreinte) | cadrée (touche des tests de zone protégée) | fige l'existant avant de le changer |
| **Q3** | Champ `profil` sur la fiche et sur `projet.json`, dans l'empreinte | **protégée** (`harness.py`, `commandes/profils.py`) | le geste « changer de profil » |
| **Q4** | Profils nommés en données : `code`, `lecteur`, `local`, puis `code-onyxia`, `mainteneur`, `superviseur` | **protégée** | `outils-profils-…` § 4 |
| **Q5** | Un vocabulaire (profil, jeu d'outils, parcours) appliqué au code, aux docs et à l'écran | cadrée | lève les trois sens de « profil » |
| **Q6** | `atelier_conversation_regler` : un point d'entrée, des classes, une ligne de journal | **protégée** | un seul geste pour tout opérer |
| **Q7** | Kit K1 et K2 : les quatre commandes, le journal d'outils, la garde d'édition (`kit-atelier.md`) | cadrée | donne enfin des skills et des hooks livrés |
| **Q8** | Jeton par conversation à la place de la clé propriétaire (passerelle, puis wikichat) | **protégée** | précondition de la voix et des canaux |

Q1 et Q2 peuvent partir **sans aucune décision** : ils ne changent rien au comportement.

## 10. Questions pour la personne

1. **Profil = fichier de données dans le dépôt** (`profils/<nom>.json`), ou dans le dossier de l'instance
   (`~/work/.atelier-etat/`) pour qu'une personne puisse en ajouter sans passer par le dépôt ?
2. **Changer de profil en cours de conversation** : seulement vers plus étroit (libre), ou aussi vers plus large
   (« À valider ») ?
3. **Le contrat de wikichat** : voulez-vous que j'ouvre son dépôt pour le définir, avant Q3 ?
4. **Les sous-agents** (`relecteur`, `verificateur`) : à livrer avec le kit, ou après l'essai d'héritage MCP, non mesuré ?
5. **Q1 d'abord ?** C'est le plus petit pas, et il vous donne une vue en phrases pour juger tout le reste.
6. **Les trois niveaux d'autonomie** (§ 7 bis) : Prudent · Équilibré · Autonome vous parlent-ils, ou préférez-vous d'autres mots ?

## 11. Ce que ce document ne dit pas

- Il ne lit pas le dépôt de wikichat : tout ce qui le concerne vient des documents de l'Atelier.
- L'arbitrage exact des `allow` et `deny` entre `--settings`, projet et global, et le poids des `CLAUDE.md`
  dans le contexte du modèle, restent **à vérifier sur le pod**.
- L'effet de `--strict-mcp-config` sur les sous-agents est « non mesuré » (`kit-atelier.md`).
- Rien n'a été essayé avec de vraies personnes.
