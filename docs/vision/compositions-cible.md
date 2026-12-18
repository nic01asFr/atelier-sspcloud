# Les compositions de l'Atelier : cible complète et plan de livraison

*Statut : plan à valider, avant tout code. Version 2 du 18/12/2026. Rédigé à partir du code de `main` (a5c4ec7), de l'étude d'un moteur de référence (moteur d'exécution, cycle de vie, personnalisation d'outils, interface) et de l'observation de l'Atelier en marche. Ce qui est déduit sans avoir été observé en exécution est marqué **[déduit]** ; ce qui reste à vérifier, **[à vérifier]**.*

## 1. Objet

La passerelle intégrée à l'Atelier sait enchaîner des outils (une *composition*), en faire un outil appelable (*promotion*) et figer des paramètres (*variante*). Elle doit aller plus loin, **pour deux usages à égalité** :

- **la personne**, qui construit, lance, suit et corrige une composition depuis l'écran Connecteurs ;
- **les agents de l'Atelier**, qui doivent pouvoir déclarer, valider, lancer, suivre, reprendre et annuler une composition par des outils (§ 4.4 dit lesquels, et pour qui).

**Cas qui conditionne la cible** : des services image, vidéo et 3D hébergés sur Onyxia, composés entre eux, avec des jobs GPU de plusieurs dizaines de minutes, un seul GPU à séquencer, et des services qui peuvent être arrêtés au moment de l'appel.

**Scénario d'acceptation** (jalon A, § 5) : une composition écrite entièrement par un agent, qui réveille un service image arrêté, génère une image, attend la fin du job, réveille le service vidéo, en tire 5 secondes de vidéo sous un bail GPU, prévient la personne à la fin, **survit à un redémarrage de l'Atelier pendant l'attente**, et peut être annulée à tout moment. Une version de test emploie de faux services et un faux job de 3 minutes.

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
| Interface | Compositeur à 4 types (`views/composition-builder.js`) ; la fiche d'une variante affiche ses valeurs figées en clair. |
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
- `_item`, `_index`, `_parent`, `_root` dans un `foreach` ; `_now` partout (ISO 8601 UTC).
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

Résultat : `{results: [...], errors: [...], count: N}`. Séquentiel par défaut (un seul GPU). Plafond dur 50 éléments ; au-delà, refus explicite et non troncature silencieuse.

**`subcomposition`** :

```json
{"step_id": "mise_en_page", "type": "subcomposition", "subcomposition": {
  "composition": "habiller-un-rendu", "inputs": {"image": "${rendu.structured.url}"}}}
```

Le fils est un run à part (`parent_run_id`), le parent est suspendu jusqu'à sa fin. **L'échec du fils fait échouer l'étape du parent** (sauf `optional`). Profondeur 5 au plus ; cycles détectés à l'enregistrement. Le fils s'exécute sous le profil du lanceur du parent.

**`agent`** (existant) : lancer un agent et suspendre jusqu'à sa fin. Il couvre aussi le besoin de « mettre en forme un résultat avec un modèle » : voir § 6.

**`approval`** : `allowed_roles` est remplacé par `reponse_par` : `"personne"` (défaut) ou `"personne_ou_agent"`. Un jeton d'agent ne peut pas répondre à une approbation qui exige la personne ; le contrôle est fait à la reprise, par toutes les routes. Un refus **échoue** le run (sauf `optional`).

**Réveil d'un service arrêté** : un service Onyxia hébergé à la demande peut être arrêté. Une étape `tool` peut déclarer ce dont elle dépend :

```json
{"step_id": "rendu", "type": "tool", "tool": "genimg__generate",
 "reveil": {"service": "generation-images", "attente_max_s": 600}}
```

Avant l'appel, le moteur lit l'état du service (`service_status`). Arrêté, il appelle **`service_warm`**, puis suspend le run et interroge l'état jusqu'à ce que le service réponde, ou échoue au délai. Règles :

- seul `service_warm` est automatique : l'Atelier le classe *réversible* ([`cible.md`](cible.md) § 410) ;
- `service_deploy`, `project_start` et `service_provision` sont *engageants* (ils engagent le quota) : si le service n'est pas déployé, le run **suspend sur une approbation de la personne** et ne les appelle jamais seul ;
- le réveil passe par les mêmes bornes que l'outil Onyxia du projet (`yaml_path` imposé) ; la correspondance entre le nom du connecteur et son fichier de service est **[à vérifier]** ;
- l'attente est visible comme telle (« réveil du service en cours, depuis N s ») ;
- un service qui répond mal après le réveil échoue l'étape avec la cause lue.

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

**Purge** : les runs terminés au-delà de 90 jours (réglable), jamais un run `running` ou `suspended`.

