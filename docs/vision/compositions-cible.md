# Les compositions de l'Atelier : cible complète et plan de livraison

*Statut : plan à valider, avant tout code. Version 3 du 18/12/2026. Rédigé à partir du code de `main` (a5c4ec7), de l'étude d'un moteur de référence (moteur d'exécution, cycle de vie, personnalisation d'outils, interface) et de l'observation de l'Atelier en marche. Ce qui est déduit sans avoir été observé en exécution est marqué **[déduit]** ; ce qui reste à vérifier, **[à vérifier]**.*

## 1. Objet

La passerelle intégrée à l'Atelier sait enchaîner des outils (une *composition*), en faire un outil appelable (*promotion*) et figer des paramètres (*variante*). Elle doit aller plus loin, **pour deux usages à égalité** :

- **la personne**, qui construit, lance, suit et corrige une composition depuis l'écran Connecteurs ;
- **les agents de l'Atelier**, qui doivent pouvoir déclarer, valider, lancer, suivre, reprendre et annuler une composition par des outils (§ 4.4 dit lesquels, et pour qui).

**Cas qui conditionne la cible** : des services image, vidéo et 3D hébergés sur Onyxia, composés entre eux, avec des jobs GPU de plusieurs dizaines de minutes, un seul GPU à séquencer, et des services qui peuvent être arrêtés au moment de l'appel.

**Scénario d'acceptation** (jalon A, § 5) : une composition écrite entièrement par un agent (l'Assistant ou un client distant), qui réveille un service image arrêté, bascule le GPU vers lui, génère une image, attend la fin du job, bascule le GPU vers le service vidéo, en tire 5 secondes de vidéo, **attend son tour si le GPU est tenu par un autre projet**, **rend le GPU à la fin** (et en cas d'annulation ou d'échec), prévient la personne, **survit à un redémarrage de l'Atelier pendant l'attente**, et peut être annulée à tout moment. Une version de test emploie de faux services et un faux job de 3 minutes.

## 2. Ce qui existe (lu dans `main`, observé dans l'Atelier en marche)

| Domaine | État |
|---|---|
| Types d'étape | `tool`, `elicit`, `wait_until`, `approval`, `agent` (`compositions/executor.py:13`). Noms `wait_callback` et `subcomposition` réservés, sans code. |
| Reprise | Automatique pour `agent` seulement (à l'avis de fin d'un lancement, et au démarrage : `service.reprendre_les_agents_finis`). **Jamais pour `wait_until`** : le run reste suspendu tant que personne n'appelle `gateway_resume_composition`. |
| Délais | `timeout_seconds` est lu et conservé, **jamais appliqué**. |
| Références | `${input.x}`, `${step_<id>.chemin}`, index numérique dans une liste (`compositions/refs.py`). Pas de joker, pas de variable d'itération, pas de condition. |
| Approbation | `allowed_roles` est copié dans la suspension, jamais vérifié. |
| Exécutions | Table `composition_runs` : un bloc `state_json` **réécrit en entier à chaque étape, images produites comprises**. API `/composition-runs` (liste, détail, reprise, abandon), notifications push à l'attente et à la clôture. Dans l'écran Connecteurs, aucune liste ni historique visibles (observé le 18/12). |
| Schéma | `CREATE TABLE IF NOT EXISTS` seulement (`db.py`) : aucun mécanisme pour ajouter une colonne à une table existante. |
| Surface agent | 7 outils `gateway_*`, **réservés à l'Assistant et aux clients distants** : l'agent de projet n'en a aucun (`acteurs-et-acces.md` § 8). `gateway_save_composition` n'accepte par étape que `tool`, `parameters`, `label`. Ni annulation, ni liste des exécutions, ni validation seule. |
| Compositions réelles | 3 le 18/12, aucune durable : deux variantes d'un outil wikichat en production, un brouillon de deux étapes jamais promu. |
| Interface | Compositeur complet (`views/composition-builder.js`, `ui/compositeur/`) : tous les types d'étapes et leurs blocs, vérification en direct, essai d'une étape ; la fiche d'une variante affiche ses valeurs figées en clair (lot 6). |
| Services du cas d'usage | `generation-images` et `webtools` répondent 503 le 18/12 : arrêtés, aucun pod. |

## 3. Principes

1. **Un seul exécuteur durable.** Tout run passe par lui, qu'il suspende ou non. Une seule sémantique pour `optional`, les erreurs d'outil (`isError`), les délais.
2. **Un seul résolveur de références**, partout : paramètres, messages, entrées d'une sous-composition, conditions.
3. **Une définition figée au lancement.** Le run garde son instantané.
4. **Une seule validation**, appelée par chaque chemin d'écriture (création, modification, enregistrement par un agent, promotion, import).
5. **Un seul prédicat d'autorisation** pour lister et pour appeler un outil, revérifié à l'exécution : une composition ne donne jamais plus de droits que son lanceur (principe déjà en place, `service.py`).
6. **La personne seule promeut.** Un agent enregistre un brouillon ; l'activation, la promotion et la réponse aux pauses qui exigent la personne lui restent réservées.
7. **Une erreur se dit.** Référence introuvable, outil disparu, paramètre figé écrasé, service qui ne répond pas : refus explicite avec la cause, jamais une valeur vide ni un 503 brut.
8. **Rien ne se perd au redémarrage, rien ne se rejoue sans le savoir.** Les déploiements de l'Atelier sont fréquents et un run dure des dizaines de minutes : la reprise est un cas central (§ 4.3).
9. **Toute transition d'état est atomique** (comparer puis changer, en une instruction). Le planificateur, une reprise manuelle, un agent qui termine peuvent arriver ensemble ; un seul gagne.
10. **Le vocabulaire est celui de l'Atelier**, en français, vouvoiement.

## 4. Conception

### 4.1 Références

Grammaire unique, évaluée par `compositions/refs.py` (réécrit) :

- `${input.a.b}` : entrées, chemin imbriqué permis.
- `${<étape>.chemin}` ; le préfixe `step_` reste accepté. Le chemin parcourt objets et listes.
- `[N]` : élément N ; `[*]` : tous les éléments, aplatis d'un niveau par joker.
- `_item`, `_index`, `_root` (la liste entière) dans le `do` d'un `foreach` ; `_now` partout (ISO 8601 UTC). `_parent` n'est pas offert : il n'aurait de sens que dans une boucle imbriquée, que ce plan n'ouvre pas.
- `${ref ?? valeur}` : valeur de repli si la référence est absente ou nulle.
- `$${` : un `${` littéral.
- Une référence qui occupe **toute** la valeur garde son type (liste, nombre, objet) ; au milieu d'un texte elle est convertie en texte.
- Absente : **erreur explicite** nommant la référence et l'étape. Un `null` présent est une valeur, pas une absence.

Contrôle à l'enregistrement : toute référence vise une entrée déclarée ou une étape **antérieure**.

### 4.2 Étapes

