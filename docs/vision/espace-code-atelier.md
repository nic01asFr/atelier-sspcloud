# L'espace Code de l'Atelier : l'Atelier pilote son propre développement

> Demande du 04/12 : un échange direct et continu avec un agent de l'Atelier, et dans l'Atelier un espace
> Code dédié à l'Atelier lui-même, qui contient toutes les informations (standard et personnalisées)
> utiles pour éditer et suivre l'Atelier de la personne. Ce document ne crée aucun rôle : il assemble
> ce qui existe. Il prolonge `projet-atelier.md` (§ 2, 3, 5), `auto-amelioration.md` et `kit-atelier.md`.
> `[lu]` = vu dans un document ou le code ; `[déduit]` ; `[à construire]`.

## 1. Qui s'en sert, dans quelle situation

- **La personne** ouvre la vue Code, voit en tête un projet marqué « Atelier » (projet système), y ouvre une
  conversation et dit ce qu'elle veut changer ou suivre, avec ses mots. Elle voit ce que fait l'agent,
  accepte ou refuse chaque geste engageant, relit la proposition. Défaut sûr : l'agent propose sur une
  branche, il ne fusionne ni ne déploie jamais (`CLAUDE.md`, `projet-atelier.md` § 5).
- **Un agent de l'Atelier** y travaille avec le profil `code` du projet, dans un clone dédié.
- **Une session de développement extérieure** (comme celle-ci) échange avec lui par les commandes qui
  existent déjà : `atelier_envoyer`, `atelier_suivre`, `atelier_transcript`, `atelier_conversations`
  [lu]. La personne voit les deux côtés dans le fil.

## 2. Ce qu'est cet espace : la vue Code, pas une nouvelle vue

Pas de huitième écran. C'est le projet système « Atelier » dans la vue Code existante, avec :

| Élément | Source déjà là | Reste à faire |
|---|---|---|
| Le dépôt, en clone unique | `atelier_projet_depuis_github` [lu] | désigner `atelier-sspcloud`, ranger `-2` (décision de la personne) |
| La consigne de l'agent | `CLAUDE.md` du dépôt [lu] | rien |
| Le cadre (zones, cliquet) | `zones.json`, `scripts/verifier-zones.py`, CI « Zones » [lu] | rien |
| Le contexte généré du projet | `project_context.py`, bloc `atelier:contexte` [lu] | **y ajouter les trois couches du § 3** [à construire] |
| Le travail en cours | lancements, « À valider », journal [lu] | un résumé en tête du projet [à construire] |
| Un projet marqué système | la carte connaît déjà `systeme` [lu] | l'afficher en tête de la vue Code [à construire] |

## 3. Ce que contient le contexte : trois couches, générées

Rien n'est écrit à la main : le contexte se génère à l'ouverture, comme le bloc `atelier:contexte`
d'un projet ordinaire, pour que la personne n'ait pas à le maintenir (`CLAUDE.md` : ce qu'elle ne peut pas
évaluer se génère).

1. **Standard (le noyau).** Ce qui existe et ce qui manque : `docs/fonctionnalites.md`, les défauts
   ouverts du registre, les zones, les décisions prises, la structure (`structure-optimale.md`).
