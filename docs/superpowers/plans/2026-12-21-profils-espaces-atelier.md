# Plan : un profil, un espace, le projet « Atelier »

> Plan d'exécution de [`docs/vision/profils-et-espace-atelier.md`](../../vision/profils-et-espace-atelier.md) (21/12/2026).
> **Rien ne se construit avant l'accord de Nicolas sur la note de conception.** Ce plan dit comment, dans quel ordre, avec
> quelles preuves. `A/` = `atelier-src/mcp_gateway/atelier/`, `MG/` = `atelier-src/mcp_gateway/`, `W/` = `A/web/`.

## Configuration d'abord, jointures ensuite

Ce plan **configure** l'Atelier avec ce qui existe ; le code ne sert qu'aux jointures (note § 3 bis). Deux familles de lots :

| Famille | Lots | Nature |
|---|---|---|
| **Jointures** (code minimal, une par lot) | P1, P2 (+ correction R1), l'octroi de P5, la livraison de P3 et l'export de P6 | zone protégée pour la plupart : branches de personne |
| **Configuration** (données livrées, relues comme du code) | C1 profils, C2 compositions, C3 consignes, C4 projet « Atelier » | `catalog.yaml`, compositions livrées, `mcp_instructions`, `projet.json` |
| **Conformité** | C0 : le **test de conformité** | écrit d'abord, avant toute configuration |

- **C0 · test de conformité** (avant tout) : relit la configuration livrée, **compare ce que chaque profil promet à ce que `system/init` d'un lancement
  (faux CLI des tests, vrai CLI sur le pod) déclare** (`A/coherence.py` `lire_init`), et échoue sur un outil inexistant, une classe contournée, un secret, un
  profil enfant plus large que son parent, un socle au-delà de 1 300 mots, un mot de l'écran contredit, une recette qui vise une zone protégée.
- **C1 · profils** dans `catalog.yaml` : un par rôle (Assistant, agent code, lecteur, `mainteneur`, …), chacun avec ses consignes, ses méta-outils,
  ses services ; les profils actuels `code` et `assistant` y sont **décrits sans changer leur comportement**. Dépend de P1/P2 pour être **appliqués**.
- **C2 · compositions** : les six structures de départ (+ variantes), avec étapes `approval` seulement après la correction R1.
- **C3 · consignes** : le texte qui dit quoi proposer est **dans les profils et les compositions** (descriptions), compilé dans les contextes ;
  `socle.md` reste au plafond.
- **C4 · projet « Atelier »** : sa fiche (`projet.json`, profil `mainteneur`, drapeau `systeme`), sans autre code que la création.

La table des lots P0 à P6 ci-dessous reste le **découpage des jointures** ; C0 à C4 s'intercalent : C0 dès P0, C1 avec P1/P2, C2 avec P3, C3 avec P4,
C4 avec P5.

## Bases : sur quoi chaque lot s'appuie

- **P0 à P4, P6** : sur `main` (backend, protégé ou cadré).
- **P3 (accueil), P5 (repérage), S2, S3** : sur la **pile de PR de refonte de l'interface**, non fusionnée (carte de départ, « Lancer un
  agent », « À traiter », fiche de projet). Tant qu'elle n'est pas fusionnée, leur partie interface s'empile sur sa dernière PR ; leur partie
  serveur reste sur `main`.
- S1 vit sur la branche `interface-defauts-style`, empilée sur la même pile.

## Règles communes à tous les lots

- Une branche par lot, empilées dans l'ordre ; **je ne fusionne rien** : j'ouvre la PR, la personne fusionne.
- Un lot qui touche la zone protégée (`zones.json`) est une **branche de personne** (`claude/…` ou nom libre, jamais `agent/*`),
  et sa PR le dit en tête. Vérifier avant chaque PR : `python3 scripts/verifier-zones.py main HEAD`.
- Chaque PR porte **une ligne « Ce que la personne voit »** (ou « rien : invisible »), les preuves, et ce qui n'est **pas** vérifié.
- Preuves : tests écrits d'abord et vus échouer ; une **mutation** sur au moins un test du lot (**sans objet pour P0**, qui ne livre que des tests de caractérisation) ; la suite JS complète ; les
  suites Python concernées (base connue de 28 échecs Windows sans rapport).