**Planificateur** : une tâche asyncio du service, au rythme de 5 s (l'horloge est injectable pour les tests). Elle reprend les `wait_until` échus, exécute les interrogations dues, expire les attentes dépassées, interroge l'état des services en réveil, et reprend les runs `agent` et `subcomposition` dont la fin est connue.

**Limites** : au plus N runs simultanés (réglable). Les étapes qui tiennent le GPU prennent un bail auprès du courtier GPU décrit dans [`gpu-arbitrage.md`](gpu-arbitrage.md) ; tant que ce courtier n'existe pas, un **verrou local nommé** l'imite : une étape demande `gpu: "t4"`, le run attend son tour (suspendu, visible comme tel). Le verrou est un **bail stocké en base avec une échéance**, renouvelé par le planificateur tant que le run vit ; un run mort ne tient pas le GPU.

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

**Qui les a.** Aujourd'hui seuls l'Assistant et les clients distants disposent de `gateway_*` ; l'agent de projet n'en a aucun, et le contrôle de cohérence de l'Atelier vérifie ce préfixe. Pour que « les agents puissent tout », il faut décider quels acteurs reçoivent ces outils (§ 7, décision 3) et mettre à jour la matrice de [`acteurs-et-acces.md`](acteurs-et-acces.md) § 8 et le contrôle de cohérence **dans le même lot**.

Les outils engageants gardent la règle de l'Atelier (aperçu puis jeton). L'agent qui a lancé un run est prévenu à sa fin. Promouvoir ou retirer une composition émet la notification de changement de la liste d'outils. Un nom de composition qui entre en collision avec un outil existant est refusé. Les descriptions des outils sont écrites pour guider un modèle (quand l'employer, ce qu'il rend, l'erreur fréquente) et testées : un test vérifie qu'elles nomment tous les types d'étape.

### 4.5 Personnalisation d'outil (variante)

Par paramètre, trois modes : **exposé** (renommable, redécrit, avec valeur par défaut), **fixé** (valeur imposée, visible), **caché** (valeur imposée, absente du schéma exposé). Règles :

- l'appelant qui passe un paramètre fixé ou caché reçoit un **refus explicite** ;
- la valeur par défaut d'un paramètre exposé est **appliquée à l'exécution** ;
- la variante référence l'outil source **par identifiant** et mémorise l'empreinte de son schéma ; si l'outil disparaît ou change, la variante est marquée **obsolète** (liste, écran, appel) au lieu d'échouer sans explication ;
- une valeur fixée dont le nom de paramètre évoque un secret (`key`, `token`, `secret`, `password`) est **affichée masquée** et signalée à l'enregistrement. Elle n'est pas refusée (le nom ne prouve rien) ; la vraie réponse est une référence à un secret, qui dépend du chantier « secrets » (§ 7).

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
| 2 | **Attendre** : planificateur ; `wait_until` à interrogation ; réveil d'un service arrêté ; limites de runs ; verrou GPU à bail | un faux job de 3 minutes est attendu sans appel manuel ; un service arrêté est réveillé puis appelé ; un service non déployé demande l'approbation ; deux runs se partagent un slot en séquence ; un run mort libère le slot | L |
| 3 | **Surface des agents** : les huit outils ; décision de profil et matrice mise à jour ; approbation réservée à la personne ; notification de changement de liste d'outils ; collisions de noms | un agent déclare, valide, lance, suit, reprend, annule et relance sans l'interface ; le contrôle de cohérence passe | M |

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

## 7. Décisions à prendre

1. **Jalons et ordre** : A (lots 0 à 3) d'abord, puis B ; ou un autre découpage.
2. **Secrets** : ils sont aujourd'hui dans la configuration des connecteurs et copiés dans l'environnement des agents ; ce plan n'y touche pas. Chantier séparé, à lancer quand ?
3. **Qui reçoit les outils de composition** : l'Assistant seul (état actuel), aussi les agents de projet, aussi les clients distants par profil de jeton ? Cela touche la matrice d'accès et une zone protégée : c'est à la personne de trancher.
4. **Verrou GPU** : le courtier de [`gpu-arbitrage.md`](gpu-arbitrage.md) n'existe pas encore ; accepte-t-on le verrou local à bail en attendant ?
5. **Durées** : purge à 90 jours, expiration d'une pause à 24 h, d'une attente à 30 jours : à confirmer.
6. **Deux copies du moteur** : le dépôt de la passerelle autonome (Cerema) a divergé de celle de l'Atelier (environ un millier de lignes sur l'exécuteur seul). Recommandation : développer ici, garder les modules du moteur (`executor`, `refs`, `validate`, planificateur) **sans import propre à l'Atelier** (la part « agent » reste de ce côté), et proposer le résultat au dépôt amont dans une PR séparée, plus tard.

## 8. Risques

- **Étape incertaine** : si un redémarrage tombe entre l'appel d'un outil et l'écriture de son issue, le risque de doublon existe quand même pour un outil non idempotent. La confirmation de la personne le borne ; elle ne le supprime pas.
- **Verrou GPU local** : il ne protège que les compositions. Un autre demandeur du GPU (session Jupyter, autre projet) l'ignore tant que le courtier n'existe pas.
- **Environnement de test** : l'environnement Python du dépôt principal est installé en mode éditable vers son propre dossier. Les tests lancés depuis une branche doivent forcer l'import du code de la branche ; le lot 0 le règle une fois pour toutes.
- **Version déployée** : l'Atelier en ligne n'a pas été comparé à `main` **[à vérifier]** ; l'essai réel du jalon A commence par là.
- **Charge** : un planificateur à 5 s interroge des outils distants ; l'intervalle minimal d'une interrogation (`every_seconds`) est borné à 10 s.

## 9. Historique

- **v1 (18/12)** : première version du plan, sept lots horizontaux.
- **v2 (18/12)** : lots regroupés en deux jalons autour du cas réel ; ajout des conditions `when`, du réveil de service, de la reprise après redémarrage avec étape incertaine, des transitions atomiques, du stockage hors état des résultats volumineux, du mécanisme de migration, du bail GPU ; `transform` retiré ; question des profils qui reçoivent les outils posée ; tailles et scénario d'acceptation ajoutés.
