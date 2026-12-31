# Fonctionnalités de l'Atelier : guide de référence

État au 26/09/2026 : vagues 1 à 3 et leurs correctifs, reprise de l'interface (v4) comprise. Ce guide dit, pour
chaque fonctionnalité, à quoi elle sert, comment s'en servir (la personne, dans l'interface ; un
agent, par quel outil et avec quel profil), ce qu'elle ne fait pas, où est le code et où est la
doc détaillée. Il a été vérifié contre le code ; quand un document plus ancien le contredit,
c'est le code (et ce guide) qui fait foi.

Les noms de vues cités (Code, Assistant, Connecteurs, Agents, À valider, Journal, Ma mémoire)
sont ceux de l'interface actuelle. Ils sont **susceptibles d'évoluer** : une reprise de
l'interface est en cours. Ce guide décrit les usages, pas la mise en page.

Statuts employés :

- **en service** : déployé et vérifié en réel sur le pod ;
- **intégré** : dans `main`, testé par la suite, essayé sur le pod, avec des points encore non
  vérifiés en réel (listés dans la doc de la brique) ;
- **pas fait** : prévu par la vision (`docs/vision/`), absent du code.

Pour un agent, la version courte et opérationnelle de ce guide est le socle des consignes,
[`atelier-src/mcp_gateway/atelier/consignes/socle.md`](../atelier-src/mcp_gateway/atelier/consignes/socle.md).