- Mots interdits dans code, doc, commits, PR : aucun nom d'outil tiers désigné par la personne (grep des lignes ajoutées = 0).
- Jamais la clé de l'Atelier déployé ; essais navigateur sur une **instance locale jetable à clé propre**.
- Les essais sur le pod passent par l'Atelier de la personne (outils de la passerelle), en lecture d'abord ; un redémarrage se
  demande à chaque fois.

## P0 — Mesurer sans rien changer (cadrée, tests seulement)

**Branche** `profils-p0-mesures`. **But** : transformer les [non vérifié] R1, R2, R4, R5, R6 en faits ou en défauts nommés.

| Mesure | Comment | Résultat attendu |
|---|---|---|
| R1 : sous quel profil une étape `atelier_*` s'exécute, **avant et après une attente `approval`**, après `resume`, au planificateur et après un redémarrage | test d'intégration : une composition de test appelle une commande de test classée, lancée par un profil restreint ; l'exécuter (a) d'un trait, (b) avec une étape `approval` puis une reprise par la personne, (c) par `reprendre_apres_redemarrage` ; lire le journal (acteur, profil) | le profil du **lanceur** est appliqué dans les trois cas, sinon : défaut à corriger **avant P2** (mémoriser profil, acteur et conversation dans le run) |
| R2 : A1/A2 (clé propriétaire et jeton dans l'environnement d'un tour ; `owner_key` lisible) | lire `harness._env`, les permissions de `~/work/.secrets` côté code ; sur le pod : `atelier_journal` et lecture seule, **sans jamais afficher une valeur** | état écrit dans la note, avec la date |
| **Leviers natifs non employés** (`--tools`, `--disallowedTools`, `--agents`, plugins, réglages gérés en `-p`, hooks par session) | lancer un faux CLI de test et le vrai CLI du pod (lecture seule) avec chaque drapeau ; noter ce qui est accepté, appliqué, ignoré (comme `--append-system-prompt`, accepté mais sans effet) | tableau « accepté / appliqué / ignoré » par levier et par version du CLI |
| R4 : skills de projet sur les trois surfaces | lire `claude_home.py`, `coherence.py` (lignes `commands/skills/plugins/agents`) ; un test de caractérisation de ce qui est synchronisé | tableau « posé par l'Atelier / lu par le CLI » |
| R5 : réglages d'un agent code | test de caractérisation de ce que `harness` passe en `--settings` pour `kind=code` | les `allow`/`deny` réels listés |
| R6 : Onyxia pour le pod de l'Atelier | lire `regles_code`, `borne_du_projet` ; test : un `deploiement` visant `atelier-0` expose quoi ; lister ce qu'un octroi de niveau 3 devrait classer | liste des outils réellement visibles et de leur classe |

**Sortie** : un § « Mesures du 21/12 » ajouté à la note de conception (zone libre) et des tests de caractérisation. **Dépend de** : rien.

## P1 — Le concept de profil, posé : éléments, attachements, résolveur (protégée)

> **Cadrage mis à jour** (note § 3 ter). P1 ne se limite plus à « un champ `profil` dans `projet.json` » : il pose le **résolveur unique** et la
> **table d'attachements** ; le projet n'en est qu'un sujet. Les étapes 1 à 6 ci-dessous restent la réalisation pour le sujet « projet »,
> et sont **précédées** de : (a) la **commande de l'Atelier** comme cinquième sorte d'élément du catalogue (`MG/tools_exposure.py`), avec sa classe ;
> (b) la **table d'attachements** et le **résolveur** (`MG/profiles.py`), qui rend le profil effectif d'un appel ; (c) le profil personnel qui
> porte **consignes**, **enveloppe** et **parent** restreignant ; (d) les profils `code` et `assistant` **décrits comme profils livrés**
> (`catalog.yaml`) sans changer leur comportement, vérifié par des tests de caractérisation ; (e) le **même résolveur** appelé par `tools/list`,
> `tools/call` et la recherche d'outils.

## P1 (suite) — La jointure pour le projet

