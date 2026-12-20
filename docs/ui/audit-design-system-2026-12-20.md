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

1. **Socle** : correspondance `--kit-*`, polices Figtree et Atkinson servies avec la page,
   `data-pack` et `data-mode`, planchers globaux (14 px, 44 px, focus), thème de la personne
   par-dessus. Met à jour le guide d'interface (plancher 14 px).
2. **Coque** : navigation (regroupement des huit onglets, place de « À valider »,
   mobile), en-têtes de vue, états vides avec action, zone de diagnostic séparée,
   dialogues et formulaires conformes.
3. **Code et conversation** : arbre et titres, en-tête, compositeur (libellés des
   réglages), actions de message. Une attention particulière à la **présentation des
   projets** (carte de projet : nom, dépôt, état, connecteurs, applications et projets liés,
   suivi de l'Atelier) et à celle des **contenus du fil** (appels d'outils et leurs
   résultats, liens, pièces jointes, créations). Demande de Nicolas, 20 décembre : ces deux
   présentations se jugent sur des données réelles, pas sur l'instance vide de cet audit.
4. **Connecteurs et Réglages** : ajout guidé (catalogue, adresse et secret avant le JSON),
   services de l'Atelier à part, groupes d'outils et bureaux du service, Réglages en
   sections avec sommaire.
   La **personnalisation et la composition d'outils** y sont soignées et intégrées : elles se
   règlent depuis l'interface comme par l'API de la passerelle, avec la configuration de
   l'Atelier et celle du profil (profils de la passerelle, groupes d'outils, descripteur de
   service) au même endroit, sans écart entre ce que l'écran montre et ce que l'API accepte.
5. **Agents, À valider, Journal, Mémoire** : onglets Agents, Gardiens, Tâches (déjà
   proposés en septembre), journal regroupé.
6. **Compositeur, exécutions, panneau** : après la seconde passe sur données réelles.

**Exigences transverses (Nicolas, 20 décembre)** : harmoniser et normaliser les
fonctionnements d'interface et la présentation, et soigner les interactions. Une seule
façon de faire chaque chose, dans tout l'Atelier : ouvrir et fermer un dialogue, confirmer
une action risquée, remplir un formulaire, montrer un chargement, un état vide, une erreur
ou un succès, ouvrir un menu, naviguer au clavier. Le lot 2 fixe ces motifs (composants et
règles, consignés dans `guide-interface.md`) ; chaque lot suivant les applique, et une
revue de cohérence clôt le dernier lot.

Chaque lot : captures avant et après, mesures du § 1 rejouées, suites JS et Python vertes,
une PR.

## 6. Écrans jugés sur le code seulement

Compositeur (`ui/compositeur/`, `css/compositeur.css`), exécutions (`css/executions.css`,
`ui/zone-executions.js`), panneau et applications (`views/panneau.js`,
`views/applications.js`), fiches de connecteur (`views/connectors.js`, 1 320 lignes, le
plus gros fichier de vue), cartes de pause et d'autorisation, mémoire garnie. Les vues les
plus volumineuses (`connectors.js`, `agent.js` 1 083 lignes, `message-render.js` 1 097
lignes) sont aussi celles où l'écart aux composants `m-*` sera le plus coûteux.

## 7. Décisions à prendre

1. L'accent passe-t-il au bleu maison, ou l'Atelier garde-t-il le brun doré comme
   couleur de marque secondaire ? (Le contrat prévoit une couleur secondaire.)
2. Les composants `m-*` sont-ils adoptés tels quels (copie de la référence, sans
   modification, comme le fait GristCoder), ou l'Atelier garde-t-il son propre balisage et
   n'en reprend que les variables et les planchers ?
3. La navigation à huit onglets est-elle remise en cause (lot 1) ?
