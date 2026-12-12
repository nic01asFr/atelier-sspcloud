# Applications de bureau de l'Atelier : un standard pour travailler comme en local

Statut : **déclaration de travail** (12/12/2026). Rien n'est construit. Ce qui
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

### 1. Le dossier des projets est monté dans l'application

Le service voit `/home/onyxia/work/projects` (le dossier des projets de
l'Atelier), **et rien d'autre** de l'Atelier : ni `.secrets`, ni réglages, ni
conversations. Un projet y a le même chemin pour l'agent et pour l'application.

Comment, selon ce que SSPCloud permet (à trancher par l'essai
[`exploitation/essai-volume-partage`](../exploitation/essai-volume-partage/README.md)) :

| Voie | Condition | Effet |
|---|---|---|
| **A. Volume partagé** | une classe `ReadWriteMany` (CephFS) accordée | les projets vivent sur ce volume, monté par l'Atelier et par chaque application ; vrai « comme en local » |
| B. Même machine | aucune ; affinité de pod sur le volume RWO de l'Atelier | fonctionne, mais l'Atelier peut rester bloqué au redémarrage si sa machine change : **déconseillé** |
| C. Copie | aucune | synchro entre le volume de l'Atelier et celui du service, pilotée par l'Atelier ; plus lent, pas tout à fait « local » |

La voie A impose une migration : le dossier `projects/` de l'Atelier passe du
volume actuel à un volume partagé. Elle touche le chart (fichiers protégés) et
se fait avec Nicolas, sauvegarde faite.

### 2. Le connecteur déclare ce qu'il sait faire

Le connecteur annonce déjà son bureau à l'Atelier (`atelier.vues` lu par
`apps/bureaux.py`). Il annoncerait en plus, par exemple :

```json
"atelier": {
  "vues": [{"nom": "bureau", "genre": "bureau", "par_projet": true}],
  "projets": {"monte": "/home/onyxia/work/projects", "mode": "partage"}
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
| L0 | Essai du volume partagé | Nicolas lance (droits Kubernetes) ; je lis | — |
| L1 | Contrat écrit (déclaration du connecteur, en-tête projet, chemins) et tests côté Atelier | moi | L0 |
| L2 | Blender : une instance et un bureau par projet, plafond, arrêt à l'inactivité, mémoire du pod relevée | moi, dans `BlenderRemoteMCP` | L1 |
| L3 | Atelier : passer le projet, ouvrir le bureau du projet, monter ou synchroniser `projects/` | moi ; chart et volume avec Nicolas | L0, L1 |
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

1. Voie A, B ou C, selon le résultat de L0.
2. Quota mémoire du pod Blender : jusqu'où le monter (12 Go proposés).
3. Un service voit-il **tous** les projets montés, ou seulement celui en cours
   (sous-dossier monté à la demande, plus sûr mais impose un redémarrage du
   service) ?
4. Ordre : Blender d'abord (besoin du projet `bati-3d`), puis QGIS, puis n8n ?