**Branche** `profils-p1-jointure` (empilée sur P0). **Fichiers** : `A/commandes/structure.py` (champ `profil` du modèle `Projet`
strict), `A/commandes/profils.py` (`profil_effectif`, `profil_du_type`, `message_hors_profil`), `A/mcp_sync.py`
(`configuration_du_profil` : le profil vient du projet), `A/harness.py` (empreinte), `A/project_context.py` (contexte généré),
une commande engageante `atelier_projet_modifier` étendue (profil), tests `test_profils_*.py`.

1. **Caractérisation d'abord** : les profils `code` et `assistant` actuels figés par des tests (outils exposés, refus, contexte).
2. **Le champ** `profil` du modèle `ProjetJson` (`.atelier/projet.json`), valeur par défaut = comportement d'aujourd'hui (`code`) ;
   `projet.json` reste strict : on **ajoute** le champ, on n'en ouvre pas d'autre.
3. **`profil_effectif`** lit le profil du **projet de la conversation** et calcule `plafond de la nature ∩ liste du profil` ; l'en-tête
   ne peut toujours que restreindre. Valeur pour un agent lancé : celle du projet, ou plus étroite (note § 5 bis).
4. **Empreinte du harnais** : le **nom du profil entre explicitement dans `_empreinte`** (le contenu du fichier MCP n'y suffit pas : la
   jointure est côté serveur) ; un changement relance avec `--resume`, effet « au tour suivant ».
5. **Journal** : une ligne par changement (qui, quoi, avant, après), sans secret.
6. **La commande** : `atelier_projet_modifier` est **réversible** et ne touche que `projet.json` et `.mcp.json` ; on lui **ajoute** le profil
   par une commande dédiée à classe dynamique (`allegement`) : réversible si le profil resserre, **engageante** (aperçu, « Oui ») s'il
   élargit.

**Preuves** : un test par ligne ci-dessus ; test de non-régression « sans champ, rien ne change » ; test que changer le profil change
l'empreinte ; mutation sur la règle « l'en-tête ne peut que restreindre ». **Ce que la personne voit** : le profil d'outils dans la fiche de projet (lecture). **Dépend de** : P0.

## P2 — Commandes dans un profil, compositions pour l'agent code (protégée)

**Branche** `profils-p2-commandes-compositions`. **Fichiers** : `MG/profiles.py` (liste d'outils acceptant des `atelier_*`),
`MG/mcp/gateway.py` (`_restreint` : un profil restreint peut avoir ses compositions), `A/commandes/profils.py`
(`OUTILS_DU_PROFIL_CODE` calculé depuis le profil), tests.

1. **Gate R1** : ne commencer qu'une fois R1 mesuré et, si besoin, corrigé (mémoriser profil, acteur et conversation dans le run, les
   rétablir à la reprise ; cette correction est dans ce lot si P0 la révèle).
2. Un profil peut lister des `atelier_*` ; le plafond de la nature de session reste appliqué **en plus** (intersection).
3. Un agent code peut appeler **les compositions de son profil**, et elles s'exécutent sous son profil (R1).
4. Les trois commandes de structure bornées au projet (§ 9 de la note) : `atelier_projet_structurer` et `atelier_projet_deployer_declarer`
   (engageantes), `atelier_app_deposer` (réversible).
5. **Forme de l'ouverture des compositions** : une liste explicite dérivée du profil (note § 5 bis) ; `gateway_run_composition` refuse tout
   identifiant hors liste ; les méta-outils de profil et le pool restent fermés aux agents code.
6. **Modification d'un profil** : commande `atelier_*` classée (réversible si elle resserre, engageante si elle élargit) ; les méta-outils
   `gateway_*profile*` restent refusés aux agents code.

**Preuves** : un agent code ne voit ni n'appelle une commande hors de son profil ; une composition ne contourne pas la classe d'une
commande (test ; mutation : retirer la vérification de classe) ; aucun accès au pool hors profil. **Ce que la personne voit** : la vue
« Ce que cet agent peut faire » (Q1) en phrases. **Dépend de** : P1, R1.

## P3 — Les structures en compositions (cadrée)

**Branche** `profils-p3-structures`. **Fichiers** : livraison de compositions (nouveau, sur le modèle de `charger_le_catalogue`),
`W/js/ui/structures-de-depart.js` (lit les compositions étiquetées « structure de départ »), tests `accueil-structures.suite.mjs`.

