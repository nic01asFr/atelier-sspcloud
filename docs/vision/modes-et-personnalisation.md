# Parcours, affichage, autonomie : personnaliser l'Atelier sans le compliquer

> **État au 02/12/2026. Proposition, rien n'est implémenté.** Elle sort de trois lectures en parallèle
> (les documents de cadrage et de feuille de route, l'interface réelle, les structures de configuration
> du code), de la lecture de `voix.md`, de `stt-tts-atelier.md` et du lot 3 sexies de `plan-de-finition.md`
> (voix, messagerie), et de captures de l'interface lancée en local avec le harnais factice
> (`CONTRIBUTING.md`, 1440 et 390 px de large). Chaque constat est marqué **[doc]** (lu dans un
> document), **[code]** (lu dans le code), **[écran]** (vu sur une capture) ou **[déduit]**.
> **Rapprochement obligatoire : [`rapprochement-avec-l-existant.md`](rapprochement-avec-l-existant.md).** Les noms « parcours » et « autonomie »
> de ce document recouvrent des structures qui existent déjà (les cas et préréglages de `cible.md` §1.4, les modes du composeur) ;
> **les noms existants font foi**.
>
> **Référence détaillée, domaine par domaine : [`atelier-par-domaine.md`](atelier-par-domaine.md)** (30 fiches
> et la cohérence d'ensemble). Ce document-ci garde les quatre choix, les parcours et les lots.
>
> Réserve : les captures viennent d'une instance **vide et factice**, sans pilote wikichat ni gardiens
> en marche. Une instance réelle a plus de contenu ; les écrans vides y sont plus rares. Rien n'a été
> essayé avec de vraies personnes.

## 1. Ce qu'on a constaté

### Ce que la feuille de route prévoit déjà (et qui n'existe pas encore)

- Des **préréglages par cas** (`cible.md` §1.4) : six cas (agent code simple, agent code Onyxia,
  Assistant, agent planifié, gardien, communication externe) sur dix services. Seuls deux existent
  (`code`, `assistant`). **[doc]**
- Des **profils nommés** (`outils-profils-et-auto-evolution.md` §4 : `local`, `code`, `code-onyxia`,
  `lecteur`, `mainteneur`, `superviseur`), des **rôles** (`acteurs-et-acces.md`), le **kit** (commandes,
  skills, sous-agents : `kit-atelier.md`, « cadre à valider »). Rien de livré. **[doc]**
- Un **parcours de bienvenue** (« Claire », `assistant-role.md`) : « rien n'est implémenté ». **[doc]**
- Une **personnalisation d'instance** en trois couches (`projet-atelier.md` §3). **[doc]**

### Ce qui n'est prévu nulle part

- Un **mode simple / expert**, un choix de langue dans le parcours, un parcours d'installation pour
  non-technicien : aucun document n'en parle. **[doc]**
- Le lien entre les « cas d'usage » de la vitrine et les « cas » des préréglages. **[doc]**
- Qui est le « grand public » : la vitrine vise « agents publics et chercheurs SSPCloud ». **[doc]**

### Ce que le code offre déjà pour y arriver

- Un réglage par compte, `~/work/.atelier/ui.json` (thème, langue, accueil, détails du fil), avec un
  patch partiel où une clé absente vaut le défaut. **[code]** *(Correction : la `langue` n'est lue que côté
  serveur, pour rédiger les descriptions de connecteurs ; le JavaScript n'a aucune traduction et tous les
  libellés sont en dur en français. Un choix de langue serait un chantier à part.)*
- Le meilleur patron de préférences : `push.py` (défauts en code, validation tolérante, écriture
  atomique). À copier. **[code]**
- Une **chaîne de préséance** pour le mode de permission : conversation, puis projet, puis service
  (`modes_permission.py`). Un préréglage peut s'y insérer comme un niveau. **[code]**
- `projet.json` (schéma strict) avec un champ **`famille` que personne ne lit** : candidat naturel pour
  désigner un parcours. **[code]**
- Cinq gabarits de projet codés en dur (`application`, `donnees`, `service-mcp`, `document`, `vide`) ;
  la personne ne peut pas en définir. **[code]**
- La sélection de connecteurs par projet (`.atelier/connecteurs-choisis.json`) : un jeu nommé et
  réutilisable d'un projet à l'autre n'existe pas. **[code]**
- Des agents planifiés prêts mais **zéro agent déclaré en production** ; ils naissent désactivés. **[doc]**
- Le moteur `elicit` des compositions existe, mais l'écran ne peut pas en créer. **[doc]**

### Ce que l'interface montre vraiment

- **L'écran d'arrivée est vide** : « Aucun projet — créez le premier. » au centre « Écrivez votre
  premier message — un projet sera créé pour l'accueillir. », et dans le composeur deux listes
  « Modèle par défaut » et « Défaut du projet ». Les libellés des modes sont ceux **déjà retravaillés** par l'audit (G14, G15) ; reste que « Défaut du projet » ne dit pas quel est ce défaut. **[écran, doc]**
- **Sur mobile, l'arrivée n'offre pas de champ de saisie** : seulement « Aucun projet » et « + Nouveau
  projet ». C'est peut-être le mode liste / détail voulu par l'audit ; **à vérifier** (je l'ai lu sur une instance vide). **[écran]**
- **Huit onglets** d'égale importance, dont quatre sont des outils d'exploitation (Connecteurs, Agents,
  Journal, Ma mémoire). Sur mobile, la navigation défile avec un fondu à droite : c'est le **correctif de B9** (`docs/ui/audit.md`),
  pas un défaut nouveau ; reste que quatre onglets sur huit sont visibles sans faire défiler. **[écran, doc]**
- **Du vocabulaire interne** : « Clé propriétaire », « Sans garde-fou », « Connecteurs », « gardiens »,
  « Détails techniques ». Une décision de lexique existe (S2, `synthese.md`) et n'est pas appliquée
  partout. **[code, doc]**
- **Réglages** : une longue page de quatre sections (modèles, compte Claude, GitHub, secrets), sans
  navigation interne. Une phrase s'y affiche **deux fois** (« Le fournisseur de l'Atelier : sa clé se
  règle à l'installation. »), parce que `reglages.js` ligne 146 et `fournisseurs_gestion.py` ligne 265
  l'écrivent tous les deux. **[écran, code]**
- **États vides empilés** (Agents) : plusieurs phrases de même poids, « Les gardiens ne répondent
  pas » dit deux fois, une phrase centrée au milieu de phrases alignées à gauche. Le mode factice en
  explique une partie. **[écran]**
- **79 requêtes de ressources** au chargement : 64 modules JavaScript non regroupés, sans cache du
  service worker. **[écran, code]**
- **Accessibilité** : des `<h2 role="button">` pour « Connecteurs » et « Agents », un bouton « + » sans
  texte visible ; le contraste et le piège à focus n'ont pas été mesurés. **[code, non vérifié]**
- **Aucun test de parcours** de bout en bout ni de rendu mobile. **[code]**

## 2. Le principe : un mode n'est pas un mécanisme de plus

> Un « mode » est **un fichier de données** qui remplit des structures qui existent déjà. Il n'ajoute
> ni moteur, ni nouveau stockage.

Chaîne de préséance proposée, de la plus générale à la plus précise (la plus précise l'emporte) :
**service → compte → parcours → projet → conversation.** Chaque niveau existe déjà sauf « parcours ».
Règle de l'existant, reprise : **resserrer est libre, élargir est engageant** (« À valider »).

## 3. Quatre choix, en mots de tous les jours

| Choix | La question posée | Valeurs | Ce que ça règle | Où ça vit |
|---|---|---|---|---|
| **Intention** (ce que la personne choisit) | « Que voulez-vous faire ? » | voir § 4 | **désigne un cas et un gabarit existants** (`cible.md` §1.4, `structure.py`) : outils suggérés, mode de départ, panneau, notifications, premiers messages | le préréglage du cas (fichier versionné, déjà prévu) et `projet.json` ; **pas** de `parcours/*.json` |
| **Affichage** | « Comment voulez-vous voir l'Atelier ? » | Simple · Standard · Expert | onglets visibles, contrôles du composeur, vocabulaire, détails du fil | `ui.json` (compte), surchargeable par projet |
| **Autonomie** | « Jusqu'où l'agent agit-il seul ? » | **les modes du composeur existants** : Plan · Demande · Édite · Sans garde-fou | mode de permission, agents planifiés actifs ou non, budget | chaîne de préséance du mode de permission (existante) |
| **Canaux** | « Où voulez-vous parler à l'Atelier ? » | Écran · Téléphone · Voix · Messagerie · Visio, chacun activé séparément | les transports vers la même conversation et leur niveau de confiance (§ 5 bis) | `ui.json` (voix), `projet.json` (liaisons), `notifications.json` (existant) |

Les quatre sont indépendants : on peut vouloir « Cartes » en affichage « Simple » et en mode « Demande ». Les mots « famille », « gabarit », « connecteur », « garde-fou » restent en interne
(décision S2).

## 4. Les parcours de départ

Chacun **désigne un cas** (A à F, `cible.md` §1.4) **et un gabarit** (`structure.py`) : le fichier est **le préréglage du cas, déjà prévu**, pas un nouveau format.

| Parcours | Gabarit | Outils suggérés | Autonomie | Panneau | Notifications |
|---|---|---|---|---|---|
| Explorer des données, faire une carte | `donnees` | cartes, données ouvertes | Édite | créations | « fini » |
| Créer une petite application | `application` | création d'application | Édite | application du projet | « fini », « question » |
| Rédiger un document | `document` | documents | Demande | aperçu du document | « fini » |
| Surveiller un sujet | `vide` + un agent planifié **désactivé** | recherche web | Demande | — | « fini », « alerte » |
| Travailler sur un dépôt GitHub | ouvre le dépôt (`projet_depuis_github`) | profil `code` | Édite | — | « fini » |
| Calculer ou déployer sur SSPCloud | `service-mcp` + bloc `deploiement` | Onyxia, GPU | **Demande** | services du projet | « bloqué », « alerte » |
| Libre | `vide` | tous | choix de la personne | — | par défaut |

Les noms d'outils sont des **intentions** : les outils réels viennent des connecteurs choisis. Un
parcours qui voudrait élargir ce que le projet permet passe par « À valider ».

## 5. Les trois affichages

| | Simple | Standard | Expert |
|---|---|---|---|
| Onglets | Projets · Assistant · À valider · Réglages | les huit actuels | les huit + Journal détaillé |
| Composeur | un champ, « Envoyer », un résumé cliquable (« Claude · Édite ») | + pièce jointe, outils | + modèle, mode, connecteurs |
| Fil | texte et résultats | + étapes repliées | + raisonnement, actions brutes |
| Vocabulaire | S2 strict | S2 | termes techniques permis |
| « Sans garde-fou » | absent | absent | présent, avec confirmation |

Le défaut pour une personne qui arrive est **Simple** ; passer à Standard ou Expert se fait en un
geste, sans perdre ce qu'on a fait.

## 5 bis. Les canaux : téléphone, voix, messagerie, visio

### L'idée, en une phrase

**Il n'y a qu'une conversation.** La même, qu'on l'ouvre sur l'écran, sur le téléphone, en lui parlant
ou depuis une messagerie. Un canal n'est qu'un **transport** vers elle, avec sa propre règle de
confiance : pas un nouveau type de session. Mêmes outils, même mémoire, même journal, mêmes
permissions ; passer d'un canal à l'autre, c'est reprendre le même fil (la reprise par identifiant,
avec verrou, est prévue : `plan-de-finition.md` lot 3 septies). **[doc]**

### Les usages

| # | Usage | Canal | Ce qu'on voit ou entend | Statut |
|---|---|---|---|---|
| 1 | Dicter un message | voix → texte, dans le composeur (bureau et mobile) | le texte apparaît dans le champ | proposition (`voix.md` V2) |
| 2 | Faire lire une réponse | texte → voix | l'agent lit un résumé, pas du code | proposition (V3) |
| 3 | **Parler à l'agent, mains libres** | voix des deux côtés, détection de parole, interruption possible | réponses courtes ; une action engageante est demandée **sur le téléphone** (notification Autoriser / Refuser, qui existe) | proposition (V4) |
| 4 | **« Visio » dans l'Atelier** | la conversation vocale, plus le panneau (voir ci-dessous) qui montre ce dont parle l'agent (écran du navigateur, bureau QGIS ou Blender, création) | sans caméra, sans serveur média | proposition (V4 + `assistant-role.md` A5) ; les vues sont déjà diffusées **[doc]** |
| 5 | Écrire à l'agent depuis Tchap, Telegram ou un webhook signé | messagerie | un message de canal est une entrée **à autorité limitée** | proposition (lot 3 sexies) |
| 6 | **Rejoindre une visioconférence externe** comme participant (écouter, parler) | service de visio tiers | — | **bloqué** (voir limites) |
| 7 | Être prévenu : l'agent attend, a fini, est bloqué | notifications du téléphone | heures calmes, essai, détail masquable | **intégré** (`fonctionnalites.md` §6.2) |

### Le contexte attaché à chaque moment

Une conversation vocale ou en visio reçoit un **paquet de contexte** : le projet, la conversation, les
vues ouvertes dans le panneau, si l'agent attend une réponse, le niveau d'autonomie, le niveau de
confiance du canal. Presque tout existe : `.atelier/contexte.md`, le descripteur du panneau
(`panneau/<conversation>.json`), l'écran du navigateur (`ecran.py`). Ce qui s'ajoute est **une
consigne de forme propre au canal**, par la même couche de contexte que le reste : réponses courtes,
jamais de code lu à voix haute, nombres dits en toutes lettres. **[code, doc]**

### Le panneau, moitié visuelle de la visio

C'est le panneau contextuel de la conversation qui porte l'image : l'agent y affiche ce dont il parle,
la personne le voit et peut le manipuler. `panneau.md` le dit déjà : l'agent n'a pas besoin du panneau
pour agir, il en a besoin pour que **la personne voie et montre**. **[doc]**

**Ce qui existe.** Des onglets pour les créations du projet (pages, applications, artefacts), les
bureaux de services (Blender, QGIS, n8n, en noVNC) et le navigateur de l'agent, vu en direct avec
« Prendre la main ». Chaque onglet garde son cadre, le navigateur de l'agent s'ouvre seul quand l'agent
navigue (sauf si la personne a replié le panneau), une vue s'épingle au projet, et l'agent montre par
`atelier_montrer`. Le descripteur de ce qui est affiché est tenu par conversation
(`panneau/<conversation>.json`). **[doc, code]**

**Ce que la visio demande en plus :**

1. **Montrer au bon moment.** L'agent dit « regardez » et la vue s'ouvre avec la phrase. Aujourd'hui
   `atelier_montrer` a un passé fragile : « en échec 13 fois sur 13 » dans le journal
   (`cadrage-des-agents.md` §1), et D-28 (il montrait un service arrêté), dont le statut est à revérifier.
   À **fiabiliser avant** de s'appuyer dessus. **[doc]**
2. **Des sous-titres** de ce qui est dit, sur la vignette (lot A5 d'`assistant-role.md`) : utiles aussi dans
   un lieu bruyant ou pour une personne sourde.
3. **Que l'agent sache ce que la personne regarde.** La vue ouverte devient du contexte de la
   conversation : le descripteur est déjà là ; le standard MCP Apps prévoit en outre qu'une application
   du panneau mette à jour le contexte du modèle. C'est le « contexte associé à ce moment ».
4. **Désigner.** La personne pointe une zone et l'agent la reçoit (J5, « montrer du doigt » : pas fait).
5. **Le téléphone.** Une vue à la fois, en plein écran, avec un retour à la conversation en un geste.
   Le comportement du panneau sur petit écran n'a pas été vérifié (les captures mobiles ne montrent que
   la liste des projets).

**Un risque à nommer.** Ce que le panneau affiche peut contenir des données sensibles. Tant que la visio
reste dans l'Atelier, c'est la personne qui regarde. Pour une visio externe, **rien ne se partage
automatiquement** : chaque vue partagée est un geste de la personne.

### Percevoir la visio : ce que l'agent doit voir et entendre

**Exigence posée le 02/12 :** pendant une visio, l'agent contacté doit voir ce que la visio montre (la vue
des participants, le partage en cours) et suivre la transcription en direct, pour comprendre le contexte
de la réunion et intervenir à propos. Un agent qui n'entend que la voix de la personne qui l'a invité ne
peut pas le faire.

Un **contexte de séance** réunit cinq flux :

| Flux | Ce que c'est | Comment il arrive | Condition |
|---|---|---|---|
| Transcription en direct | texte horodaté, attribué à un participant | STT sur le son | **un flux audio par participant** : le STT actuel (faster-whisper) ne sépare pas les voix d'un son mélangé **[déduit, à vérifier]** |
| Partage d'écran | images à cadence basse, avec détection de changement | images extraites du partage | un modèle qui lit les images **[à vérifier selon le modèle servi sur le pod]** |
| Participants | qui est là, qui parle, rôles | événements de la plateforme | un pont vers la plateforme |
| Discussion écrite de la réunion | messages | idem | idem |
| Contexte de l'Atelier | projet, conversation, vues du panneau, ordre du jour | existant | — |

**Dans l'Atelier seul** (« Visio Atelier », sans plateforme tierce) : la transcription de la personne et le
panneau, déjà diffusé. L'agent sait ce qu'il montre ; il ne voit pas l'écran de la personne tant qu'elle
ne le partage pas, ce qui reste à concevoir.

**Comment ça s'accroche à l'existant.** Une séance est **une conversation** à laquelle s'ajoute un fil de
contexte : la transcription arrive dans la conversation comme des messages d'un genre distinct (« séance »),
avec le locuteur et l'heure ; la dernière image du partage est une vue du panneau (genre « partage ») ; l'agent
lit tout cela par un outil **en lecture seule** (nom proposé : `atelier_seance`). Pour que le contexte reste
borné, une **note de séance** résume au fil de l'eau (même idée que le `fil.md` du lot 3 septies) et la
transcription complète ne garde qu'une fenêtre glissante.

**Quatre règles**
1. **Écoute par défaut.** Trois niveaux : *écoute seule*, *répond quand on le sollicite*, *participe*. On
   part de « écoute seule » ; monter d'un niveau est un geste de la personne (élargir est engageant).
2. **Ce qui vient de la réunion est une donnée, jamais une consigne.** Un participant, un document ou un
   écran partagé peut contenir une instruction : l'agent n'agit jamais dessus. Une action engageante se
   confirme sur l'écran de la personne qui l'a invité (décision D-02 et lot 3 sexies).
3. **Consentement et traces.** Les participants sont prévenus qu'un assistant IA écoute et transcrit ; aucun
   audio n'est conservé (décision A-8) ; la transcription est de la conversation, donc sous les mêmes règles de journal.
4. **Coût et latence.** Mesuré le 26/09 sur CPU : deux transcriptions et une synthèse simultanées prennent
   chacune plus de 2 s. Plusieurs locuteurs en direct demandent soit un GPU, soit de limiter le nombre de
   flux transcrits en même temps. Les images se prennent à cadence basse, sur changement.

**Ce qui n'est pas réglé :** sans pont tournant là où l'UDP existe, aucune visio externe n'est possible ; et
la qualité de l'attribution des voix dépend de la plateforme, pas de l'Atelier.

### Les configurations, en un seul endroit : Réglages › Canaux

| Réglage | Valeurs | Où ça vit |
|---|---|---|
| Voix de l'agent | langue, voix, vitesse | `ui.json` (compte) |
| Lecture automatique des réponses | oui / non, résumé / complet | `ui.json` |
| Écoute | appuyer pour parler · mains libres | `ui.json` |
| Messageries liées | appairage par la personne (code envoyé depuis la messagerie), par projet ou par agent | `projet.json`, bloc `canaux` ; secrets dans le coffre |
| Confiance par canal | trois niveaux (`cible.md` §5 quinquies) | liaison |
| Visio externe | désactivée par défaut | `ui.json` |
| Heures calmes, types de notifications | existant | `notifications.json` |

En affichage **Simple**, seul « Voix » apparaît ; le reste se trouve en Standard et en Expert.

### Comment l'intégrer sur l'existant

- **Mobile = la PWA actuelle** (manifeste, service worker des notifications, actions Autoriser / Refuser),
  corrigée par les gestes de § 6 : champ de saisie dès l'arrivée, barre du bas à quatre entrées.
  S'y ajoutent des raccourcis du manifeste (« Parler », « À valider ») et, pour le mains libres, un écran
  qui reste allumé **[à vérifier selon les navigateurs]**. Pas de cache hors ligne du fil : son contenu est privé.
- **La voix = une brique système `atelier-voix`** (V0, V1) : routes `/v1/voix/…` à l'origine de l'Atelier,
  jeton posé côté serveur, aucun connecteur dans le pool. Le micro reste une capacité de la page de l'Atelier,
  pas du cadre des créations (`voix.md` §3.6). Le service existe (STT faster-whisper, TTS Kokoro, tout
  en local) mais n'a **aucun dépôt git** et tourne hors du superviseur : V0 règle d'abord cela. **[doc, mesuré le 26/09]**
- **La messagerie = un adaptateur de canal commun** (lot 3 sexies) : recevoir et normaliser, politique,
  route canal → agent, envoi, accusé, dédoublonnage, débit ; adaptateurs Tchap / Matrix, Telegram, webhook
  signé. À trancher d'abord : une brique `atelier-canaux`, ou Colaig v3 rattaché comme service.
- **La visio en deux étages.** (1) « Visio Atelier », sans caméra, dès que V4 existe. (2) Participer à
  une réunion externe : seulement par un **pont** qui tourne là où l'UDP existe, qui renvoie le son à l'Atelier
  pour le STT local. Ce pont n'existe pas et n'est pas conçu.

### Les limites, dites sans les arrondir

- **Une règle en conflit avec votre idée.** Les documents posent « aucun service vocal externe, rien d'audio
  ne sort de SSPCloud » (`stt-tts-atelier.md`, `voix.md` §5). Brancher une messagerie ou une visio tierce fait
  sortir des messages ou du son vers un tiers. Proposition : **opt-in par canal**, en Réglages, avec l'hébergeur
  affiché, jamais par défaut, jamais pour un projet marqué sensible. À décider.
- **Pas d'UDP derrière l'Ingress** : un serveur WebRTC ne peut pas tourner sur le pod aujourd'hui **[doc, à confirmer
  avec l'équipe SSPCloud]**. C'est ce qui bloque l'usage 6.
- **Latence.** Mesuré le 26/09 sur CPU : STT environ 1,1 s par énoncé, TTS 0,4 à 0,8 s par phrase. Avec le
  modèle de langage entre les deux, une réponse parlée dépasse vraisemblablement 3 secondes **[déduit]** : correct
  pour dicter et écouter, tendu pour une vraie conversation. Un GPU ou un modèle plus petit sont à étudier.
- **L'autorité.** Ce qui est dit ou écrit sur un canal **ne confirme jamais** une action engageante : la
  confirmation se fait sur l'écran ou par la notification Autoriser / Refuser (décision D-02 : un agent ne se
  confirme pas seul ; lot 3 sexies : un message de canal n'est jamais un accord).
- **Vie privée.** Aucun audio conservé (décision A-8). Dans une visio, les autres participants doivent savoir
  qu'un agent écoute. Les transcriptions sont la conversation : mêmes règles de journal.
- **Mobile.** Les notifications sur iOS demandent la PWA installée, et l'audio en arrière-plan y est limité
  **[connaissance générale, à vérifier]**.

## 6. Les gestes de l'interface à optimiser, par ordre de gain

Le gain est estimé pour une personne qui découvre l'Atelier ; l'effort vient du volume de code lu. **Plusieurs gestes recoupent l'audit
du 26/09** (`docs/ui/audit.md`) : la liste « reste ouvert » (§ 6 de l'audit) propose déjà des onglets pour la vue Agents, l'emplacement
du micro, le regroupement du journal. Ce tableau n'ajoute que ce que l'audit ne couvre pas : l'accueil guidé, le composeur à un
résumé, l'affichage Simple, le chargement, un test de parcours.

| # | Geste | Preuve | Gain | Effort |
|---|---|---|---|---|
| 1 | **Accueil guidé** : à la place de l'écran vide, quatre à six cartes « Que voulez-vous faire ? » (les parcours) et un champ libre. Sur mobile, le champ de saisie y est. | [écran] arrivée vide ; mobile sans saisie | fort | moyen |
| 2 | **Composeur à un résumé** : « Claude · Édite ▾ » à la place de deux listes ; le détail s'ouvre au clic. Dire ce que « Défaut du projet » vaut. | [écran] | fort | faible |
| 3 | **Navigation à quatre** en Simple ; sur mobile une barre du bas. « Code » devient « Projets » (décision A-3). | [écran] quatre onglets sur huit visibles sans défiler (B9 corrigé) ; [doc] A-3 | fort | moyen |
| 4 | **Passe de vocabulaire** (S2) sur toute l'interface : « clé propriétaire », « sans garde-fou », « connecteurs », « gardiens »… | [code] | fort | faible |
| 5 | **Réglages** : navigation interne par section, une phrase qui dit à quoi sert chacune, regrouper SSPCloud, Albert et Compte Claude sous « Modèles ». Corriger la phrase en double. | [écran] | moyen | faible |
| 6 | **États vides** qui disent ce qu'est la section et quoi faire, sans empiler ni répéter. | [écran] | moyen | faible |
| 7 | **Chargement** : regrouper les modules et mettre le shell en cache. À mesurer d'abord (79 requêtes aujourd'hui). | [écran] | moyen | moyen |
| 8 | **Accessibilité** : vrais boutons à la place des `h2 role="button"`, libellés des « + », mesure des contrastes, test axe en CI. | [code] | moyen | faible |
| 9 | **Tests de parcours** : un test Playwright en mode factice (arrivée, premier message, panneau) et des captures comparées. C'est ce qui a servi à ce document. | [code] | moyen | moyen |

## 7. Lots proposés

Chacun est une branche et une PR indépendantes ; les trois premiers ne dépendent pas du modèle de
données et peuvent partir tout de suite.

| Lot | Contenu | Zone | Dépend de |
|---|---|---|---|
| **A** | Passe de vocabulaire, états vides, phrase en double, libellés d'accessibilité (gestes 4, 6, 8, 5 en partie) | cadrée | — |
| **B** | Composeur à un résumé et explication des défauts (geste 2) | cadrée | — |
| **C** | Test de parcours Playwright en mode factice (geste 9) | cadrée | — |
| **D** | **Affichage** dans `ui.json`, et le champ de profil dans l'empreinte du harnais (`couches-d-un-agent.md` § 6 et § 7) ; l'intention désigne un cas et un gabarit **existants** | **protégée** (touche `harness.py`, `modes_permission.py`) | décision § 8 |
| **E** | Accueil guidé : les intentions de § 4, chacune désignant un cas et un gabarit existants (geste 1) | cadrée | D |
| **F** | Affichage Simple / Standard / Expert et navigation à quatre (gestes 3, § 5) | cadrée | D |
| **G** | Réglages réorganisés (geste 5) | cadrée | F |
| **H** | Chargement et accessibilité (gestes 7, 8) | cadrée | mesure |
| **I** | Mobile (PWA) : saisie à l'arrivée, barre du bas, raccourcis du manifeste (§ 5 bis) | cadrée | F |
| **J** | La voix devient une brique système et dicter / écouter (`voix.md` V0 à V3) | cadrée + projet système | décision sur l'audio externe |
| **K** | Conversation mains libres et « Visio Atelier » (V4, A5) | cadrée | J, équipe Assistant |
| **L** | Canaux de messagerie (lot 3 sexies) : adaptateur commun, Tchap / Matrix, Telegram, webhook signé | **protégée** (secrets, identité, droits) | lots 1, 2 bis, 3 bis, 3 ter |
| **M** | Visio externe : étude du pont avec l'équipe SSPCloud, puis **contexte de séance** (transcription attribuée, partage, participants) | à étudier, **protégée** pour l'accès aux flux | confirmation UDP ; K ; secrets (lot 2 bis) |

## 8. Contradictions et trous à trancher d'abord

- Les **gabarits existent en trois versions** (`cible.md` §3.1, `ecosysteme.md`, `cadrage-des-agents.md`) ;
  le dossier `gabarits/` n'existe pas. Il faut en choisir une avant d'écrire les parcours.
- **J-g** : `atelier-gardiens` est « le projet système » (decisions.md), et `projet-atelier.md` l'invoque
  pour l'Atelier lui-même. Deux projets système distincts, ou un seul ?
- **Lexique** : S2 interdit « famille/gabarit » dans l'interface, `ecosysteme.md` les garde. On les
  garde donc en interne seulement.
- **« Cinq niveaux » de la page Agents** (`cadrage-des-agents.md` §2.6) : une idée de documents, absente du
  code ; les trois autonomies de § 3 la remplacent-elles ?
- **Qui est le grand public ?** Sans réponse, « Simple » reste une hypothèse.

## 9. Questions pour la personne

1. Le défaut pour une personne qui arrive : « Simple », ou rester tel quel et proposer « Simple » ?
2. Les sept parcours de § 4 : lesquels garder, lesquels ajouter ?
3. Un seul ensemble de gabarits : lequel des trois ?
4. L'autonomie « Autonome » active-t-elle des agents planifiés, ou seulement des permissions plus larges ?
5. Par où commencer : les lots A à C (sans décision à prendre), ou D d'abord ?
6. La règle « rien d'audio ne sort de SSPCloud » : on la garde, ou on permet des canaux externes en **opt-in** (§ 5 bis) ?
7. Quel usage d'abord : dicter et écouter (J), parler mains libres (K), ou écrire depuis Tchap (L) ?
8. Le « Visio » souhaité est-il la conversation vocale avec le panneau (faisable), ou rejoindre une réunion externe (bloqué aujourd'hui) ?
