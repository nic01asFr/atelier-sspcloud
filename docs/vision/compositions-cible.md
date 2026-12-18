# Les compositions de l'Atelier : cible complète et plan de livraison

*Statut : plan à valider, avant tout code. Rédigé le 18/12/2026 à partir du code de `main` (a5c4ec7) et de l'étude d'un moteur de référence (moteur d'exécution, cycle de vie, personnalisation d'outils, interface). Ce qui est déduit sans avoir été observé en exécution est marqué **[déduit]**.*

## 1. Objet

La passerelle intégrée à l'Atelier sait enchaîner des outils (une *composition*), en faire un outil appelable (*promotion*) et figer des paramètres (*variante*). Elle doit aller plus loin, **pour deux usages à égalité** :

- **la personne**, qui construit, lance, suit et corrige une composition depuis l'écran Connecteurs ;
- **les agents de l'Atelier**, qui doivent pouvoir tout faire par les outils `gateway_*` : déclarer une composition complète (pauses comprises), la valider, la lancer, la suivre, la reprendre, l'annuler.

Cas d'usage qui conditionne la cible : des services image, vidéo et 3D hébergés sur Onyxia, composés entre eux, avec des jobs GPU de plusieurs dizaines de minutes et un seul GPU à séquencer.

## 2. Ce qui existe (lu dans `main`)

| Domaine | État |
|---|---|
| Types d'étape | `tool`, `elicit`, `wait_until`, `approval`, `agent` (`compositions/executor.py:13`). Noms `wait_callback` et `subcomposition` réservés, sans code. |
| Reprise | Automatique pour `agent` seulement (à l'avis de fin d'un lancement, et au démarrage : `service.reprendre_les_agents_finis`). **Jamais pour `wait_until`** : le run reste suspendu tant que personne n'appelle `gateway_resume_composition`. |
| Références | `${input.x}`, `${step_<id>.chemin}`, index numérique dans une liste (`compositions/refs.py`). Pas de joker, pas de variable d'itération. |
| Approbation | `allowed_roles` est copié dans la suspension, jamais vérifié. |
| Exécutions | Table `composition_runs` (un bloc `state_json`), API `/composition-runs` (liste, détail, reprise, abandon), notifications push à l'attente et à la clôture. Un seul run affiché dans l'écran Connecteurs. Pas d'heure par étape, pas de purge, pas de relance. |
| Surface agent | `gateway_save_composition` n'accepte par étape que `tool`, `parameters`, `label` : un agent ne peut pas déclarer de pause. Pas d'outil d'annulation. |
| Variante | Composition d'une étape `tool` aux paramètres figés (`ui/tool-variant.js`). |
| Interface | Compositeur à 4 types (`views/composition-builder.js`). |

## 3. Principes

1. **Un seul exécuteur durable.** Tout run passe par lui, qu'il suspende ou non. Une seule sémantique pour `optional`, les erreurs d'outil (`isError`), les délais.
2. **Un seul résolveur de références**, partout : paramètres, messages, entrées d'une sous-composition, conditions d'attente.
3. **Une définition figée au lancement.** Le run garde son instantané ; modifier la composition ne change pas un run en cours.
4. **Une seule validation**, appelée par chaque chemin d'écriture (création, modification, enregistrement par un agent, promotion, import). Aucune route ne l'évite.
5. **Un seul prédicat d'autorisation** pour lister et pour appeler un outil.
6. **Une erreur se dit.** Référence introuvable, outil disparu, paramètre figé que l'appelant tente d'écraser : refus explicite, jamais une valeur vide silencieuse.
7. **Rien ne se perd au redémarrage.** Un run durable est repris, ou marqué `interrompu` et relançable.
8. **Les agents peuvent tout ce que la personne peut**, sauf répondre à sa place quand une étape demande la personne.
9. **Le vocabulaire est celui de l'Atelier**, en français, vouvoiement.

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

Champs communs : `step_id`, `type`, `optional`, `timeout_seconds`, `retry` (`max`, `delay_seconds`) pour les étapes `tool`.