1. **Livraison** : les compositions fournies avec l'Atelier sont ajoutées à l'instance au chargement, **sans réécrire ni retirer**
   celles de la personne.
2. Six compositions : Onyxia, application, artefact, Grist, QGIS, Blender, avec variantes (gabarit et connecteurs fixés) ; celles
   qui n'ont pas de gabarit serveur le disent dans une étape explicite.
3. L'accueil lit la liste (route existante des compositions) ; repli sur la liste actuelle tant que la livraison n'a pas eu lieu.

**Preuves** : une instance neuve a les six ; une instance qui en a modifié une la garde ; un test relit la liste livrée contre les
commandes existantes (un nom de commande inconnu fait échouer). **Dépend de** : P2 pour les agents ; l'accueil seul peut précéder.

## P4 — Consignes et savoir générés depuis le profil (protégée : `assistant.py`)

**Branche** `profils-p4-consignes`. **Fichiers** : `A/assistant.py` (`texte_des_consignes`, `texte_des_outils`),
`A/project_context.py` (`bloc_contexte`), `A/consignes/socle.md` (plafond 1 300 mots, un test le vérifie).

- **Le socle est déjà au plafond** (1 300 mots exactement, `tests/test_socle.py`) : tout ajout se paie par un retrait équivalent, ou va dans la
  section générée plutôt que dans `socle.md`.
- Le texte qui dit **quoi proposer** (structures, bureaux, applications, pods liés) est **généré** de la liste du profil et des
  descriptions des compositions : pas de seconde copie à la main. Le prompt de l'Assistant cesse d'interdire un mot qu'il doit
  employer (« gabarit »), en le remplaçant par le mot de l'écran (« structure »).
- Test de plafond de contexte (`test_plafond_de_contexte.py`) : la section générée tient dans le budget ; test « ce que l'agent croit =
  ce qu'il a » : chaque outil cité existe dans le profil.

**Dépend de** : P2, P3.

## P5 — Le projet « Atelier » (protégée + cadrée)

**Branche** `profils-p5-projet-atelier`. **Fichiers** : `A/projects.py` (création du projet, drapeau `systeme`), commande de
création (réversible), `A/commandes/structure.py` (octroi Onyxia de niveau 3), `A/onyxia_projet.py` (règles de l'octroi pour le pod
de l'Atelier), profil `mainteneur`, `W/js/views/code-tree.js`,
`W/js/ui/fiche-projet.js`, `W/js/controllers/lancer-agent.js`, vue « À traiter ».

1. Création du projet « Atelier » (slug `atelier`, réservé par `PROJETS_SYSTEME`, clone unique du dépôt) ; les deux clones `atelier-sspcloud*`
   restent des projets ordinaires, signalés comme doublons.
2. Profil `mainteneur` : commandes de configuration en variantes + compositions + consignes.
3. **Octroi Onyxia de niveau 3** (note § 7 bis) sur le pod de l'Atelier : un octroi **daté et révocable** de la personne (champ et règles
   dans `A/commandes/structure.py`, `A/onyxia_projet.py`, zone protégée), mêmes arguments imposés que `regles_code`, **chaque outil classé**
   (défaut engageante : `exec`, `write_file`, redémarrage = aperçu et « Oui »), journal. Refusés même octroyé : mode shell, `kubectl`/`helm`
   modificateurs par `exec`, exposition publique, `~/work/.secrets/`. Lever explicitement la règle de `outils-profils-…` § 5 « aucun projet
   ne déclare le pod de l'Atelier » **pour cet octroi seulement**. **Condition d'arrêt** : si R2 montre A1/A2 ouverts, **ne pas livrer
   l'octroi** ; le projet reste en lecture et en proposition.
   *Le niveau 1 (projet à pod lié, accès borné par le `deploiement`) ne change pas et n'attend rien de ce lot.*
4. **Repérage** (cf. note § 7) : épinglé sous la Mémoire (renommée), bandeau permanent, avertissement dans « Lancer un agent »,
   marque « Modifie l'Atelier » dans « À traiter ».
5. **Délégation** : l'Assistant lance un agent sur ce projet ; branche `agent/…` imposée pour le noyau.

