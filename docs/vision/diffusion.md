# Mettre une création à disposition : la diffusion

> **État au 29/12/2026.** La porte est écrite et testée (`atelier-src/mcp_gateway/diffusion/porte.py`), et éprouvée sur
> SSPCloud devant une application factice, supprimée depuis. Les versions figées sont écrites dans l'Atelier. Le service de
> diffusion (`diffusion/service.py`, `installateur.py`, `pages.py`) est écrit et testé devant un faux cluster : il n'a encore
> rien installé sur SSPCloud. L'Atelier sait proposer une version (`commandes/diffusion.py`). Le chart `diffusion` installe
> l'ensemble, éprouvé sur un cluster jetable.

On crée dans l'Atelier, puis on choisit qui s'en sert : soi, des personnes invitées, des programmes, tout le monde. Cette
note dit comment le faire sans exposer l'Atelier. Elle précise [`atelier-hebergement.md`](../atelier-hebergement.md) §3 et §6.

SSPCloud sert de démonstration : tous les modes doivent y marcher, accès public compris. Rien n'y est propre à SSPCloud,
hormis le nom des adresses : le même ensemble s'installe sur un autre cluster Kubernetes.

## La règle

**L'Atelier décide, il ne transporte pas.** Ce qui est partagé tourne ailleurs, dans son propre pod. Dans le pod de
l'Atelier, une application a le même utilisateur Unix que les agents : elle peut lire les projets et les secrets.

```
visiteur, programme ──> PORTE ──> application isolée
                          ▲
                          │ registre (empreintes seulement)
Atelier ── propose ──> DIFFUSION <── la personne confirme
```

| Pièce | Ce qu'elle fait | Ce qu'elle ne peut pas faire |
|---|---|---|
| **Porte** | reçoit tout le trafic, vérifie l'accès, compte, limite, note l'usage | rien créer dans le cluster ; joindre autre chose que les applications partagées |
| **Application isolée** | sert une version figée, avec ses données et ses seuls secrets | joindre l'Atelier, un autre service, Kubernetes ; voir une clé ou une session |
| **Diffusion** | la page où la personne ouvre un partage ; installe l'application, tient le registre | exécuter du code d'agent ; installer autre chose que le modèle de pod prévu |
| **Atelier** | propose une ouverture, montre l'état et l'usage, révoque, coupe | ouvrir |

**Fermer se fait de partout, ouvrir à un seul endroit.** La confirmation n'est pas dans l'Atelier parce qu'un agent, qui
partage son utilisateur Unix, pourrait l'imiter. La page de diffusion a sa propre clé, que le pod de l'Atelier n'a jamais.

## Qui entre, et comment

| Public | Moyen | Remarques |
|---|---|---|
| Un programme | une clé par usage, dans `Authorization: Bearer` | datée, révocable, plafond par jour |
| Une personne invitée | un lien, qui ouvre une session de 12 h | le jeton est après le `#` : ni journal ni aperçu de messagerie ne le voit |
| Tout le monde | rien | débit par visiteur, plafond par jour pour le partage entier |

Un partage peut combiner les trois. Les adresses `/mcp` passent par la même porte avec une clé.

Un lien d'invitation se transmet : il prouve qu'on l'a reçu, pas qui l'on est. Pour une identité, il faut une connexion
SSPCloud, qui demande à l'Insee d'enregistrer nos adresses. La porte est l'endroit où la brancher ; rien ne l'attend.

## Ce que la porte garantit

- L'application ne reçoit ni clé, ni session, ni en-tête `X-Atelier-*` inventé par un visiteur ; elle reçoit
  `X-Atelier-Acces` (`cle`, `invitation`, `public`) et `X-Atelier-Visiteur` (l'identifiant de l'accès).
- Révoquer un accès ferme aussi les sessions qu'il a ouvertes, à la requête suivante.
- Une écriture venue d'un hôte voisin est refusée : tous les services de SSPCloud sont « du même site » pour un navigateur.
- Le journal n'a ni adresse IP ni paramètres d'adresse. Le registre ne contient que des empreintes.
- Un registre abîmé ou douteux ferme, il n'élargit pas.

## Ce que l'essai a montré (28/12/2026, sur SSPCloud)

| Vérifié | Résultat |
|---|---|
| Un pod sans règle réseau atteint les autres services de l'espace | **oui** : l'isolation n'est pas acquise, elle se pose |
| Règle « rien ne sort » : services, Atelier, API Kubernetes, stockage, Internet, administration de la porte | tous fermés |
| Règle « Internet seul » | Internet ouvert, services internes fermés |
| Pod sans privilège, sans jeton Kubernetes, disque en lecture seule | accepté, l'application tourne |
| Clé, lien dans Chrome, public, corps trop gros, débit, tout couper | conformes, par la vraie adresse |
| Délai d'une révocation | moins d'une demi-seconde |
| Adresse IP inventée par un visiteur pour échapper au débit | sans effet |
| Mémoire de la porte | environ 55 Mo |

