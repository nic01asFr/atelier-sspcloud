# Guide de l'interface

Les règles retenues par le refine de l'interface (v4), pour que les équipes
suivantes restent cohérentes. L'audit qui les motive est dans
`docs/ui/audit.md`. Le code : `atelier-src/mcp_gateway/atelier/web/`.

## Principes

1. **Le geste se voit tout de suite.** Un clic change l'écran dans l'image qui
   suit : on ouvre, on referme, on grise, puis le service confirme. Si le
   service refuse, on revient en arrière et on dit pourquoi. On n'attend
   jamais une réponse réseau avant le premier retour visuel.
2. **On ne reconstruit que ce qui change.** Un rendu qui refait un nœud sous
   le pointeur perd le clic, le survol et le focus. Liste : empreinte, puis
   mise à jour ciblée (`empreinteDeLArbre`, `synchroniserNoeuds`). Aucune
   veille périodique ne redessine une vue qu'elle ne concerne pas.
3. **Le clair d'abord, le technique en dépliant.** Une phrase en français au
   premier plan ; le nom d'outil, le JSON, le code de sortie sous « Détails
   techniques » ou dans un pli. Rien ne disparaît : tout reste accessible.
4. **Une seule façon de faire chaque chose** : un bouton principal par zone,
   les mêmes badges d'état, les mêmes icônes, les mêmes confirmations.

## Jetons

**Le design system maison est le socle.** L'interface charge le paquet « maison »
(`css/maison/`, copie de la référence, à ne pas modifier à la main : refaire la copie
depuis `site/assets/maison/`) : les 26 variables `--kit-*` du contrat kit-theme/0.1, en
clair et en sombre, les polices Atkinson Hyperlegible (texte) et Figtree (titres) servies
avec la page, les rayons, les traits et l'anneau de focus. `<html>` porte
`data-pack="maison"` et `data-mode` (`clair` ou `sombre`, absent pour suivre le système) ;
`data-theme` reste le réglage de l'Atelier et les deux se posent ensemble.

**Couleurs : `css/jetons.css`, et nulle part ailleurs.** Les jetons de l'Atelier
(`--surface-*`, `--texte-*`, `--accent`, `--ok`…) renvoient aux variables du kit une fois
pour toutes (`var(--kit-…)` ou `color-mix(…)` entre elles) : ils n'ont pas de valeur par
thème. Seules restent écrites en dur, par thème, la coloration du code, les voiles et les
ombres. `app.css` n'écrit aucune couleur — `tests/js/jetons.suite.mjs` échoue sinon, et
vérifie que chaque jeton écrit en dur a son pendant clair. Une couleur qui manque au kit
s'ajoute au kit (la référence), pas ici ; en attendant, un jeton dérivé par `color-mix` à
partir des variables du kit. Le socle est gardé par `tests/js/maison.suite.mjs`.

**Le reste (`css/app.css`, `:root`)** : espacements, rayons, tailles de
texte, polices, durées. Les anciens noms de couleur (`--bg`, `--text`,
`--muted`, `--danger`…) sont des alias des jetons, gardés pour les règles qui
les emploient.

| Famille | Jetons | Usage |
|---|---|---|
| Surfaces | `--surface-0` (barres), `--surface-1` (page), `--surface-2` (cartes, champs), `--surface-3` (bulle, menus) ; `--surface-survol`, `--surface-active` | du plus bas au plus haut |
| Texte | `--texte-1` (principal), `--texte-2` (secondaire), `--texte-3` (discret) ; `--sur-accent`, `--sur-erreur` | tous AA sur toutes les surfaces |
| États | `--ok`, `--attention`, `--erreur`, `--info`, `--focus` ; `--accent` pour l'action principale ; `--x-fond` / `--x-texte` pour les badges | pastilles, badges, bordures |
| Divers couleurs | `--line`, `--bordure-champ` (3:1), `--code-fond`, `--hl-*` (coloration), `--voile`, `--bandeau-fond` / `-texte`, `--ombre-1`, `--ombre-2` | |
| Espacements | `--esp-1` à `--esp-6` (4, 8, 12, 16, 24, 32 px) | marges, écarts |
| Rayons | `--rayon-1` à `--rayon-4` (2, 3, 4, 4 px : ceux du kit), `--rayon-rond` | formes nettes, pas de bulle arrondie |
| Tailles | `--t-xs` et `--t-s` 14 px, `--t-m` 15 px, `--t-base` 16 px, `--t-l` 18 px, `--t-xl` 22 px | pas d'autre taille, rien sous 14 px |
| Cibles | `--cible` 44 px, `--cible-dense` 32 px | 44 px partout ; 32 px seulement pour une ligne dense (en-tête de pli, tour de la conversation) |
| Polices | `--font` (Atkinson Hyperlegible), `--display` (Figtree, titres), `--mono` (code, noms techniques) | |
| Divers | `--duree` (120 ms), `--colonne-fil` (52 rem) | |