**Preuves** : un agent de ce projet ne modifie pas une zone protégée (CI « Zones ») ; ne redémarre pas le pod sans aperçu et « Oui » ; l'octroi se révoque et l'accès cesse ; le mode shell reste refusé ; un test
interface vérifie le bandeau et l'avertissement ; essai sur le pod : création du projet, lecture du journal du pod, **sans
redémarrage**. **Dépend de** : P1, P2, P4.

## P6 — Configurer l'instance, réversiblement (cadrée)

**Branche** `profils-p6-instance`. **Fichiers** : `A/instance_git.py` (liste blanche, `RESTAURABLES`), export des profils d'outils, des compositions
et des définitions d'agents planifiés (SQLite et `A/agents_parametres.py`), commande classée de modification d'un profil, tests.

- Les profils, compositions et agents planifiés sont exportés dans l'instance (champs nommés ; contrôle des motifs de jeton de
  `coherence.py` avant chaque commit, comme aujourd'hui).
- « Revenir à cet état » restaure les profils et compositions : l'export se **rejoue** (comme `connecteurs/pool.json`), il n'écrase pas.
- Les compositions livrées (P3) sont recréées au démarrage si absentes.

**Preuves** : un profil créé, modifié, puis restauré ; aucun secret dans le dépôt d'instance (test de motifs) ; mutation sur la liste blanche
(un champ interdit ajouté fait échouer). **Dépend de** : P1 ; précède l'écriture de l'instance par un agent (P5). 

## P7 — Livrer les recettes guidées en natif (cadrée)

**Branche** `profils-p7-natif`. **Fichiers** : génération de `.claude/skills/`, `.claude/commands/`, `.claude/agents/` depuis le profil ; `A/claude_home.py`
(`_SYNC_DIRS` : ajouter `agents`) ; `A/harness.py` (`--tools`/`--disallowedTools` si P0 les confirme) ; éventuellement un plugin.

- Les skills et commandes sont **générés des descriptions des compositions et des consignes du profil**, pas écrits à la main.
- Les natifs d'un profil se disent par `--tools`/`--disallowedTools` **si** P0 montre qu'ils sont appliqués par le CLI du pod ; sinon par `deny`.
- **Preuves** : `system/init` liste les skills, commandes et agents attendus ; un profil plus étroit n'en a pas plus. **Dépend de** : P0, P4.

## S — Le style, de front (cadrée)

Avance **en parallèle de P0 à P5**, dans un autre espace de travail, sans dépendre d'eux.

| Lot | Contenu | État |
|---|---|---|
| S1 | défauts notés (auteur des messages de l'agent, fond des blocs de code en clair, contraste « au repos », recherche dans le menu de modèles) ; fiche de projet avec les données existantes ; reste de l'audit du 20/12 | en cours (branche `interface-defauts-style`) |
| S2 | habillage de P5 : épinglage, bandeau, marque « Modifie l'Atelier », fiche de projet « profil d'outils » | après P5 (la partie purement visuelle peut précéder avec des données simulées) |
| S3 | « Ce que cet agent peut faire » en phrases (vue Q1) | après P2 ; la vue elle-même peut se faire sur le contexte généré d'aujourd'hui |

Les PR de style sont empilées sur #156 ; elles ne touchent pas la zone protégée.

## Ordre, dépendances, ce qui peut partir tout de suite

```
P0 ── P1 ── P2 ── P3 ── P4 ── P5
 │      └── P6 ───────────────┘ (P6 avant l'écriture de l'instance par un agent)
 │            └─ gate R1
S1 ───────────── S2 (après P5) ── S3 (après P2)
```

- **Part sans décision** : P0 (mesures), S1 (style en cours), et la note de conception elle-même.
- **Part avec accord de la personne** : tout lot qui change un comportement (P1 à P5) attend son accord sur la note (questions du § 14).
- **Risque principal** : R1. S'il montre qu'une étape de composition s'exécute sans la restriction de son lanceur, c'est un défaut
  à corriger **avant** d'ouvrir quoi que ce soit aux agents code, et il passe devant tous les lots.

## Ce que ce plan ne couvre pas

Le jeton signé par conversation (lot 1 de `plan-de-finition.md`), les rôles nommés des agents lancés (`acteurs-et-acces.md` § 8),
le moteur de rôles complet du lot 3, wikichat, les gabarits serveur de Grist, QGIS et Blender.