Deux enseignements :

- **Les modèles et le stockage de SSPCloud ont une adresse interne.** « Internet seul » les coupe donc. Les ouvrir ouvrirait
  aussi l'entrée du cluster, donc les adresses publiques des autres services. Une application qui a besoin d'un modèle
  passera par un **guichet** : il tient la clé, applique un budget, et l'application ne voit jamais la clé.
- **Un pod sans réseau attend longtemps chaque recherche de nom.** Le modèle de pod lui donne un résolveur local, qui refuse
  aussitôt.

## L'installateur, et ce qu'il coûte

L'Atelier n'a aucun droit de créer dans l'espace, et c'est à garder : ses agents en hériteraient. Il faut donc une pièce
qui l'ait. Un rôle limité aux objets utiles (déploiements, services, volumes, adresses, règles réseau) est accepté par
SSPCloud en simulation ; son attribution n'a pas été essayée.

Ce rôle n'est étroit qu'en apparence : **qui crée un pod choisit les secrets et le compte de service qu'il monte.** La
sûreté vient donc de ce que l'installateur ne fait pas : pas d'agent, pas de code tiers, un seul modèle de pod dont seuls
quelques champs varient, pas d'adresse publique autre que sa page.

### Ce qu'il fait, dans l'ordre

1. L'Atelier dépose une archive du commit figé et la propose. Son jeton est lisible par ses agents : il permet de déposer,
   proposer, lire l'état et **couper**, rien d'autre.
2. La page montre à la personne ce que la version demande, relu **dans l'archive**, à part de ce que l'Atelier déclare
   (résumé, tests). La page a sa propre clé, que le pod de l'Atelier n'a pas. Les secrets se saisissent là et ne reviennent
   jamais à l'écran, ni dans l'état gardé, ni vers l'Atelier.
3. Un pod de **préparation** (Internet, aucun secret) reprend l'archive avec un jeton d'une seule lecture et vérifie son
   empreinte. Un pod d'**application** (ses secrets, réseau fermé sauf demande acceptée, code en lecture seule) prend la suite.
4. Sans données, la nouvelle version est prête avant que l'ancienne parte. Avec des données, l'ancienne s'arrête, les données
   sont sauvegardées, puis la nouvelle démarre. Dans les deux cas, un échec remet la précédente, avec ses données et ses
   secrets, et sa raison se lit sur la page.
5. Mise en service ne veut pas dire ouverte : personne n'entre tant que la personne n'a pas créé un accès ou ouvert à tous.

Les deux versions précédentes sont gardées, prêtes à reprendre. Y revenir ne ramène pas les données en arrière.

**Limites connues.** Les données ne sont remises dans leur état d'avant qu'en cas d'échec de la bascule, pas quand la personne
revient plus tard à une version ; la sauvegarde existe, le geste pour la reprendre n'est pas écrit. Rien n'efface encore un service entier
(volumes compris).

### L'installer

Un chart à part, [`charts/diffusion`](../../charts/diffusion/values.yaml), un par espace, à côté de l'Atelier. Il pose la porte,
le service de diffusion, son rôle et leurs règles réseau. Ses notes donnent la page et sa clé. L'Atelier le trouve de lui-même
à son redémarrage suivant : le chart pose un Secret `atelier-diffusion-acces`, le seul que lit le pod de l'Atelier.

- **Adresses** : `pub-<création>`, avec un mot propre à la diffusion ; sans lui, une création nommée « atelier » prendrait
  l'adresse de l'Atelier.
- **Rôle** : créer, modifier et effacer déploiements, tâches, services, volumes, adresses, règles réseau et secrets de
  l'espace. Il ne liste pas les secrets, ne crée pas de pod directement et n'entre dans aucun.
- **Le supprimer** ferme la porte : les applications tournent encore, plus personne n'y entre. Son volume reste.

`scripts/essai-diffusion/essai.py` rejoue tout le parcours sur un cluster jetable à chaque changement : droits, réseau fermé,
version ratée, données gardées, retour en arrière, redémarrage.

## Ce que SSPCloud demande