Champs communs : `step_id`, `type`, `optional`, `timeout_seconds` (**appliqué**, par `asyncio.wait_for`), `retry` (`max`, `delay_seconds`, pour `tool`), `rejouable` (booléen, § 4.3), `when` (condition, ci-dessous).

**`when` : condition d'exécution.** Une étape peut ne s'exécuter que si une condition est vraie ; sinon elle est *ignorée* (statut `skipped`), sans faire échouer le run.

```json
{"step_id": "reprise", "type": "tool", "tool": "genimg__generate",
 "when": {"path": "controle.structured.score", "lt": 0.7}}
```

Opérateurs : `equals`, `in`, `exists`, `lt`, `lte`, `gt`, `gte`, `not`. Pas de logique plus riche : au-delà, on écrit une sous-composition ou on délègue à un agent.

Le `path` commence par `input.` (une entrée déclarée) ou par l'identifiant d'une étape **antérieure** ; les valeurs de la condition sont des constantes (une référence `${…}` y est refusée, car elle n'y serait pas lue). Lire ensuite le résultat d'une étape ignorée est une erreur qui le dit (« ignorée par sa condition »), sauf avec un repli : `${controle.structured.score ?? 0}`.

**`wait_until` avec interrogation** (attente de fin d'un job) :

```json
{"step_id": "rendu", "type": "wait_until", "rejouable": true, "wait_until": {
  "poll": {
    "tool": "h3video__job_status",
    "parameters": {"job_id": "${lancer.structured.job_id}"},
    "done_when":   {"path": "structured.state", "in": ["done", "succeeded"]},
    "failed_when": {"path": "structured.state", "in": ["error", "failed"]},
    "every_seconds": 30,
    "max_seconds": 3600,
    "max_errors": 3
  }}}
```

Résultat : le dernier statut lu (`.structured`, `.text`) plus `polls` et `waited_seconds`. Dépasser `max_seconds` ou `max_errors` consécutifs échoue l'étape. L'attente par durée (`wait_seconds`, `resume_at`, `until`) reste, mais **reprend désormais toute seule**.

**`foreach`** :

```json
{"step_id": "vignettes", "type": "foreach", "foreach": {
  "items": "${liste.structured.images}",
  "do": {"tool": "genimg__vignette", "parameters": {"image": "${_item}"}},
  "max_items": 50, "concurrency": 1, "on_error": "stop"}}
```

Résultat : `{results, errors, count, total}`. `results[i]` répond à `items[i]` : un élément en échec laisse `null` à son rang et paraît dans `errors` (`{index, erreur}`), de sorte que l'alignement n'est jamais perdu. `count` compte les réussites, `total` les éléments. Séquentiel par défaut (un seul GPU) ; `concurrency` va jusqu'à 10. Plafond dur 50 éléments (`max_items` ne peut que l'abaisser) ; au-delà, refus explicite avant tout appel et non troncature silencieuse. `items` doit donner une liste. `on_error` : `stop` (défaut, la boucle s'arrête au premier échec et l'étape échoue en nommant l'élément) ou `continue` (l'étape échoue seulement si **tous** les éléments échouent). `do` n'appelle qu'un outil ; `timeout_seconds` de l'étape vaut pour chaque appel. Chaque élément entre dans la chronologie (`item_succeeded`, `item_failed`) et dans le journal des appels. Un run annulé s'arrête avant l'élément suivant.

**`subcomposition`** :

```json
{"step_id": "mise_en_page", "type": "subcomposition", "subcomposition": {
  "composition": "habiller-un-rendu", "inputs": {"image": "${rendu.structured.url}"}}}
```

Le fils est un run à part (`parent_run_id`, et `launched_by` = `sous-composition:<run du parent>`, car `parent_run_id` lie aussi une relance depuis le début à son original), le parent est suspendu jusqu'à sa fin. **L'échec du fils, ou son annulation, fait échouer l'étape du parent** (sauf `optional`). Profondeur 5 au plus, contrôlée à l'enregistrement (cible introuvable, cycle, trop de niveaux) et de nouveau à l'exécution ; la cible se nomme par identifiant ou par nom. Le fils s'exécute sous la session du parent, donc sous le profil de son lanceur.

Le résultat de l'étape est celui de la dernière étape réussie du fils (`${mise_en_page.structured.url}` se lit comme si cette étape était dans le parent), avec `run_id` et `composition`. Le fils ne repasse ni par l'aperçu des engagements ni par la limite de runs : le parent, déjà admis, **énumère les engagements de ses fils** (`habillage/video`) et c'est cette liste que la personne confirme. Annuler le parent annule ses fils ; la fin d'un fils reprend son parent aussitôt, et le planificateur rattrape ce qui a échappé à ce chemin (fils annulé ou expiré, Atelier arrêté entre-temps). Un fils qui finit alors que son parent attend déjà un autre fils (parent relancé) est ignoré.

**`agent`** (existant) : lancer un agent et suspendre jusqu'à sa fin. Il couvre aussi le besoin de « mettre en forme un résultat avec un modèle » : voir § 6.

**`approval`** : `allowed_roles` est remplacé par `reponse_par` : `"personne"` (défaut) ou `"personne_ou_agent"`. Un jeton d'agent ne peut pas répondre à une approbation qui exige la personne ; le contrôle est fait à la reprise, par toutes les routes. Un refus **échoue** le run (sauf `optional`).

**Mobiliser un pod : prendre, attendre, rendre.** Un service Onyxia hébergé à la demande peut être arrêté (constaté le 18/12 : `generation-images` et `webtools` répondent 503, leurs pods n'existent pas), et le GPU est un slot unique que se disputent des projets. Trois verbes, valables pour les deux cas.

*Prendre.* Une étape `tool` déclare ce dont elle dépend :

```json
{"step_id": "video", "type": "tool", "tool": "h3video__animate",
 "reveil": {"service": "h3video", "attente_max_s": 600},
 "gpu": {"projet": "h3video", "liberer": "fin_du_run"}}
```

- **Service arrêté** : le moteur lit l'état (`service_status`) ; arrêté, il appelle `service_warm`, suspend le run et interroge l'état jusqu'à ce que le service réponde. Un service non déployé ne se déploie jamais seul : `service_deploy`, `project_start` et `service_provision` engagent le quota ; le run **suspend sur une demande à la personne**.
- **GPU** : le courtier réel (`sspcloud_mcp/gpu_broker.py`) ne connaît pas de bail ; chaque projet a son pod GPU, un seul est actif, et `gpu_switch` fait basculer le slot. Si le slot est libre ou déjà tenu par ce projet, le moteur appelle `gpu_switch` (sans préemption) et attend que le pod soit prêt.

*Attendre.* Si le slot est tenu **par un autre projet**, le run **entre dans la file d'attente du GPU** et attend, suspendu ; il n'échoue pas. La file est ordonnée par arrivée ; elle est lisible (position, qui tient le slot, depuis quand). Le moteur interroge `gpu_status` et prend le slot dès qu'il se libère et qu'il est en tête. Le temps maximal d'attente est celui du run (réglable, 24 h par défaut), pas un seuil d'échec court. Après `alerte_apres_s` (10 min par défaut), la personne reçoit une **demande qui ne met pas fin à l'attente** : *continuer d'attendre*, *libérer le détenteur* (sa décision seule, jamais celle d'un modèle : [`gpu-arbitrage.md`](gpu-arbitrage.md), principe 5), ou *annuler le run*. Même règle pour un service qui tarde à répondre au réveil.

*Rendre.* **Ce que le run a pris, il le rend ; ce qu'il n'a pas pris, il n'y touche pas.**

- Le moteur tient le **registre des ressources du run** : pour chaque GPU ou service, s'il l'a *pris* (il l'a réveillé, ou le slot était libre) ou *trouvé* (déjà actif, ou déjà tenu par ce projet pour un autre travail). Seul ce qu'il a pris est rendu.
- `gpu.liberer` : `"fin_du_run"` (défaut), `"apres_etape"` (libère dès la fin de cette étape, pour laisser la place à la file), ou `"jamais"`. Pour un service réveillé, `reveil.apres` : `"arreter"` ou `"laisser"` (défaut : laisser, un autre peut s'en servir).
- Le rendu se fait **dans tous les cas de fin** : run terminé, en échec, annulé, abandonné, expiré. Un échec se compense : un run qui plante ne garde jamais le GPU.
- Le GPU se rend par `gpu_release` ; à l'inverse, un enchaînement qui change de projet n'a pas besoin de rendre : `gpu_switch` bascule d'un pod à l'autre.
- **Run mort ou interrompu** : tant que l'Atelier tourne, le planificateur renouvelle `vue_vivante_le` de chaque run `running` ou `suspended` qui tient une ressource, quelle que soit la cause de la pause. Un run `interrupted` (redémarrage), ou dont le renouvellement s'est arrêté, qui tient une ressource la **rend après `bail_s`** (15 min par défaut) ; à la reprise, il repasse par la file. Un redémarrage de l'Atelier ne laisse donc jamais le slot retenu par un run qui n'existe plus.
- Un run qui attend la personne pendant longtemps (approbation, saisie) **garde** son slot : le rendre tuerait le job en cours dans le pod. Pour ne pas bloquer la file, l'étape qui précède la pause déclare `liberer: "apres_etape"`.

**Engagements d'une composition.** `gpu_switch`, `service_deploy` et `project_start` engagent le quota ([`cible.md`](cible.md) § 411). À la validation, le moteur calcule la liste des **engagements** d'une composition (chaque étape avec `gpu` ou un réveil qui pourrait déployer). Lancer une telle composition suit la règle des commandes engageantes de l'Atelier : un premier appel rend un **aperçu** qui énumère ces engagements, et un jeton ; le run ne part qu'avec la confirmation de la personne. Une composition promue en production fige cette liste, approuvée une fois à la promotion. Les étapes qui ne font que lire ou réchauffer n'engagent rien.

### 4.3 Exécutions

**Statuts** : `running`, `suspended`, `completed`, `failed`, `abandoned` (existant, conservé), `interrupted` (nouveau). Une étape ignorée par `when` a le statut d'étape `skipped`.

| De | Vers | Cause |
|---|---|---|
| `running` | `suspended` | étape qui attend |
| `running` | `completed` / `failed` | fin |
| `running` | `abandoned` | annulation demandée (prise en compte entre deux étapes ; un appel d'outil en cours va à son terme) |
| `suspended` | `running` | reprise (réponse, échéance, job fini, fils fini) |
| `suspended` | `abandoned` / `failed` | abandon ; expiration (`ttl_seconds`) |
| `running` | `interrupted` | redémarrage du service pendant le run |
| `interrupted` / `failed` | `running` | relance, après confirmation si l'étape est incertaine |

Chaque transition est une instruction conditionnelle (`UPDATE … WHERE id = ? AND status = ?`) ; zéro ligne changée veut dire qu'un autre a gagné, et l'appelant le reçoit comme tel.

**Redémarrage et étape incertaine.** Avant chaque appel d'outil, le moteur écrit l'événement `step_started` ; après, `step_succeeded` ou `step_failed`. Au redémarrage :

- un run `suspended` reprend son cours (le planificateur le relit) ;
- un run `running` dont la dernière étape est **terminée** passe à `interrupted` et se relance **tout seul** à l'étape suivante ;
- un run `running` dont la dernière étape est **commencée sans issue connue** est *incertain* : l'outil a peut-être été appelé (un job GPU a peut-être été lancé). Il passe à `interrupted` avec la mention de l'étape incertaine, et attend la confirmation de la personne ; sauf si l'étape est déclarée `rejouable: true` (une interrogation, une lecture), auquel cas elle est rejouée seule.

**Stockage** : `composition_runs` gagne `definition_json` (instantané), `parent_run_id`, `launched_by`, `finished_at`. Nouvelle table `composition_run_events` :

| Colonne | Contenu |
|---|---|
| `run_id`, `seq` | clé |
| `step_id`, `kind` | `step_started`, `step_succeeded`, `step_failed`, `step_skipped`, `step_suspended`, `step_resumed`, `poll`, `run_*` |
| `at`, `duration_ms` | horodatage et durée |
| `detail_json` | métadonnées et résultat tronqué à 64 Ko, **secrets retirés** |

**Résultats volumineux.** Une étape qui produit une image ou un fichier ne le garde plus dans `state_json` : le contenu va dans un fichier sous le dossier de données du run (`runs/<id>/<étape>.<ext>`), l'état n'en porte que la référence (type, taille, chemin), et le résolveur la relit quand une étape suivante demande `.image`. L'état d'un run reste de quelques Ko. La purge supprime aussi ces fichiers.

**Migration de la base.** Un petit mécanisme de schéma est introduit au lot 0 : une table `schema_version` et des migrations numérotées, chacune idempotente (ajout de colonne gardé par `PRAGMA table_info`). Les runs existants sont migrés sans perte : l'instantané manquant est reconstruit une fois depuis la composition courante, puis figé.

**Ressources** : table `composition_run_resources` (`run_id`, `genre` gpu ou service, `reference`, `etat` en_attente / tenue / rendue, `prise_par_le_run`, `en_file_depuis`, `prise_le`, `rendue_le`, `vue_vivante_le`). Elle porte à la fois la file d'attente du GPU et le registre de ce qu'il faut rendre ; sa lecture suffit à dire qui attend, qui tient, et depuis quand.

**Purge** : les runs terminés au-delà de 90 jours (réglable), jamais un run `running` ou `suspended`.

**Planificateur** : une tâche asyncio du service, au rythme de 5 s (l'horloge est injectable pour les tests). Elle reprend les `wait_until` échus, exécute les interrogations dues, expire les attentes dépassées, interroge l'état des services en réveil, et reprend les runs `agent` et `subcomposition` dont la fin est connue.

**Limites** : au plus N runs simultanés (réglable). Le slot GPU se séquence par la file et le registre décrits en § 4.2, qui lisent le courtier réel ; ils n'ordonnent que les compositions de l'Atelier, et la vérité sur qui tient le GPU reste celle de `gpu_status`.

**Traçabilité** : chaque appel d'outil d'une composition entre dans le journal unique (acteur, composition, étape, durée, résultat), ce que l'[état des lieux de la passerelle](passerelle-etat-des-lieux.md) relève comme manquant.

### 4.4 Surface des agents

| Outil | Rôle |
|---|---|
| `gateway_save_composition` | accepte tous les types d'étape et leurs blocs ; enregistre **en brouillon** ; renvoie les erreurs de validation en clair |
| `gateway_validate_composition` | validation seule, avec contrôle des références, des outils et des droits du lanceur |
| `gateway_run_composition` | lance ; la réponse **s'explique seule** : `run_id`, statut, ce qu'il attend, outil de statut |
| `gateway_composition_run_status` | statut, progression (étape courante, temps écoulé, dernier statut lu, prochaine vérification) |
| `gateway_composition_runs` | liste avec filtres (composition, statut, depuis) |
| `gateway_resume_composition` | répond à une pause (refusé si la pause exige la personne) |
| `gateway_cancel_composition` | annule (nouveau) |
| `gateway_retry_composition_run` | relance avec les mêmes entrées, ou reprend à l'étape en échec ou incertaine (nouveau) |

**Qui les a.** Aujourd'hui seuls l'Assistant et les clients distants disposent de `gateway_*` ; l'agent de projet n'en a aucun, et le contrôle de cohérence vérifie ce préfixe. La matrice d'accès pose le refus par défaut et la déclaration par projet avec un niveau ([`acteurs-et-acces.md`](acteurs-et-acces.md) § 8). Ce plan s'y tient :

- **Assistant** : les huit outils (il a déjà les sept existants).
- **Clients distants** (claude.ai, Codex…) : la surface qu'ils ont aujourd'hui, étendue aux nouveaux outils sans rien ajouter de plus ; l'état des lieux signale qu'un jeton OAuth donne la surface « sans conversation », ce que le plan d'accès traite (capacités courtes), pas celui-ci.
- **Agents de projet** : rien par défaut. Plus tard, un service déclarable `compositions` avec les niveaux *aucun*, *lecture* (lister, statut), *projet* (brouillons et lancement de ses propres compositions), livré avec la matrice et non en parallèle.
- **Agents lancés ou déclarés (automates)** : leur surface reste incluse dans celle du lanceur ; ils ne lancent que des compositions déjà promues, dont les engagements ont été approuvés.

La matrice de [`acteurs-et-acces.md`](acteurs-et-acces.md) § 8 et le contrôle de cohérence sont mis à jour **dans le même lot** que les nouveaux outils.

Les outils engageants gardent la règle de l'Atelier (aperçu puis jeton). L'agent qui a lancé un run est prévenu à sa fin. Promouvoir ou retirer une composition émet la notification de changement de la liste d'outils. Un nom de composition qui entre en collision avec un outil existant est refusé. Les descriptions des outils sont écrites pour guider un modèle (quand l'employer, ce qu'il rend, l'erreur fréquente) et testées : un test vérifie qu'elles nomment tous les types d'étape.

### 4.5 Personnalisation d'outil (variante)

Par paramètre, trois modes : **exposé** (renommable, redécrit, avec valeur par défaut), **fixé** (valeur imposée, visible), **caché** (valeur imposée, absente du schéma exposé). Règles :

- l'appelant qui passe un paramètre fixé ou caché reçoit un **refus explicite** ;
- la valeur par défaut d'un paramètre exposé est **appliquée à l'exécution** ;
- la variante référence l'outil source **par identifiant** et mémorise l'empreinte de son schéma ; si l'outil disparaît ou change, la variante est marquée **obsolète** (liste, écran, appel) au lieu d'échouer sans explication ;
- une valeur fixée dont le nom de paramètre évoque un secret (`key`, `token`, `secret`, `password`) est **affichée masquée** et signalée à l'enregistrement. Elle n'est pas refusée (le nom ne prouve rien) ; la vraie réponse est une référence `secret://<id>`, prévue au lot 2 bis du [plan de finition](plan-de-finition.md) (coffre de secrets) ; les compositions l'adopteront quand ce coffre existera, sans inventer un second mécanisme.

### 4.6 Interface (écran Connecteurs)

- **Compositeur** : un formulaire par type d'étape, avec les mots de l'Atelier : *Outil*, *Demander*, *Approbation*, *Attendre*, *Attendre la fin d'un job*, *Pour chaque*, *Sous-composition*, *Lancer un agent*, et le réglage *Seulement si…*. Les pauses se regroupent à part des actions.
- **Aide à la saisie des références** : un sélecteur propose les entrées déclarées, les étapes précédentes et, après un essai, les champs réellement rendus. Les champs numériques, oui/non et à liste fermée acceptent une référence.
- **Test** : essai d'une étape seule avec des valeurs saisies ; essai de la composition entière. Les étapes qui agissent sur le monde demandent confirmation.
- **Validation en direct** avec les messages exacts du serveur.
- **Exécutions** : liste filtrable, historique par composition, détail en chronologie (début, durée, résultat par étape), une carte par type de pause, boutons *Reprendre*, *Relancer*, *Annuler*. Mises à jour en direct par le canal que l'Atelier utilise déjà ; pas de sondage qui s'arrête en silence.
- **Job long** : temps écoulé, dernier statut lu, prochaine vérification, réveil de service en cours, et qui tient le GPU.
- **Variantes** : les trois modes par paramètre, l'indicateur *obsolète*.

## 5. Livraison

Chaque lot est une PR distincte, avec ses tests écrits d'abord, déposée en « À valider » (`atelier_proposer_changement`). Aucun ne fusionne sans l'accord de la personne. Taille : **S** moins d'une journée de travail, **M** 1 à 3, **L** davantage.

### Jalon A : le cas du studio (lots 0 à 3)

| Lot | Contenu | Fin de lot | Taille |
|---|---|---|---|
| 0 | **Fondations** : mécanisme de migration de la base ; résolveur unique et grammaire complète (sans `foreach`) ; validation commune sur tous les chemins d'écriture ; instantané de la définition ; transitions atomiques ; `timeout_seconds` appliqué ; outillage de test (faux serveur d'outils, import forcé du code de la branche) | une trentaine de cas de grammaire ; aucune route n'évite la validation ; un run garde sa définition après modification ; migration rejouable | M |
| 1 | **Exécutions** : statuts, table d'événements, résultats volumineux hors de l'état, reprise après redémarrage avec étape incertaine, annulation, relance, purge, journal unique ; **liste et détail minimaux dans l'écran** | un run interrompu par un redémarrage se reprend ; une étape incertaine demande confirmation ; chronologie lisible par API et à l'écran | L |
| 2 | **Attendre** : planificateur ; `wait_until` à interrogation ; réveil d'un service arrêté ; **mobilisation d'un pod** (réveil, file d'attente du GPU, bascule sans préemption, rendu dans tous les cas de fin, registre des ressources, balayage des runs morts) ; engagements et aperçu ; limites de runs | un faux job de 3 minutes est attendu sans appel manuel ; un service arrêté est réveillé puis appelé ; un service non déployé demande l'approbation ; un slot tenu par un autre projet met le run en file, sans échec, puis la personne est alertée ; le GPU pris est rendu à la fin, en échec et à l'annulation ; ce qui était déjà tenu n'est pas rendu ; un run mort rend le slot après `bail_s` ; deux runs en file passent dans l'ordre d'arrivée ; une composition à engagements rend un aperçu et ne part pas sans jeton | L |
| 3 | **Surface des agents** : les huit outils pour l'Assistant et les clients distants ; matrice mise à jour ; approbation réservée à la personne ; notification de changement de liste d'outils ; collisions de noms | un agent déclare, valide, lance, suit, reprend, annule et relance sans l'interface ; le contrôle de cohérence passe | M |

**Fin du jalon A** : le scénario d'acceptation du § 1, en version de test. Un essai réel suit, avec les vrais services, quand `generation-images` et `webtools` sont de nouveau en ligne.

### Jalon B : composer plus

| Lot | Contenu | Fin de lot | Taille |
|---|---|---|---|
| 4 | `when`, `foreach`, `subcomposition` | plafonds, cycles, échec propagé, conditions testés | M |
| 5 | **Interface complète** : compositeur avec tous les types, sélecteur de références, test d'étape, exécutions riches | parcours vérifié dans le navigateur, à toutes les largeurs | L |
| 6 | **Variantes** : trois modes, défauts, dérive, masquage | outil source modifié → variante marquée obsolète | M |

Ordre : A avant B, car A débloque le cas réel avec le moins de surface ; au sein de B, selon ce que la personne utilise en premier.

### Documentation et consignes, dans chaque lot

Mise à jour de [`fonctionnalites.md`](../fonctionnalites.md), de la matrice des acteurs et des consignes des agents quand un outil change ; exécution du contrôle de cohérence (`bin/atelier-verifier-coherence`) avant chaque dépôt.

## 6. Ce qui n'est pas fait

- Multi-organisation, rôles d'équipe, revue entre pairs : l'Atelier sert une personne et ses agents.
- Rappel par webhook public (`wait_callback`) : l'interrogation d'un statut couvre le besoin ; à rouvrir si un service ne sait que rappeler.
- **`transform` (un modèle met en forme un résultat)** : retiré de cette version. Il exigerait d'appeler un modèle depuis le moteur (coût, choix du modèle, dépendance à un autre service) alors que l'étape `agent` existe déjà. À rouvrir si l'usage montre un besoin que `agent` ne couvre pas.
- Plan d'exécution en langage naturel sans confirmation : un agent compose avec `gateway_save_composition` et la personne valide.
- Exécution parallèle générale : tout reste séquentiel ; seul `foreach` accepte `concurrency`, à 1 par défaut.
- Coffre de secrets et filtrage de l'environnement des serveurs : chantier à part (§ 7).

## 7. Décisions

Prises le 18/12/2026 par l'agent de développement, sur délégation de la personne, après vérification dans le code et les documents. Chacune reste révisable.

| # | Question | Décision | Pourquoi |
|---|---|---|---|
| 1 | Découpage | Jalon A (lots 0 à 3), puis jalon B (lots 4 à 6) | A débloque le cas réel avec le moins de surface ; B enrichit selon l'usage. |
| 2 | Secrets | **Pas de chantier à part dans ce plan.** Les compositions adoptent `secret://<id>` quand le coffre du lot 2 bis du [plan de finition](plan-de-finition.md) existe ; en attendant, valeurs sensibles masquées à l'affichage et signalées à l'enregistrement | Le coffre est déjà prévu ailleurs ; en inventer un second créerait deux mécanismes. |
| 3 | Qui reçoit les outils | Assistant et clients distants au lot 3 ; agents de projet **rien par défaut**, puis un service déclarable `compositions` livré avec la matrice d'accès ; automates : compositions déjà promues, à engagements approuvés | Refus par défaut, déclaration par projet : c'est la règle de [`acteurs-et-acces.md`](acteurs-et-acces.md) § 8. |
| 4 | GPU et pods | **Mobilisation complète : prendre, attendre en file, rendre.** Pas de bail dans le courtier (il bascule le slot entre pods, sans préemption) : étape `gpu` qui lit `gpu_status` et appelle `gpu_switch` ; file d'attente d'abord, jamais un échec court ; **rendu dans tous les cas de fin** de ce que le run a pris, et de cela seul ; libérer le détenteur reste à la personne ; `gpu_switch` traité comme **engageant** (aperçu et jeton) | Le courtier réel n'est pas celui de la spécification ; le slot est unique et partagé : il faut qu'un run sache attendre sans le bloquer et le rendre sans le perdre. |
| 5 | Durées | On **garde les défauts existants** (demande 300 s, approbation 24 h, attente 24 h par défaut), plafond d'attente 30 jours, interrogation d'au moins 10 s, purge des runs terminés à 90 jours, le tout réglable | Ne pas changer un comportement sans raison ; seule la purge est nouvelle. |
| 6 | Deux copies du moteur | **Développer dans l'Atelier.** Il est nettement en avance sur le dépôt Cerema : `compositions/service.py` 1062 lignes contre 562, `mcp/gateway.py` 1152 contre 778. Pas de fusion depuis Cerema ; modules du moteur sans import propre à l'Atelier ; PR vers l'amont plus tard, séparée | Il n'y a rien à reprendre de l'amont ; l'écart ne ferait que croître. |

**Ce qui reste à la personne**, parce que le code ne le tranche pas :

- `gpu_switch` est classé *réversible* à [`cible.md`](cible.md) § 279 et *engageant* au § 411 : le document se contredit. Le plan retient *engageant* (le plus prudent) ; à corriger dans `cible.md`.
- Toute modification d'un fichier de zone protégée (`zones.json`) ou de secrets : le plan n'en prévoit aucune, et s'en abstiendra.
- La mise en ligne : chaque lot passe par « À valider » ; le redémarrage de l'Atelier après livraison est déjà autorisé d'avance (12/12), l'accord de fusion ne l'est pas.

## 8. Risques

- **Étape incertaine** : si un redémarrage tombe entre l'appel d'un outil et l'écriture de son issue, le risque de doublon existe quand même pour un outil non idempotent. La confirmation de la personne le borne ; elle ne le supprime pas.
- **File locale** : elle n'ordonne que les compositions. Un autre demandeur du GPU (session Jupyter, autre projet) ne la voit pas ; c'est `gpu_status` qui fait foi, la bascule se fait sans préemption, et un détenteur extérieur qui ne rend jamais laisse le run en attente jusqu'à l'alerte à la personne.
- **Rendre tue le pod** : rendre le GPU éteint le pod du projet et le job qui y tourne. Le moteur ne rend qu'à la fin du run, ou à la fin d'une étape déclarée `apres_etape` dont le job est terminé ; jamais pendant une interrogation de job.
- **Environnement de test** : l'environnement Python du dépôt principal est installé en mode éditable vers son propre dossier, mais `pyproject.toml` place `.` dans `pythonpath` : lancés depuis `atelier-src`, les tests importent le code de la branche. Vérifié au lot 0 ; à lancer depuis ce dossier, jamais depuis la racine du dépôt.
- **Version déployée** : l'Atelier en ligne a démarré le 17/12 vers 03 h 08 UTC, après les commits de l'étape `agent` et des outils `agent_<id>` (16/12) ; il les contient donc très probablement, et il est à une fusion près de `main` au plus (#126, fusionnée dix minutes avant son démarrage). Je n'ai pas pu le lire dans le pod (`atelier-0` n'exécute pas Jupyter) ; l'essai réel du jalon A le vérifiera par la liste des outils.
- **Charge** : un planificateur à 5 s interroge des outils distants ; l'intervalle minimal d'une interrogation est borné à 10 s.
- **Interrogation de services arrêtés** : un statut lu sur un service qui dort donne une erreur ; `max_errors` doit tolérer le temps d'un réveil, sinon l'attente échoue à tort.

## 9. Historique

- **v1 (18/12)** : première version du plan, sept lots horizontaux.
- **v2 (18/12)** : lots regroupés en deux jalons autour du cas réel ; ajout des conditions `when`, du réveil de service, de la reprise après redémarrage avec étape incertaine, des transitions atomiques, du stockage hors état des résultats volumineux, du mécanisme de migration ; `transform` retiré ; tailles et scénario d'acceptation ajoutés.
- **v3 (18/12)** : décisions prises (§ 7) ; GPU refondu sur le courtier réel (étape `gpu`, sans bail ni préemption) ; engagements et aperçu au lancement ; périmètre des outils par acteur aligné sur la matrice d'accès ; secrets rattachés au coffre déjà prévu ; version déployée estimée.
- **v3.1 (18/12)** : mobilisation d'un pod en trois verbes (prendre, attendre en file, rendre) ; registre des ressources du run ; rendu dans tous les cas de fin ; balayage des runs morts ; attente sans échec court, avec alerte à la personne.
- **Avancement (18/12)** : lot 0 fait (migrations, résolveur strict, validation unique, instantané de définition, transitions atomiques, délais). Lot 1 fait côté moteur et écran minimal : table des événements, annulation entre deux étapes, reprise après redémarrage avec étape incertaine, relance (à l'étape ou depuis le début), gros résultats hors de l'état, purge à 90 jours, journal des appels d'outil, routes `/v1/composition-runs`, section « Exécutions » du détail d'une composition. Écarts avec ce plan : l'identifiant de session n'est jamais écrit (`launched_by` porte un libellé d'acteur), et `parent_run_id` sert déjà à la relance depuis le début. Non vérifié : l'écran dans un vrai navigateur.
- **Avancement lot 2 (19/12)** : planificateur (5 s, horloge injectable), `wait_until.poll`, conditions (`equals`, `in`, `exists`, `lt`, `lte`, `gt`, `gte`, `not`), réveil d'un service, mobilisation du GPU (prendre, file d'attente dans l'ordre d'arrivée, rendre dans tous les cas de fin, registre `composition_run_resources`, balayage des runs morts après `bail_s`), engagements avec aperçu et jeton, limite de runs, routes `/v1/composition-gpu` et `…/liberer-le-detenteur`. Écarts avec ce plan : (1) une demande (`elicit`, `approval`) n'expire que si l'étape déclare `ttl_seconds` (le défaut d'affichage ne fait plus échouer une question laissée une nuit) ; (2) `reveil.service` est le chemin du `<nom>.service.yml`, que les outils Onyxia attendent ; (3) un `reveil` seul n'est pas un engagement, seul `gpu` l'est ; (4) l'alerte d'attente prévient par notification et par la chronologie, sans carte de décision dédiée (cela attend le lot 5) ; (5) les appels aux pods passent par le pool amont et non par le routeur MCP, car c'est le moteur qui agit, sous la confirmation des engagements. Non vérifié : le format de `service_status` (lu de façon tolérante), un essai réel avec un vrai pod, l'écran.
- **Avancement lot 3 (19/12)** : les huit outils (`save` accepte tous les types d'étapes et leurs blocs, `validate`, `run`, `run_status` avec progression, `composition_runs`, `resume`, `cancel_composition`, `retry_composition_run`), `approval.reponse_par` contrôlé à la reprise (un client MCP répond « en agent », l'écran « en personne »), refus d'une collision de nom d'outil à l'activation, annonce `listChanged` à l'activation et au retrait, descriptions écrites pour guider un modèle (un test vérifie qu'elles nomment tous les types d'étapes), matrice des acteurs mise à jour. Écarts avec ce plan : (1) `allowed_roles` n'est plus accepté à l'écriture (message qui renvoie à `reponse_par`) mais reste toléré dans une définition déjà enregistrée ; (2) une réponse d'agent à une approbation réservée est **refusée sans échouer le run** : l'exécution reste suspendue, la personne peut encore répondre ; (3) la promotion refusait les attentes par interrogation (`poll`), faute de durée : corrigé. Reste à faire : notification de l'agent qui a lancé le run à sa fin, libellé `launched_by` propre aux appelants MCP, service `compositions` déclarable pour les agents de projet, restriction des automates aux compositions activées, modification d'une composition existante par `save`. Non vérifié : `bin/atelier-verifier-coherence` (à lancer sur le pod), l'écran.
- **Avancement lot 4 (19/12)** : `when` sur toute étape (statut `skipped`, événement `step_skipped`, repli `??` pour lire une étape ignorée), `foreach` (plafond dur de 50 refusé sans rien appeler, `concurrency`, `on_error`, résultats alignés, un événement et une ligne de journal par élément, arrêt entre deux éléments), `subcomposition` (run fils, reprise du parent à sa fin, échec et annulation propagés, annulation du parent en cascade, profondeur 5, cycles, engagements des fils comptés dans l'aperçu du parent), balayage `sous_compositions` du planificateur. Écarts avec ce plan : (1) `_parent` n'est pas offert dans une boucle (voir § 4.1) ; (2) `do` n'appelle qu'un outil : une boucle de jobs longs se fait aujourd'hui en enchaînant des étapes, et un `do` de sous-composition reste à décider ; (3) l'écriture refuse une sous-composition dont la cible est introuvable, ce qui oblige à créer le fils avant le parent ; (4) `foreach` n'est pas une attente : une boucle d'appels longs bloque l'appelant jusqu'à sa fin. Risque connu, à traiter au lot 5 : l'éditeur de l'écran Compositions ne relit que quatre types d'étape et réécrit les autres sans leurs blocs, ce qui défait `foreach`, `subcomposition`, `when` (et déjà `agent`, `poll`, `gpu`) quand on modifie à l'écran une composition écrite par un assistant. Non vérifié : un essai réel, l'écran, `bin/atelier-verifier-coherence`.
- **Avancement lot 5 (19/12)** : le serveur de l'écran (`POST /v1/compositions/verifier`, `…/essayer-etape`, `POST /v1/composition-runs/<id>/resume`, `definition` complète à l'écriture avec identifiants d'étape stables et refus des doublons, `progression` dans le détail d'un run) ; le compositeur (les huit types d'étapes, `when`, `foreach`, `subcomposition`, blocs `gpu` et `reveil`, entrées, références cliquables, vérification en direct avec temporisation, essai d'une étape, aller-retour sans perte d'une définition écrite par un assistant) ; les exécutions (zone globale avec filtres, bandeau « À vous de répondre », une carte par type de pause, file du GPU avec « Libérer le détenteur », fenêtre des engagements, chronologie enrichie, temps écoulé qui avance sur place). Écarts avec ce plan : (1) pas de canal poussé dans l'écran : une **veille** relit les exécutions affichées (4 s si un run travaille ou attend, 15 s sinon, arrêtée hors de l'écran) et dit son état (« À jour à … » ou « Lecture impossible… »), faute de flux global ; (2) les cartes « GPU » et « service non déployé » n'offrent que Continuer ou Annuler ; (3) le schéma des champs d'une question (`elicit`) se lit mais ne s'édite pas encore ; (4) les conditions avancées (`not` imbriqué) s'affichent en JSON et se conservent telles quelles ; (5) l'essai d'une étape refuse les étapes à `gpu` ou `reveil` et exige une confirmation pour un outil qui n'est pas en lecture seule ; (6) le détail d'un run masque les champs secrets, et le texte copié des résultats est reconstruit depuis la version masquée ; (7) une réponse mal formée à une question ou une approbation est refusée **avant** de réveiller le run (avant : le run restait « en cours » sans avancer, y compris par l'outil MCP du lot 3) ; (8) un doublon d'identifiant d'étape n'est pas détecté côté écran, le serveur le refuse. Trouvé seulement dans un vrai navigateur : un `querySelectorAll` réel ne rend pas un tableau (l'écran Exécutions entier tombait), d'où la suite `nodelist.suite.mjs` qui interdit les méthodes de tableau sur ces résultats ; et la zone se redessinait à chaque relecture (le bouton changeait sous le doigt), d'où `empreinte-lecture.js` et le compteur qui avance sans redessiner. Non vérifié : un essai réel avec un vrai pod, `bin/atelier-verifier-coherence` (à lancer sur le pod), l'écran sur l'Atelier déployé (l'essai du navigateur s'est fait sur une instance locale jetable, avec sa propre clé).
- **Avancement lot 6 (19/12)** : variantes d'outil à trois modes par paramètre (exposé sous un nom, avec description et valeur par défaut ; fixé ; caché), compilées par un module pur `compositions/variantes.py` et enregistrées avec un bloc `variant` (empreinte de la forme de l'outil source, paramètres cachés) ; refus à l'appel d'un argument que la variante impose (sans jamais redire la valeur d'un secret ni d'un caché) ; dérive : variante « obsolète » si l'outil source a changé de forme (noms, types, énumérations, formats, éléments, obligatoire) ou disparu, refusée à l'appel avec un message en clair (409), signalée dans la liste et la fiche ; `POST /v1/compositions/<id>/reconfirmer-la-source` (rejoue les modes contre la forme actuelle, refusée en 409 avec les problèmes listés si un nouveau paramètre obligatoire n'est pas couvert) ; fiche à tableau (paramètre, mode, détail), bandeau d'obsolescence, « Lancer » fermé avec sa raison, création en trois modes avec champs conditionnels. Écarts avec ce plan : (1) seules les variantes qui portent le bloc `variant` sont contrôlées à l'appel : une variante plus ancienne garde son indicateur mais n'est pas bloquée ; (2) un paramètre exposé optionnel que l'appelant ne fournit pas est retiré de l'appel au lieu d'échouer sur une référence introuvable ; (3) l'empreinte couvre noms, types, énumérations, formats, éléments et obligatoire, pas les descriptions ; un cache d'outils vide ne permet aucun jugement ; (4) les secrets sont masqués dans la description `variante` et dans les étapes de la fiche, mais la `definition` brute garde la valeur pour l'éditeur (le propriétaire) ; (5) le serveur n'a pas de canal d'information : les avertissements de création (par exemple une valeur fixée sous un nom évoquant un secret) s'affichent dans la bannière rouge « Variante créée, à vérifier » ; (6) changer les modes d'une variante existante se fait en la recréant ou depuis le compositeur (le bloc est conservé) ; (7) `ouvrirVariante` n'a pas d'appelant sur la page Connecteurs (seulement depuis un agent). Trouvé seulement dans un vrai navigateur : la liste des étapes de la fiche affichait la valeur d'un secret fixé et celle d'un paramètre caché (la définition brute revient de l'API), d'où `parametresAffiches` ; et le refus de reconfirmation disait deux fois la même chose (le message reprenait la liste des problèmes). Sur l'écran : des tests de `messages-erreur.suite.mjs` étaient creux avant ce lot (condition donnée en chaîne, jamais exécutée), non corrigés. Non vérifié : un essai réel avec un vrai pod, `bin/atelier-verifier-coherence` (à lancer sur le pod), le format de `service_status`, la fenêtre de création d'une variante dans un navigateur (couverte par la suite JS seulement), l'écran sur l'Atelier déployé (l'essai du navigateur s'est fait sur une instance locale jetable, avec sa propre clé).
- **Essai réel (19/12, après la fusion de la PR 127)** : migrations appliquées sur la base de l'Atelier déployé, les trois compositions existantes ont survécu et les variantes anciennes se lisent (« non vérifiées », sans bloc `variant`). Redémarrage d'`atelier-0` : l'arrêt de l'ancien pod a pris environ 8 minutes avant que le nouveau ne démarre. Deux défauts que les tests locaux ne pouvaient pas voir : (1) le catalogue `mcp/catalog.yaml` n'énumérait que sept méta-outils dans le bundle « tout » : `validate`, `composition_runs`, `cancel_composition` et `retry_composition_run` du lot 3 n'atteignaient aucun client réel (refus « non exposé par le profil actif ») ; un test relit désormais le catalogue livré ; (2) la liste d'outils d'un service n'était lue qu'à la connexion : le pont `unreal` a gagné ses outils `bim_*` après coup, et `gateway_call_tool` refusait un outil qui existait. La passerelle relit maintenant la liste d'un service (espacée de 30 s par service) quand un outil `service__nom` lui est demandé et qu'elle ne le connaît pas, et quand on cherche dans un service précis ; une relecture ratée garde la dernière liste connue. (3) `gateway_save_composition` laissait remonter une erreur Python brute quand `input_schema` arrivait en texte JSON (forme fréquente chez les clients de modèles) : le texte est lu, ou refusé en nommant le champ ; (4) une entrée citée seulement par un `when` n'était pas déduite ; (5) une entrée parcourue par un `foreach` était déduite en texte et le moteur refusait la liste. Vu à l'essai : un run réel (fiche, `foreach` sur deux classes, alertes) sur le pont `unreal` ; une approbation réservée à la personne reste en attente et refuse la réponse d'un agent MCP avec la consigne de prévenir la personne. (6) Après la fusion de la PR 128 et un second redémarrage, les quatre outils du lot 3 restaient refusés : le catalogue de l'instance est copié sur le volume une seule fois (`build_gateway_settings` ne copie que si le fichier manque), donc un catalogue livré plus tard n'atteint jamais une instance existante. Le chargement ajoute désormais à l'instance les méta-outils du catalogue livré (`charger_le_catalogue`), sans réécrire le fichier ni rien retirer. Pas encore fait : relecture sur `notifications/tools/list_changed` et à intervalle, et groupes d'outils contextuels déclarés par un service. Services `generation-images` et `webtools` éteints (503), slot GPU tenu par `ue-desktop-0` : essais de réveil et de file GPU encore à faire.
- **À traiter : le bureau d'Unreal dans l'Atelier (19/12)** : le pod `ue-desktop-0` (un bureau distant GPU, Selkies, avec un conteneur `ue-mcp` à côté) doit pouvoir s'ouvrir dans le panneau comme le bureau de Blender. Le mécanisme existe (`apps/bureaux.py`, vue de genre `application` relayée sous `/_services/unreal/bureau/`, jeton lu dans un fichier de `~/work/.secrets/apps/`) et la déclaration proposée est valide pour le lecteur. Mise à jour : le pod diffuse en KasmVNC (HTTP et WebSocket, pas de WebRTC), que le relais sait passer ; le service `ue-desktop` (ports 8080 et 8100) est dans son manifeste ; le bureau est derrière une authentification HTTP Basic, ce que le relais ne savait pas poser (il préfixait `Bearer`) : le jeton déclare maintenant son `schema` (`basic`), le secret contient `utilisateur:motdepasse`. Deux gestes restent à la personne : poser la clé `atelier` sur l'entrée `unreal` (refusée à un modèle) et créer le fichier de secret (Réglages > Secrets, « Pour : Bureaux et applications » ; un essai du 20/12 a montré que l'écran écrivait à la racine alors que les vues lisent dans `apps/` : corrigé, et l'écran annonce les secrets attendus par les vues). Pour ne plus les faire à la main, le service peut se décrire (`/.well-known/atelier-service.json`) : l'ajout du connecteur dépose alors une proposition « À valider » dont l'acceptation pose la clé (amont déduit de l'adresse du connecteur, secret nommé par l'Atelier ; voir `docs/vision/panneau.md`). KasmVNC n'admet qu'un client à la fois (le panneau chasse la session directe) ; le comportement sous le préfixe `/_services/unreal/bureau/` reste à voir sur l'Atelier déployé. Point fragile non vérifié : si Selkies diffuse en WebRTC, le flux vidéo passe en UDP et le relais HTTP ne le porte pas (écran noir) ; le repli est le mode WebSocket de Selkies, ou un lien externe sans relais.
- **À traiter : le GPU tenu par un pod hors du courtier (19/12)** : `ue-desktop-0` est un StatefulSet brut, sans release Helm, invisible dans Onyxia ; `gpu_status` le range en « détenteur externe » et le seul emplacement (quota 1/1) est pris. Une mobilisation de pod ne peut ni attendre ce GPU avec une file honnête, ni le lui faire rendre. À décider : faire de ce bureau un détenteur géré par le courtier (contrat de nom, release, PVC), ou déclarer qu'il rend le GPU à la demande. Indépendant de l'intégration du bureau dans le panneau. Décision (19/12) : Unreal reste allumé en permanence ; la voie retenue pour l'étude est celle du service GPU suspendable sur déclaration (un libellé sur le StatefulSet, jamais préempté par `gpu_switch`, suspendu seulement sur accord de la personne), écrite côté courtier (PR 8 de `sspcloud-mcp`, en attente de fusion : libellé `gpu-broker.sspcloud/service`, état `service_holder`, `gpu_release` avec aperçu puis `confirm`) puis côté Atelier : le détenteur déclaré par ce libellé est marqué `service` dans l'état du GPU, la file et la carte de pause disent « service interactif », le geste s'appelle « Suspendre le service » (la fenêtre dit que la session s'arrête, que le volume reste, et que la décision est celle de la personne) et la suspension passe `confirm` au courtier ; un projet ordinaire se libère sans confirmation, comme avant. Restent les gestes de la personne : fusion de la PR du courtier, déploiement dans le pod `mcp`, libellé sur le StatefulSet `ue-desktop`.
- **Essai réel, suite (19/12, après la fusion de la PR 129 et un troisième redémarrage)** : les onze méta-outils sont exposés sur l'Atelier déployé. Vus à l'œuvre : `validate` (une définition fautive rend ses deux erreurs, outil inconnu et référence d'étape inconnue), `composition_runs`, `cancel` (un run suspendu sur une attente de 30 minutes passe à `abandoned`), `retry` (depuis l'étape : le même run reprend à l'étape en échec et garde les résultats précédents ; depuis le début : un nouveau run), et un `foreach` sur une vraie liste dont l'entrée est déduite `array` (la valeur courante s'écrit `${_item}`). Défauts relevés, non corrigés : `gateway_find_tools` avec `kind` et sans requête s'arrête à 10 résultats alors que sa description annonce un inventaire complet (le onzième outil, `validate`, n'y figure pas) ; `validate` avec une `definition` répond « step_id requis » sans dire que la forme attendue est celle de la définition enregistrée ; un pont qui rend `ok: false` dans son résultat sans marquer l'erreur laisse l'étape `succeeded`. Effet de bord de l'essai : l'appel de `bim_focus` sur un objet inexistant a laissé le focus du modèle BIM sur `inexistant-essai-reel`. Non éprouvés : réveil de `webtools` et de `generation-images` (`service_warm` préchauffe un pod GPU et demande un chemin de fichier de service), file du GPU derrière `ue-desktop-0`, reprise d'une étape interrompue en plein appel, écran de l'Atelier déployé.
- **Correctifs des trois défauts de l'essai réel (19/12)** : (1) `gateway_find_tools` : la limite par défaut de 10 ne borne plus qu'une recherche (avec requête) ; une énumération par nature ou par service rend tout ce qui correspond, avec les schémas jusqu'à 40 outils et sans eux au-delà (le message le dit), et la réponse porte `restants` quand une limite coupe. (2) `gateway_validate_composition` avec une `definition` écrite comme à l'enregistrement (libellé, outil, paramètres) en dérive les identifiants d'étape au lieu de répondre « step_id requis » ; des `steps` qui ne sont pas une liste d'objets reçoivent un message qui dit la forme attendue. (3) Une étape d'outil dont le résultat est `ok: false` accompagné d'un `code`, d'une `error` ou d'une `erreur` échoue (même lecture dans un `foreach`, où l'élément est rangé dans les erreurs) ; un `ok: false` sans explication reste une donnée, et une étape `optional` garde son droit d'échouer. Ce troisième correctif change le comportement des compositions existantes dont un outil rendrait un `ok: false` expliqué : elles échouent désormais à cette étape.