---

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Projets et conversations](#2-projets-et-conversations)
3. [Profils d'accès](#3-profils-daccès)
4. [L'Assistant](#4-lassistant)
5. [Commandes de l'Atelier](#5-commandes-de-latelier)
6. [« À valider », journal, annulation, veille et notifications](#6--à-valider--journal-annulation)
7. [Créations, panneau, bureaux](#7-créations-panneau-bureaux)
8. [Le navigateur de l'agent](#8-le-navigateur-de-lagent)
9. [Connecteurs et passerelle MCP](#9-connecteurs-et-passerelle-mcp)
10. [wikichat](#10-wikichat)
11. [Mémoire](#11-mémoire)
12. [Gardiens et réparateurs](#12-gardiens-et-réparateurs)
13. [Onyxia et déploiement d'un projet](#13-onyxia-et-déploiement-dun-projet)
14. [Vérificateur de cohérence](#14-vérificateur-de-cohérence)
15. [Voix](#15-voix)
16. [Combinaisons d'usage](#16-combinaisons-dusage)
17. [Ce qui n'existe pas encore](#17-ce-qui-nexiste-pas-encore)
18. [Repères : processus, ports, scripts](#18-repères--processus-ports-scripts)

---

## 1. Vue d'ensemble

L'Atelier fait travailler Claude Code sur un pod SSPCloud, un pod par personne. Deux maisons
se partagent le travail (`docs/vision/architecture-transverse.md` §0) :

- **l'Atelier** tient l'état opérationnel : conversations et tours, connecteurs et secrets par
  référence, créations servies, navigateur, commandes, journal, « À valider », interface ;
- **wikichat** tient la connaissance et la coordination : registre des projets, cartographie,
  connaissance, mémoire, messagerie entre agents, agents planifiés et automates.

Chacun lit l'autre par API, aucun ne recopie les données de l'autre.

**Les acteurs** :

| Acteur | Qui | Profil |
|---|---|---|
| Personne | la propriétaire du pod | l'interface ; seule à accepter, activer, accorder, publier |
| Assistant | les conversations de son dossier (`~/work/wikichat-memory`) | `assistant` |
| Assistant d'un projet | la conversation ouverte pour un projet, dans `~/work/assistants/<projet>` | `assistant_projet` |
| Agent code | toute autre conversation d'un projet | `code` |
| Agent lancé | un agent démarré par l'Atelier pour wikichat, un gardien ou l'Assistant | `code`, avec plafonds |
| Gardien | contrôles en code, sans modèle, dans un processus à part | aucun outil de modèle |
| Application | une création en mode serveur | ce que déclare son `artefact.json` |

**Les vues de l'interface** (port 8787 du service Onyxia) :

| Vue | Ce qu'on y fait |
|---|---|
| Code | les conversations, rangées par projet ; le fil, le composeur, le mode, le panneau |
| Assistant | la recherche et la liste des Assistants de projet, puis les conversations de l'Assistant ; même fil et même panneau que Code |
| Connecteurs | le pool de connecteurs, leurs outils, les compositions, l'accord d'un secret |
| Agents | agents planifiés, gardiens, tâches automatiques, agents lancés en cours et récents |
| À valider | la file unique de ce qui attend l'accord de la personne (badge du nombre en attente) |
| Journal | qui a fait quoi, sur quoi, avec quel résultat |
| Ma mémoire | ce que l'Atelier retient de la personne, avec « Corriger » et « Oublier » |
| Réglages | les fournisseurs de modèles de langage (SSPCloud, Albert, compte Claude) et leurs modèles |

---

## 2. Projets et conversations

**En service.**

**À quoi ça sert.** Un projet est un dossier de travail sous `~/work/projects/<slug>`, dépôt git
dès sa création. Une conversation est un fil avec un agent code dans ce projet. La même
conversation s'ouvre dans l'interface, dans VS Code et au terminal, avec les mêmes outils.

**La personne.**

- Dans Code : une nouvelle conversation crée son projet à l'envoi du premier message ; on peut
  aussi créer, renommer, ranger et ressortir projets et conversations (rien n'est effacé).
- Le fil montre les textes, les outils appelés (résultats repliés au-delà de 1 500 caractères
  ou 25 lignes), les demandes d'autorisation (cartes « Autoriser / Refuser », avec « toujours
  pour ce fil ») et les questions à choix de l'agent.
- On peut écrire pendant qu'un tour travaille : le message attend (« en attente », avec
  « Retirer » tant qu'il n'est pas parti), puis l'agent le lit entre deux outils, ou au tour
  suivant s'il a déjà fini. « Arrêter » interrompt l'agent sans perdre ce qu'il a écrit ; un
  second clic force l'arrêt. Changer de page, recharger ou perdre le réseau n'arrête rien : au
  retour, le fil reprend où il en est. Plusieurs conversations peuvent tourner ensemble :
  « Arrêter », « Envoyer » et la file sont ceux de la conversation affichée, et changer de
  conversation ne mélange rien (un tour lancé d'ici, d'un autre onglet ou de VS Code se suit de la
  même façon, et « Arrêter » l'arrête). On peut joindre des
  fichiers. Plusieurs écrans (un autre onglet, VS Code) regardent la même conversation sans la
  déclencher.
- Le modèle de la conversation se choisit dans la barre du message, comme `/model` dans Claude
  Code : avant le premier message (il vaut dès le premier tour) ou ensuite (pour les tours à
  venir, le processus repart avec `--model` et reprend la conversation). La liste est celle de
  Claude Code : modèles SSPCloud et fournisseurs (Albert). `/model` seul la dit, `/model <nom>`
  change de modèle (identifiant, fin d'identifiant, alias `opus`/`sonnet`/`haiku`, `default`).
- Les fichiers se joignent aussi avant le premier message : ils attendent à l'écran et partent
  dès que la conversation naît ; sans texte, le premier fichier nomme le projet. Le fil les
  montre en pastilles, avec leur nom.
- « Ouvrir dans VS Code » ouvre code-server sur la conversation elle-même ; ce qui s'y dit
  apparaît en direct dans l'interface, et inversement.
- Le bouton « Échanges » paraît quand la conversation a des fils wikichat ouverts avec d'autres
  agents.

**Les agents déclarés d'un projet.** Un agent dédié à un projet (vue Agents, `atelier_agent_creer`) a sa ligne sous ce
projet, avec l'icône d'agent ; ses conversations sont dedans, pas avec celles du projet, et la fiche porte une carte
« Agents ». Deux contextes s'emboîtent : le projet (son dossier, son `CLAUDE.md`, son mode, ses connecteurs), puis
l'agent (sa consigne, ses outils, son modèle, sa durée). Pour lui parler :

- *une nouvelle conversation* (« + ») : la demande s'ajoute après sa consigne, sans la remplacer ; vide, il fait sa
  mission habituelle. L'aperçu montre tout ce qu'il recevra. Ses demandes d'autorisation reviennent à la personne. Son
  budget (par jour, pause entre deux) vaut ici aussi ;
- *suivre une conversation* : l'ouvrir et y écrire, comme toute autre, sans compter dans son budget.

Une conversation est à un agent quand sa fiche dit `lance_par` = `agent:<id>`. Un agent retiré garde sa ligne tant qu'il
lui reste des conversations. Route : `GET /v1/agent/declares`. Code : `agents_lancement.py`,
`web/js/ui/agents-du-projet.js`, `web/js/controllers/agents-du-projet.js`.

**Modes de travail.** Une seule liste, identique sur toutes les surfaces :

| Mode (CLI) | Libellé | Effet |
|---|---|---|
| `plan` | Plan | l'agent réfléchit et propose, sans rien modifier |
| `default` | Demande | il demande avant d'écrire ou d'exécuter |
| `acceptEdits` | Édite | il modifie les fichiers sans demander (défaut du service) |
| `bypassPermissions` | Sans garde-fou | il agit sans rien demander, y compris hors du projet ; confirmation demandée |

Un défaut par projet (`.claude/settings.local.json`, `PUT /v1/projets/{slug}/mode`) et un choix par
conversation qui le remplace (magasin de l'extension VS Code, sous l'identifiant du CLI) : choisir
un mode dans l'interface le met aussi dans VS Code et au terminal. Un onglet VS Code déjà ouvert
garde son mode jusqu'à sa fermeture ; l'interface le signale sous la saisie. Le gardien Sécurité
signale tout processus `claude` sans garde-fou sans fiche de l'Atelier.

**Mêmes outils partout.** Chaque projet reçoit un `.mcp.json` en références (jamais de secret),
écrit par l'Atelier à partir de son profil ; les tours de l'Atelier lisent un fichier effectif
équivalent. VS Code et le terminal passent par l'enveloppeur `atelier-claude-vscode`, qui charge
`~/work/.secrets/claude-env.sh` et applique le mode ; `atelier-entetes-mcp` dit au serveur
`atelier` quelle conversation l'appelle. Le vérificateur de cohérence (§14) contrôle l'égalité.

**Un processus par conversation**, gardé entre les tours : il s'éteint après 10 minutes de silence
(`cli_inactivite_s`), trois au plus à la fois (`cli_processus_max`). Le modèle passe par le relais
LLM local (port 8790), qui porte la compaction et corrige les réponses de la passerelle de modèles.

**GitHub** (onglet Réglages). La personne colle une fois un jeton « fine-grained » (le plus étroit : dépôts
choisis, contenu seulement) : l'Atelier le vérifie auprès de GitHub puis le garde en 0600 dans
`~/work/.secrets/github_token`, ne le rend jamais (ni à l'écran, ni dans une erreur, ni au journal), et git le lit par
`GIT_ASKPASS` pour les gestes de l'Atelier, et par un *credential helper* de github.com pour les `git push` et `git clone` d'un agent ou d'un terminal
(`atelier-git-credential.sh`, qui relit le fichier à chaque usage : reconnecter GitHub suffit, sans redémarrer), jamais par l'adresse ni par une commande. L'écran liste les dépôts publics et privés du compte (recherche,
« Ouvrir comme projet »). `atelier_github_depots` (lecture) et `atelier_projet_depuis_github` (réversible : Annuler range
le projet) font la même chose pour l'Assistant, et seulement pour lui. Le dépôt est cloné dans `~/work/projects/<slug>`
(nom validé `proprietaire/depot`, taille plafonnée à 500 Mo, origine sans secret) ; les fichiers de l'Atelier
(`.mcp.json`, `.atelier/…`) vont dans `.git/info/exclude`, jamais dans son `.gitignore` ; le dépôt ouvert est noté
(`.git/atelier-clone.json`, `~/work/.atelier-etat/depots.json`). Le propriétaire de la publication se déduit du compte
connecté. Pas encore : mettre à jour un dépôt ouvert, pousser sur `agent/*` (suite du lot).

**Structure type d'un projet** (`atelier_projet_creer`, ou `atelier_projet_structurer` pour un
projet ancien) : `CLAUDE.md` dont la première ligne importe `@.atelier/contexte.md`, `ETAT.md`
(seul endroit de l'état : lot courant, « À décider », « Demandé à l'Atelier »…), `README.md`,
`docs/cahier-des-charges.md`, `docs/decisions/`, `.atelier/projet.json` (déclaration machine :
titre, commandes, chemins protégés, vues épinglées, déploiement), `.gitignore`.

**Ce que lit un agent en entrant.** Claude Code charge le `CLAUDE.md` du projet et celui du
dossier parent :

1. `~/work/projects/CLAUDE.md` : le socle, commun à tous les projets
   ([`atelier-src/mcp_gateway/atelier/consignes/socle.md`](../atelier-src/mcp_gateway/atelier/consignes/socle.md)),
   posé depuis le code déployé par `install/atelier-init.sh` et à chaque démarrage de l'Atelier
   (`atelier-relancer` compris) : écriture atomique, et un fichier modifié à la main est gardé
   en copie datée sous `~/work/.atelier-etat/socle/`, avec une ligne au journal, avant d'être
   remplacé (`atelier/socle.py`). Il ne répète pas ce que dit la section suivante ;
2. la section `atelier:contexte` (ou `.atelier/contexte.md` pour un projet à la structure type),
   régénérée par l'Atelier : projet, liste exacte des outils `atelier_*` du profil, wikichat,
   Onyxia, manière de montrer ses créations ;
3. le reste du `CLAUDE.md` du projet, qui lui appartient ;
4. le briefing et le courrier de wikichat, par ses hooks `SessionStart` et `UserPromptSubmit`.

**Un agent.** Un agent code ne gère ni projets ni conversations. L'Assistant le fait par les
commandes `atelier_projet_*` et `atelier_conversation_*` (§5).

**Ce que ça ne fait pas.**

- La publication sur GitHub (`POST /v1/projects/{slug}/git/publish`, commande réservée
  `atelier_projet_publier`) n'a pas de bouton ; elle demande `~/work/.secrets/github_token` et
  `ATELIER_GITHUB_OWNER`.
- Une conversation ouverte directement dans VS Code, jamais vue par l'Atelier, n'a pas de fiche :
  ses outils `atelier_*` reposent sur le projet annoncé par son `.mcp.json`.

**Code** : `atelier/sessions.py`, `harness.py`, `projects.py`, `git_repos.py`,
`project_context.py`, `modes_permission.py`, `modes_routes.py`, `decisions.py`, `vscode_handoff.py`,
`mcp_sync.py`, `commandes/structure.py`, `commandes/migration.py` ; `web/js/views/code-*.js`.
**Doc** : [`structure-projet.md`](structure-projet.md),
[`atelier-vscode-passage-de-main.md`](atelier-vscode-passage-de-main.md),
[`vision/profils-acces.md`](vision/profils-acces.md) (« Mode de permission »).

---

## 3. Profils d'accès

**Intégré** (vague 1 à 3 ; contrat [`vision/profils-acces.md`](vision/profils-acces.md)).

**À quoi ça sert.** Ce qu'un agent reçoit dépend de son profil, jamais de la surface. Le profil
est filtré **à la source**, par le serveur qui expose les outils, à la liste (`tools/list`) et à
l'appel (`tools/call`).

| Brique | Profil `code` (agent code, agent lancé) | Profil `assistant` |
|---|---|---|
| Outils natifs | tous sauf WebSearch | lecture, écriture limitée à `notes/` ; Bash, WebSearch, sous-agents et planification refusés |
| Serveur `atelier` | **14 outils** : `atelier_artefacts`, `atelier_artefact_creer`, `_verifier`, `_demarrer`, `_arreter`, `_journal`, `atelier_montrer`, `atelier_navigateur_ouvrir`, `atelier_rappel`, `atelier_fiche`, `atelier_demander_au_lanceur`, `atelier_app_deposer`, `atelier_app_rapatrier`, `atelier_signaler` ; projet imposé par la conversation | toutes les commandes exposées, plus `gateway_find_tools` et `gateway_call_tool` |
| Connecteurs | ceux choisis pour le projet | tout le pool, par les méta-outils |
| wikichat | 26 outils bornés au projet (état, notes, mémoire, connaissance, messagerie, tâches, idées) ; ni lancement d'agent, ni trigger, ni routine, ni vue globale | noyau de 10 outils ; le reste par le catalogue de la passerelle |
| Navigateur | une fenêtre Chrome à lui | idem |
| Onyxia | seulement les outils du pod déclaré par le projet (§13) | les 24 outils ; `expose_public` et `unexpose_public` réservés |

**Qui décide du profil** (`commandes/profils.py`, `profil_effectif`) : la fiche de la
conversation, côté serveur. Une conversation de l'Assistant donne `assistant`, celle de l'Assistant
d'un projet `assistant_projet`, toute autre `code` ; l'en-tête `X-Atelier-Profil` ne peut que restreindre. Une conversation inconnue (VS Code,
terminal) reçoit `code` et son projet vient de `X-Atelier-Projet`.

**Profil `assistant_projet`** (l'Assistant d'un projet, §4) : restreint comme `code`, avec de quoi piloter
les agents de son projet. La liste est fermée (`OUTILS_DE_L_ASSISTANT_DE_PROJET`) et chaque objet désigné
(projet, conversation, demande) doit être du projet (`CADRES`). Pas de méta-outils : les connecteurs réservés
aux Assistants et la recherche web (réglage `assistant_projet_connecteurs`) lui sont déclarés directement ; tout
autre connecteur est refusé. L'en-tête ne donne jamais ce profil : seule la fiche le donne.

**Ce que ça ne fait pas.** La clé de la porte `/mcp` est celle du propriétaire, que les agents du
pod peuvent lire : un agent qui la lit et omet l'en-tête de conversation garde un accès complet.
Le fermer demande des capacités courtes par conversation (décision « trousseau », hors de ces
vagues).

**Code** : `atelier/commandes/profils.py`, `mcp_endpoint.py`, `mcp/gateway.py`, `mcp_sync.py`,
`assistant.py` ; wikichat `src/profils.mjs`. **Doc** : [`vision/profils-acces.md`](vision/profils-acces.md).

---

## 4. L'Assistant

**Intégré** (vague 3).

**À quoi ça sert.** La porte d'entrée de la personne : il connaît l'Atelier (la carte), règle ses
objets par les commandes, et confie le travail dans les projets à des agents code.

**La personne.** Vue Assistant : « Nouvelle conversation », puis on parle. Le réglage « Ouvrir
l'Atelier sur l'Assistant » (désactivé par défaut) en fait l'accueil. Chaque commande qui agit
laisse dans le fil une **carte d'action** construite par la commande (jamais rédigée par le
modèle) : titre, résumé, preuve, « Voir », « Annuler ». Une commande engageante laisse un aperçu
avec « Oui ». Un « fait » annoncé sans carte est marqué « non vérifié ».

**Comment il travaille.**

- **Contexte toujours présent (C1)** : son `CLAUDE.md` importe `atelier/consignes.md`,
  `outils.md`, `carte.md` (vue synthétique de la carte) et `a-valider.md`, régénérés avant chaque
  tour et relus après compaction. Environ 16 000 unités d'entrée mesurées.
- **Commandes `atelier_*`** déclarées, appelées par leur nom.
- **Tout le reste** (connecteurs, wikichat hors noyau, Onyxia) par deux méta-outils :
  `gateway_find_tools` (chercher, avec deux formulations dont une en anglais, avant de conclure
  qu'une capacité manque) puis `gateway_call_tool(name, arguments)` avec un nom exact rendu par la
  recherche. La classe d'action est vérifiée par le serveur à l'appel : le méta-outil ne
  contourne rien.
- **Faire ou confier** : il agit seul si une commande existe, touche un objet de l'Atelier, tient
  en quelques appels, a une inverse et rend une preuve. Sinon il **délègue** :
  `atelier_lancer_agent(projet, message)` (engageante : aperçu, puis « Oui » de la personne),
  suit par `atelier_lancements`, rend compte depuis la carte d'action.
- **Superviser** : avec `supervise=true`, l'agent lancé **pose** ses demandes d'autorisation (sinon
  elles sont refusées sans bruit) ; elles apparaissent dans `en_attente` de `atelier_lancements`,
  et le lanceur répond par `atelier_decider` — **sans avoir à aller les chercher** : si le lanceur est un agent (conversation), la demande lui est envoyée comme message de l'Atelier (`relais_au_lanceur.py`) ; inactif, il est **relancé** par ce message ; occupé, il la voit par `atelier_suivre` ou, après 20 s sans réponse, le message est mis en file. Une demande n'est relayée qu'une fois (au plus 30 messages par lancement), et ce qui sort du périmètre ou toute question à la personne attend la personne. Le lanceur est aussi prévenu de la **fin** de l'agent lancé s'il est inactif. L'agent lancé reçoit, après sa tâche, une note de l'Atelier qui dit jusqu'où son lanceur répond (lire et écrire dans sa copie, commandes simples ; pas de code en ligne, de réseau ni d'installation) et comment lui parler. L'agent lancé peut **interroger son lanceur sans bloquer** par `atelier_demander_au_lanceur(question)` : la question part comme message, la réponse arrive par `atelier_envoyer`, qui relance l'agent lancé (un agent supervisé peut toujours attendre son lanceur). Sans cela, une demande restée sans lanceur disponible attendait la personne — sans « Oui » à chaque fois dans le périmètre : la personne a consenti en validant l'aperçu du lancement supervisé (seule exception à « l'Assistant n'accepte jamais seul » ; une règle « toujours » et tout ce qui sort du périmètre restent à la personne). Le périmètre est tenu par l'Atelier
  (`perimetre_du_lanceur.py`) : lire et écrire dans le projet, commandes locales courantes,
  `git` de lecture et de commit. Quand le lanceur est l'Assistant, il peut aussi autoriser la lecture ou la copie d'un
  fichier du dossier de sa propre conversation (`cp`, `cat`, Read ; jamais `mv`, un dossier entier ni un nom caché).
  Tout le reste — réseau, clés, `.git`, envoi, installation de
  dépendances, autres outils — reste à la personne (le lanceur peut toujours le *refuser*), qui le voit dans l'Atelier. Sans `branche`,
  l'aperçu avertit que l'agent modifie directement le projet.
- Il peut refuser une proposition de « À valider », jamais l'accepter.
- **Trouver l'Assistant d'un projet** : `atelier_assistants(recherche)` compare ce que la personne a dit aux noms,
  résumés et thèmes des projets, sans accents et malgré les fautes ; cinq fiches au plus ; si deux projets se valent,
  `a_preciser` lui demande de poser la question.

**L'Assistant d'un projet** (`assistant_projet.py`). Un projet peut avoir
le sien, nommé « Assistant » suivi du titre du projet. Une seule conversation est active par projet ; en ouvrir une neuve
range la précédente.

- *À l'écran* : la première ligne du projet, « Assistant du projet », et un bouton de sa fiche ; le menu « … » en commence
  une neuve. La vue Assistant liste ceux qui sont ouverts, au-dessus du général, et cherche les autres par nom ou par sujet.
  Quand le général a trouvé un projet, une carte offre « Ouvrir » (un bouton par projet s'il hésite). Le bouton Connecteurs
  et « Ouvrir dans VS Code » n'y sont pas : ses outils sont fixés, et ses limites n'ont pas été vérifiées dans VS Code.
- *Ouvrir par l'API* : `POST /v1/projects/<projet>/assistant` (`{"neuve": true}` pour une neuve ; 409 s'il répond encore ou si le
  projet est rangé) ; `GET` rend la conversation active, 404 s'il n'y en a pas.
- *Ce qu'il fait* : suivre les agents du projet, leur écrire, répondre à leurs demandes, en lancer un (aperçu, puis « Oui »,
  toujours supervisé), montrer une création, se servir du téléphone à son tour.
- *Ce qu'il lit* : son projet et son dossier. Ses réglages refusent, dans tous les modes, les autres projets, les autres
  Assistants, leurs conversations, les secrets et l'état de l'Atelier. Les fichiers de clés de son projet (`.env`, `*.pem`…) aussi. *Ce qu'il écrit* : `notes.md`. Rien dans
  un projet, ni consigne, ni réglage, dans tous les modes ; ailleurs, l'accord de la personne est demandé, sauf en « bypass ».
- *Son courrier* : une adresse wikichat fixe par projet, donnée aux agents du projet dans leur contexte dès qu'il a été
  ouvert une fois. Elle suit l'Assistant quand on ouvre une conversation neuve, comme les demandes et la fin des agents qu'il a lancés.
- *Limites* : un projet créé pendant un de ses tours ne lui est fermé qu'au suivant (en « bypass » seulement ; sinon le lire
  demande l'accord). Ses échanges entrent dans la mémoire du projet : les agents du projet les retrouvent par
  `atelier_rappel`. Il ne consulte pas encore l'Assistant d'un autre projet. Passer du général à lui ne transmet rien de
  ce qui vient d'être dit. Son écran a été essayé avec Qwen 4 seulement, sur un projet.

**Ce que ça ne fait pas.** Il n'écrit pas dans les projets (seulement dans son dossier `notes/`),
n'active pas d'agent, n'accorde pas de secret, ne publie pas. Il n'a pas de voix aujourd'hui
(§15). Un outil `wikichat__*` appelé par `gateway_call_tool` part sous le nom
`passerelle-atelier`, pas sous celui de la conversation.

**Code** : `atelier/assistant.py`, `commandes/`, `mcp/gateway.py`, `tool_search.py`
(mots d'intention), `lancements.py` ; `web/js/views/assistant*.js`, `web/js/{ui,controllers}/assistant-du-projet.js`.
**Doc** : [`vision/assistant-synthese.md`](vision/assistant-synthese.md),
[`vision/assistant-role.md`](vision/assistant-role.md),
[`vision/assistant-contexte.md`](archives/vision/assistant-contexte.md).

---

## 5. Commandes de l'Atelier

**En service** (vague 1, complétées en vagues 2 et 3).

**À quoi ça sert.** L'interface, l'Assistant et les agents agissent sur les objets de l'Atelier
par **les mêmes commandes**, exposées en outils MCP (`/mcp`), en HTTP
(`GET /v1/commandes`, `POST /v1/commandes/<nom>`) et par le catalogue de la passerelle. Chaque
commande déclare son objet, sa **classe**, son **inverse**, ses règles, et rend une carte
d'action. La vérification a lieu dans `Catalogue.executer`, à chaque appel.

**Les classes.**

| Classe | Appelée par un modèle | Appelée par la personne |
|---|---|---|
| `lecture` | exécutée, sans carte ni ligne au journal (sauf refus et erreurs) | exécutée |
| `reversible` | exécutée ; carte avec « Annuler » | idem |
| `engageante` | **aperçu et jeton**, rien n'est fait ; le « Oui » de la personne confirme (jeton d'usage unique, 10 minutes, mêmes arguments) | idem, ou confirmation du jeton d'un agent **seulement après un « oui » écrit clair de la personne, donné pour lui** (« attends » ou une question ne valent pas ; si plusieurs aperçus attendent : « oui les deux », « oui tous » ou le bouton ; sinon refus qui dit quoi faire, D-02, `accord_ecrit.py`) |
| `reservee` | **refusée** (non exposée en MCP) | exécutée, depuis l'interface |

La clé du propriétaire en HTTP compte comme un modèle pour les commandes réservées : seule la
session de l'interface est « la personne ».

**Le catalogue** (74 commandes ; `GET /v1/commandes` fait foi). Profil `code` : les 14 marquées
« code » ; profil `assistant` : toutes les exposées.

| Objet | Commande | Classe | Inverse | Code |
|---|---|---|---|---|
| projet | `atelier_projets` | lecture | | |
| | `atelier_projet_creer` | reversible | `atelier_projet_ranger` | |
| | `atelier_projet_modifier` | reversible | elle-même | |
| | `atelier_projet_ranger` / `_ressortir` | reversible | l'une l'autre | |
| | `atelier_projet_structurer` | engageante (`a_blanc` : lecture) | `atelier_projet_destructurer` | |
| | `atelier_projet_destructurer` | reversible | `atelier_projet_structurer` | |
| | `atelier_projet_deployer_declarer` | engageante | elle-même | |
| | `atelier_projets_lier` | reversible | elle-même | |
| | `atelier_connecteur_choisir` | reversible | elle-même | |
| | `atelier_projet_publier` | **reservee** | | |
| | `atelier_reparation_fusionner` | **reservee** | | |
| conversation | `atelier_conversations`, `atelier_suivre`, `atelier_transcript` | lecture | | |
| | `atelier_ouvrir` | reversible | `atelier_conversation_ranger` | |
| | `atelier_envoyer` | reversible | `atelier_interrompre` | |
| | `atelier_interrompre` | reversible | | |
| | `atelier_conversation_ranger` / `_ressortir` | reversible | l'une l'autre | |
| autorisation | `atelier_decider` | engageante (`deny` : reversible) | | |
| création | `atelier_artefacts`, `atelier_artefact_verifier`, `atelier_artefact_journal` | lecture | | oui |
| | `atelier_artefact_creer` | reversible | | oui |
| | `atelier_artefact_demarrer` / `_arreter` | reversible | l'une l'autre | oui |
| | `atelier_version_figer` | reversible | | copie numérotée d'un commit, préparée et testée à part (son projet) |
| | `atelier_versions` | lecture | | les versions d'une création serveur, et celle en service (son projet) |
| | `atelier_version_servir` | engageante | `atelier_version_servir` | met une version en service ou revient à une autre, données sauvegardées avant |
| | `atelier_diffusion_proposer` | reversible | | envoie une version figée au service de diffusion ; elle passe seule si la personne laisse les agents mettre à jour et qu'elle ne demande rien de plus. Ces commandes n'existent que si ce service est réglé ; l'agent les a pour son projet |
| | `atelier_diffusion_servir` | engageante | | met en service une version proposée, ou une version gardée |
| | `atelier_diffusion_partager` | engageante | | ouvre à une personne (un lien), à un programme (une clé, montrée à la personne seulement) ou à tous (plafond par jour) |
| | `atelier_diffusion_rouvrir`, `atelier_diffusion_couper` | engageante | | rouvre ou coupe tout accès |
| | `atelier_diffusion_mises_a_jour` | engageante (`personne` : reversible) | | qui met à jour l'application, les agents ou la personne |
| | `atelier_diffusion_retirer` | reversible | | retire un accès, ou ferme l'accès public |
| | `atelier_diffusion_etat`, `atelier_diffusion_journal` | lecture | | versions, adresse, accès, raison d'un échec ; dernières lignes de l'application |
| vue, accès | `atelier_montrer` | lecture | | oui |
| | `atelier_navigateur_ouvrir` | reversible | | oui |
| application de bureau | `atelier_app_deposer`, `atelier_app_rapatrier` | reversible | | oui (son projet) |
| modèle | `atelier_modele_demander` | lecture | | un tour d'un modèle choisi, avec des images d'un projet ; tâche `reperer` : des boîtes de 0 à 1000 ; 500 appels par jour, jamais le compte Claude ; hors profil `code` tant que `profils.py` ne l'ajoute pas |
| mémoire | `atelier_rappel`, `atelier_fiche` | lecture | | oui (son projet) |
| | `atelier_memoire` | lecture | | |
| | `atelier_memoire_proposer` | reversible | `atelier_a_valider_refuser` | |
| | `atelier_proposer_changement` | reversible | `atelier_a_valider_refuser` | décrit une branche du projet de l'Atelier (commits, fichiers, zones) dans « À valider » ; ne pousse ni ne fusionne ; hors profil `code` tant que `profils.py` ne l'ajoute pas |
| | `atelier_suivi_atelier` | lecture | | où en est l'Atelier : lancements, à valider, branches à proposer, défauts du registre avec les gestes possibles ; ne passe aucun geste ; les signalements nouveaux y figurent |
| signalement | `atelier_signaler` | reversible | `atelier_signalement_ecarter` | oui ; accordé d'avance, dix par jour et par conversation (§6) |
| | `atelier_signalements` | lecture | | |
| | `atelier_signalement_ecarter` / `_rouvrir` | reversible | l'une l'autre | |
| | `atelier_instance_historique` | lecture | | l'historique de la configuration de la personne (`~/work/instance/`) : quand, par quoi, quels fichiers ; jamais un secret |
| | `atelier_instance_restaurer` | engageante | `atelier_instance_restaurer` | remet l'affichage et l'état des projets comme à un état de l'historique, après aperçu et « Oui » ; l'état d'avant est gardé |
| | `atelier_memoire_retenir`, `_corriger`, `_oublier` | **reservee** | oublier / corriger / retenir | |
| agent | `atelier_agent_creer` | reversible | `atelier_agent_supprimer` | |
| | `atelier_agent_modifier` | reversible | elle-même | |
| | `atelier_agent_supprimer` | reversible | `atelier_agent_creer` | |
| | `atelier_agent_desactiver` | reversible | `atelier_agent_activer` | |
| | `atelier_agent_activer` | **reservee** | `atelier_agent_desactiver` | |
| | `atelier_lancer_agent` | engageante | | |
| | `atelier_lancements` | lecture | | |
| | `atelier_demander_au_lanceur` | reversible | | oui |
| connecteur | `atelier_connecteur_ajouter` | engageante | `atelier_connecteur_retirer` | |
| | `atelier_connecteur_retirer` | reversible | `atelier_connecteur_ajouter` (reprise) | |
| | `atelier_connecteur_accorder` | **reservee** | | |
| carte | `atelier_carte` | lecture | | |
| | `atelier_assistants` | lecture | | |
| validation | `atelier_a_valider` | lecture | | |
| | `atelier_a_valider_refuser` / `_rouvrir` | reversible | l'une l'autre | |
| | `atelier_a_valider_accepter` | **reservee** | | |
| journal, action | `atelier_journal` | lecture | | |
| | `atelier_annuler` | reversible | | |

`atelier_envoyer`, `atelier_transcript`, `atelier_suivre` et `atelier_ouvrir` ne sont plus
déclarées à l'Assistant (il délègue par `atelier_lancer_agent`) mais restent joignables par ses
méta-outils.

**Règles notables.** Un agent créé naît **désactivé**, avec un budget obligatoire (`tours`,
`par_jour` de 1 à 24) ; une modification par un modèle le désactive. Un connecteur s'ajoute sans
aucun secret en argument ; le secret s'accorde ensuite, par son **nom** de fichier, par la
personne. `atelier_projet_creer` pose la structure type et commite.

**Ce que ça ne fait pas.** Pas encore de règle « plus de trois actions à la suite = engageante »
côté serveur (c'est une consigne de l'Assistant) ; pas de coût dans l'aperçu ; pas d'inverse pour
`atelier_artefact_creer`. Les gestes sur les gardiens passent encore par
`POST /v1/automates/action`, hors catalogue.

**Code** : `atelier/commandes/` (`modele.py`, `catalogue.py`, `existants.py`, `natives.py`,
`agents.py`, `connecteurs.py`, `liens.py`, `migration.py`, `deploiement.py`, `carte.py`,
`rappel.py`, `signalements.py`, `routes.py`). **Doc** : [`vision/architecture-transverse.md`](vision/architecture-transverse.md) §1.8.

---

## 6. « À valider », journal, annulation

**En service** (vague 1 pour le modèle et l'API, vague 2 pour les écrans).

**« À valider »** : la liste unique de ce qui attend l'accord de la personne. Elle reçoit :

- les propositions des gardiens et de leurs réparateurs (une branche à fusionner) ;
- la fin de travail d'un agent lancé sur une branche ;
- les propositions de mémoire (préférences, interprétations) ;
- les propositions des agents planifiés du Pilote de wikichat (lues sans migration, identifiant
  `pilote:<agent>:<action>`) ;
- toute action qu'un modèle ne peut pas faire seul et qu'il dépose pour la personne.

*La personne* : vue À valider ; chaque proposition dit ce qui était constaté, ce qu'accepter fera,
et porte « Accepter » (réservé à la personne, exécute l'action proposée par le catalogue) et
« Refuser » (motif facultatif). *L'Assistant* : `atelier_a_valider`, `atelier_a_valider_refuser`,
`_rouvrir` ; jamais accepter. *Un agent code* : aucun outil ; il dit ce qui revient à la personne
et le note dans `ETAT.md`. Stockage : un fichier par proposition dans
`~/work/.atelier-etat/a-valider/` ; une même empreinte en attente n'est pas dupliquée.

**Journal unique** : `~/work/.atelier-etat/journal/AAAA-MM.jsonl`, une ligne par événement
(commande, contrôle de gardien, geste, lancement, validation, résumé de mémoire…), avec son acteur
(`conversation:<id>`, `personne`, `cle-proprietaire`, `gardien:<nom>`…), son résultat, son coût,
et l'inverse quand il y en a une. Aucune valeur secrète : les valeurs de `claude-env.sh` sont
remplacées partout. *La personne* : vue Journal, en phrases, filtrable par projet, acteur et source.
*L'Assistant* : `atelier_journal`. API : `GET /v1/journal`.

**Signalements** : ce qui ne va pas dans l'Atelier lui-même, ou ce qui lui manque. *Un agent*, quel que soit son projet,
appelle `atelier_signaler` (défaut ou évolution, attendu, obtenu) sans accord à demander, puis reprend son travail ; une
commande qui plante le lui rappelle. *La personne* signale et écarte depuis le « Suivi de l'Atelier », sous le projet de
l'Atelier dans la vue Code. *L'Assistant* : `atelier_signalements`, `_ecarter`, `_rouvrir`. Un même problème fait une
seule fiche qui compte ses occurrences, dans `~/work/.atelier-etat/signalements/`, secrets retirés. Code :
`atelier/signalements/`, `commandes/signalements.py`. Pas encore fait : le tri et la correction par des agents, la
réponse à l'auteur ([conception](superpowers/specs/2026-12-24-signalements-design.md)). Sans projet de l'Atelier désigné,
le suivi n'a pas d'écran : les fiches se lisent par `atelier_signalements`.

**Annulation** : « Annuler » sur une carte d'action appelle `atelier_annuler(action)`, qui
applique une fois l'inverse notée au journal. Quand l'auteur de l'action ou la personne annule,
son geste vaut accord pour une inverse engageante ; une inverse réservée reste refusée à un modèle.

### 6.1 Attendre sans refuser : la veille et la reprise

Une question à la personne n'est **jamais** un refus. Quand un agent demande une autorisation
ou pose une question :

- si on répond dans les **10 minutes** (`veille_apres_s`), le tour repart là où il s'était arrêté ;
- sinon, ou tout de suite quand personne ne regarde le tour (agent lancé, client distant), le tour
  **s'endort** : le processus est rendu, la question reste posée sur le disque, **rien n'est répondu
  au modèle**. La conversation affiche « en attente de vous » ;
- la réponse, **quand elle vient** (dans une heure, après un redémarrage), **relance le travail** :
  un nouveau tour part avec `--resume` et un message de l'Atelier (« Tu attendais l'accord de la
  personne pour : … »). « Pour cette fois » est une règle à usage unique, consommée à l'usage ;
  « Toujours » reste la règle que le CLI suggère lui-même ;
- un **agent lancé** qui dort est « en attente de vous » (jamais « fini ») et repart sous le même
  lancement ; l'arrêter ferme sa question ; « Classer » une demande ne réveille pas l'agent.

### 6.2 Notifications (PWA)

L'Atelier est installable (manifeste, icônes, service worker) et **prévient la personne** quand un
agent a besoin d'elle, application fermée. La cloche de l'en-tête ouvre le panneau :

- **Me prévenir sur cet appareil** : demande la permission au navigateur, jamais avant. Sur iPhone
  et iPad, le panneau dit d'abord d'ajouter l'Atelier à l'écran d'accueil (condition d'Apple) ;
- **Me prévenir quand** : une action attend mon accord · un agent me pose une question · un agent
  a terminé (coupé par défaut) · un agent est bloqué · une alerte grave ;
- **Heures calmes** : pas de son ni de vibration, la notification reste lisible ;
- **Montrer ce que l'agent demande sur l'écran verrouillé** (coupable : discrétion) ;
- **Envoyer un essai** : dit honnêtement « reçu sur N appareils » ou pourquoi rien n'est parti ;
- la liste des appareils, avec « Retirer ».

Une demande d'accord arrive avec ses boutons **Autoriser** et **Refuser** (Android, ordinateur) :
la réponse part **sans ouvrir l'application**. Elle porte un *jeton de décision* — la question, une
échéance, une signature dérivée de la clé du propriétaire — qui ne permet de répondre qu'à **cette**
question, « pour cette fois ». Le jeton ne voyage que dans la charge chiffrée de bout en bout vers
l'appareil. Une question (`AskUserQuestion`) s'ouvre au toucher : on ne répond pas à l'aveugle. La
notification se referme quand on a répondu ailleurs.

**Ce que ça ne fait pas.** Pas d'avant/après visuel des créations (attend J8) ; pas de mode hors
ligne (le service worker ne met rien en cache) ; l'envoi dépend de la sortie du pod vers les
services de poussée (FCM, Mozilla, Apple) — c'est ce que vérifie « Envoyer un essai » ;
`pywebpush` doit être installé (sinon le panneau dit « indisponible »).

**Code** : `commandes/a_valider.py`, `commandes/journal.py`, `commandes/natives.py`,
`commandes/routes.py`, `decisions.py`, `push.py`, `push_routes.py`, `notifications.py` ;
`web/sw.js`, `web/manifest.webmanifest`, `web/js/controllers/notifications.js`,
`web/js/views/a-valider.js`, `journal.js`, `assistant-cartes.js`.
**Doc** : [`vision/architecture-transverse.md`](vision/architecture-transverse.md) §1.7 et §1.8 ;
[`vision/attendre-sans-refuser.md`](vision/attendre-sans-refuser.md).

### 6.3 Messages par SMS

*Essayé avec un vrai téléphone et un vrai modèle (Qwen 4) sur quelques messages ; pas encore téléphone verrouillé longtemps,
ni avec un accord à donner.* La personne écrit au numéro d'un téléphone dédié, l'Assistant général lui répond par SMS. Le
téléphone est relié à un relais à part, que l'Atelier interroge : rien n'entre dans l'Atelier depuis l'extérieur.

- **Relier** : Réglages, « Messages par SMS » : l'adresse du relais et un jeton de droit « ligne », puis « Ouvrir les SMS ».
  Coupé au départ, et réservé à la personne : un agent qui a la clé peut lire l'état, pas le régler ;
- **La conversation** : « Messages du téléphone », dans la vue Assistant. Elle prend le modèle de votre dernière conversation
  d'Assistant et se règle comme une autre. Ce que vous y tapez à l'écran ne part pas par SMS ; si vous y écrivez pendant que
  l'Assistant répond à un SMS, la réponse peut rester à l'écran, et un SMS vous le dit ;
- **La réponse** part seule : texte simple, 480 caractères au plus (coupée proprement au-delà), 30 par jour. Plusieurs SMS
  arrivés pendant que l'Assistant travaille reçoivent une seule réponse ;
- **La forme** : la réponse d'abord, puis trois points au plus, un par ligne, une ligne vide entre les parties, et l'heure de la
  personne (celle des notifications). L'Atelier le demande à l'Assistant, et remet lui-même en texte simple ce qui arriverait
  mis en forme : titres, gras, puces, tableaux. Si le texte est trop long, les lignes vides cèdent la place avant qu'il soit coupé ;
- **Ce qui vous attend** : à chaque SMS, l'Atelier joint au message un relevé fait à l'instant : questions et accords demandés par
  des agents, file « À valider », points « À décider » de l'`ETAT.md` de chaque projet (ni rangé, ni du système). Un projet par
  ligne, avec les sujets. L'Assistant répond avec ce relevé ; s'il n'a pas pu être fait, le message le dit. Ces textes sont écrits
  par des agents : ils sont donnés comme des informations, et ne peuvent pas imiter une consigne de l'Atelier. Le relevé ne se voit
  pas dans la bulle du message ;
- **Lire l'Atelier est libre, modifier se demande à l'écran** : le numéro affiché se falsifie, un SMS ne prouve donc pas que
  c'est vous. Dans cette conversation, l'Assistant lit vos projets et répond seul. Écrire à un agent, en lancer un, changer un
  projet, lancer une composition, se servir d'un connecteur, ouvrir une adresse ou lire la conversation entière d'un agent attend
  votre accord à l'écran, dans tous les modes. Cela vaut pour tous ses tours, y compris la suite d'un « Oui », et pour une copie de la conversation. Il
  n'y écrit ni note, ni message wikichat, ni signalement : pour cela, passez par une autre conversation. *Essayé le 30/12/2026
  avec le vrai Claude Code (2.1.358), un faux téléphone et un faux modèle ; pas encore avec un vrai SMS.*
- **Un SMS ne vaut jamais accord** : un « oui » par SMS ne confirme aucun aperçu, et le tour se joue en mode `default` même si la
  conversation est réglée autrement. Ce que vous accordez « Toujours » à l'écran, dans cette conversation, vaut en revanche aussi
  pour un SMS : réservez-le à ce qu'un inconnu pourrait faire sans dommage. Une exception : « Toujours » sur
  `gateway_call_tool`, qui mène à tous les connecteurs, n'y vaut que pour cette fois. Si l'Assistant attend un accord, il s'arrête
  et sa réponse le dit ; les SMS suivants attendent que vous ayez répondu à l'écran, et l'Atelier vous le dit. Un faux numéro peut
  donc retenir la ligne ainsi, sans rien obtenir de plus ;
- **Couper** agit tout de suite : plus rien n'est relevé ni envoyé. Une réponse en cours se termine dans l'Atelier ; elle part
  par SMS si vous rouvrez la ligne dans la journée ;
- **Un redémarrage ne perd rien** : un message est gardé sur disque avant d'être accusé, une réponse garde le même identifiant
  d'un essai à l'autre, et le téléphone ne l'envoie qu'une fois. Après deux essais sans succès, l'Atelier abandonne le message
  et demande par SMS de le renvoyer.

**Ce que ça ne fait pas.** L'Assistant n'écrit pas le premier : pas de SMS quand un agent attend. Pas d'image ni de pièce
jointe. Un message vieux de plus d'un jour n'est pas traité. Quand vous donnez à l'écran l'accord attendu, la suite se lit à
l'écran. Ouverte dans VS Code ou au terminal, cette conversation reprend les droits habituels de l'Assistant. L'Atelier ne
connaît pas le numéro admis : il est inscrit sur le téléphone, qui filtre aussi les codes de connexion.

**Code** : `ligne_sms.py`, `acces_du_telephone.py`, `ce_qui_attend.py`, `ligne_routes.py` (`/v1/ligne`), `sessions.py` (`jouer_si_libre`), `web/js/views/ligne.js`.

---

## 7. Créations, panneau, bureaux

### 7.1 Créations

**En service.**

**À quoi ça sert.** Montrer ce qu'un agent fabrique sans jamais ouvrir de port : une création =
un dossier `artifacts/<nom>/` du projet = une adresse
`https://<hôte des applications>/<projet>/<nom>/`, derrière la connexion de l'Atelier. L'hôte des
applications (port 8788) est une **autre origine** que l'Atelier : rien de ce qu'un agent produit
ne s'exécute dans l'origine de l'Atelier.

| Mode | Ce que c'est | Ce que fait l'Atelier |
|---|---|---|
| autonome | des fichiers (`index.html` à la racine, tout embarqué) | les sert en bac à sable (CSP, sans cookie ni stockage) ; écriture par `PUT` si `artefact.json` déclare `"edition": true` |
| serveur | un processus déclaré par `artefact.json` (`commande` avec `{port}`, `sante`, `protocoles`, `repertoire`, `secrets`) | attribue le port (19000-19099), lance, sonde, redémarre, arrête après inactivité (30 min), relaie HTTP, WS et SSE déclarés ; journal dans `~/work/logs/apps/` |

*Un agent code* : `atelier_artefact_creer(nom, mode?)`, `atelier_artefact_verifier`,
`_demarrer`, `_arreter`, `_journal`, `atelier_artefacts` ; sans MCP, `~/work/bin/atelier-app`.
Il n'agit pas sur la création d'une autre conversation (`forcer` sur demande). *La personne* :
dans le panneau, le catalogue des créations du projet (mode, état, auteur ; Montrer, Télécharger,
Démarrer, Arrêter, Journal, Copier l'URL).

**Télécharger** : sur la fiche du catalogue et dans l'onglet, pour une création autonome. Un seul
fichier est donné tel quel, au nom de la création ; plusieurs font une archive `.zip`. Ce sont les
fichiers d'origine, sans les noms cachés, `node_modules`, `artefact.json` ni les liens symboliques.
Une application serveur ne se télécharge pas : son code peut être ailleurs dans le projet. Une page
qui lit ses données par script peut ne pas s'afficher en entier une fois ouverte depuis le disque.
Route : `GET /v1/apps/{projet}/{nom}/telecharger`, toujours en pièce jointe.

**Codes de passage et portée.** Les deux origines ne partagent aucun cookie. Pour ouvrir une
création, l'Atelier émet un **code** d'usage unique (60 s pour la personne), lié à une **portée**,
que l'hôte échange contre sa propre session `__Host-atelier_apps`. Portées : un projet (ses
créations), un connecteur (`connecteur:qgis`, ses vues relayées), une conversation
(`conversation:<id>`, l'écran du navigateur de l'agent). Elles ne se recouvrent jamais. Le code
d'**agent** (`atelier_navigateur_ouvrir`) est borné au seul projet de la conversation, vaut deux
minutes, ouvre une session d'une heure qui ne s'élargit jamais, et ne donne jamais le cookie de
l'Atelier. Seule la personne ouvre un connecteur ou l'écran d'une conversation.

**Secrets d'une création** : `secrets` de `artefact.json` nomme des fichiers de
`~/work/.secrets/apps/` ; les variables d'une session se demandent dans `.atelier/env.json` (nom de
variable vers nom de fichier de `~/work/.secrets/`). Pour le secret d'une vue de bureau ou
d'application (`secret:<réf>` d'un connecteur), Réglages > Secrets propose « Pour : Bureaux et
applications » : la valeur est écrite dans `~/work/.secrets/apps/`, là où les vues la lisent, et
l'écran annonce les secrets que des vues déclarées attendent encore, avec un geste pour les créer.

**Versions** : une application serveur peut être figée à partir d'un commit, mise en service à son
adresse, puis remplacée ou ramenée à une version précédente ; les fichiers du projet restent ouverts
à côté, à l'adresse suivie de `~brouillon/`. Voir [`atelier-applications.md`](atelier-applications.md).

**Ce que ça ne fait pas.** Pas de version pour une page autonome, pas d'installation ni de partage à
d'autres : `acces` vaut `proprietaire` seulement. Sans hôte des applications déclaré, « Ouvrir » est
grisé.

**Code** : `atelier/artifacts.py`, `artefacts_servis.py`, `outils_conversation.py`, `apps/`
(`manifeste.py`, `superviseur.py`, `proxy.py`, `passage.py`, `serveur.py`, `cadrage.py`,
`telechargement.py`, `versions.py`),
`bin/atelier-app` ; `web/js/views/applications.js`.
**Doc** : [`atelier-applications.md`](atelier-applications.md),
[`atelier-hebergement.md`](atelier-hebergement.md).

### 7.1 bis Partager une création avec d'autres

**En service, là où le chart `diffusion` est installé.** L'agent du projet tient l'application (versions, mises à jour,
invitations, retour en arrière, journal) par `atelier_diffusion_*` ; elle tourne dans son propre pod, isolé. La personne répond
« Oui » sur la carte de la conversation, ou dans l'onglet « Partage » (§7.2) : ni clé, ni autre page. Elle accepte toujours la
première mise en service et toute ouverture. Ensuite, une version qui ne demande rien de plus passe seule, si elle le permet.
Ces accords doivent être vus par l'Atelier : une conversation ouverte dans VS Code ne se confirme pas à elle-même. Pas encore : l'usage d'un partage, et effacer
un service entier. Conception, limites et lots : [`vision/diffusion.md`](vision/diffusion.md).

### 7.2 Panneau

**En service.**

La colonne à droite du fil, en onglets, hors du fil (une vue ne se recharge pas quand le fil se
redessine). Une vue est épinglée à la conversation (`~/work/panneau/<conversation>.json`) ou, par
« Épingler au projet », au projet (`vues_epinglees` de `projet.json`).

- *Un agent code* : `atelier_montrer(nom, chemin?, titre?)` épingle la création à la conversation
  et **ouvre le panneau** chez la personne (décision J-f), sans geste de sa part : il n'existe aucun
  bouton « Exposer ». Il ne montre que les créations de son projet.
- *L'Assistant* : `atelier_montrer(projet, nom, …)` montre la création **d'un autre projet** dans le
  panneau de sa conversation, sans rien écrire dans ce projet. Son panneau est le même que celui des
  projets, avec trois différences : le catalogue (« + ») range les créations **de tous les projets**,
  un bloc par projet, et la personne en choisit une comme l'agent ; chaque onglet d'un autre projet que
  celui de la conversation dit son projet (« autre · secret »), car deux projets peuvent avoir une
  création du même nom ; l'épingle « au projet » n'est pas proposée pour ces vues, qui restent à la
  conversation. Il n'a pas de projet à lui et n'écrit
  que dans `notes/` : `atelier_artefact_creer` et `atelier_navigateur_ouvrir` lui sont refusés, avec
  la voie à suivre (déléguer à un agent code par `atelier_lancer_agent`, puis montrer).
- *Avant d'annoncer qu'une page est prête* : `atelier_artefact_verifier` (avec `nom`) et
  `atelier_montrer` rendent des `avertissements` pour une page autonome : `index.html` absent ou
  dossier vide, fichier référencé introuvable, chemin absolu, ressource externe (une page autonome
  n'a pas accès au réseau). Ils n'empêchent rien : le panneau s'ouvre quand même.
- *Le cadre du panneau* : la CSP de l'interface nomme l'hôte des applications dans `frame-src`
  (`apps/cadrage.py`, `politique_interface`) ; sans lui le navigateur refuse la redirection de
  `/v1/apps/…/ouvrir` et le cadre reste vide.
- *La personne* : le catalogue du panneau (créations du projet, onglet « Bureaux ») ; onglet
  « Navigateur de l'agent » (§8).
- Un flux vivant (bureau, navigateur) ne s'ouvre que sur un geste ou un événement de navigation,
  n'est jamais épinglé, et s'arrête quand son onglet est masqué.

**La disposition** : la poignée du panneau règle sa largeur (souris, doigt, ou flèches ; Entrée ou un double
clic rend celle d'origine), retenue sur l'appareil. « Pleine largeur » couvre le fil sans le déplacer. Les
gestes de la page sont des icônes dans la rangée des onglets ; ils passent dessous quand le panneau est étroit.
« Demander un changement » cite la création dans le message, sans l'envoyer ; il n'existe pas pour un service
ni pour le navigateur de l'agent.

**L'onglet « Partage »** (`views/partage.js`) : les applications du projet ouvertes hors de l'Atelier. Il vient avec la première
version proposée. On y lit ce qui tourne, qui peut l'ouvrir et ce qu'une version en attente demande ; on y met en service, invite,
ouvre à tous, retire, coupe, revient en arrière. Un lien ou une clé tout juste créés s'y copient pendant une heure. Une version
qui attend met un signal, sans ouvrir le panneau. Il n'est pas dans l'Assistant général, qui suit tous les projets.

**L'onglet « En cours »** : l'agent de la conversation, dès son premier tour. En tête, l'étape, la durée et
« Arrêter » ; puis les accords attendus, le plan, les fichiers écrits, les messages en attente ; en bas,
l'équipe : sous-agents de Claude Code et agents lancés (`atelier_lancer_agent`). Au repos, le bilan du
dernier tour. Il n'ouvre jamais le panneau seul : le bouton dit « en cours », et un accord attendu y met
un signal. Un fichier écrit par une commande du terminal n'y figure pas : seuls les outils d'écriture se
lisent dans le fil. La règle de qui répond ne change pas : l'agent pilote dans le projet, la personne au dehors (`perimetre_du_lanceur.py`).
Une demande endormie y reste et se répond de là ; si elle disparaît (conversation arrêtée, supprimée, demande
classée), l'agent lancé est arrêté avec elle au lieu d'attendre sans fin.
Un sous-agent de Claude Code ne s'arrête pas d'ici : il faut passer par l'agent qui l'a appelé.
Routes : `GET /v1/sessions/{id}/equipe` et `…/equipe/{agent}/fil`.

**Code** : `atelier/panneau.py`, `web/js/views/panneau.js`, `web/js/controllers/largeur-panneau.js` ; pour « En cours »,
`web/js/ui/lecture-du-tour.js`, `web/js/views/tour.js`, et pour l'équipe `atelier/equipe.py`,
`web/js/views/equipe.js`. **Doc** : [`vision/panneau.md`](vision/panneau.md).

### 7.3 Bureaux relayés (QGIS, Blender, n8n)

**En service** (bureau QGIS vérifié en direct dans le panneau le 26/09).

Les services du namespace (bureau noVNC de QGIS ou Blender, éditeur n8n) sont relayés par l'hôte
des applications sous `/_services/<connecteur>/<vue>/`, avec le jeton du service posé côté serveur
et caviardé au retour. Ils se déclarent dans l'entrée du pool du connecteur, sous une clé
`atelier.vues` jamais écrite dans un `.mcp.json` ; **seule la personne** la pose (un modèle se la
voit refuser par `atelier_connecteur_ajouter`). *La personne* : onglet « Bureaux » du catalogue
du panneau (`GET /v1/bureaux`). Un bureau se corrige aussi à la main : la personne et l'agent
travaillent sur le même objet, l'agent par les outils du connecteur.

**Code** : `apps/bureaux.py`, `apps/proxy.py`. **Doc** : [`vision/panneau.md`](vision/panneau.md).

---

## 8. Le navigateur de l'agent

**Intégré** (Chrome par conversation depuis le 25/09 ; écran en direct et « Prendre la main » en
vague 3).

**À quoi ça sert.** Chaque conversation a son propre Chrome (`chrome-devtools-mcp` en stdio,
lancé par `~/work/bin/atelier-chrome` au premier outil). Il sert à chercher sur le web (il
remplace WebSearch, refusé), à **tester ce que l'agent fabrique**, et à utiliser des sites qui
demandent une connexion.

**Un agent** (tous profils) :

- lectures autorisées d'office, quel que soit le mode : `list_pages`, `take_snapshot`,
  `take_screenshot`, `wait_for`, console et réseau (J-f3) ; naviguer, cliquer, remplir suivent le
  mode de la conversation ;
- plafond de 8 onglets par conversation (`ATELIER_CHROME_ONGLETS_MAX`) ;
- pour ouvrir une création du projet : `atelier_navigateur_ouvrir(chemin)` puis naviguer vers
  l'adresse rendue, jamais `file://` ni `127.0.0.1:<port>` ;
- le profil du navigateur est gardé le temps de la conversation (connexions aux sites
  comprises), sous `/tmp` : il ne survit pas au redémarrage du pod.

**La personne.** Dès que l'agent ouvre ou change de page, l'onglet « Navigateur de l'agent »
s'ajoute au panneau : il s'ouvre si le panneau est fermé, et porte un signal si un autre onglet
est regardé. L'écran montre la page en direct (images JPEG, au plus 8 par seconde, seulement quand
quelqu'un regarde). **« Prendre la main »** : la personne clique, tape, change d'adresse
(`http`/`https` seulement) ; les actions de l'agent sur le navigateur **attendent** (son tour
n'est pas interrompu, ses autres outils continuent). « Rendre la main » : l'action en attente
repart avec une « Note de l'Atelier », ou un message relance l'agent. Si la page a changé pendant
la main, une action qui visait un élément par son identifiant est refusée jusqu'à une relecture.
Une main oubliée est rendue après 5 minutes sans spectateur.

**Ce que ça ne fait pas.** Pas de boîtes de dialogue ni de choix de fichier à l'écran ; deux
onglets de même adresse se confondent ; dans VS Code et au terminal, l'écran dépend de la
transmission de `CLAUDE_CODE_SESSION_ID` au serveur stdio (non vérifié). Le gardien Santé ne se
sert pas encore du navigateur pour vérifier une création.

**Code** : `bin/atelier-chrome`, `bin/atelier-chrome-onglets.mjs`, `atelier/navigateur.py`,
`navigateur_routes.py`, `ecran.py`, `apps/page_ecran/`, `web/js/views/panneau.js`.
**Doc** : [`navigateur-atelier.md`](navigateur-atelier.md) (§8 pour l'écran).

---

## 9. Connecteurs et passerelle MCP

**En service.**

**À quoi ça sert.** Le **pool** (`~/work/mcp/gateway.db`) tient tous les serveurs MCP : le socle
fourni par l'Atelier et ceux que la personne branche. La **passerelle** intégrée les sert aux
agents, projet par projet, avec leurs secrets par référence.

**La personne** (vue Connecteurs) : ajouter, sonder, activer, décrire un connecteur ; voir ses
outils ; « Accorder un secret » (liste des **noms** de `~/work/.secrets/`, jamais une valeur) ;
choisir les connecteurs d'un projet ou d'une conversation ; créer des **compositions** (plusieurs
outils enchaînés, `${input.x}` et `${etape.champ}`), les tester et les promouvoir. Le détail d'une
composition liste ses **exécutions** : leur statut (en cours, en attente, terminée, échouée,
annulée, **interrompue**), leur chronologie étape par étape avec les durées, et deux gestes,
**Annuler** (un appel d'outil déjà parti va à son terme) et **Relancer** (à l'étape qui a manqué ;
si l'Atelier s'est arrêté pendant l'appel d'un outil, l'étape est *incertaine* et la relance
demande d'abord confirmation). Un run arrêté entre deux étapes par un redémarrage repart seul ;
les runs terminés depuis plus de 90 jours sont purgés ; les images d'un résultat vivent dans
`runs/<run>/` à côté de la base, pas dans l'état du run.

**Attendre sans rester planté là.** Un planificateur (une tâche de l'Atelier, toutes les 5 s)
reprend seul les attentes de durée échues, interroge les jobs qu'une étape `wait_until.poll`
attend (outil de statut, `done_when`, `failed_when`, `every_seconds`, `max_seconds`,
`max_errors`) et fait échouer les demandes dont l'étape a déclaré `ttl_seconds` : sans ce délai
déclaré, une question reste posée aussi longtemps qu'il le faut. Une attente conduite par le
moteur (job, pod, agent) ne fait pas sonner le téléphone : elle ne demande rien à la personne.

**Mobiliser un pod.** Une étape d'outil peut déclarer `reveil` (un service qui dort, désigné par
le chemin de son `<nom>.service.yml`) et `gpu` (le slot GPU unique, par projet). Le moteur
réveille le service, bascule le GPU **sans préempter personne** et, si un autre projet tient le
slot, met le run **en file d'attente** : il attend, suspendu, et passe dans l'ordre d'arrivée.
Après `alerte_apres_s` (10 min par défaut) la personne est prévenue, et peut continuer
d'attendre, **libérer le détenteur** quand l'Atelier le gère (jamais un détenteur externe), **suspendre le
service** quand le détenteur est un service interactif déclaré au courtier (le bureau d'Unreal : sa session s'arrête, son volume
reste, il se rallume sur demande) ou annuler. Un service non déployé n'est jamais déployé seul : le run attend la décision de la
personne et reprend dès que le service répond. **Ce que le run a pris, il le rend** dans tous les
cas de fin (réussite, échec, annulation) ; ce qu'il a trouvé déjà tenu, il n'y touche pas ; deux
runs d'un même projet ne se coupent pas le slot. Un run mort ou interrompu rend son slot après
`bail_s` (15 min). Les routes `/v1/composition-gpu` (la file) et
`/v1/composition-runs/<id>/liberer-le-detenteur` servent l'écran.

**Engagements.** Prendre le GPU engage le quota : une composition qui le fait rend d'abord un
**aperçu** (ce qu'elle engage) et un jeton (dix minutes, une fois, pour ces entrées) ; elle ne part
qu'avec `confirmation`. Promue en production, elle fait approuver ses engagements une fois, à la
promotion. Au plus 20 runs occupent le moteur en même temps (réponse 429 au-delà) ; les runs qui
attendent la personne ne comptent pas.

**Mener une composition sans l'écran.** L'Assistant et les clients distants disposent de huit outils :
`gateway_save_composition` (toutes les étapes : outil, question, approbation, attente, agent ; enregistre en
brouillon et rend ce qui empêcherait encore de l'activer), `gateway_validate_composition` (vérifie sans rien
changer, outils hors de son périmètre compris), `gateway_run_composition` (la réponse dit où suivre l'exécution
et ce qu'elle attend), `gateway_composition_run_status` (étape courante, temps écoulé, prochain contrôle),
`gateway_composition_runs` (liste filtrée), `gateway_resume_composition`, `gateway_cancel_composition` et
`gateway_retry_composition_run`. Une approbation se déclare `reponse_par` : « personne » (défaut) ou
« personne_ou_agent » ; un assistant ne répond pas à une approbation réservée à la personne, qui répond depuis
l'Atelier. Deux compositions ne peuvent pas prendre le même nom d'outil, et activer ou retirer une composition
prévient les clients que la liste des outils a changé.

**Composer plus : conditions, boucles, sous-compositions.** Toute étape accepte `when` (un chemin et un
opérateur : `equals`, `in`, `exists`, `lt`, `lte`, `gt`, `gte`, `not`) : elle n'a lieu que si la condition tient,
sinon elle est ignorée et le run continue. Une étape `foreach` appelle un outil pour chaque élément d'une liste, dans
l'ordre, jusqu'à 50 éléments (au-delà, elle refuse sans rien appeler) ; `${_item}`, `${_index}` et `${_root}` se
lisent dans son `do`, et son résultat garde la place de chaque élément. Une étape `subcomposition` lance une autre
composition (cinq niveaux au plus, sans cycle) : le parent attend sa fin, l'échec ou l'annulation du fils fait échouer
l'étape, et annuler le parent annule le fils. Ce que le fils engage (le GPU, par exemple) figure dans l'aperçu du
parent. Ces blocs se déclarent par un assistant **ou à l'écran** : le compositeur connaît tous les types d'étapes et
leurs blocs, vérifie la composition pendant qu'on l'écrit et permet d'essayer une étape seule.

**L'écran des exécutions.** La zone « Exécutions » réunit celles de toutes les compositions, avec un filtre par statut
et par composition. Un bandeau « À vous de répondre » rassemble ce qui attend une personne : une question (formulaire
tiré du schéma), une approbation (réservée à une personne si la composition le demande), une attente de GPU, un
service à réveiller, un agent, une sous-composition. La file du GPU montre le détenteur et l'ordre d'attente, et laisse
libérer le détenteur sur décision de la personne (ou suspendre un service interactif, dit comme tel). Lancer, activer ou relancer ce qui prend le GPU ouvre d'abord la
fenêtre des engagements. L'écran se relit seul (veille de 4 s ou 15 s) et dit quand il a lu pour la dernière fois.

**Variantes d'outil.** Une variante est un outil existant dont on a réglé les paramètres ; elle reste une composition à une étape, appelable comme un outil. Chaque paramètre a un mode : **exposé** (l'appelant le renseigne ; il peut porter un autre nom, une autre description et une valeur par défaut, appliquée à l'exécution ; un exposé facultatif qu'on ne renseigne pas n'est pas envoyé), **fixé** (valeur imposée, visible sur la fiche) ou **caché** (valeur imposée, absente de ce que voit l'appelant et de la fiche). Passer un paramètre fixé ou caché est refusé en le disant, et un argument que la variante ne connaît pas n'est plus ignoré en silence. La variante retient la forme du schéma de son outil (noms, types, listes fermées, obligations ; pas les descriptions) : si l'outil disparaît ou change, elle est marquée **obsolète** dans la liste, sur la fiche et à l'appel (qui est refusé avec l'explication, 409 sur la route). « Reconfirmer » la remet à jour si elle s'accorde encore à l'outil, et refuse, sans rien écrire, si un paramètre qu'elle utilise a disparu ou si un nouveau paramètre obligatoire n'est couvert par rien. Une valeur fixée sous un nom qui évoque un secret (`key`, `token`, `secret`, `password`) est signalée à l'enregistrement et affichée masquée ; elle n'est pas refusée, le nom ne prouvant rien. Les variantes écrites avant ce réglage se lisent de la même façon (tout paramètre imposé y est « fixé ») ; faute de forme de référence, seule la disparition de leur outil est constatée.

**Un agent code** : reçoit les connecteurs choisis pour son projet (`/mcp` les montre). Un
connecteur en échec d'authentification n'est pas distribué. Il ne peut rien ajouter.

**Un connecteur réservé aux sessions Assistant** (`reserve_assistant`, un téléphone par exemple) n'est distribué à aucun
projet : ni `.mcp.json`, ni `claude-env.sh`. Seule une conversation de l'Assistant, général ou d'un projet, le voit et l'appelle, par la passerelle ;
un agent lancé (même sans projet), un agent code, un client distant, l'interface ou une composition reprise sans Assistant sont refusés. Un tour par
connecteur, tenu en mémoire : la main reste tant que l'Assistant répond et au plus 120 s après sa dernière action (une session hors de l'interface n'a que la durée), sauf pour `device_status` qui ne la prend pas.
L'Assistant qui revient après un autre est arrêté une fois, avant d'agir, pour relire l'état. L'Assistant peut demander la
réservation en ajoutant un connecteur ; la lever ou réserver un connecteur existant revient à la personne (fiche,
« Réglages »). Seul un service distant se réserve. *Limite* : c'est une règle entre agents du même propriétaire, pas une frontière ; la clé de la porte reste
lisible dans le pod.

**L'Assistant** : `atelier_connecteur_ajouter` (engageante, aucun secret en argument),
`_retirer` (garde la déclaration hors service), `atelier_connecteur_choisir` ; tout outil du pool
par `gateway_find_tools` / `gateway_call_tool`.

**L'Atelier comme connecteur distant.** `/mcp` sur le port 8787 se branche dans un client distant
(claude.ai) par OAuth ; la page de consentement demande la clé de l'Atelier ; renouveler la clé
révoque les jetons accordés.

**Ce que ça ne fait pas.** Un connecteur fait maison d'un projet n'est pas encore publiable dans
le pool (J9). Les plugins Claude Code et leurs serveurs MCP sont écartés par
`--strict-mcp-config` (tension T19).

**Code** : `mcp_gateway/` (`registry.py`, `upstream/`, `mcp/gateway.py`, `tool_search.py`,
`compositions/`, `schema_migrations.py`, `oauth.py`), `atelier/mcp_sync.py`, `mcp_registry.py`, `mcp_secrets.py`,
`accords.py`, `reserve_assistant.py`, `commandes/connecteurs.py` ; `web/js/views/connectors.js`, `composition-builder.js`, `ui/compositeur/`, `ui/executions.js`, `ui/zone-executions.js`.
**Doc** : [`atelier-mcp-unified.md`](archives/mcp/atelier-mcp-unified.md),
[`atelier-mcp-distant.md`](atelier-mcp-distant.md).

---

## 10. wikichat

**En service** (service local sur `127.0.0.1:3777`, données sous `~/.wikichat`, lien vers le
volume).

**Coordination.** Chaque conversation a une identité wikichat automatique (`<slug>-<id6>`, par le
pont stdio qui porte l'identifiant du CLI) : un agent n'appelle pas `register`. Briefing et
courrier arrivent par les hooks `SessionStart` et `UserPromptSubmit`. Pour joindre un autre
projet, un agent passe par ses agents : `list_sessions`, `contact_agent`,
`send_message(channel="@<agent>")`, avec le protocole `over` / `standby` / `done`. La personne
voit les fils d'une conversation par le bouton « Échanges ».

**Connaissance.** Axes de connaissance sous `~/.wikichat/knowledge/`, clôtures de projet
absorbées par le code, idées ; `search_knowledge` (profil `code` : commun et son projet). Notes
partagées d'un projet : `add_project_note` ; mémoire privée : `remember` / `recall`.

**Cartographie et carte de l'Atelier.** wikichat publie le graphe des projets
(`GET /api/cartographie` : relations déclarées, proximités, santé, connecteurs choisis) ; l'Atelier
l'assemble avec sa couche opérationnelle (créations, conversations, connecteurs, tâches
automatiques, alertes, « À valider ») et sert la **carte** par `GET /v1/carte` et `atelier_carte`
(formes synthétique, projet, complète ; 20 s de cache, recalculée après toute commande qui agit).
Seul l'Assistant la lit ; elle n'a pas de vue dans l'interface. Lier deux projets :
`atelier_projets_lier` (Assistant).

**Agents planifiés et automates.** Un agent de la vue Agents est un trigger du **Pilote** de
wikichat : horaire cron ou à la demande, budget obligatoire, **né désactivé** ; seule la personne
l'active (« Activer »), tout le monde peut le désactiver. wikichat ordonne ses triggers, routines
et jobs déterministes (cartographie, clustering, audits) ; la liste « Tâches automatiques » de la
vue Agents les montre tous, avec les gardiens (`GET /v1/automates`).

**Lancements par l'Atelier.** wikichat (réveil sur mention, trigger, routine) et les gardiens ne
lancent plus `claude` eux-mêmes : ils le demandent à l'Atelier (`POST /v1/lancements`, clé du
lanceur). L'Atelier crée une conversation visible, applique le profil `code` et le mode du projet,
et tient les plafonds (3 simultanés, 24 par origine et par jour, 100 par jour, 15 minutes par
défaut et 30 au plus). Un lancement avec `branche` (`agent/…` ou `gardien/…`) travaille dans une
copie `.atelier/reparations/<id>`, ne peut ni pousser ni toucher `main`, et sa fin est déposée
dans « À valider » avec l'action réservée `atelier_reparation_fusionner`. Vue Agents, « En cours
et récents » : origine en mots, projet, état, durée, branche, « Arrêter ».

**Ce que ça ne fait pas.** Un agent code ne voit pas les autres projets, ne lance pas d'agent, ne
crée ni trigger ni routine. La porte dormante ne coupe pas la nuit (tension T17) ; ce sont les
plafonds qui bornent.

**Code** : dépôt wikichat (branche `atelier-coherence`) ; côté Atelier `wikichat_mcp.py`,
`wikichat_pilote_proxy.py`, `pilote_client.py`, `carte.py`, `commandes/carte.py`,
`commandes/agents.py`, `commandes/liens.py`, `lancements.py`, `automates.py` ;
`web/js/views/agent.js`, `lancements.js`, `fils.js`.
**Doc** : [`atelier-wikichat-alignment.md`](archives/mcp/atelier-wikichat-alignment.md),
[`vision/architecture-transverse.md`](vision/architecture-transverse.md) §1.3 et §5.1, et
`docs/atelier-coherence.md` du dépôt wikichat.

---

## 11. Mémoire

**Intégré** (vague 3 ; résumé direct et recherche par le sens décidés le 26/09).

**À quoi ça sert.** Retrouver le passé sans relire les transcripts, et retenir ce que la personne
accepte qu'on retienne d'elle.

**Fiches de conversation.** wikichat extrait par le code les faits de chaque conversation (projet,
créations, fichiers touchés, agents lancés, erreurs), toutes les 15 minutes et à la fin d'une
conversation, à partir du transcript **filtré** fourni par l'Atelier (les valeurs secrètes
deviennent des empreintes). Les fiches vivent sous
`~/.wikichat/knowledge/conversations/<projet>/<id>.md`, avec un index.

**Retrouver.**

- `atelier_rappel(requete, projet?, depuis?, limite?)` : au plus 5 fiches, une ligne chacune,
  environ 450 jetons. Profil `code` : son projet seulement.
- `atelier_fiche(id)` : une fiche (2 500 caractères au plus ; 8 caractères d'identifiant
  suffisent). Profil `code` : une fiche d'un autre projet est introuvable.
- **Recherche par le sens** : les fiches sont aussi vectorisées (`qwen3-embedding-8b`, par
  `POST /v1/memoire/vecteurs` de l'Atelier) ; le rappel fusionne les rangs lexical et sens, et
  retombe sur le lexical seul si le point d'accès ne répond pas.

**Résumé des conversations.** Le résumé d'une conversation est un **appel direct** de l'Atelier
(`POST /v1/memoire/resumer`, clé du lanceur, identifiant de conversation seulement) : l'Atelier
lit, filtre, borne l'entrée à 58 000 caractères, appelle `qwen3-8-27b` (1 200 jetons de sortie au plus, `SORTIE_MAX_JETONS`),
20 par jour, un à la fois, chaque appel au journal. La **routine de nuit** de wikichat, qui
enchaîne ces résumés (20 conversations au plus), **naît désactivée** : son activation attend la
décision du propriétaire.

**Mémoire de la personne.** Les faits extraits par le code sont retenus d'office ; préférences,
traits et interprétations ne sont que **proposés** (`atelier_memoire_proposer`, Assistant, trois
par conversation au plus) et passent par « À valider ». *La personne* : vue **Ma mémoire** (qui
vous êtes, préférences, ce que l'Assistant a compris, faits retenus ; « d'où ça vient » ;
« Corriger », « Oublier » ; un fait oublié n'est plus réenregistré). *L'Assistant* :
`atelier_memoire` pour la lire.

**Ce que ça ne fait pas.** La mémoire ne donne jamais le contenu d'un résultat d'outil ; le flux en
direct vers l'écran de la personne n'est pas filtré (aucun modèle ne le lit). Non vérifié en réel :
le point d'accès des vecteurs sur SSPCloud, le seuil de similarité (0,35), une nuit complète.

**Code** : `atelier/memoire.py`, `memoire_modele.py`, `filtre_transcripts.py`,
`commandes/rappel.py` ; `web/js/views/memoire.js` ; wikichat `src/memoire/`.
**Doc** : [`vision/architecture-transverse.md`](vision/architecture-transverse.md) §1.6 bis,
[`vision/decisions.md`](vision/decisions.md) A-7 et A-9.

---

## 12. Gardiens et réparateurs

**En service** (exécuteur et vue Agents déployés en vagues 1 et 2 ; réparateurs intégrés).

**À quoi ça sert.** Surveiller l'Atelier sans modèle ni jeton, prévenir, et proposer une
réparation que la personne accepte.

**L'exécuteur** : un processus à part (`python -m mcp_gateway.gardiens`, lancé par
`install/atelier-init.sh`), API en boucle locale sur `127.0.0.1:8791`. Il fait tourner les
contrôles déclarés dans `mcp_gateway/gardiens/gardiens.json`, écrit chaque exécution au journal,
tient **une alerte par empreinte** (avec un compteur), et signale un contrôle qui n'a pas tourné à
l'heure (homme mort).

| Contrôle | Ce qu'il regarde | Geste seul |
|---|---|---|
| `entretien.automates` | inventaire des tâches automatiques (wikichat, gardiens, créations serveur) : budget, échecs | |
| `sante.atelier`, `sante.relais`, `sante.wikichat` | le service répond | relance par le script officiel (`atelier-relancer`, relais, `start_wikichat.sh`) |
| `sante.creations` | l'état des créations serveur au superviseur (`en_echec`) | |
| `sante.ci-main`, `sante.image-main` | CI de `main` et image publiée | |
| `sante.disque` | la place | |
| `sante.memoire` | la mémoire de travail du conteneur (sans le cache libérable) face à son plafond : attention à 80 %, alerte à 92 % | |
| `sante.zombies` | les processus terminés non ramassés (signe d'une image sans `tini`) | |
| `securite.ecoutes` | ports en écoute non déclarés, `0.0.0.0` | |
| `securite.secrets-en-clair` | jetons dans les fichiers que lisent Claude Code ou git (par empreinte) | |
| `securite.droits` | droits des fichiers de secrets (0600) | |
| `securite.bypass` | processus `claude` sans garde-fou sans fiche, ou plus permissif que son mode | |
| `coherence.surfaces` | une fois par jour (5 h 40), le vérificateur du §14 en mode rapide : chaque écart entre surfaces et profil est une alerte | |

Les gestes forment une **liste fermée** (trois relances), coupables par
`ATELIER_GARDIENS_GESTES=0`, et ne s'appliquent pas à l'Atelier en mode image.

**La personne** : dans la vue Agents, chaque gardien est une carte (état, derniers constats,
alertes) avec « Lancer maintenant » et « Couper / Réactiver » ; la personne seule coupe un
gardien. Les alertes figurent aussi sur la carte de l'Atelier, que lit l'Assistant.

**Réparateurs** (G5) : un contrôle peut déclarer `proposer` (après N heures ou N occurrences, dans
un **projet** nommé). Le gardien demande alors un lancement à l'Atelier sur une branche
`gardien/<gardien>/<date>-<sujet>` ; l'agent reproduit, corrige, vérifie et commite ; l'Atelier
dépose la proposition dans « À valider » (constat, commits, écart) ; « Accepter » exécute
`atelier_reparation_fusionner`, qui fusionne sans pousser. Au plus 3 par jour
(`ATELIER_REPARATIONS_PAR_JOUR`), coupables par `ATELIER_GARDIENS_REPARATIONS=0`. **Dans la
déclaration livrée, seul `sante.ci-main` porte `proposer`, et sans projet : il reste un
signalement.** Aucun réparateur ne part donc tant qu'un projet n'est pas déclaré.

**Le hook du socle** : `garde_bash` refuse, avant qu'elles partent, les commandes Bash qui tuent
par motif (`pkill -f`, `killall`, `kill $(pgrep …)`) ou écoutent partout (`0.0.0.0`,
`http.server` sans `-b`). L'exécuteur le pose à son démarrage dans `~/work/.claude/settings.json`
(le fichier réel derrière le lien `~/.claude/settings.json`), entrée `hooks.PreToolUse`,
`matcher: "Bash"`, commande `<python> -m mcp_gateway.gardiens.garde_bash`, délai 10 s ; il suit
le lien, ne touche à aucun autre hook, et sa commande ne contient pas « wikichat » pour survivre à
la fusion des réglages. `ATELIER_GARDIENS_HOOKS=0` empêche la pose ;
`python -m mcp_gateway.gardiens.garde_bash --poser [fichier]` la fait à la main,
`--verifier <commande>` dit si une commande serait refusée. Si le module ne s'importe pas, le hook
échoue sans bloquer.

**Le hook de navigation** : `garde_navigation`, posé de la même façon (matcher
`mcp__chrome-devtools-mcp__(navigate_page|new_page|evaluate_script)|WebFetch`), refuse que le
navigateur d'un agent ou `WebFetch` ouvre autre chose qu'une page web hors du pod. Refusés : un
schéma qui n'est pas `http`/`https` (`file:`, `chrome:`, `devtools:`, `javascript:`…), une adresse du
pod ou de son réseau (`localhost`, `127.0.0.1`, `0.0.0.0`, `[::1]`, réseaux privés et link-local, noms
internes `*.svc`, `*.cluster.local`, un nom sans point), y compris sous leurs écritures détournées
(entier, hexadécimal, octal, `%`-encodée, `\`, points pleine chasse), et `/vscode/proxy/<port>`
(`/proxy/<port>`, `/absproxy/<port>`) sur n'importe quel hôte. Chaque refus dit quoi faire :
`atelier_artefact_creer`, puis `atelier_navigateur_ouvrir`. `evaluate_script` est relu au mieux (une
adresse refusée en toutes lettres dans le script l'est aussi). **Aucune porte de sortie** : ni
variable ni réglage de projet ne le désactive. Mesuré sur le pod le 12/10 avant le hook : un Chrome
d'agent lisait `file:///etc/hostname` et atteignait wikichat sur `127.0.0.1:3777`. La cohérence le
vérifie à blanc comme `garde_bash` (`file://` doit sortir en code 2).

**Ce que ça ne fait pas.** Le contrôle de cohérence ne vérifie qu'un projet par profil (la
vérification complète se lance à la main, §14) et ne répare rien ; pas de vérification des
créations par le navigateur ; pas de notification hors de
l'Atelier ; pas de page Gardiens (décision J-i).

**Code** : `mcp_gateway/gardiens/` (`executeur.py`, `controles/`, `gestes.py`, `reparations.py`,
`garde_bash.py`, `api.py`, `gardiens.json`), `atelier/automates.py`, `lancements.py` ;
`web/js/views/gardiens.js`, `lancements.js`. **Doc** : [`vision/gardiens.md`](vision/gardiens.md).

---

## 13. Onyxia et déploiement d'un projet

**Intégré** (lot « profils » ; mandataire écrit et testé, liaison réelle d'un projet à un pod non
vérifiée).

**À quoi ça sert.** Relier un projet à un pod (ou à un service) Onyxia, et, s'il le faut, au GPU,
pour que ses agents y travaillent sans recevoir tout Onyxia.

**Déclarer.** `atelier_projet_deployer_declarer(projet, pod | service, namespace?, gpu?,
commande?, port?)` (engageante : aperçu, puis « Oui ») écrit le bloc `deploiement` de
`.atelier/projet.json` et attache la session `proj-<slug>` au pod ; `retirer: true` enlève la
liaison, « Annuler » remet l'état d'avant.

**Ce que reçoit un agent code** (par le mandataire `/mcp/onyxia/projet/<slug>` de l'Atelier) :

| Déclaration | Outils |
|---|---|
| aucune | aucun outil Onyxia |
| `pod` | `exec`, `job_poll`, `read_file`, `write_file`, `list_files`, `session_status`, `project_bind`, bornés à `proj-<slug>` et à son pod |
| `service` | `service_status`, `service_deploy`, `service_stop`, `service_warm`, `service_provision`, `yaml_path` imposé |
| `gpu: true` | en plus `gpu_status`, `gpu_switch` (sans préemption), `gpu_release` |

Un argument imposé qui diffère, ou un argument non prévu, est refusé. L'Assistant reçoit les 24
outils (`/mcp/onyxia`). `expose_public` et `unexpose_public` sont refusés à tout modèle.

**Ce que ça ne fait pas.** `exec` donne un shell dans le pod du projet : la borne est le pod, pas
ses droits. Un projet choisit un pod **ou** un service. Le correctif du serveur Onyxia
(`Content-Length` sur les 202) n'est pas déployé ; le mandataire le contourne.

**Code** : `atelier/onyxia_projet.py`, `commandes/deploiement.py`, `commandes/structure.py`.
**Doc** : [`onyxia-projet.md`](onyxia-projet.md).

---

## 14. Vérificateur de cohérence

**En service** (0 écart constaté au déploiement de la vague 2 : 27 dossiers, 4 surfaces).

**À quoi ça sert.** Vérifier, avec le vrai binaire `claude`, que chaque surface donne à l'agent ce
que dit son profil. Pour chaque projet (ou un échantillon) et le dossier de l'Assistant, et pour
chaque surface (app, VS Code, terminal interactif, `bash -lc`), il lance
`claude -p --output-format stream-json`, lit `system/init` et compare : serveurs, outils,
version, mode, modèle, effort, outils interdits au profil `code`, méta-outils de l'Assistant,
WebSearch refusé, hook de garde exécutable. Aucun secret affiché.

**Qui s'en sert.** La personne ou un agent qui travaille sur l'Atelier, sur le pod :

```bash
~/work/bin/atelier-verifier-coherence              # tous les projets, toutes les surfaces
~/work/bin/atelier-verifier-coherence --rapide     # un projet par profil
~/work/bin/atelier-verifier-coherence --projets carte,assistant --surfaces app,vscode --json
```

Sortie 0 sans écart, 1 sinon.

**Planifié** (intégré, pas encore vu tourner sur le pod) : le gardien Cohérence le lance une fois
par jour, à 5 h 40 et dix minutes après chaque démarrage de l'exécuteur (contrôle
`coherence.surfaces`, `gardiens/controles/coherence.py`) : `--rapide --json`, 45 s au plus par
surface, plafond de 540 s au-delà duquel le vérificateur et les `claude` qu'il a lancés sont tués.
Chaque écart est une alerte de la vue Agents (carte « Cohérence »), fermée quand il disparaît ; un
plafond atteint est une alerte d'erreur, qui ne ferme rien.

**Ce que ça ne fait pas.** Il ne répare rien. Le contrôle quotidien ne couvre qu'un projet par
profil (le plus récemment modifié).

**Code** : `bin/atelier-verifier-coherence`, `atelier/coherence.py`.
**Doc** : [`coherence-projet.md`](archives/chantiers/coherence-projet.md), [`coherence-outils-audit.md`](archives/chantiers/coherence-outils-audit.md).

---

## 15. Voix

« Parler » et « Dicter » demandent le service voix (`voix/`, chart `charts/voix`, image `ghcr.io/nic01asfr/atelier-voix`), qui
s'installe à part ; sans lui, les boutons n'apparaissent pas. Cette section dit ce que voit la personne, ce que fait le service,
comment l'Atelier le relaie, ce qu'il peut y faire et ce qui en a été mesuré.

### À l'écran

« Parler » n'apparaît que si le service est installé (`GET /v1/voix/etat`). On ne parle qu'à un Assistant : ailleurs, le bouton
mène à celui du projet, ou à l'Assistant général, et le micro attend le clic suivant. Le brouillon reste intact sous la bande.
Échap fait taire la voix sans quitter ; « Arrêter le travail » la fait taire aussi, et reste visible tant que l'agent travaille.
Micro coupé, tenir la barre d'espace ou le bouton du micro permet de parler le temps de l'appui. Quitter la conversation, la
page ou la session ferme le micro. Une ligne coupée se reprend trois fois (1, 2 et 4 s), puis la conversation continue par écrit.

« Dicter » écrit dans la zone de saisie, dans toute conversation et avant qu'elle existe ; il n'en crée aucune. Le texte provisoire
est souligné. Taper, effacer ou déplacer le curseur gagne toujours : la suite s'écrit au curseur, une seconde après la dernière
frappe ; la ponctuation qui la séparait du texte déjà écrit peut manquer. Ctrl+Z retire une phrase d'un coup, si le curseur était
dans le champ. Rien ne part seul, même si l'on dit « envoie » : « Envoyer » et Entrée coupent le micro, laissent la phrase finir
de s'écrire (deux secondes au plus), puis envoient le texte affiché. « Arrêter la dictée » et Échap attendent de même, sans
envoyer ; Échap annule un envoi qui attend. « Parler » et « Dicter » s'excluent. Si la ligne se coupe, le texte dicté reste.

### Ce qu'il fait

Un échange à la fois, de deux heures au plus, sur une liaison ouverte par l'Atelier (contrat `voix/1`) : **conversation**
avec un agent, ou **dictée**. Il reçoit le son à 16 kHz, affiche le texte pendant qu'on parle, relit la phrase finie,
l'envoie à l'agent et dit sa réponse phrase par phrase (trois au plus, le reste à l'écran), sans ses emojis ni ses balises, à 24 kHz pour la page et 16 kHz
pour le téléphone. La parole ou le bouton « couper » font taire la voix. Quand le reste est à l'écran, la voix demande « Je
continue ? » : la note jointe au message suivant dit à l'agent que la personne n'a entendu que le début, pour qu'un « oui »
ne soit pas pris pour la réponse à une question qu'elle n'a pas entendue. Aucun son n'est conservé ; le journal ne garde que
la durée, le nombre de prises de parole et les délais. L'accord reste à l'écran (`vision/decisions.md` A-8) : à un
message dit alors qu'une demande s'est endormie, la voix répond « Votre accord se donne à l'écran. ». Si l'agent répond à un
message dit sans qu'un mot de sa réponse ait pu être lu, elle dit « La réponse est à l'écran. ». Couper une réponse ne fait
pas perdre la demande d'accord qui la suivait : la voix la redit une fois, sauf si elle a été réglée entre-temps.

Un bruit se lit souvent en anglais. Une phrase courte dont tous les mots sont des mots-outils étrangers est réécoutée, puis
refusée ; « No, no. » reste un « non, non », et « T. », s'il se relit pareil, un « stop ». Un ou deux de ces mots après un
point sont ôtés, comme le « So she » relevé à la voix ; un titre ou une phrase anglaise que la personne cite reste. À une
phrase refusée, la voix répond « Pardon, je n'ai pas compris. », deux fois de suite au plus, et rien si une réponse est
attendue. Une longue énumération de noms dans une phrase (cinq virgules au moins) s'arrête au troisième (« et d'autres »), puis « La liste
est à l'écran. » et la suite de la phrase : seuls se taisent les noms entre guillemets, en gras, en code ou d'un seul mot. La
consigne le demande aussi à l'agent, qui récite encore la liste environ une fois sur trois.

**L'agent répond à une phrase dite sans raisonner d'abord** : à la voix, le raisonnement est un silence. Le relais
(`relais_llm.py`) reconnaît la note jointe à la phrase et demande la première réponse avec l'effort `none`. Dès qu'un outil a
répondu, l'agent raisonne de nouveau : sans cela, il se trompait en lisant ce qu'il venait de chercher. Un message écrit garde
son raisonnement, dans la même conversation, sans relancer l'agent. Un modèle qui refuse cet effort raisonne comme avant ; de
même le compte Claude et les fournisseurs que l'Atelier traduit (Albert), qui ne passent pas par là.

### De la page au service

La page ne parle qu'à l'Atelier, qui relaie sans lire ni garder (`voix_routes.py`, `voix.py`). Elle ne voit ni l'adresse du
service, ni son jeton, ni l'accès à la conversation.

| Route | Effet |
|---|---|
| `GET /v1/voix/etat` | `installee`, `joignable`, `occupee` ; répond en moins de deux secondes ; un bon état sert cinq secondes, un mauvais est relu à chaque demande |
| `POST /v1/voix/preparer` | réveille l'agent de la conversation pendant que le micro s'ouvre ; `reveille` est vrai s'il est prêt, même s'il l'était déjà, faux s'il travaille ou n'a pas pu démarrer |
| `WS /v1/voix/conversation/{id}` | un échange avec un Assistant, contrat `voix/1` |
| `WS /v1/voix/dictee` | une dictée ; le service ne reçoit alors aucun accès |

**On ne parle qu'à un Assistant** (celui de l'Atelier ou d'un projet), jamais dans une conversation rangée ni dans celle d'un
agent lancé. La dictée, elle, sert partout.

**Un seul échange à la fois.** En ouvrir un second ferme le premier, dans un autre onglet comme après une page disparue ;
l'Atelier attend que le service ait rendu sa place, et le second passe du premier coup. Remplacé pendant qu'il attend, un
échange l'apprend aussitôt. L'accès à la conversation tombe à la
fin de l'échange, quelle qu'en soit la cause.

| Fermeture | Sens |
|---|---|
| 4401 | session finie |
| 4403 | page étrangère, ou conversation à qui on ne parle pas ; un message `erreur` dit alors pourquoi |
| 4409 | remplacé par un échange plus récent |
| 1011 | service non installé, injoignable, ou qui refuse le jeton (le journal dit pourquoi) ; ou ligne rompue entre l'Atelier et lui |

**Le réveil** démarre le processus de l'agent sans lui écrire, avec exactement les réglages qu'aura le tour dit (hors du mode
libre) : la première phrase le trouve prêt. Il ne touche jamais un agent qui travaille, ne prend la place de personne quand
toutes sont prises, et un processus réveillé pour rien s'éteint comme les autres. Les conversations gardées sur le volume sont
recopiées dès le démarrage de l'Atelier : laissée au premier agent, cette copie faisait attendre 32 s la première phrase dite
après un redémarrage (3,5 Go). Un agent demandé pendant la copie en attend la fin. À froid, 5,5 s et 11 s d'écart ont été
mesurées sur deux conversations ; le gain exact du réveil n'est pas mesuré.

**Réglages › Voix** dit l'état du service, et quoi faire quand il manque ou ne répond pas.

### Appeler depuis un vrai téléphone

*Essayé avec un faux téléphone et un faux relais seulement : jamais encore avec un vrai appel.*

« Appeler l'Assistant », le combiné en haut de l'écran, demande à l'Atelier de décrocher, puis votre téléphone compose le numéro du
téléphone dédié. Celui-ci décroche, dit « Bonjour, je suis l'assistant de l'Atelier, une intelligence artificielle. », et vous
parlez à l'Assistant général dans la conversation « Messages du téléphone », celle des SMS (§6.3).

- **Il ne décroche que si vous l'avez demandé**, dans les deux minutes, et une seule fois. Sans cela, il sonne comme un
  téléphone ordinaire. La demande est un geste de la personne : la clé
  de l'Atelier seule reçoit un refus ;
- **Les règles sont celles des SMS** : l'Assistant lit librement, et ce qui modifie quelque chose attend votre accord à l'écran.
  Rien ne s'accorde au téléphone ;
- **Une coupure du réseau de 10 s au plus** ne met pas fin à l'appel : la phrase reprend. Un appel dure 30 minutes au plus ; la
  voix prévient à la 29e ;
- **Un seul échange à la fois** : pendant un appel, « Parler » et « Dicter » répondent que la voix est occupée, et inversement ;
- **Les SMS doivent être ouverts** : les deux passent par la même ligne. Les couper coupe les appels.

**Le numéro se falsifie.** Quelqu'un qui imiterait le vôtre pendant ces deux minutes, avant votre propre appel, serait
décroché à votre place. Il pourrait alors poser des questions sur vos projets, et rien modifier sans votre accord à l'écran.

**Ce qui est exposé.** Avec `telephone.hostname`, une adresse publique où seul `/telephone` répond. Pour l'ouvrir, il faut un
billet donné par l'Atelier pour cet appel, bon une minute et une seule fois, et la preuve que le téléphone connaît la clé de
liaison, qui ne passe ni par le relais, ni par cette adresse. Huit liaisons au plus attendent de se présenter ; une neuvième
prend la place de la plus ancienne. Après une coupure, le téléphone revient
avec un jeton qui change à chaque fois. Ni la clé, ni le numéro, ni ce qui est dit ne va au journal.

| Route | Effet |
|---|---|
| `GET`, `PUT /v1/ligne` | `appels` : ouverts, possibles, téléphone lié, attente, appel en cours, dernier appel ; ouvrir ou couper |
| `POST /v1/ligne/liaison` | le lien à coller dans le téléphone, montré une fois ; le refaire remplace la clé |
| `POST`, `DELETE /v1/ligne/attente` | décrocher l'appel des deux prochaines minutes, ou y renoncer |
| `POST /appel`, `DELETE /appel/{appel}` | du service voix, pour l'Atelier seul : réserver la voix et obtenir le billet, ou finir l'appel |
| `WS /telephone` | du service voix, publique : l'appel, contrat `voix/1` |

L'Assistant n'appelle pas encore de lui-même. Si le téléphone disparaît sans prévenir, le service met jusqu'à une
demi-minute à rendre la place. Redémarrer l'Atelier raccroche.

### Ce qu'il peut faire dans l'Atelier

L'Atelier lui remet, pour un échange, un accès à une seule conversation (`acces_conversation.py`) : deux heures au plus (35 minutes pour un appel),
gardé en mémoire sous forme d'empreinte, perdu au redémarrage. Il ouvre trois routes et rien d'autre ; ni la clé du
propriétaire, ni le cookie de l'interface, ni l'accès du téléphone n'ouvrent ces trois-là.

| Route | Effet |
|---|---|
| `POST /v1/acces/message` | écrit à l'agent, avec une note que lui seul lit ; 20 messages par minute au plus |
| `GET /v1/acces/live` | suit la conversation en direct ; l'ouverture redonne la demande et les messages qui attendent |
| `POST /v1/acces/interrompre` | arrête la réponse en cours |

Un accès fermé ou périmé reçoit 401, une conversation rangée ou supprimée 410, et le flux ouvert se termine en une ou deux
secondes. Renouveler la clé du propriétaire ferme tous les accès.

**Une phrase dite n'est pas la personne** : elle ne confirme rien et ne répond pas à une demande d'accord, qui reste posée à
l'écran, même endormie. Couper à la voix arrête la réponse, mais ne retire pas un « oui » donné à l'écran.

**Un travail demandé à la voix ne tourne jamais en mode libre.** Dans une conversation en mode libre, la phrase ouvre un tour
en mode `default`. Dite pendant un tour libre lancé à l'écran, elle attend sa fin puis ouvre le sien ; dans un tour qui n'est
pas libre, elle est lue en route. Choisir le mode libre pendant un tour où la voix est entrée ne vaut qu'au tour suivant.
Accorder à l'écran une demande née d'un tel tour le relance hors du mode libre, même après un redémarrage.

La note n'apparaît ni dans le fil, ni dans le titre, ni dans les journaux ; elle est dans l'enregistrement que le CLI fait de
la conversation, donc visible dans VS Code.

### Installer

Le chart `voix` n'est pas publié (`release.yml` n'empaquette que `atelier` et `diffusion`) : il s'installe depuis
le dépôt. Il demande l'adresse publique de l'Atelier (`atelier.url`, remplie par Onyxia). Il crée un Secret
`atelier-voix-acces` (adresse interne et jeton, pour l'Atelier), un volume de 5 Gio pour les modèles et un pod de 2 à
6 processeurs, sans droit dans le cluster, ni adresse publique sauf pour les appels (`telephone.hostname`). L'Atelier lit ce Secret à son démarrage : les commandes sont
dans [`installer.md`](installer.md). Seuls les pods de l'Atelier le joignent, et les contrôleurs d'ingress quand cette adresse est donnée ; il ne sort que vers
les noms et le HTTPS (port 443, réglable par `reseau.portsHttps`, qui ne peut pas être vide). Au premier démarrage il télécharge 1,6 Go de modèles à des
révisions fixes, puis vérifie leur taille et leur empreinte à chaque démarrage. Si le programme de la voix rate deux
démarrages de suite, ou deux synthèses de suite, l'échange en cours reçoit une erreur et `/sante` répond 503 : Kubernetes relance alors le pod. De même
si l'écoute tombe en panne (détecteur de parole ou transcription en échec pendant une seconde de son, en conversation comme
en dictée) : la personne lit « Je n'entends plus : continuez par écrit. ».

### Moteurs, crédits et licences

| Rôle | Moteur | Licence |
|---|---|---|
| Transcription au fil de la parole | NVIDIA Nemotron 3.5 ASR streaming 0.6B (int8, conversion sherpa-onnx) | OpenMDW-1.1 |
| Relecture de la phrase finie | NVIDIA Parakeet TDT 0.6B v3 (int8, conversion sherpa-onnx) | CC-BY-4.0 |
| Fin de tour | Smart Turn v3.2 (pipecat-ai) | BSD-2-Clause |
| Détection de la parole | Silero VAD 5.1.2 | MIT |
| Voix | Pocket TTS de Kyutai : programme compilé 3.3.0 et poids sans clonage de voix | MIT ; poids CC-BY-4.0 |
| Timbre `estelle` | enregistrement de Kyutai | CC0 |
| Exécution | sherpa-onnx 2.0.4, onnxruntime 1.32.0 | Apache-2.0 ; MIT |

La fiche des poids de Pocket TTS interdit en plus d'imiter la voix de quelqu'un sans son accord et de faire passer un son
fabriqué pour un enregistrement vrai.

### Mesures

`voix/banc/mesurer.py`, sur un pod SSPCloud sans carte graphique, 20 phrases, faux agent répondant en 0,9 s, voix de synthèse
en guise de micro. Médianes ; la machine était partagée et chargée. Le réseau et le navigateur n'y sont pas.

| Délai | Visé | 6 processeurs | Sans limite |
|---|---|---|---|
| Fin de phrase → texte | 0,6 s | 1,3 s | 0,7 s |
| Première phrase de l'agent → premier son | 0,35 s | 0,15 s (9 sur 10 sous 0,6 s) | 0,14 s (9 sur 10 sous 0,4 s) |
| Bouton « couper » → silence | 0,3 s | immédiat | immédiat |
| Parole qui coupe → silence, depuis son début | 0,3 s | 0,9 s | 0,6 s |

- **Le texte tarde encore** : après 0,3 s de silence, Smart Turn (0,16 à 0,24 s) et la relecture (0,26 à 0,46 s) travaillent
  ensemble ; la transcription en direct n'est vidée que si la relecture ne rend rien, ou lit un mot court dans une autre
  langue. Sans limite, le silence et la relecture font déjà 0,6 s, la détection de la fin de la parole et la file de
  l'écoute environ 0,1 s de plus. À 6 processeurs (1,2 à 1,3 s sur trois passages), la question n'est posée que 0,7 s après
  la dernière parole au lieu de 0,3 : décoder 0,32 s en direct prend 0,28 s, la file prend du retard ; la relecture prend
  ensuite 0,46 s.
- **La liaison « D'accord. »** part avant presque chaque réponse quand l'agent met 0,9 s à répondre ; quand il répond vite,
  sa voix attend derrière.
- **La parole qui coupe** : le son baisse après 0,1 s et se tait après environ 0,6 s (0,8 à 1 s à 6 processeurs). Elle n'est
  reconnue qu'après 0,3 s de voix nette, voulu pour qu'un bruit ne coupe pas.
- **Mots courts** : la relecture se trompe parfois. Dits seuls, « we » et « way » sont rendus « Oui. », « no »
  « Non. » et « top » « Stop. » ; « what » n'est pas compris, car ce peut être un « Quoi ? » ; d'autres erreurs restent
  (« Oui. » lu « We're not. », « Stop. » lu « T. » : ces deux-là sont désormais réécoutés). La consigne orale demande à l'agent de faire confirmer un mot seul avant
  une action qui ne se défait pas.
- **Bruits imités** : clics, clavier et toux ne font pas une phrase ; un raclement de gorge en fait presque toujours une
  (« Oh. », « So »). Relus seuls par Parakeet, hors de la détection de parole, une toux ou des clics donnent parfois
  « Yeah. ».
- **Fin de tour** : avec une hésitation de 0,4 à 1 s au milieu, la phrase est souvent conclue trop tôt, puis réunie par la
  reprise, y compris sur un son de téléphone (silences à -90 dB). Au dernier passage, toutes l'ont été sauf une, à 1 s de
  pause : c'est la limite de la reprise.
- **Mémoire** : 1,8 Go pour le service, 0,5 Go au plus pour Pocket TTS.

**Le temps du modèle**, mesuré le 30 décembre avec le vrai CLI et qwen4-35b-moe, les trois réglages en même temps, sur trois
questions posées cinq fois chacune. Médianes, du départ de la question au premier mot :

| Question | Raisonner toujours | Pas avant le premier outil (retenu) | Jamais |
|---|---|---|---|
| « Quel projet mérite mon attention en premier ? » | 4,0 s | 0,4 s | 0,5 s |
| « Où en est ce projet ? » | 4,3 s | 3,4 s | 2,0 s |
| « Tous les agents qui ont travaillé cette semaine » | 49,8 s ; 5 réponses justes sur 5 | 7,6 s, réponse finie à 23,6 s ; 4 sur 5 | 1,4 s ; 1 sur 5 |

La troisième demande plusieurs recherches et reste longue, jusqu'à 44 s : la voix meuble. Le premier mot est alors parfois une
annonce (« je regarde »), pas la réponse. Les autres efforts, `thinking: disabled` et un budget de raisonnement n'ôtent rien au
raisonnement de ce modèle.

**Premier essai avec une vraie voix**, le même jour, dans la page, avant ces deux corrections : une dictée et deux questions
comprises et répondues ; 34,8 s d'attente pour la première (la copie), environ 10,8 s pour la seconde (le raisonnement).

**Second essai avec une vraie voix**, le 31 décembre, après ces deux corrections : quatre échanges, 17 prises de parole. De la
fin de la phrase au premier son : 1,7 à 2,2 s en médiane par échange, 2,9 s au pire. Il a montré les bruits pris pour des
phrases, une liste de 21 noms lue en entier et un « je n'ai pas d'historique » faux, corrigés depuis et pas réessayés à la voix.

### Ce qui n'est pas vérifié

Le relais et le réveil ne sont essayés que sur un poste, avec le vrai serveur du service, une séance de carton et un faux
CLI ; l'écran, dans Chrome seulement, avec un micro factice. L'essai
avec une vraie voix tient en deux essais, d'une vingtaine de prises de parole en tout. Restent : une voix en français dans la pièce,
que rien ne distingue de celle de la personne ; l'écho d'un haut-parleur, couper la parole avec une vraie voix, une
demande d'accord en pleine conversation orale ; un téléphone, Safari, Firefox, un lecteur d'écran. Les pannes de l'écoute et de la voix n'ont été provoquées qu'avec de faux
moteurs et un faux programme ; l'effet des notes sur un vrai agent n'a pas été essayé.

À part, un projet du pod sert aussi un STT (faster-whisper) et un TTS (Kokoro) auto-hébergés avec un serveur MCP
(`dire`, `ecouter`), sans passer par l'interface de l'Atelier ([`consignes/stt-tts-atelier.md`](consignes/stt-tts-atelier.md)).

---

## 16. Combinaisons d'usage

### Une création serveur, testée par l'agent, puis montrée

1. La personne, dans une conversation du projet : « fais-moi une carte des parcelles, servie par
   une petite application ».
2. L'agent : `atelier_artefact_creer("carte", mode="serveur")`, complète `artefact.json`
   (`commande` avec `{port}`, `sante`, `protocoles`), `atelier_artefact_verifier`, puis
   `atelier_artefact_demarrer`. En cas d'échec, `atelier_artefact_journal`.
3. Il vérifie lui-même : `atelier_navigateur_ouvrir(chemin="carte/")`, `navigate_page` vers
   l'adresse rendue, `take_snapshot`, `list_console_messages`. La personne voit son navigateur en
   direct dans le panneau.
4. Il corrige, recharge, puis `atelier_montrer("carte")` : la création s'ouvre dans le panneau,
   à côté du fil.
5. La personne l'épingle au projet pour la retrouver dans toutes les conversations.

### Une connexion qu'un agent ne peut pas faire seul

1. L'agent navigue vers un site qui demande une connexion ou un CAPTCHA, et le dit.
2. La personne clique « Prendre la main » dans l'onglet « Navigateur de l'agent », se connecte.
3. Elle rend la main : l'action de l'agent qui attendait repart avec la « Note de l'Atelier » ;
   l'agent relit la page et continue. La connexion dure le temps de la conversation.

### Une alerte de gardien, jusqu'à la preuve dans le journal

1. `sante.ci-main` constate que la CI de `main` est rouge : une alerte ouverte, visible sur la
   carte du gardien Santé (vue Agents) et sur la carte de l'Atelier.
2. Si le contrôle déclare `proposer` avec un projet, après 24 h le gardien demande un
   réparateur : l'Atelier lance un agent sur `gardien/sante/<date>-…`, visible dans « En cours et
   récents ».
3. À la fin du tour, la proposition arrive dans « À valider » : constat, commits, écart.
4. La personne accepte : `atelier_reparation_fusionner` fusionne la branche, sans pousser.
5. Le journal montre la chaîne : contrôle, lancement, validation, fusion, avec leurs acteurs ; au
   prochain passage, le constat disparaît et l'alerte se ferme.

Aujourd'hui, l'étape 2 demande d'ajouter un `projet` au `proposer` de `sante.ci-main` dans
`gardiens.json` ; sinon la chaîne s'arrête au signalement.

### Déléguer depuis l'Assistant

1. « Ajoute un export CSV au Lecteur Grist. »
2. L'Assistant cherche au besoin (`gateway_find_tools`), puis `atelier_lancer_agent(projet,
   message)` : un aperçu s'affiche, la personne répond « Oui ».
3. Un agent code part dans le projet, sous son profil et son mode, avec un plafond de durée.
4. L'Assistant suit par `atelier_lancements`, et rend compte en trois lignes depuis l'état du
   lancement ; le travail est lisible dans la conversation lancée, vue Code.

### Retrouver une décision passée

Un agent code, avant de changer un format de fichier : `atelier_rappel("format export csv")`, puis
`atelier_fiche("3fa9c1d2")` sur la ligne pertinente. S'il faut l'avis d'un autre projet :
`contact_agent` vers un agent de ce projet, `status="over"`, `expects_reply=true`.

### Un nouvel agent planifié

L'Assistant : `atelier_agent_creer(...)` avec un budget ; l'agent naît désactivé. La personne
l'active dans la vue Agents (« Activer »), et le coupe au même endroit. Ses propositions arrivent
dans « À valider ».

---

## 17. Ce qui n'existe pas encore

| Prévu | Où c'est décrit | État |
|---|---|---|
| « Montrer » de la personne vers l'agent (un clic ou une sélection dans le panneau) | `vision/panneau.md`, J5 | pas fait ; le bouton « Montrer » du catalogue ouvre une création dans le panneau |
| Brouillon, installation, partage d'une création ; registre des promotions | `vision/ecosysteme.md`, J8 | pas fait |
| Connecteur fait maison d'un projet, appelable depuis claude.ai | J9 | pas fait |
| Vérification des créations par le navigateur, par les gardiens | `vision/synthese.md` §2 | pas fait |
| Vue de la carte, tableaux de bord système | `architecture-transverse.md` §5.3 | pas fait (la carte n'est lue que par l'Assistant) |
| Coût par acteur au relais LLM | T18 | pas fait |
| Capacités courtes par conversation (fermer l'accès complet par la clé du propriétaire) | `vision/profils-acces.md` | pas fait |

---

## 18. Repères : processus, ports, scripts

| Processus | Adresse | Rôle |
|---|---|---|
| Atelier | port 8787 (interface, `/v1`, `/mcp`, `/vscode/`) | le service |
| Hôte des applications | port 8788, second Ingress `…-apps` | créations, bureaux, écran du navigateur |
| Relais LLM | `127.0.0.1:8790` | chemin unique vers le modèle, compaction |
| Gardiens | `127.0.0.1:8791` | contrôles, alertes, pilotage par l'Atelier |
| wikichat | `127.0.0.1:3777` | coordination, connaissance, Pilote |
| Créations serveur | `127.0.0.1:19000-19099` | ports attribués par l'Atelier, jamais à ouvrir à la main |

Scripts posés dans `~/work/bin/` par `install/atelier-init.sh` :

| Script | Usage |
|---|---|
| `atelier-app` | créations sans MCP : `liste`, `creer`, `verifier`, `demarrer`, `arreter`, `journal`, `montrer`, `ouvrir-navigateur` |
| `atelier-relancer` | relancer le service sans tuer par motif (détenteur du port par l'inode de sa socket) |
| `atelier-verifier-coherence` | le vérificateur du §14 |
| `atelier-chrome`, `atelier-chrome-onglets.mjs` | lanceur du navigateur de l'agent et son filtre (plafond, écran, pause) |
| `atelier-claude-vscode` | enveloppeur de `claude` pour VS Code et le terminal (secrets, mode) |
| `atelier-entetes-mcp` | dit au serveur `atelier` quelle conversation l'appelle |
| `atelier-bashrc` | charge `claude-env.sh` avant la garde non interactive de `~/.bashrc` |
| `atelier-figer-le-travail.sh` | hook `SessionEnd` (posé par l'installation) : commite le travail non commité, sans pousser |
| `node-relais` | lance un serveur MCP en JavaScript avec le `node` épinglé de l'Atelier |

Installation et réglages : [`installer.md`](installer.md). Consignes des agents :
[`consignes/`](consignes/README.md).