2. **Personnalisé (l'instance).** Ce que cette personne a réglé : fournisseur de modèle, profils et
   modes choisis, agents planifiés et leurs budgets, connecteurs en service, affichage, projets et
   conventions. Ce sont des données (`projet-atelier.md` § 3), jamais du code du noyau.
3. **Suivi (l'état).** Ce que l'Atelier a mesuré : fins de lancement, permissions réglées, décisions,
   alertes des gardiens, défauts nouveaux. Lecture seule, depuis `~/work/.atelier-etat/`.

L'agent de l'espace Atelier reçoit les trois couches **en résumé** (comme la mémoire de la personne),
et lit le détail à la demande. Il ne reçoit jamais de secret : la couche 2 donne des noms et des états,
pas des valeurs.

## 4. Échange direct et continu

L'échange direct existe déjà (envoyer, suivre, lire la transcription) ; il manque la **continuité** :

- une conversation **durable** de l'espace Atelier, reprise d'une séance à l'autre (`--resume`, déjà là) ;
- un **fil de suivi** : ce que l'agent a proposé, ce qui a été relu, fusionné, déployé, annulé, tiré du
  journal et des PR, jamais retapé à la main ;
- la règle d'adresse : une session extérieure parle à l'agent **sur demande de la personne**, et la
  personne voit l'échange (`CLAUDE.md` : ne pas lancer d'agents sans demande).

## 5. Le cycle de pilotage

Le cycle est celui de `projet-atelier.md` § 5 (observer, proposer, éprouver, relire, promouvoir,
surveiller). Dans l'espace Atelier, chaque étape devient un geste visible :

| Étape | Ce que la personne voit | Classe | État |
|---|---|---|---|
| observer | « Suivi de l'Atelier » sous le projet : à valider, branches, agents lancés, défauts | lecture | **fait** (`atelier_suivi_atelier` et le bloc de la vue Code) ; les fins de lancement y figurent (faits bruts, étape 1 d'`auto-amelioration.md`) ; les permissions réglées restent à ajouter |
| proposer | une carte « Changement proposé » : branche, commits, fichiers, zones, vérifié / non vérifié | réversible | **fait** : `atelier_proposer_changement` (hors profil `code` tant que `profils.py` ne l'ajoute pas) |
| éprouver | verdict de la suite et de « Zones » | lecture | zones posées ; le reste en cours |
| relire | la PR et ses fichiers protégés mis en évidence | personne | existe |
| promouvoir | « Fusionner » et « Déployer » : boutons de la personne seule | **réservée** | geste humain |
| surveiller | les mêmes mesures, avant et après | lecture | [à construire] : dépend du tableau de mesure |

## 6. Ordre

1. ~~Désigner le clone unique et le marquer système dans la vue Code~~ : fait (menu du projet, en tête de liste).
2. ~~Générer le contexte des trois couches~~ : fait.
3. ~~La commande « proposer un changement »~~ : fait (`atelier_proposer_changement`).
4. ~~Le suivi sous le projet~~ : fait ; reste à y brancher les mesures (fins de lancement, permissions réglées).
5. La voie de livraison de la PR, après la seconde identité GitHub (décision de la personne).

Les lots 1 à 4 sont en zone cadrée ou libre ; le lot 5 touche l'authentification (zone protégée).

## 7. À ne pas perdre de vue

- **L'agent qui améliore l'Atelier est lui-même cadré par l'Atelier** : zone protégée interdite, tests
  obligatoires, fusion humaine. Si ce cadre reste une consigne tant que `main` n'est pas protégée, on le dit.
- **Personnalisation sans casser le noyau** : si une envie exige de toucher au noyau, on ajoute un point
  d'extension une fois, proprement ; la personnalisation reste une donnée.
- **Le contexte ne remplace pas la lecture** du code et des documents ; il oriente, il ne tranche pas.

## 8. Décisions (04/12)

Tranchées par la personne : le suivi se fait **avec des gestes** (rouvrir un défaut, lancer un correctif ; chacun
passe par « À valider » quand il engage). Le reste lui a été laissé : choix retenus, à corriger si besoin.

- **Visibilité** : le projet « Atelier » est visible dans la vue Code pour la personne ; les gestes qui modifient
  restent à la personne ou à un agent du profil `code` sous « À valider ». Un profil Assistant ne le modifie pas.
- **Désignation** : un geste de la personne (`systeme` sur le projet), réversible ; `atelier` et `atelier-gardiens`
  le sont d'office.
- **Seconde identité GitHub** : oui, retenue comme cible (compte ou App sans droit de fusion) ; elle est en zone
  protégée et se pose par la personne.
