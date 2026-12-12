# Applications de bureau de l'Atelier : un standard pour travailler comme en local

Statut : **déclaration de travail** (12/12/2026), mise à jour le même jour : la copie directe est retenue pour les fichiers. Rien n'est construit. Ce qui
est dit « lu » l'a été dans les dépôts ou sur le pod le même jour ; le reste est
proposé et attend l'accord de Nicolas.

## Ce que l'on veut

L'Atelier tourne sur SSPCloud. Ses applications de bureau (aujourd'hui
**Blender, QGIS, n8n**) aussi, chacune dans son pod, et chacune est déjà un
service MCP standardisé pour SSPCloud. On veut qu'une fois un service branché
sur l'Atelier, on travaille **comme en local** :

- un projet de l'Atelier a **son** contexte dans l'application (sa scène
  Blender, son projet QGIS, ses workflows n8n) et **son** bureau ;
- l'agent du projet et l'application voient **les mêmes fichiers, au même
  chemin** : ce que l'un écrit, l'autre l'ouvre, sans outil de transfert ;
- plusieurs projets travaillent **en parallèle** sans se marcher dessus ;
- c'est **le même contrat pour toutes les applications**, pas un bricolage
  par service.

Cas qui a fait apparaître le besoin : l'agent « bâti 3D » (projet `bati-3d`)
devait passer ses scripts à Blender en les collant dans un appel, et le bureau
Blender montrait le fichier d'une autre personne.

## État lu le 12/12/2026

| | Blender (`BlenderRemoteMCP`) | QGIS (`QgisRemoteMCP`, `qgis-sspcloud`) | n8n (`n8n-onyxia`) |
|---|---|---|---|
| Pod | `blender-remote-mcp-0`, mode mono | `qgis-workspace-…`, `qgis-hub`, `qgis-agent` | `n8n-…` |
| Instances | **une seule**, partagée par tous | un espace de travail ; des « études » | une instance ; rangement par étiquettes |
| Bureau | un noVNC, relayé par l'Atelier (`apps/bureaux.py`) | idem | éditeur web relayé |
| Fichiers | volume propre (`/projects`, Ceph RBD, `ReadWriteOnce`) ; API `/api/files/*` en base64 | volume propre ; `upload_file` / `download_file`, `bridge_put` / `bridge_get` décrits mais pas codés | volume propre ; pas d'échange de fichiers |
| Projet de l'Atelier connu du service | non | non | non (étiquettes posées par l'Atelier, voir `n8n.md`) |

Constats :

1. **Chaque service a son volume et son API de fichiers**, toutes différentes ;
   « local » y désigne le poste de l'utilisateur, pas le dossier de l'agent.
2. **Aucun service ne sait quel projet l'appelle.** Pour Blender, tous les
   projets, agents et la personne partagent la même scène et le même bureau.
3. **Le pod Blender est à sa limite de mémoire** (6,0 Go sur 6, 121 butées,
   aucun arrêt forcé) avec une seule instance.
4. Les volumes sont `ReadWriteOnce` : un même volume ne peut pas être monté par
   deux pods sur deux machines.

## Le standard proposé : trois contrats

### 1. Les fichiers d'un projet sont copiés directement entre l'Atelier et l'application

**Retenu (12/12/2026) : la copie directe, pilotée par l'Atelier.**

- Chaque application garde, sur son propre volume, **un dossier par projet**
  (Blender : `/projects/<slug>/`). C'est le dossier de travail de l'instance
  du projet.
- L'Atelier **dépose** dans ce dossier ce que le projet lui donne (entrées,
  scripts) et **rapatrie** dans le dossier du projet ce que l'application
  produit (fichiers de travail, rendus, exports, comptes rendus), sous un
  sous-dossier fixe du projet (proposé : `apps/<connecteur>/`).
- Le transfert passe par l'**adresse interne** du service dans le namespace,
  avec le **jeton du connecteur déjà en place** : ni S3, ni accès qui expire,
  ni nouveau secret.
- Il se fait **en flux** (pas en base64 comme l'API de fichiers actuelle de
  Blender), **seulement ce qui a changé** (empreinte et taille comparées), et
  les fichiers lourds ne sont rapatriés que sur demande ou au-delà d'un seuil
  déclaré.
- Moments de synchronisation : à l'ouverture de la session du projet, après
  chaque appel d'outil qui écrit, et à la demande (outils `deposer` /
  `rapatrier`, que l'agent n'a presque jamais à appeler).
- Le service expose pour cela une interface commune (liste avec empreintes,
  lecture et écriture en flux, bornées au dossier du projet). C'est la même
  pour Blender, QGIS et n8n.