**Thèmes.** Trois choix, retenus par personne (« Affichage » dans
l'en-tête, `ui.theme` côté service) : suivre le système (défaut, pas
d'attribut), clair (`<html data-theme="clair">`), sombre
(`data-theme="sombre"`). `js/theme-initial.js`, chargé de façon bloquante
avant les feuilles de style, pose l'attribut depuis la copie locale : aucun
éclair au chargement.

**Contrastes visés.** Texte courant du fil : AAA (7:1). Tout autre texte :
AA (4,5:1). Bordures de champ, focus, icônes porteuses de sens : 3:1. Le
retrait d'un texte passe par `--texte-2` ou `--texte-3`, jamais par
l'opacité. Rien sous 14 px ; aucune cible sous 44 px (32 px pour une ligne dense, nommée
dans `tests/js/maison.suite.mjs`). Un contrôle sans hauteur déclarée prend le plancher
général de `app.css`.

## La coque

La coque suit la **fenêtre commune** du design system (fenêtre d'app de la
référence) : une barre de 56 px qui porte aussi les sections, le contenu dessous
sur toute la largeur.

- **La barre** : le bouton du panneau de gauche, la marque (quatre carrés) et
  « Atelier », les **cinq piliers**, puis à droite « À traiter » avec son badge,
  Affichage (thème), la cloche (notifications) et le menu « Moi » (Journal,
  Réglages, Quitter).