**`wait_until` avec interrogation** (attente de fin d'un job) :

```json
{"step_id": "rendu", "type": "wait_until", "wait_until": {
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

Résultat : `{results: [...], errors: [...], count: N}`. Séquentiel par défaut (un seul GPU). Plafond dur 50 éléments ; au-delà, refus explicite et non troncature silencieuse. `do` accepte une étape `tool` ou `transform`.

**`subcomposition`** :

```json
{"step_id": "mise_en_page", "type": "subcomposition", "subcomposition": {
  "composition": "habiller-un-rendu", "inputs": {"image": "${rendu.structured.url}"}}}
```

Le fils est un run à part (`parent_run_id`), le parent est suspendu jusqu'à sa fin. **L'échec du fils fait échouer l'étape du parent** (sauf `optional`). Profondeur 5 au plus ; cycles détectés à l'enregistrement. Le fils s'exécute sous le profil du parent.

**`transform`** : un modèle met en forme un résultat.

```json
{"step_id": "fiche", "type": "transform", "transform": {
  "source": "${analyse.text}", "instruction": "Extraire la fiche de l'ouvrage.",
  "output_schema": {"type": "object", "properties": {"titre": {"type": "string"}}, "required": ["titre"]}}}
```

Le résultat est validé contre `output_schema` ; non conforme, l'étape échoue. Le modèle appelé est un réglage de l'Atelier (à arrêter, voir § 7).

**`approval`** : `allowed_roles` est remplacé par `reponse_par` : `"personne"` (défaut) ou `"personne_ou_agent"`. Un jeton d'agent ne peut pas répondre à une approbation qui exige la personne ; le contrôle est fait à la reprise, par toutes les routes. Un refus **échoue** le run (sauf `optional`).

### 4.3 Exécutions

**Statuts** : `running`, `suspended`, `completed`, `failed`, `abandoned` (existant, conservé), `interrupted` (nouveau).

| De | Vers | Cause |
|---|---|---|
| `running` | `suspended` | étape qui attend |
| `running` | `completed` / `failed` | fin |
| `running` | `abandoned` | annulation demandée (prise en compte entre deux étapes) |
| `suspended` | `running` | reprise (réponse, échéance, job fini, fils fini) |
| `suspended` | `abandoned` / `failed` | abandon ; expiration (`ttl_seconds`) |
| `running` | `interrupted` | redémarrage du service pendant le run |
| `interrupted` | `running` | relance depuis la dernière étape terminée |
| `failed` / `interrupted` | `running` | reprise à l'étape en échec |

**Stockage** : `composition_runs` gagne `definition_json` (instantané), `parent_run_id`, `launched_by`, `finished_at`. Nouvelle table `composition_run_events` :

| Colonne | Contenu |
|---|---|
| `run_id`, `seq` | clé |
| `step_id`, `kind` | `step_started`, `step_succeeded`, `step_failed`, `step_suspended`, `step_resumed`, `poll`, `run_*` |
| `at`, `duration_ms` | horodatage et durée |
| `detail_json` | résultat tronqué à 64 Ko, **secrets retirés** |

Purge : les runs terminés au-delà de 90 jours (réglable), jamais un run `running` ou `suspended`.

**Planificateur** : une tâche asyncio du service, au rythme de 5 s. Elle reprend les `wait_until` échus, exécute les interrogations dues, expire les attentes dépassées, et reprend les runs `agent` et `subcomposition` dont la fin est connue. Au démarrage, elle relit `composition_runs` : les `suspended` reprennent leur cours, les `running` passent à `interrupted`.

**Limites** : au plus N runs simultanés (réglable). Les étapes qui tiennent le GPU prennent un bail auprès du courtier GPU décrit dans [`gpu-arbitrage.md`](gpu-arbitrage.md) ; tant que ce courtier n'existe pas, un verrou local nommé l'imite (une étape demande `gpu: "t4"` ; le run attend son tour, suspendu, visible comme tel).

**Réveil d'un service arrêté** : un service Onyxia hébergé à la demande peut être arrêté (constaté le 18/12 : `generation-images` et `webtools` répondent 503, leurs pods n'existent pas). Une étape `tool` peut déclarer ce dont elle dépend :

```json
{"step_id": "rendu", "type": "tool", "tool": "genimg__generate",
 "reveil": {"service": "generation-images", "attente_max_s": 600}}
```

Avant l'appel, le moteur lit l'état du service (`service_status`). Arrêté, il appelle **`service_warm`**, puis suspend le run et interroge l'état jusqu'à ce que le service réponde, ou échoue au délai. Règles :

- seul `service_warm` est automatique : l'Atelier le classe *réversible* ([`cible.md`](cible.md) § 410) ;
- `service_deploy`, `project_start` et `service_provision` sont *engageants* (ils engagent le quota) : si le service n'est pas déployé, le run **suspend sur une approbation de la personne** et ne les appelle jamais seul ;
- le réveil passe par les mêmes bornes que l'outil Onyxia du projet (`yaml_path` imposé) ; la correspondance entre le nom du connecteur et son fichier de service est **[à vérifier]** ;
- l'attente est visible comme telle (« réveil du service en cours, depuis N s ») ;
- un service qui répond mal après le réveil échoue l'étape avec la cause lue, pas un 503 brut.

**Traçabilité** : chaque appel d'outil d'une composition entre dans le journal unique (acteur, composition, étape, durée, résultat), ce que l'[état des lieux de la passerelle](passerelle-etat-des-lieux.md) relève comme manquant.

### 4.4 Surface des agents

| Outil | Rôle |
|---|---|
| `gateway_save_composition` | accepte tous les types d'étape et leurs blocs ; renvoie les erreurs de validation en clair |
| `gateway_validate_composition` | validation seule, avec contrôle des références et des outils |
| `gateway_run_composition` | lance ; la réponse **s'explique seule** : `run_id`, statut, ce qu'il attend, outil de statut |
| `gateway_composition_run_status` | statut, progression (étape courante, temps écoulé, dernier statut lu, prochaine vérification) |
| `gateway_composition_runs` | liste avec filtres (composition, statut, depuis) |
| `gateway_resume_composition` | répond à une pause |
| `gateway_cancel_composition` | annule (nouveau) |
| `gateway_retry_composition_run` | relance avec les mêmes entrées, ou reprend à l'étape en échec (nouveau) |

Les outils engageants gardent la règle de l'Atelier (aperçu puis jeton). L'agent qui a lancé un run est prévenu à sa fin. Promouvoir ou retirer une composition émet la notification de changement de la liste d'outils. Un nom de composition qui entre en collision avec un outil existant est refusé.

### 4.5 Personnalisation d'outil (variante)

Par paramètre, trois modes : **exposé** (renommable, redécrit, avec valeur par défaut), **fixé** (valeur imposée, visible), **caché** (valeur imposée, absente du schéma exposé). Règles :

- l'appelant qui passe un paramètre fixé ou caché reçoit un **refus explicite** ;
- la valeur par défaut d'un paramètre exposé est **appliquée à l'exécution** ;
- la variante référence l'outil source **par identifiant** et mémorise l'empreinte de son schéma ; si l'outil disparaît ou change, la variante est marquée **obsolète** (liste, écran, appel) au lieu d'échouer sans explication ;
- les valeurs fixées qui ressemblent à des secrets sont refusées à l'enregistrement : un secret se référence, il ne se fige pas.

### 4.6 Interface (écran Connecteurs)

- **Compositeur** : un formulaire par type d'étape, avec les mots de l'Atelier : *Outil*, *Demander*, *Approbation*, *Attendre*, *Attendre la fin d'un job*, *Pour chaque*, *Sous-composition*, *Mettre en forme*, *Lancer un agent*. Les pauses se regroupent à part des actions.
- **Aide à la saisie des références** : un sélecteur propose les entrées déclarées, les étapes précédentes et, après un essai, les champs réellement rendus. Les champs numériques, oui/non et à liste fermée acceptent une référence.
- **Test** : essai d'une étape seule avec des valeurs saisies ; essai de la composition entière. Les étapes qui agissent sur le monde demandent confirmation.
- **Validation en direct** avec les messages exacts du serveur.
- **Exécutions** : liste filtrable, historique par composition, détail en chronologie (début, durée, résultat par étape), une carte par type de pause, boutons *Reprendre*, *Relancer*, *Annuler*. Mises à jour en direct par le canal que l'Atelier utilise déjà ; pas de sondage qui s'arrête en silence.
- **Job long** : temps écoulé, dernier statut lu, prochaine vérification, et qui tient le GPU.
- **Variantes** : les trois modes par paramètre, l'indicateur *obsolète*.

## 5. Livraison par lots

Chaque lot est une PR distincte sur une branche, avec ses tests, déposée en « À valider » (`atelier_proposer_changement`). Aucun ne fusionne sans accord de la personne.

| Lot | Contenu | Fin de lot |
|---|---|---|
| 0 | Résolveur unique et grammaire complète ; validation commune appelée par tous les chemins d'écriture ; instantané de la définition | tests de la grammaire (au moins une trentaine de cas) ; aucune route n'évite la validation ; un run garde sa définition après modification |
| 1 | Exécutions : statuts, table d'événements, reprise après redémarrage, annulation, relance, purge, journal unique | un run interrompu par un redémarrage se reprend ; chronologie lisible par API |
| 2 | Planificateur ; `wait_until` à interrogation ; réveil d'un service arrêté ; limites de runs ; verrou GPU | un faux job de 3 minutes est attendu sans appel manuel ; un service arrêté est réveillé puis appelé ; un service non déployé demande l'approbation de la personne ; deux runs se partagent un slot en séquence |
| 3 | `foreach`, `subcomposition`, `transform` | plafonds, cycles, échec propagé testés |
| 4 | Surface des agents ; approbation réservée à la personne ; notification de changement de liste d'outils ; collisions de noms | un agent déclare, lance, suit, reprend et annule sans l'interface |
| 5 | Interface : compositeur complet, sélecteur de références, test, exécutions | parcours vérifié dans le navigateur, à toutes les largeurs |
| 6 | Variantes : trois modes, défauts, dérive, refus des secrets figés | outil source modifié → variante marquée obsolète |

Les lots 0 à 2 débloquent le cas image, vidéo et 3D ; les lots 3 à 6 l'enrichissent.

## 6. Ce qui n'est pas fait

- Multi-organisation, rôles d'équipe, revue entre pairs : l'Atelier sert une personne et ses agents.
- Rappel par webhook public (`wait_callback`) : l'interrogation d'un statut couvre le besoin ; à rouvrir si un service ne sait que rappeler.
- Plan d'exécution en langage naturel sans confirmation : un agent compose avec `gateway_save_composition` et la personne valide.
- Exécution parallèle générale : tout reste séquentiel ; seul `foreach` accepte `concurrency`, à 1 par défaut.
- Coffre de secrets et filtrage de l'environnement des serveurs : relève d'un chantier à part (voir § 7).

## 7. Décisions à prendre

1. **Périmètre et ordre des lots**, notamment la place du lot 6.
2. **Modèle de `transform`** : quel modèle, quelle limite de coût, appelé par quel service (le LLM de l'Atelier, ou un connecteur dédié).
3. **Secrets** : ils sont aujourd'hui dans la configuration des connecteurs et copiés dans l'environnement des agents ; ce plan n'y touche pas. À traiter en lot 7, ou séparément.
4. **Verrou GPU** : dépend du courtier GPU de [`gpu-arbitrage.md`](gpu-arbitrage.md) ; accepte-t-on le verrou local en attendant ?
5. **Durées** : purge à 90 jours, expiration d'une pause à 24 h, d'une attente à 30 jours : à confirmer.

## 8. Risques

- **Deux copies du moteur** : le dépôt de la passerelle autonome (Cerema) a divergé de celle de l'Atelier d'environ un millier de lignes sur l'exécuteur seul. Les lots 0 à 3 modifient justement ces fichiers ; il faut décider comment ce travail remonte ou non au dépôt amont.
- **Environnement de test** : l'environnement Python du dépôt principal est installé en mode éditable vers son propre dossier. Les tests lancés depuis une branche doivent forcer l'import du code de la branche.
- **Migrations** : les runs en cours au déploiement n'ont pas d'instantané ; ils sont reconstruits depuis la composition courante, une fois, puis figés.