Les [conditions d'utilisation](https://datalab.sspcloud.fr/custom-resources/tos_fr.md) visent l'expérimentation sur données
ouvertes, sans garantie de disponibilité, proscrivent les données directement identifiantes et permettent de suspendre un
usage excessif. D'où, pour tout partage :

- un plafond par jour **obligatoire** dès que le partage est public ;
- une date de fin par défaut (30 jours), prolongeable ;
- pour un envoi de fichiers : types et tailles limités, position retirée des photos, durée de conservation affichée,
  effacement à la demande ; ni plan nominatif ni photo de personnes.

## Le cycle d'un service

**Le projet est l'endroit où l'on fabrique et répare ; le service est une version figée de ce projet.** Aucun agent ne
modifie ce qui est en service : il en propose une version suivante.

| Étape | Qui | Ce qui se passe |
|---|---|---|
| Fabriquer | agents | ils travaillent et essaient sur les fichiers du projet, comme aujourd'hui |
| Figer | agent | le commit est copié à part, préparé et testé **dans la copie** ; elle reçoit un numéro et ne change plus |
| Mettre en service | la personne | elle voit les changements et les accès demandés, et confirme |
| Basculer | installateur | la version démarre, passe un essai réel, puis reçoit les nouvelles connexions |
| Surveiller | gardien | pannes, erreurs, usage, sauvegarde |
| Réparer | agent du projet | sur une branche : reproduire, ajouter un test, proposer la version suivante |

- **Prêt veut dire essayé.** Le contrôle de santé déclaré par le projet ne répond qu'une fois le service utilisable : modèles
  chargés, une demande d'essai passée. Un port ouvert ne suffit pas.
- **Bascule sans raccrocher.** Les nouvelles connexions vont à la nouvelle version, l'ancienne finit les siennes dans un délai
  borné. Il faut la place de deux versions ; sinon, la page annonce une coupure.
- **Retour en arrière.** Automatique si la nouvelle version n'est pas prête. Les données sont à part du code et sauvegardées
  avant la bascule. Une version qui change leur forme le déclare : une fois qu'elle a écrit, revenir perdrait ces écritures,
  donc c'est la personne qui décide. « Sans données » est une réponse valable.
- **Préparer avec Internet, sans secret ; servir avec ses secrets, sans plus d'accès que ce qui est accepté.** Les deux ne se
  font jamais dans le même pod.
- **Modèles lourds** : nom et empreinte figés avec la version, fichiers sur un volume en lecture seule, hors de l'image.
- **Accès à l'Atelier** : un service comme la voix en a besoin. Il reçoit un jeton borné à une conversation et daté, montré
  avec les autres accès.
- **L'adresse ne passe pas par l'Atelier** : son redémarrage dure plusieurs minutes.
- **Installable ailleurs** : aucun compte, chemin ou jeton d'origine dans l'image ni la configuration. Le service peut lire sa
  propre version, pour l'écrire dans ce qu'il produit.

### Le pod d'essai

Un service qui ne vaut que dans son pod (Blender, QGIS, n8n) se modifie d'abord en direct, là où l'on voit si ça marche. Cela
se fait dans un **pod d'essai**, lancé au besoin, jamais dans le pod en service. Ce qui marche est reporté dans le dépôt, figé,
puis mis en service. Sans cette séparation, le code en service n'est plus celui d'aucun dépôt : c'est ce qui a été constaté le
28/12/2026 sur plusieurs services.

### Qui valide

La personne valide chaque mise en service. L'agent qui répare lit des journaux où un visiteur a pu écrire : il ne publie donc
jamais seul. Plus tard, service par service, elle pourra laisser passer les corrections dont les tests réussissent et qui ne
demandent aucun nouvel accès.

L'Assistant du projet répond de l'état du service et peut proposer une version.

## Lots

1. **Porte** : écrite, testée, éprouvée. Elle ne relaie pas encore les WebSocket ; un appel depuis la page d'un autre site
   (CORS) avec une clé n'est pas prévu.
2. **Versions**, dans l'Atelier : écrit (`apps/versions.py`). Figer une création, la mettre en service, y revenir ; le
   brouillon reste ouvert à côté. Usage : [`atelier-applications.md`](../atelier-applications.md).
3. **Diffusion** : la page de confirmation, le modèle de pod, la bascule et le chart sont écrits et testés. Restent une première
   installation sur SSPCloud et le pod d'essai.
4. **Surveiller et réparer** : un contrôle des gardiens par service, qui demande une réparation au projet. Zone protégée.
5. **Diffusion vue de l'Atelier** : proposer, lire l'état et couper sont écrits, pour les agents. Reste l'écran : la diffusion
   sur la fiche d'une création, avec son usage.
6. **Premiers services réels** : une petite application, puis un service qui demande un modèle, avec son guichet. Les
   services déjà en ligne suivent un par un, leur code enregistré d'abord dans leur dépôt.
7. **Pages seules** : servies figées par la même porte, sans pod.
