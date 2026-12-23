# Demander ou exécuter : l'autorisation des outils, par défaut, par projet et par session

Étude du 23 décembre 2026, puis lots 1 et 2 développés le même jour (le § 2 décrit l'état d'avant). Elle complète
[`profils-et-espace-atelier.md`](profils-et-espace-atelier.md), § 17.

## 1. Ce qui est demandé

Chaque outil (service de la passerelle, outil personnalisé, composition) dit s'il **demande** ou s'il **s'exécute sans
demander**, comme le prévoit Claude Code. La valeur vient de l'outil quand il la déclare, sinon elle se règle à la
main. Un **profil** la précise outil par outil. Les profils s'appliquent par défaut, puis par projet, puis par
session : un projet donne à ses agents la configuration nécessaire, une session peut en recevoir une plus restreinte.

## 2. Ce qui est en place, et ce qui ne l'est pas

| Élément | État |
|---|---|
| Profils de la passerelle (services, outils un par un, compositions) | en place ; **aucun profil perso créé** sur l'instance |
| Profil sur un agent lancé ou planifié | en place : compilé en `deny` (il retire, il n'accorde rien) |
| Profil sur un projet, sur une conversation | absent |
| « Demander ou non » dans un profil | absent |
| Annotations des outils (`readOnlyHint`, `destructiveHint`) | **perdues** : le cache garde seulement le schéma d'entrée (`tool_cache.py`) ; 0 outil sur 462 |
| Classes des commandes de l'Atelier (lecture, réversible, engageante, réservée) | en place |
| Acceptation d'office aujourd'hui | les connecteurs choisis d'un projet (en entier), la liste `outils` d'un lancement, les lectures du navigateur, « Toujours », et l'option `autonome` |

## 3. Ce que Claude Code impose

Lu dans la documentation (permissions, réglages, sous-agents).

1. Les règles se lisent dans l'ordre **`deny`, puis `ask`, puis `allow`**, toutes couches confondues. Les listes
   s'additionnent. **Une couche plus précise peut donc resserrer, jamais desserrer** un `ask` ou un `deny` écrit ailleurs.
2. Une règle vise un serveur (`mcp__webtools__*`) ou un outil (`mcp__webtools__webtools_search`).
3. Un sous-agent natif se restreint par `tools` et `disallowedTools`. Il n'a **pas** de règles `allow` ou `ask` à lui :
   il hérite de celles de la conversation.
4. La documentation ne dit pas que `readOnlyHint` évite une demande. C'est à l'Atelier de le traduire en règle.
5. Un outil peut marquer `_meta["anthropic/requiresUserInteraction"]` : il demande alors à chaque appel.

## 4. Approches

| | Comment | Pour | Contre |
|---|---|---|---|
| **A. Compiler en règles Claude Code** | l'Atelier résout les trois niveaux et écrit `allow`, `ask`, `deny` à chaque tour | natif, vaut aussi pour les sous-agents, rien à exécuter au moment de l'appel | ne lit pas les arguments : `gateway_call_tool` reste opaque |
| **B. L'Atelier répond aux demandes** | tout demande, l'Atelier répond selon le profil | voit les arguments, donc l'outil réel derrière `gateway_call_tool` | ne vaut ni dans VS Code ni au terminal ; touche `decisions.py`, protégé |
| **C. A, plus B pour les seuls méta-outils** | **retenue** | le natif pour presque tout, B là où A est aveugle | deux chemins à éprouver, une seule table |

## 5. La proposition

**Une seule table, trois valeurs par outil** : `absent`, `demander`, `libre`.

**D'où vient la valeur par défaut**, dans cet ordre :

1. ce que la personne a réglé à la main sur la fiche du connecteur ;
2. ce que l'outil déclare : `readOnlyHint` vrai donne `libre`, pour les services que la personne a marqués de
   confiance ;
3. sinon `demander`.

Une déclaration vient du serveur, pas de la personne. Elle ne doit donc **jamais élargir en silence** : un outil qui
devient `libre` après une mise à jour, ou un outil nouveau, reste à `demander` et le signale dans « À valider ».

**Outils maison :**

- commandes de l'Atelier : `lecture` donne `libre`, `engageante` donne `demander`, `réservée` reste à la personne ;
- **compositions** : la valeur la plus stricte de leurs étapes, sauf accord donné à la mise en production
  (`engagements_approuves`). Claude Code ne voit que l'appel de la composition : c'est la passerelle qui doit tenir
  les étapes. Le défaut R1 (une composition perd son profil après une reprise) est à revérifier avant ;
- outil personnalisé sans déclaration : `demander`.

**Le profil** est l'objet existant, avec un champ de plus : `autorisations`, par service ou par outil. Ce qu'il ne dit pas
suit le défaut.

**Les niveaux** : défaut de l'instance, puis profil du projet, puis profil de la session ou de l'agent. L'Atelier
résout la table lui-même et le plus précis l'emporte. Un agent ne peut que resserrer le sien ; élargir est un geste de
la personne.

**Ce qui est écrit, et où** (à cause du § 3, point 1) :

- dans les réglages du dossier du projet, lus aussi par VS Code et le terminal : seulement les `allow` du projet ;
- dans `--settings` au lancement de chaque tour : les `ask` et `deny` de la session.

**Les sous-agents natifs** reçoivent la restriction d'outils (`tools`, `disallowedTools`), générée depuis leur profil.
La valeur demander ou libre est celle de la conversation qui les mobilise.

L'option `autonome` est retirée : le profil du projet la remplace. Le **délégué** garde son rôle, répondre à ce qui
reste demandé.

## 6. Exemple : le projet « Reconstitution »

Profil de projet : webtools, data.gouv, QGIS, Blender. Lectures `libre`, le reste `demander`, sauf ce qu'il faut pour
modéliser dans Blender.

| Rôle | Services | Libre |
|---|---|---|
| documentaliste | webtools, data.gouv | recherche, extraction |
| géomètre | webtools, data.gouv, QGIS | lectures, calculs sur ses propres couches |
| bâtisseur | Blender | modélisation dans sa collection |
| contrôleur | Blender, webtools | captures et lectures |

À décider en connaissance de cause : rendre libre l'exécution de Python dans Blender permet à l'agent d'y exécuter
n'importe quel code.

## 7. Lots

| Lot | Contenu | Fichier protégé |
|---|---|---|
| **0** | Mesures : combien d'outils déclarent leurs annotations ; `ask` en mode sans demande ; règles vues par les sous-agents | aucun |
| **1** | Garder les annotations ; table par défaut, réglable sur la fiche du connecteur | aucun |
| **2** | `autorisations` dans les profils ; résolution et compilation pour les agents lancés | `harness.py` (la clé `ask`) |
| **3** | Profil de projet et de conversation | `harness.py` |
| **4** | Méta-outils et compositions | `mcp_endpoint.py`, `commandes/profils.py`, `decisions.py` |
| **5** | Fiches des sous-agents générées depuis les profils | aucun |

Les lots 1 et 2 suffisent à faire travailler un agent lancé sans demandes inutiles.

## 8. Le modèle par défaut

L'instance propose aujourd'hui `claude-albert-gpt-oss-120b` (clé `model` des réglages), alors que les variables du pod
désignent `qwen4-35b-moe`. Qwen 4 est souhaité : il se choisit dans les réglages de l'Atelier.

## 9. Ce qui n'est pas vérifié

- Mesuré le 23/12 après déploiement : 126 outils sur 462 portent des annotations, dont 70 en lecture seule.
- Le comportement d'une règle `ask` en mode sans demande.
- L'état de R1 sur la version actuelle.