L'agent et la personne retrouvent ainsi les fichiers du projet des deux côtés
sans y penser, avec un délai de quelques secondes : ce n'est pas un dossier
unique, mais l'usage est celui du local.

**Voies écartées, et pourquoi** (essai
[`exploitation/essai-volume-partage`](../exploitation/essai-volume-partage/README.md)) :

| Voie | Pourquoi pas |
|---|---|
| Volume partagé entre pods | refusé par SSPCloud le 12/12 : le stockage par défaut (`rook-ceph-block`) ne partage qu'en disque brut ; aucune classe CephFS connue. **À reprendre** si l'équipe SSPCloud en propose une : l'interface de l'agent et de l'application ne changerait pas |
| Même machine (affinité sur le volume de l'Atelier) | l'Atelier pourrait rester bloqué au redémarrage si sa machine change |
| S3 comme lieu d'échange | les accès injectés par Onyxia expirent 7 jours après la création du service (constaté, `qgis-sspcloud/OPS.md`) : panne chaque semaine sans geste humain. S3 reste possible pour une livraison ponctuelle |
| S3 monté comme dossier | le pod n'a ni `/dev/fuse` ni le droit système requis (constaté sur le pod Blender) |

Le service ne voit jamais le volume de l'Atelier : ni `.secrets`, ni réglages,
ni conversations. Il ne reçoit que ce que l'Atelier lui dépose.

### 2. Le connecteur déclare ce qu'il sait faire

Le connecteur annonce déjà son bureau à l'Atelier (`atelier.vues` lu par
`apps/bureaux.py`). Il annoncerait en plus, par exemple :

```json
"atelier": {
  "vues": [{"nom": "bureau", "genre": "bureau", "par_projet": true}],
  "projets": {"echange": "/v1/projets/{slug}/fichiers", "lourds_au_dela_mo": 50}
}
```

L'Atelier sait alors, sans code propre au service, qu'il peut ouvrir ce service
dans le dossier d'un projet et en montrer le bureau de ce projet.

### 3. Une session par projet

Chaque appel de l'Atelier au service porte le projet (en-tête
`X-Atelier-Projet`, déjà connu de la passerelle). Le service :

- ouvre ou réutilise **l'instance de ce projet** (Blender : un processus
  Blender et son écran virtuel ; QGIS : son projet ; n8n : ses étiquettes),
  dont le dossier de travail est celui du projet ;
- sert **le bureau de ce projet** à l'adresse que l'Atelier relaie ;
- arrête une instance inactive, avec un plafond d'instances simultanées
  (deux pour commencer sur Blender, faute de mémoire) ;
- reste utilisable sans projet (comportement actuel) pour un client hors
  Atelier.

Le projet, plutôt que la conversation : il garde son fichier et son état d'une
conversation à l'autre, et plusieurs agents du même projet travaillent sur la
même scène, ce qui est voulu.

## Lots

| Lot | Contenu | Qui | Dépend de |
|---|---|---|---|
| L0 | Essai du volume partagé | fait le 12/12 : refusé, voir l'essai | — |
| L1 | Contrat écrit (déclaration du connecteur, en-tête projet, interface d'échange de fichiers) et tests côté Atelier | moi | — |
| L2 | Blender : une instance, un bureau et un dossier par projet, interface d'échange en flux, plafond, arrêt à l'inactivité, mémoire du pod relevée | moi, dans `BlenderRemoteMCP` | L1 |
| L3 | Atelier : passer le projet, ouvrir le bureau du projet, synchroniser `apps/<connecteur>/` | moi | L1 |
| L4 | QGIS puis n8n alignés sur le contrat | moi, avec les dépôts concernés | L1 |
| L5 | Outils dédiés de l'agent « bâti 3D » par-dessus (variantes et compositions) | moi | L2, L3 |

## Hors périmètre

- Un pod par projet (isolation complète, coût et démarrage trop lourds pour
  commencer) : gardé en recours si L2 ne suffit pas.
- Rendre les applications accessibles hors de l'Atelier par une nouvelle
  adresse publique.
- Les données lourdes des projets (LiDAR, textures) au-delà de ce qu'un projet
  dépose : à ranger dans S3 si le volume partagé est trop lent.

## Questions ouvertes (à Nicolas)

1. Demander à l'équipe SSPCloud s'il existe une classe de stockage partageable
   (CephFS ou autre) : si oui, la voie du volume partagé revient.
2. Quota mémoire du pod Blender : jusqu'où le monter (12 Go proposés).
3. Où ranger dans le projet ce qui vient d'une application : `apps/<connecteur>/`
   proposé ; et faut-il versionner ces fichiers dans le git du projet, ou les
   ignorer par défaut (rendus, fichiers lourds) ?
4. Ordre : Blender d'abord (besoin du projet `bati-3d`), puis QGIS, puis n8n ?
