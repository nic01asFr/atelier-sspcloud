# L'Atelier opère sur l'Atelier : un projet système dédié

> **État au 02/12/2026. Proposition. Posé par ce lot : `zones.json`, `scripts/verifier-zones.py`, la CI
> « Zones », `CLAUDE.md` (la consigne des agents), ce document. Rien d'autre n'est implémenté** : les
> commandes de § 5 et la personnalisation d'instance de § 3 sont à construire, et à valider d'abord.
> Il prolonge [`cadrage-des-agents.md`](cadrage-des-agents.md) §2.1 (la colonne « Agent plateforme »,
> marquée « à définir »), la décision J-g (un projet système, sous git) et
> [`auto-amelioration.md`](auto-amelioration.md) (la boucle et ses garde-fous). Ce qui est dit de
> GitHub vient de ce que cette session a constaté, et le dit.

## 1. L'intention

Le dépôt `nic01asFr/atelier-sspcloud` n'est pas un projet de code comme les autres. C'est **le
projet de l'Atelier lui-même**, avec un cadre à lui : qui y travaille, sur quoi, avec quelle
consigne, quelle preuve, quelle porte humaine. Les agents de la plateforme y améliorent l'Atelier
**à travers l'Atelier**, de façon fiable, propre et sûre.

Trois choses à tenir ensemble : **développer** (corriger, ajouter), **personnaliser** (adapter une
instance sans forker le code), **opérer en continu** (des agents qui observent, proposent, éprouvent).

## 2. Ce qui existe déjà

| Brique | Rôle ici | Statut |
|---|---|---|
| Projet depuis GitHub (`atelier_projet_depuis_github`) | ouvrir le dépôt comme projet | en service |
| Lancements bornés (copie de travail, branche `agent/<sujet>`, `deny` de `push` et `merge`) | un agent travaille sans toucher à `main` | en service |
| « À valider », journal unique, classes de commandes | la porte humaine et la trace | en service |
| `fin` d'un lancement, `permission.reglee` (lots 1, 1 bis et 2) | les mesures dont une amélioration se juge | en service |
| Gardiens, agents planifiés à budget | les capteurs et le plafond | en service |
| `zones.json` + CI « Zones » + `CLAUDE.md` | le cadre de ce document | **posé par ce lot** |

Ce qui manque est précis : un **clone unique** désigné projet système (il y en a deux sur le pod),
une **voie de livraison** (un lancement sur branche ne pousse pas : sa fin arrive en « À valider » avec
une fusion locale), des **commandes dédiées** (§ 5) et une **personnalisation d'instance** (§ 3).

## 3. Trois couches, pour que la personnalisation ne casse pas le noyau

| Couche | Où elle vit | Qui la change | Comment |
|---|---|---|---|
| **Noyau** | le dépôt (`atelier-src/`, chart, installation) | un agent propose, la personne fusionne | branche → épreuve → PR → relecture |
| **Personnalisation d'instance** | `~/work/.atelier-etat/` et les projets : profils, consignes de projet, gabarits, agents planifiés, connecteurs | la personne, ou un agent par « À valider » | fichiers de données, pas du code ; versionnés dans un dépôt d'instance |
| **État** | `~/work/.atelier-etat/` (journal, lancements, décisions) | l'Atelier | jamais édité à la main |

La règle : **ce qu'on veut différent sur une instance ne se code pas dans le noyau.** Si une
personnalisation exige de toucher au noyau, c'est qu'il manque un point d'extension : on l'ajoute au
noyau, une fois, proprement, et la personnalisation reste une donnée.

## 4. Trois zones dans le noyau (`zones.json`)

- **Protégée** : ce qui contrôle les agents ou garde des secrets : permissions et décisions,
  authentification, gardiens, profils, secrets, CI, chart, `CLAUDE.md`, ce document, `zones.json`.
  Un agent n'y touche jamais ; la CI refuse une branche `agent/*` qui y touche. Une autre branche
  (une personne, une session de développement) peut y toucher, et la sortie de la CI le signale pour
  une relecture attentive.
- **Cadrée** : le reste du code. PR, tests verts, relecture.
- **Libre** : documentation, site, journal des modifications.

La liste est une proposition de départ, à amender. Elle est **elle-même en zone protégée** : une
boucle qui améliore ne doit pas pouvoir élargir son propre périmètre.

## 5. Opérer à travers l'Atelier : le cycle et ses gestes

```
 observer ──► proposer ──► éprouver ──► relire ──► promouvoir ──► surveiller ──► (revenir en arrière)
 agent        agent/<sujet>   code         personne     personne      code
 (lecture)    branche + test  (CI, zones)  (PR)         (fusion,      (mesures des
                                                         redémarrage)  lots 1, 1 bis, 2)
```

| Geste | Classe | Qui | État |
|---|---|---|---|
| ouvrir le projet de l'Atelier (clone unique) | réversible | agent | existe (`atelier_projet_depuis_github`) |
| proposer un changement (branche, tests, description) | réversible | agent | à construire : une commande, pas cinq appels |
| éprouver (suite, zones, cliquet des tests) | lecture | code | zones : posé ; le reste : étape 2 d'`auto-amelioration.md` |
| déposer la PR | engageante | agent, avec « À valider » | à construire (aujourd'hui rien ne pousse depuis le pod) |
| fusionner | **réservée** | personne | geste humain, jamais un agent |
| déployer (image, redémarrage) | **réservée** | personne | geste humain ; l'image par SHA reste à faire |
| revenir en arrière | réservée | personne, puis automatique (étape 4) | à construire |

## 6. Ce qui reste fragile (à dire sans l'arrondir)

- **La fusion « jamais un agent » est une consigne, pas une barrière.** Le jeton GitHub de l'Atelier
  est celui du propriétaire : avec lui, un agent pourrait ouvrir **et fusionner** sa propre PR. La
  vraie barrière demande une seconde identité (un compte ou une App dédiée à l'agent, sans droit de
  fusion) et une règle de branche qui exige une relecture que l'agent ne peut pas donner.
- **`main` n'est pas protégée** (constaté le 30/11 : « Branch not protected ») ; la règle ne peut pas
  être posée depuis une session d'agent. Tant qu'elle manque, la CI « Zones » n'est qu'un signal.
- **Aucun contrôle ne remplace la relecture** des fichiers de la zone protégée.
- **Le déploiement est lent et peut se bloquer** (un build est resté figé plus de 20 minutes le 30/11) ;
  l'image est en `latest`, sans retour arrière simple.

## 7. Par où commencer

1. *(posé)* Zones, vérificateur, CI, consigne des agents.
2. Poser la protection de `main` et décider de la seconde identité (§ 6).
3. Désigner le **clone unique** (`atelier-sspcloud`) et ranger le doublon `atelier-sspcloud-2`.
4. Étape 1 d'`auto-amelioration.md` : le tableau de mesure, qui lit ce que les lots 1, 1 bis et 2 enregistrent.
5. La commande « proposer un changement » et la voie de livraison (§ 5), derrière « À valider ».
6. Le point d'extension de la personnalisation d'instance (§ 3), à étudier avec un cas réel.

## 8. Questions pour la personne

1. Les zones de `zones.json` vous conviennent-elles, ou y a-t-il des fichiers à ajouter ou retirer ?
2. Une seconde identité GitHub pour les agents : oui (compte ou App), ou on s'en tient à la relecture seule ?
3. Le clone à garder : `atelier-sspcloud` ou `atelier-sspcloud-2` ?
4. Un dépôt d'instance séparé pour la personnalisation, ou un dossier dans ce dépôt ?
