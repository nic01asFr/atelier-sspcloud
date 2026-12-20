# Audit de l'interface au regard du design system maison

20 décembre. Complète `docs/ui/audit.md` (26 septembre), qui portait sur l'usage et dont
les corrections sont faites : on ne reprend pas ici ce qui y est réglé. Celui-ci mesure
l'écart entre l'interface réelle et le design system maison, et relève au passage ce qui
gêne l'usage. Référence : l'Atelier de style (contrat `kit-theme/0.1`, paquet « maison »,
composants `m-*`, fenêtre d'app, planchers du `CLAUDE.md` commun).

## Méthode et limites

- Instance locale jetable, harnais factice, clé générée pour l'occasion, sur `main` au
  commit `1f72cb8`. Aucune page du pod déployé n'a été ouverte ni modifiée.
- Vues parcourues : les huit onglets (Code, Assistant, Connecteurs, Agents, À valider,
  Journal, Ma mémoire, Réglages), à 1280 px et à 390 px (mobile), en clair et en sombre.
- Mesures par script sur l'arbre affiché : taille du texte, taille des cibles, contraste
  calculé sur le fond effectif, noms accessibles, anneau de focus.
- **Limite** : l'instance est vide et le harnais factice ne produit ni appel d'outil, ni
  panneau, ni compositeur rempli, ni exécutions, ni « À valider » garni. Ces écrans ne sont
  jugés que sur le code (§ 6). Une seconde passe sur des données réelles est nécessaire
  avant de figer leur refonte.

## 1. Mesures (desktop 1280 px, clair)

| Vue | Textes < 14 px | Contrôles < 44 px (dont < 32 px) | Contraste < 4,5:1 |
|---|---|---|---|
| Code (conversation) | 14 | 28 (17) | 1 : « au repos · 1 tour », 4,29 |
| Assistant | 6 | 19 (8) | 0 |
| Connecteurs | 17 | 18 (10) | 0 |
| Agents | 12 | 16 (8) | 0 |
| À valider | 4 | 14 (6) | 0 |
| Journal | 2 | 15 (4) | 0 |
| Ma mémoire | 2 | 11 (3) | 0 |
| Réglages | 35 | 25 (17) | 0 |

- Thème sombre : aucun défaut de contraste mesuré, sur les huit vues.
- Dans les feuilles : environ 77 déclarations de `font-size` sous 14 px (0,8 rem : 19 ;
  0,82 rem : 23 ; 0,85 rem : 30, plus quelques valeurs en `em`).
- Mobile (390 px) : aucun débordement horizontal ; seuls 5 onglets sur 8 se voient.
- Noms accessibles : 1 lien sans nom (Réglages). Focus : 3 contrôles sur 26 sans anneau
  distinct (zone de saisie, « Connecteurs pour ce fil », « Envoyer »).

## 2. Écart au design system

| Point | Atelier aujourd'hui | Design system |
|---|---|---|
| Variables | jetons propres (`--surface-*`, `--texte-*`, `--accent`…) | 26 variables `--kit-*`, mode par `data-pack` et `data-mode` |
| Accent | brun doré (boutons, onglet actif, focus) | bleu `#3E5DE7`, couleur secondaire facultative |
| Polices | serif pour les titres, sans pour le texte, mono | Figtree (titres), Atkinson Hyperlegible (texte) |
| Plancher de texte | 12 et 13 px admis par le guide d'interface | 14 px, sans exception hors graduations d'axe |
| Cibles | onglets 32 px, boutons `btn-sm` | 44 px ; 32 px réservé aux vues de données |
| Composants | classes CSS propres (`.primary`, `.ghost`, `.btn-sm`, `.agent-card`…) | éléments `m-*` (bouton, champ, carte, onglets, dialogue, menu, toast, vide, chargement…) |
| Thème de la personne | `data-theme` clair, sombre ou système | ThemeDef par-dessus le thème maison |

Ce qui est déjà bon et se garde : toutes les couleurs passent par `jetons.css` (aucune
couleur en dur ailleurs, une suite de tests y veille), deux thèmes, contrastes sombres
conformes, principes du guide (le geste se voit, on ne
reconstruit que ce qui change, le clair d'abord).

## 3. Ce qui gêne l'usage (vu sur l'interface)

**Navigation**
- Huit onglets au même rang. « À valider » (ce qui attend la personne) est rangé entre
  Agents et Journal, à côté de réglages. L'attention de la personne n'a pas de place à
  elle.
- Mobile : Journal, Ma mémoire et Réglages sont cachés derrière un défilement horizontal
  que seul un estompage laisse deviner.

**États vides et diagnostics**
- Trois tailles de texte différentes pour dire « il n'y a rien », sans action proposée
  (« Aucun projet — créez le premier. », « Aucun — branchez un service… »).
- La vue Agents affiche, dans le fil de lecture normal, des notes de diagnostic grises
  (« Les gardiens ne répondent pas. », « Le pilote de wikichat n'est pas branché »,
  « Lecture des agents… » qui reste affiché). Un état de service n'est pas du contenu.

**Connecteurs**
- Deux boutons pour la même action (le « + » de la colonne et « + Ajouter un
  connecteur »).
- Ajouter un connecteur = coller un JSON. Pas de choix dans un catalogue, pas de formulaire
  adresse + secret, alors que le descripteur de service sait décrire un service.
- Les services propres de l'Atelier (« Accès aux outils », « Compositions ») sont rangés
  comme des connecteurs ; « À surveiller » et « Clients distants » occupent la page même
  vides.
- Rien ne montre le bureau d'un service (Unreal, QGIS) ni ses groupes d'outils.

**Réglages**
- Une seule page longue : modèles, compte Claude, GitHub, secrets, historique de la
  configuration, sans sommaire ni ancres. Deux phrases quasi identiques se suivent dans la
  carte SSPCloud (« Fournisseur de l'Atelier : sa clé se règle à l'installation. » puis
  « Le fournisseur de l'Atelier : sa clé se règle à l'installation. »).
- Hiérarchie des boutons incohérente d'une section à l'autre (« Ajouter un fournisseur »
  plein, « Donner la clé » en contour, « Se connecter » plein).

**Code et conversation**
- Le projet créé au premier message prend ce message pour nom, et la conversation aussi :
  le même libellé tronqué apparaît deux fois dans l'arbre.
- L'en-tête répète le titre et un sous-titre quasi identique.
- Le compositeur aligne deux listes (« Modèle par défaut », « Défaut du projet ») dont la
  seconde ne dit pas ce qu'elle règle (le mode d'autorisation) : le libellé de la valeur
  courante ne le dit pas, la liste ouverte oui.
- Actions de message (« Copier », « Relancer ») à 13 px et 32 px de haut.

**Formulaires**
- Le « dialogue » du nouveau connecteur est une vue en place, déclarée `role=dialog` sans
  `aria-modal` ; à l'ouverture, le focus retombe sur le corps de la page au lieu d'aller au
  premier champ.

## 4. Constat d'ensemble

1. La couche couleur est saine : le passage au contrat `--kit-*` est un travail de
   correspondance de jetons, pas de réécriture.
2. L'écart est dans les gabarits : tailles de texte, cibles, hiérarchie des boutons, états
   vides, navigation. Un thème posé par-dessus ne les corrige pas.
3. Plusieurs défauts d'usage viennent de la structure de l'information (onglets à plat,
   Réglages monolithique, services mêlés aux connecteurs), pas du style.

## 5. Proposition de lots

Plan révisé le 20 décembre après l'inventaire des fonctions (§ 8) et les consignes de
Nicolas : l'Atelier est une plateforme d'IA personnelle dont le **projet** est l'objet
central, et l'interface doit le dire.

1. **Socle** (PR 143) : correspondance `--kit-*`, polices Figtree et Atkinson servies avec
   la page, `data-pack` et `data-mode`, planchers globaux (14 px, 44 px, focus). Met à jour
   le guide d'interface.
2. **Coque** : le gabarit de la **fenêtre commune** de la référence (barre de 56 px, rail de
   cinq piliers, à droite de la barre « À valider » et le menu « Moi »), le panneau de gauche
   repliable, le mobile (rail en bas), un menu déroulant commun. Les autres motifs
   d'interaction (dialogues, confirmations, formulaires, chargement, vide, erreur, succès)
   se fixent au fil des lots qui les rencontrent.
3. **La conversation, l'interface principale** (Nicolas, 20 décembre : « hyper importante »).
   Reprise sur les pièces de conversation de la référence (`coquille/conversation.js` :
   message avec auteur, appel d'outil replié avec son état, plan, question, accord « une fois »
   ou « pour cette conversation », suggestions) en gardant la logique de l'Atelier :
   - **la barre de la conversation** (« bandeau projet en haut pas terrible ») ;
   - **le compositeur**, « nickel » : choix du modèle, mode, connecteurs et outils, pièces
     jointes, envoi et arrêt, file de messages, sur bureau comme sur téléphone ;
   - **les noms** : le nom des modèles, aussi pour les fournisseurs tiers ; le nom des
     profils ; un seul vocabulaire, simple ;
   - **le fil** : étapes et appels d'outils, cartes d'autorisation et de question, liens,
     pièces jointes, créations ; états de chargement, de reprise, d'erreur ;
   - **la page d'accueil d'une conversation** (nouvelle conversation) et **d'un projet** ;
   - **le fonctionnement vérifié sur données réelles** : navigation entre conversations et
     projets, affichages dynamiques (flux en cours, reprise, file, attente d'une décision),
     défilement, retour mobile.
   Premiers gestes faits : barre en une rangée, compositeur en une rangée (deux sur téléphone),
   champ « Message… » (sans nommer Claude Code, qui n'est pas le modèle par défaut), modèles
   nommés et groupés par fournisseur.
4. **Projets** : la **fiche de projet** (page résumé, § 8), l'arbre des projets, la
   présentation des projets (nom, dépôt, état, connecteurs, applications, projets liés, suivi).
   Les projets nés d'un premier message portent aujourd'hui ce message comme nom : à corriger.
5. **Connecteurs et Réglages** : ajout guidé (catalogue, adresse et secret avant le JSON),
   services de l'Atelier à part, groupes d'outils, bureaux déclarés sans JSON brut, Réglages
   en sections avec sommaire (thème, notifications et historique de configuration y
   rentrent ; une phrase s'y répète sous « SSPCloud »). La **personnalisation et la
   composition d'outils** y sont soignées et intégrées : gestion des profils d'outils
   (aujourd'hui sans écran), variantes d'outil (aujourd'hui seulement dans le formulaire
   d'agent), descripteur de service, au même endroit et sans écart entre ce que l'écran
   montre et ce que l'API de la passerelle accepte, avec la configuration de l'Atelier et
   celle du profil.
6. **Agents, Mémoire, Journal** : Agents en onglets (agents, gardiens, tâches, lancements)
   avec un geste « Lancer un agent » ; Mémoire comme pilier ; journal regroupé, avec
   l'annulation.
7. **Compositeur de compositions, exécutions, panneau, « À traiter »** : après la seconde
   passe sur données réelles ; les attentes des compositions (« À vous de répondre », file du
   GPU) rejoignent « À traiter ».

**Exigences transverses (Nicolas, 20 décembre)** : harmoniser et normaliser les
fonctionnements d'interface et la présentation, et soigner les interactions. Une seule
façon de faire chaque chose, dans tout l'Atelier : ouvrir et fermer un dialogue, confirmer
une action risquée, remplir un formulaire, montrer un chargement, un état vide, une erreur
ou un succès, ouvrir un menu, naviguer au clavier. Chaque lot fixe les motifs qu'il rencontre (composants et règles, consignés dans
`guide-interface.md`) et applique ceux des lots précédents ; une revue de cohérence clôt le
dernier lot. Les composants de la référence se révisent librement : on reprend la pièce de
la référence ou on la remplace, selon l'usage.

Chaque lot : captures avant et après, mesures du § 1 rejouées, suites JS et Python vertes,
une PR.

## 6. Écrans jugés sur le code seulement

Compositeur (`ui/compositeur/`, `css/compositeur.css`), exécutions (`css/executions.css`,
`ui/zone-executions.js`), panneau et applications (`views/panneau.js`,
`views/applications.js`), fiches de connecteur (`views/connectors.js`, 1 320 lignes, le
plus gros fichier de vue), cartes de pause et d'autorisation, mémoire garnie. Les vues les
plus volumineuses (`connectors.js`, `agent.js` 1 083 lignes, `message-render.js` 1 097
lignes) sont aussi celles où l'écart aux composants `m-*` sera le plus coûteux.

## 7. Décisions

Prises par Nicolas le 20 décembre :

1. **Accent** : le bleu maison.
2. **Composants** : on prend ce qui existe dans le design system maison, on adapte ou crée
   ce qui manque pour l'Atelier, bien intégré et conforme. Mise en œuvre : le paquet est
   copié tel quel (lot 1) ; les composants `m-*` de la référence sont copiés au premier
   usage (lot 2) ; les ajouts propres à l'Atelier vivent dans un dossier à part, pour être
   proposés à la référence ensuite.
3. **Navigation** : Assistant, Code, Agents, Connecteurs sont un minimum ; le reste est
   organisé selon l'usage et l'ensemble des fonctions existantes (§ 8).
4. **Notifications et « À valider »** sont deux choses : la cloche règle les notifications
   poussées ; « À valider » est la file des propositions à accepter. « À traiter » (§ 8)
   rassemble les attentes de la personne, « À valider » en est une partie.

À trancher plus tard : faut-il proposer les composants nouveaux à la référence (modifier
l'artefact « Atelier de style » est à Nicolas) ?

## 8. Inventaire des fonctions et organisation proposée

Inventaire fait le 20 décembre dans le code (commandes `atelier_*`, routes `/v1`, vues
web) et les documents de vision. Les « aucun écran » reposent sur des recherches dans le
code web : à revérifier au lot concerné.

**Le projet n'a pas de fiche.** Son mode de permission est dans le compositeur, ses
connecteurs dans une modale (« Services du projet »), ses vues épinglées dans le panneau,
son suivi seulement s'il est désigné « Atelier », son déploiement sur le pod nulle part.

**Quatre files d'attente pour la personne, sans vue commune** : « À valider » (propositions),
autorisations et questions dans le fil, « À vous de répondre » des compositions (cachées
dans Connecteurs, avec la file du GPU), « en attente de vous » des agents. La cloche n'en
liste aucune : c'est un réglage.

**Fonctions sans aucun écran** : déploiement Onyxia d'un projet, état de ses services et du
GPU ; gestion des profils d'outils (quatre fonctions d'API exportées, appelées nulle
part) ; profils d'accès `code` et `assistant` ; carte de l'Atelier, liens entre projets,
structuration d'un projet ; création d'une création ; lancement d'un agent ; publication
GitHub ; liste et retrait des règles « toujours pour ce fil » ; dépôt de fichiers entre
projet et bureau ; fiches de conversation et rappel.

**Éléments sans foyer évident** : les préférences de la personne sont réparties en cinq
endroits (thème, cloche, engrenage du fil, colonne de l'Assistant, Réglages) ; l'historique
de configuration est greffé après coup dans Réglages ; les secrets sont à trois endroits ;
les bureaux se déclarent dans un JSON brut, loin de leur catalogue ; Agents mêle agents
planifiés, mécanismes, gardiens, tâches et lancements ; l'Assistant et Code partagent un
écran mais font deux entrées ; les boutons « Panneau » et « Échanges » se cachent quand ils
n'ont rien à montrer, ce qui les rend introuvables.

**Vocabulaire à unifier** : « Services du projet » désigne des connecteurs alors qu'un vrai
service du pod n'a aucun nom à l'écran ; artefact, création et application désignent la même
chose ; « profil » a quatre sens ; « mode » a deux listes. Règle proposée : *connecteur* =
un outil du pool ; *service* = ce qui tourne sur le pod ; *création* = un artefact ;
*bureau* = une application de bureau (QGIS, Blender, Unreal) ; *profil d'outils* = le
profil de la passerelle.

**Organisation proposée**

- **Piliers** : Assistant (l'idée de Claude Desktop), Code (Claude Code), Agents (tâches
  planifiées et agents qui tournent seuls), Connecteurs (gestion complète des connexions, des
  outils, des profils et des compositions), Mémoire (wikichat : ce que l'Atelier retient de
  la personne, le support mémoire).
- **À traiter** : une entrée et un badge pour toutes les attentes (propositions à valider,
  autorisations, réponses à des compositions, agents en attente). « À valider » en est un
  onglet.
- **Menu « Moi »** : Journal, Réglages (thème, notifications, comptes, secrets, historique de
  configuration), Quitter.
- **Panneau de gauche** : repliable ; il devient le navigateur de projets.
- **Fiche de projet** (page résumé) : conversations ; configuration (mode, connecteurs,
  profil d'outils) ; services du pod avec leur état et le GPU ; créations ; bureaux ; suivi ;
  projets liés ; dépôt GitHub. Tout ce qui s'attache à un projet se règle d'ici.
- **Mobile** : barre du bas avec les cinq piliers, « À traiter » et « Moi » en haut.