- **Les piliers** (`#app-nav`, dans la barre ; c'était un rail de 88 px à gauche,
  rendu au contenu) : Code, Assistant, Agents, Connecteurs, Mémoire, icône à côté du
  libellé, `aria-current="page"` sur le pilier ouvert. Sous 1 100 px, seul le pilier
  ouvert garde son nom (les autres : icône, nom en infobulle et pour les lecteurs
  d'écran) ; sous 900 px, la marque perd aussi son nom. Avec « Ouvrir l'Atelier sur
  l'Assistant », Assistant passe devant et Code devient « Projets ».
- Huit vues, toutes joignables ; `data-view` marque ce qui y mène. Thème et
  notifications rejoindront Réglages quand celui-ci sera en sections.

**Panneau de gauche.** Code, Assistant, Agents et Connecteurs ont une colonne
de gauche ; le bouton de l'en-tête la replie et la déplie, et le choix est retenu
sur l'appareil (`localStorage`, `atelier.volet-replie`) : il tient à la taille
de l'écran, pas à la personne. Le bouton n'est montré que là où la colonne existe.

**Téléphone (≤ 720 px).** Les piliers passent en barre fixe sous le contenu, cinq
sections dont tous les libellés restent visibles (chacune prend la place du sien,
56 px de haut) ; « À traiter », la cloche, le thème et « Moi » restent en haut. La colonne de
gauche est déjà une page (liste, puis détail) : pas de bouton de repli.

## Composants

**Boutons.** `primary` (action principale, une par zone), `ghost btn-sm`
(secondaire, bordé), `ghost btn-sm danger` ou classe dédiée pour détruire (mot
rouge, bordure rouge atténuée), `icon-btn` (icône seule, 28 px, 40 px au
doigt, toujours avec `aria-label`), `linklike` (lien dans une phrase). Un
bouton principal désactivé prend la surface neutre, jamais une opacité.

**Champs.** Dans un `.field` : libellé au-dessus (`--texte-2`, `--t-s`), aide
en dessous (`.modal-hint`), 34 px de haut, `--rayon-2`, `--surface-1`.
Listes, zones de texte et recherches ont la même allure. Une liste de plus
d'une vingtaine d'entrées a un champ de recherche (voir `filtrerOutils`).

**Cartes et lignes.** Une ligne cliquable qui porte ses propres boutons reste
un `<li>` rendu activable (`rendreActivable` : rôle, tabulation, Entrée,
Espace). Élément actif : `--surface-active` et trait d'accent à gauche.

**Badges d'état.** `mcp-badge` + `-ok` / `-stdio` (info) / `-warn` / `-err` /
`-off`, en français (« active », « brouillon », « connecté »). Un badge ne
déborde pas : tronqué, texte complet en `title`. Pastilles de liste :
`status-dot-ok|busy|warn|err|off`.

**Icônes.** Uniquement `ui/icones.js` (`icone(nom)` ou `svgIcone(nom)` pour
du HTML statique) : tracés SVG au trait de 2, `currentColor`, taille `1em`,
toujours `aria-hidden`. **Aucun emoji** dans l'interface
(`tests/js/sans-emoji.suite.mjs` y veille). Pour une icône neuve : l'ajouter à
la table, sur une grille de 24.

**Plis.** `<details>` avec un `<summary>` sans marqueur natif, chevron
`chevron-droite` tourné de 90° quand ouvert. Un pli garde l'état que la
personne lui a donné d'un rendu à l'autre.

**Menus et panneaux flottants.** `.popover` : `--surface-3`, `--rayon-3`,
`--ombre-2`. Ils se referment par Échap (le focus revient au bouton qui les a
ouverts), par un clic ailleurs, ou par leur bouton (`aria-expanded`).

**Menu déroulant** (`ui/menu-deroulant.js`, classe `.menu-deroulant`) : un bouton
`aria-haspopup="menu"` et une liste de gestes `.menu-item` (`role="menuitem"`).
Ouvert, le focus va au premier geste ; ↑ ↓ Début Fin se déplacent en boucle ; Échap
referme et rend le focus au bouton ; Tab referme ; un clic sur un geste referme puis
le laisse agir. Tout menu de gestes se bâtit ainsi, avec ce module : un panneau de
réglages (cases, choix) reste un `.popover` de type dialogue.

**États vides, chargement, erreur.** Vide : une phrase qui dit ce qui
apparaîtra là, en texte courant, alignée à gauche. Chargement de plus de
200 ms : squelette (`.fil-squelette`) ou ligne « Lecture de … ». Erreur : dite
en français, jamais un code brut (`causeLisible`) ; bandeau pour ce qui
bloque, message dans le fil pour ce qui concerne un tour.

## La conversation : barre, compositeur, modèles

- **La barre de la conversation** : une rangée de 56 px. Le titre, et sous lui le projet ;
  à droite Échanges, Panneau, VS Code, détails techniques, sans cadre au repos. Sur téléphone
  le retour aux conversations y est un bouton-icône (le libellé reste pour le lecteur d'écran).
  Sur l'accueil, le choix du projet se met à côté du titre.
- **Le compositeur** : le champ, puis une seule rangée de pastilles : pièce jointe, connecteurs
  (icône prise, libellé « Connecteurs » et nombre de connecteurs actifs), **modèle**, **mode de
  travail**, « Envoyer » à droite. Le modèle et le mode sont deux pastilles comme « Connecteurs » :
  une icône, la valeur (« Modèle par défaut », « Défaut du projet » tant que rien n'est choisi, puis
  le nom du modèle ou du mode), un chevron. Chacune ouvre sa fenêtre de choix. **Quand la rangée
  ne tient plus sur une ligne**, « Modèle par défaut » et « Défaut du projet » ne gardent que leur
  icône (44 px) ; « Connecteurs » garde son libellé, et un choix fait (autre qu'un défaut) se lit
  encore. La règle est une requête de conteneur sur le pied du compositeur (`container-name:
  composer-pied`, seuil 730 px de contenu : la rangée complète en fait 707), pas une détection
  de retour à la ligne en JS. Elle ne vaut qu'au-dessus de 720 px : un conteneur ancrerait la
  fenêtre de choix du téléphone (`position: fixed`) à son pied. Sur téléphone, les deux pastilles
  gardent leur icône ; « Connecteurs » aussi, mais seulement sous 480 px, où la rangée se couperait.
  Le nom du bouton (`aria-label` « Modèle : Modèle par défaut ») et son infobulle disent la valeur
  même quand le libellé est masqué, et la fenêtre la coche. « Sans garde-fou » garde toujours son
  mot. Le champ s'appelle « Message… » : il ne nomme aucun produit. Suite : `composeur-pastilles.suite.mjs`.
- **Les fenêtres de choix** (`ui/menu-de-choix.js`, `ui/reglages-du-message.js`) : un menu commun
  (flèches, Début, Fin, Échap, clic ailleurs ; le focus va à la valeur courante, et revient à la
  pastille après un choix). À partir de 8 options (`SEUIL_DE_RECHERCHE`), un champ « Chercher un
  modèle » ouvre la fenêtre (le focus y va au pointeur fin, sinon à la valeur courante) : il filtre
  sur le titre, la ligne d'aide et le fournisseur, sans casse ni accents, tous les mots devant se
  retrouver ; Entrée choisit la première option restante, les flèches sautent les options masquées,
  « Aucun modèle ne correspond. » le dit quand rien ne reste. Un menu qui passe `recherche` (le
  choix du modèle) en reçoit un ; celui du mode, de quatre options, n'en a pas. Chaque option a son titre, une ligne qui l'explique, et une coche si c'est
  la valeur courante. La fenêtre du mode dit ce que fait chaque mode (« Plan : réfléchit et propose, ne
  modifie rien ») et marque « Sans garde-fou » en rouge ; en pied, « Retenir pour le projet ». Une seule
  fenêtre est ouverte à la fois ; sur téléphone, c'est une feuille au-dessus de la barre des piliers.
- **L'auteur d'un message** (`ui/auteur-du-message.js`) : au début d'une réponse de l'agent, le nom
  du modèle (« Claude », ou le nom court du modèle de la conversation) se lit au-dessus du texte ;
  les messages qui suivent sans interruption de la personne ne le répètent pas (leur nom reste pour
  le lecteur d'écran). Les rôles « outil » et « système » ne coupent pas une réponse. Le bloc de
  code du fil prend le même fond léger que son bandeau de langage (`--code-fond`), non plus le gris
  appuyé.
- **Les noms de modèle** (`ui/choix-du-modele.js`) : le nom, jamais « fournisseur · nom » collés.
  La fenêtre du modèle groupe par fournisseur (« Fournisseur de l'Atelier », « Albert API »,
  « Compte Claude », un fournisseur ajouté…) ; le rôle d'un modèle de l'Atelier s'écrit sous son nom
  (« recommandé »). Le défaut se nomme et dit ce qu'il désigne aujourd'hui : « Modèle par défaut —
  Aujourd'hui : qwen3-6-35b-moe ».

## Le fil de conversation

- Un tour : message de la personne (bulle à droite) ; « Voir les étapes (n) »
  replié ; ce qui ne se replie jamais ; la réponse (texte de la page, sans
  bulle) ; pied « heure · Copier · Relancer ».
- Une étape par appel d'outil, libellée par `libelleEtape` (`ui/etapes.js`).
  Un outil neuf ou un connecteur connu : ajouter sa ligne à la table, avec son
  test dans `etapes.suite.mjs`. Un libellé tient en une phrase courte, verbe
  d'abord (« Lecture de api.py », « Clic sur un élément »).
- Ne se replient jamais : autorisations, questions, étapes en erreur ou
  refusées, cartes d'action, messages du système.
- Pendant le flux, la ligne vivante dit l'étape en cours ; rien ne saute.
- « Détails techniques » : deux réglages de la personne, retenus par le
  service (`fil_raisonnement`, `fil_actions` dans `/v1/meta`).

## Clavier et accessibilité

| Touche | Effet |
|---|---|
| `/` | aller au composeur (hors d'un champ de saisie) |
| `Alt+N` | nouvelle conversation (Code ou Assistant) |
| `Échap` | refermer le panneau ou le menu ouvert (« Affichage », « Détails techniques », « Moi ») |
| `Échap` pendant que la voix parle | la faire taire, sans quitter la voix |
| `Espace` tenu, micro coupé | parler le temps qu'on le tient (hors d'un champ ou d'un bouton) |
| `↓` sur un bouton de menu | ouvrir le menu ; `↑` `↓` `Début` `Fin` s'y déplacent |
| `Entrée` / `Maj+Entrée` | envoyer / aller à la ligne, dans le composeur |
| `Entrée` / `Espace` | activer une ligne ou une carte ayant le focus |

Focus visible au clavier (`:focus-visible`, anneau de 3 px en `--focus` avec un liseré
de la couleur du fond, comme le kit), jamais à la souris.
Cibles de 44 px (32 px pour une ligne dense). Contraste AA : n'employer que les
jetons de texte. `prefers-reduced-motion` coupe les animations. Qui parle
dans le fil se dit au lecteur d'écran (« Vous », « Claude », « Assistant »).

## Mise en page

- Grand écran : colonne de lecture de 52 rem pour le fil et le composeur ;
  les fiches plafonnent à 60 rem.
- De 721 à 1280 px avec le panneau ouvert : la liste des conversations se
  retire, fil et panneau se partagent l'écran ; tout niveau accepte de se
  réduire (`min-width: 0`).
- Téléphone (≤ 720 px) : piliers en barre fixe en bas ; bascule liste / détail ;
  le panneau en feuille plein écran.
- Panneau de gauche replié (≥ 721 px) : la page prend toute la largeur ; avec le
  panneau d'applications ouvert, le fil et lui se partagent l'écran.

## La voix

« Parler » se place à gauche d'« Envoyer », et n'apparaît que si le service voix est
installé. Pendant qu'on parle, une bande (`views/bande-voix.js`, `css/voix.css`) prend
la place de la zone de saisie, dont le brouillon reste intact. La bande dit l'état en
toutes lettres et la phrase en cours ; la réponse de l'agent s'écrit dans le fil, et
nulle part ailleurs. Un accord se donne toujours dans le fil. « Arrêter le travail » reste
à l'écran tant qu'un tour travaille. Une conversation neuve ne naît qu'une fois le micro
accordé. La bande et le micro vont
ensemble : quitter la conversation, la page ou la session ferme les deux
(`controllers/voix.js`). On ne parle qu'à un Assistant : dans une conversation de code,
le bouton mène à celui du projet, et le micro attend le clic suivant.

« Dicter », à gauche de « Parler », est là dans toute conversation, agents de code compris, et avant
qu'elle existe. Ce qu'on dit s'écrit au curseur (`voix/dictee.js`) : le provisoire est souligné, le
définitif devient du texte ordinaire. Taper, effacer, coller ou déplacer le curseur gagne toujours :
le provisoire reste tel quel, et la suite s'écrit au curseur, une seconde après la dernière frappe, même si la
dictée s'est arrêtée entre-temps ; tant qu'un texte est choisi, elle attend. Au milieu d'une phrase,
seuls les mots-outils perdent leur majuscule. Ctrl+Z retire une phrase d'un coup. Rien ne part sans la personne : « Envoyer » et Entrée coupent le micro, laissent la
phrase finir de s'écrire (« Fin de la phrase », deux secondes au plus), puis envoient le texte affiché. Échap et
« Arrêter la dictée » attendent de même, sans envoyer ; Échap annule un envoi qui attend. Quitter la conversation
n'attend rien et n'envoie rien. « Parler » et « Dicter » s'excluent.

Quand un clic remplace des boutons par d'autres (« Terminer », « Dicter », « Arrêter la dictée »), ils ignorent
le pointeur pendant les 400 ms qui le suivent, et une touche tenue ne les actionne pas.

### L'accueil d'une conversation et la fiche d'un projet

- Sans conversation ouverte ni projet choisi, le fil montre l'accueil (`ui/accueil.js`) : une question, une ligne qui dit où ira la conversation, le choix du projet (libellé « Projet », défaut « Nouveau projet, créé avec votre message »), puis **par où commencer**. Le choix du projet ne se fait plus dans la barre : la barre dit seulement où l'on est.
- **Sans projet choisi** : une carte par structure (`ui/structures-de-depart.js` : pod Onyxia, application intégrée, artefact, widget Grist, projet QGIS, projet Blender), puis, si le compte GitHub est connecté, la recherche et les cinq dépôts les plus récents (privé/public en toutes lettres, dernière activité ; « Ouvrir comme projet », ou « Reprendre le projet » si le dépôt est déjà ouvert) et « Tous mes dépôts » vers Réglages ; non connecté, une phrase et « Connecter GitHub ». Une structure est une donnée : gabarit (l'un des cinq du service), connecteurs supposés, objectif, premier message. Choisir une carte demande le nom, crée le projet par `atelier_projet_creer` (la commande de l'Assistant, donc le même journal et « Annuler »), l'ouvre et met le premier message dans le champ **sans l'envoyer**. Un connecteur absent du catalogue n'empêche pas la création : la carte le dit avant, l'accueil le redit après, et le service qui le refuse est relayé par une seconde tentative sans connecteur (`controllers/accueil.js`).
- **Avec un projet choisi** : les départs d'un projet, qui remplissent le champ sans l'envoyer ; aucun s'il vient d'être créé depuis une structure (son premier message est déjà là).
- Grist, QGIS et Blender n'ont pas de gabarit à eux côté service (application, donnees, service-mcp, document, vide) : leurs cartes prennent le plus proche et leur connecteur, et le premier message oriente l'agent. Ajouter une structure : une entrée dans `STRUCTURES` (et un gabarit du service), rien d'autre.
- Pour voir l'accueil garni sans toucher à l'Atelier déployé : instance locale jetable, `/v1/github` et `/v1/github/depots` simulés dans la page.
- Un clic sur le nom d'un projet dans l'arbre ouvre sa **fiche** (`ui/fiche-projet.js`, lue par `controllers/fiche-projet.js`) : en-tête (nom, marques, dates, dossier sur une ligne, « À traiter » et « Nouvelle conversation » côte à côte), **Créations en tête** (une carte par création, avec un « Ouvrir » franc de 44 px), puis une grille de cartes courtes : Configuration (mode de travail, connecteurs actifs), Dépôt, Structure et déploiement, Bureaux et pages, Projets liés. **Pas de section Conversations** : le panneau de gauche les liste déjà. La page tient sans défilement sur un bureau à partir d'environ 700 px de hauteur (mesuré avec les vraies données du pod sur un écran de 769 px : fiche de 411 px pour 520 visibles ; 1280×900 et 1080 avec de la marge) ; en dessous, ou sur un téléphone, elle défile et passe à une colonne. Les lectures (mode, connecteurs, créations, puis dépôt, carte du projet et catalogue des connecteurs) sont indépendantes ; celle qui échoue se dit « Non lu », les autres s'affichent.
- **Ce que la fiche dit en plus, sans route nouvelle** (`ui/fiche-details.js`, fonctions pures ; lectures dans `controllers/fiche-projet.js`) : « À traiter : n alertes · n propositions à valider » à côté du bouton « Nouvelle conversation » quand il y en a ; **Dépôt** (branche, enregistrements, fichiers modifiés non enregistrés, dépôt distant, d'après `GET /v1/projects/<slug>/git` dont l'adresse du distant est déjà privée de ses secrets) ; **Structure et déploiement** (structure appliquée, pod Onyxia, service, GPU déclarés, d'après `atelier_carte` forme `projet`) ; **Bureaux et pages** (les vues déclarées par les connecteurs actifs du projet, ou par tout le catalogue si le projet hérite du pool) ; **Projets liés** (relation, proche, mêmes connecteurs). Suites : `fiche-projet-details` et `fiche-projet-lecture`. Pas encore sur la fiche, faute de lecture existante : le dépôt GitHub du projet côté wikichat (forme inconnue), l'état du GPU.
- La fiche et une conversation ne coexistent pas : ouvrir une conversation (`setSessionId`) efface `state.ficheProjet`. La fiche se relit à chaque ouverture.
- **L'ordre des cartes suit la structure du projet** (`ORDRE_DES_CARTES`, `ordreDesCartes(gabarit)` dans `ui/fiche-projet.js` ; le gabarit vient de la carte du projet, `details.gabarit`) : une application montre d'abord son déploiement puis ses bureaux ; un service MCP, son déploiement puis sa configuration ; un projet de données ou un document, son dépôt ; sans structure (ou structure inconnue), l'ordre par défaut. Les cartes se rangent en colonnes (`column-width`, sans trous sous les plus courtes) : trois sur un bureau, deux sur un écran moyen, une sur un téléphone ; chaque colonne se lit de haut en bas. Sur la fiche, le fil de lecture n'est pas rangé dans sa colonne centrée (`.thread:has(> .fiche)`).
- Pour ajouter une section à la fiche : une donnée de plus dans `construireFiche`, sa lecture dans `lire` du contrôleur, et un cas « vide » et « non lu » dans `fiche-projet.suite.mjs`.

### L'arbre des projets et le menu contextuel

- Le projet dont la fiche est ouverte porte `aria-current="page"` et la classe `active` (fond et trait à gauche : le marquage ne repose pas sur la couleur). `state.ficheProjet` fait partie de l'empreinte de l'arbre : sans cela, le marquage resterait sur l'ancien projet.
- Chaque rangée de projet a quatre colonnes : repli, nom (ouvre la fiche), nouvelle conversation, « … » (menu du projet). Le « … » n'apparaît qu'au survol ou au focus, toujours au toucher.
- Tout geste de l'arbre a un équivalent clavier : le menu contextuel (`ui/context-menu.js`) prend le focus, se parcourt aux flèches, Début et Fin, se ferme à Échap (le focus revient au « … » qui l'avait ouvert) ou à Tab. Un nouveau menu passe par `showContextMenu` et n'a rien d'autre à faire pour être conforme.
- Les créations de la fiche reprennent les libellés d'état du panneau des créations (`LIBELLES_D_ETAT` de `views/applications.js`) : un état se dit de la même façon partout.

### Les profils d'outils

- Un profil choisit les connecteurs que la passerelle propose à ses clients ; un seul est actif (`state.mcpProfiles.active`). Ceux de l'organisation (`kind: "org"`) se lisent et s'activent ; les perso (`kind: "custom"`) se créent, se modifient, se suppriment.
- La page vit dans Connecteurs : le bloc de la liste (`ligneDeProfil`, `ligneNouveauProfil`), la fiche (`ficheDeProfil`) et le formulaire (`formulaireDeProfil`) sont des constructeurs purs de `ui/profils-outils.js` ; `controllers/profils-outils.js` parle à la passerelle. La sélection réutilise `state.selectedConnectorId` avec la clé `profil:<kind>:<id>` (`profil:nouveau` pour la création).
- **La limite d'outils se règle par service, par outil et par composition** (`tool_allowlist`, déjà géré par la passerelle ; logique pure dans `ui/profils-limite.js`). Sous chaque connecteur choisi, « Outils : n sur m » se déplie en cases, avec « Tout cocher » et « Tout décocher » ; les compositions promues se cochent à part. Sans rien décocher, aucune limite (liste vide = « tout ») ; décocher un outil fait naître la limite avec tout le reste coché, tout recocher la lève. Sous limite, un service qu'on ajoute est proposé en entier et un service retiré emporte ses outils ; un outil ajouté plus tard n'est proposé qu'une fois coché (l'écran le dit). Les noms que l'écran ne connaît pas (un agent exposé en outil `agent_<id>`, un outil d'un service hors ligne) sont conservés tels quels à l'enregistrement. Les outils viennent de `state.toolsByService` (`GET /v1/mcp/tools`, lu par la page Connecteurs) : s'ils ne sont pas lus, le formulaire le dit et n'envoie rien de la limite, la passerelle garde la sienne. La fiche d'un profil limité dit « Mémoire : 1 sur 3 », « Compositions : 1 sur 3 ». Suites : `profils-limite`, `profils-outils`.
- **Portée de la limite.** « Activer ce profil » règle le profil de la session `web-ui` (l'interface et tout client qui envoie `Mcp-Session-Id: web-ui`). Un client distant ordinaire (un connecteur claude.ai, un autre poste) garde le preset des sessions MCP et ne peut choisir un profil perso que si son préréglage expose `gateway_use_profile` (**le préréglage livré ne l'expose pas** : en production ce chemin ne sert pas, cf. `docs/vision/profils-et-espace-atelier.md` § 17). Quand il le peut, sa session se lie à ce profil, et à elle seule (`BundleSession.set_custom`), sous le même plafond que les presets ; la limite d'outils s'applique à lui, le choix le suit à ses reconnexions, `gateway_use_bundle` l'en fait sortir. Un profil écrit par le formulaire n'a aucun méta-outil : le client lié garde ceux de son preset et de quoi sortir (`META_DE_SORTIE`). Sur le pod (22/12), un profil limité à `webtools` et activé laisse le client à 421 outils. Le formulaire lit toujours la liste complète des outils (`build_tools_by_service`, non filtrée) : activer un profil limité ne rétrécit pas ce qu'on peut cocher.
- Un geste qui parle à la passerelle dit son travail (« Activation… ») et son erreur, dans une zone `aria-live` ; le formulaire n'est pas reconstruit par un rendu qui ne change rien (signature), pour ne pas perdre le focus pendant la saisie.
- Les profils se chargent à l'arrivée sur la vue (`navigateView`, entrée directe) et après chaque geste : la passerelle fait foi. L'harnais factice répond 503 : le bloc le dit au lieu de rester vide.

### L'ajout d'un connecteur

- Trois façons, la plus courante d'abord (`MODES` de `ui/ajout-connecteur.js`) : une adresse, un programme local, une déclaration collée. Les deux premières construisent le bloc `mcpServers` (`blocDepuisAdresse`, `blocDepuisProgramme`) avec l'identifiant tiré du nom ; la troisième le prend tel que collé. Toutes passent ensuite par le même enregistrement (`importerBloc` : import, puis sondage des outils).
- Une validation qui échoue (nom, adresse, commande) ne part pas à la passerelle : elle se dit dans le formulaire. Le jeton d'accès est un champ masqué, jamais recopié dans un message, et effacé après l'ajout ou l'annulation.
- Le formulaire n'est pas reconstruit par un rendu qui ne change rien (signature mode, erreur, travail) : la saisie en cours garde son focus.

### Le journal et la mémoire

- Le journal se regroupe par jour et par redite (`regrouperLeJournal`, fonction pure de `ui/journal-groupe.js`) : deux événements consécutifs de même phrase, résultat, source et acteur ne font qu'une ligne, avec leur plage horaire. Une répétition n'offre pas « Annuler » : on ne saurait laquelle.
- « Annuler » n'apparaît que sur un événement `commande` au résultat `fait`, qui porte `action.inverse` et un identifiant, et qu'aucune ligne `atelier_annuler` n'a déjà défait. Le geste passe par `executerCommande("atelier_annuler", { action })` ; le journal est relu ensuite.
- Règle commune aux deux écrans : un geste qui échoue puis relit la liste doit **réappliquer** son erreur après la relecture, qui la remet à zéro.
- « Ma mémoire » : on écrit soi-même dans « Qui vous êtes » et « Vos préférences » (`atelier_memoire_retenir`, 300 signes au plus). Une erreur du service se dit en phrase (`messageDeLaMemoire`), jamais avec le nom du service ni un code seul.

### « À traiter »

- Une seule entrée, dans la barre, pour tout ce qui attend la personne ; son badge est la somme des trois onglets (`comptesATraiter`, `ui/a-traiter.js`). L'identifiant de la vue reste `a-valider` (adresse `?view=a-valider`, tests, liens) : seul le nom affiché a changé.
- Ce qui compte comme « attend la personne » est dit à un seul endroit : `attendLaPersonne` (une question, une approbation, un pod qui demande une décision, une file de GPU dont l'alerte est partie). Une attente qui se règle seule ne remplit pas la file.
- On répond là où l'on lit : l'onglet « Réponses attendues » rend la carte de pause des exécutions, avec les gestes du contrôleur des exécutions ; la liste est relue après chaque geste qui la change.
- Une file qui s'ajoute se branche en trois pièces : sa règle de comptage (`ui/a-traiter.js`), sa lecture (`controllers/a-traiter.js`, une source en panne ne cache pas les autres), son onglet (`views/a-traiter.js`).

### La fiche d'un connecteur, en quatre onglets

La fiche d'un connecteur du registre se range en onglets (← → pour passer de l'un à l'autre) : **Aperçu** (infos, outils, compositions), **Accès** (les noms des champs où un secret est rangé, jamais leur valeur ; « Accorder un secret », « Renouveler le secret »), **Panneau** (voir ci-dessous) et **Réglages** (adresse ou transport, suppression). Seul « Activer / Désactiver » reste dans l'en-tête. Dans la colonne de gauche, « Mes connecteurs » passe avant le socle de l'Atelier, qui est replié.

### Bureaux et pages d'un connecteur, sans JSON

- Sur la fiche d'un connecteur du registre, « Bureaux et pages dans le panneau » (`views/bureaux-du-connecteur.js`) liste ce qu'il montre : une fiche par vue (titre, bureau ou page web, portée, service, jeton dit en mots), « Modifier », « Retirer », « Ajouter un bureau ou une page », puis « Échange de fichiers par projet ». Plus de JSON à écrire : la déclaration de l'Atelier (clé `atelier`) se lit et se reconstruit dans `ui/declaration-atelier.js`, et les gestes (`controllers/bureaux-connecteur.js`) écrivent la clé entière par `atelier_connecteur_modifier`, la commande que « Modifier » emploie déjà. La clé reste un geste de la personne.
- Le jeton se choisit parmi des cas courants (aucun, l'en-tête Authorization du connecteur, un secret en Bearer, un secret en Basic, un secret posé en cookie, « Autre (avancé) »). On ne saisit jamais une valeur : on nomme un secret, qui se range dans Réglages › Secrets, pour les bureaux et applications ; vide, il prend le nom `<connecteur>-<vue>`.
- Les formulaires ne gardent que ce qu'ils savent écrire ; une clé de vue qu'ils ne connaissent pas est conservée. La validation finale est celle du service (adresse interne, jeton désigné) : son refus se lit dans la fenêtre. « Édition avancée (JSON) » ouvre encore la déclaration brute dans « Modifier ».
- Pour voir la section sans toucher à l'Atelier déployé : instance locale jetable, `/v1/mcp/overview` et `/v1/mcp/servers` simulés dans la page (la passerelle répond 503 avec `--fake`) ; la page ne lit l'aperçu des connecteurs qu'en passant d'un pilier à l'autre, pas sur un lien direct.

### La vue Agents : onglets et « Lancer un agent »

- La vue d'ensemble n'est plus une page très longue : trois onglets (`ui/onglets-de-page.js`, ← → Début Fin, un seul onglet dans l'ordre de tabulation, le focus suit) : « En cours et récents » (les agents lancés, avec leur compte quand l'un tourne ou attend), « Tâches automatiques » et « Planificateur » (le planificateur et les mécanismes). La ligne « n propositions attendent votre accord » avec « Ouvrir « À traiter » » ne s'affiche que s'il y en a. `ONGLETS_ACCUEIL`, `ongletAccueil(state)` dans `views/agent.js`.
- **Lancer un agent** (`ui/lancer-un-agent.js`, `controllers/lancer-agent.js`) : la porte de la personne vers `atelier_lancer_agent`, la commande de l'Assistant, qui est engageante. Deux temps : une fenêtre pour la mission (projet, mission, droits, où il travaille : dans une copie sur une branche `agent/…` ou directement, durée de 5 à 30 min, supervision), puis l'aperçu du service en phrases (droits retenus, branche, durée, avertissements) avec « Lancer l'agent » ; ce bouton confirme avec le jeton de l'aperçu. Rien ne part avant. Un refus du service (projet rangé, plafond atteint, copie déjà prise) se lit dans la fenêtre où l'on est. « Sans garde-fou » n'est jamais proposé : le service le refuse hors d'une routine. La route `POST /v1/lancements` reste réservée à la clé du lanceur : la personne passe par la commande, pas par elle.
- Un agent lancé par la personne se lit « Lancé par vous » (l'acteur de la commande est « personne »).

### Le panneau et les applications

Relevé sur un panneau garni (cinq créations dont une cassée, une qui démarre, des bureaux), sur une
instance locale jetable dont les routes du panneau et des applications sont simulées.

- **Une fiche** (création ou bureau, le même gabarit dans les deux rayons du catalogue) : le nom sur
  toute la largeur, dessous ce qu'on en sait (l'état en mot dans une pastille, le mode, l'auteur ; pour un
  bureau : « un par projet », « commun à tous les projets », « commun, ouvre la scène du projet »), puis
  les gestes. Nom et gestes côte à côte écrasaient le nom dans la colonne étroite.
- **Un geste qui échoue le dit** : « Démarrage impossible : port 8000 déjà pris » sur la fiche (`role="alert"`),
  et le bouton se rend. Jusqu'ici l'échec disparaissait sans un mot. « Copier l'URL » dit « Copiée ».
- **Un manifeste invalide** n'offre ni Ouvrir ni Démarrer ni Montrer ; il dit pourquoi, et garde « Journal ».
- **Les onglets** : une seule tabulation pour l'ensemble, ← → Début Fin les parcourent en boucle (le focus suit),
  l'onglet activé reste visible dans la rangée ; « Ouverture de « … »… » se lit tant que la page charge ; cibles de
  44 px (Replier, « + », croix d'onglet, gestes).
- **Le fil rétréci par le panneau** : les pastilles du composeur à leur valeur par défaut, et « Connecteurs »,
  ne gardent que leur icône ; un choix fait se lit encore.

### Les écrans des compositions

- Les états d'une composition que l'écran dit sont ceux que le moteur écrit : `production` (active), `validated` (validée), `temporary` et `draft` (brouillon). Un état que le moteur n'écrit pas ne doit pas avoir de rang à lui ; un état inconnu s'affiche tel quel plutôt que de se perdre.
- Le compositeur se règle sur la largeur de sa colonne, pas sur celle de la fenêtre : `.compositeur` est un conteneur (`container-type: inline-size`) et ses rangées de champs se replient par `@container`. Une rangée de trois champs et de deux commandes demande plus de 44 rem.
- Une zone de texte du compositeur est technique par défaut (police fixe, sans correcteur) ; `prose: true` en fait une zone de phrases.
- Pour voir ces écrans garnis sans toucher à l'Atelier déployé : instance locale jetable, routes de compositions, d'exécutions, d'outils et du GPU simulées dans la page (la passerelle répond 503 avec `--fake`).
