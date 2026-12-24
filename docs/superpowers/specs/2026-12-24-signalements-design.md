# Signalements : ce que les agents remontent sur l'Atelier, et ce qu'il en fait

> **État au 24/12/2026 : lot 1 codé (branche `signalements`, pas encore fusionné) ; lots 2 à 4 à faire.** Écarts décidés
> en le codant : voir le [plan du lot 1](../plans/2026-12-24-signalements-lot1.md). Les constats sont lus dans `main` (`d3626a7`) et dans
> wikichat au commit épinglé par l'image (`70b5b11`). Ce qui n'a pas été éprouvé est marqué « à vérifier ».
> Réalise l'outil annoncé par [`gardiens.md`](../../vision/gardiens.md) § 3.7 et fournit de la matière à
> [`auto-amelioration.md`](../../vision/auto-amelioration.md), sans construire cette boucle.
> `A/` = `atelier-src/mcp_gateway/atelier/`.

## 1. Intention

Un agent qui bute sur un défaut de l'Atelier, ou à qui une fonction manque, le signale en un appel et reprend son
travail. L'Atelier regroupe, trie, corrige ce qui peut l'être sur une branche, et ne demande à la personne que des
décisions : relire une correction, accepter une évolution.

**Buts.** Aucun défaut rencontré ne se perd ; la personne ne sert plus de relais ; chaque correction arrive avec sa preuve.

**Hors périmètre.** Pas de fusion automatique, pas de déploiement, pas de mesure « mieux ou pire » de l'Atelier,
pas de signalement des défauts d'un projet de la personne.

**Ce qui en ferait un échec.** Une file de plus à vider à la main ; des agents qui signalent au lieu de travailler ;
un détail privé publié sur GitHub, dont le dépôt est public.

## 2. Ce que le code impose

| Constat | Conséquence |
|---|---|
| Un agent `code` ne voit que 13 outils (`A/commandes/profils.py`, protégé) | y ajouter `atelier_signaler` : la personne fusionne ce lot |
| Le service `atelier` n'est jamais accordé d'avance (`CONNECTEURS_JAMAIS_AUTORISES_D_AVANCE`) | sans règle dédiée, signaler demanderait un accord que personne ne donne |
| `lancer_l_agent` sait lancer un agent du Pilote avec valeurs, budget, modèle vérifié, et exiger qu'il soit activé | les deux agents sont des agents ordinaires ; aucun ordonnanceur à écrire |
| Un tir planifié travaille sur une branche, et une branche sans commit dépose « Rien n'a été livré » | sans correction, le tri de nuit ajouterait une carte vide par nuit |
| « Accepter » un travail le fusionne dans le clone du pod, sans rien envoyer | une correction acceptée n'atteindrait jamais l'image : il faut une étape « ouvrir la PR » |
| Une copie de travail part du `HEAD` local du clone | mettre le clone à jour avant chaque correction |
| L'image contient les dépendances mais pas `pytest` | l'installer à part, sur le volume |
| L'image écrit son commit dans `/opt/atelier/VERSION` | on sait si une correction est en service, et si un problème est revenu |

## 3. Approches

| Approche | Pour | Contre |
|---|---|---|
| **A. Fiches dans l'Atelier, agents du Pilote enchaînés par le code** (retenue) | privé ; réutilise lanceur, budgets, « À valider » ; wikichat garde l'horloge et l'interrupteur | un petit registre de plus |
| B. Issues GitHub | durable, visible partout | le dépôt est public : noms de projets et extraits y partiraient |
| C. Idées wikichat et une routine | déjà là | ni version, ni preuve, ni état ; une routine enchaîne des étapes fixes et ne sait pas lire un verdict |

A a été décrite à Nicolas et retenue le 24/12, avec le départ automatique des corrections de bugs.

## 4. Le parcours d'une fiche

```
 agent, personne            tri (agent)              correction (agent)        personne
 atelier_signaler ─► nouvelle ─► triée ─► à corriger ─► en correction ─► à relire ─► PR ouverte ─► en service
                        ▲          ├─► à décider (évolution, zone protégée, preuve absente)              │
                        │          └─► écartée (doublon, erreur du modèle, service externe)              │
                        └────────────────────── le problème revient ─────────────────────────────────────┘
```

### 4.1 Signaler

`atelier_signaler(genre, resume, attendu, obtenu, contexte?, outil?, bloquant?)`, `genre` valant `bug` ou `evolution`.

- L'Atelier ajoute le projet, la conversation, le commit servi et la date. Il retire les secrets par le filtre du journal.
- La réponse est immédiate : numéro de fiche, « déjà connu » le cas échéant, et contournement s'il en existe un.
- Accordé d'avance à tout agent : une règle `mcp__atelier__atelier_signaler`, et elle seule.
- Dix signalements par conversation et par jour ; textes bornés.
- Découverte sans consigne de plus : la description de l'outil, et une phrase ajoutée à l'erreur quand une commande
  de l'Atelier **plante** (pas quand elle refuse, ce qui est normal).
- La personne signale depuis le suivi de l'Atelier ; un client distant (claude.ai) par la même commande.

### 4.2 Regrouper

Une fiche par problème, `~/work/.atelier-etat/signalements/sg-<date>-<hex>.json`, écrite de façon atomique. Même genre et
même empreinte (outil et message d'erreur normalisé), ou résumé fait des mêmes mots (un seul mot différent fait deux fiches) : une occurrence de plus, pas une fiche de plus.
Le tri regroupe ce que le code n'a pas vu.

### 4.3 Trier : agent « Tri des signalements »

- **Quand** : chaque nuit par le cron du Pilote ; aussitôt pour un signalement bloquant. Sans fiche nouvelle, le
  lancement est refusé avant tout appel au modèle.
- **Droits** : lecture du dépôt, plus deux commandes propres au projet de l'Atelier, `atelier_signalements` (lire) et
  `atelier_signalement_trier` (rendre un verdict). Ni écriture, ni terminal, donc pas de branche.
- **Verdict** : défaut de l'Atelier, erreur du modèle, service externe, doublon ou évolution ; cause probable, fichiers
  cités, gravité, contournement. Le code refuse un verdict « défaut » qui ne cite aucun fichier existant.
- **Scénario** : pour un bug, le tri rend aussi une suite d'appels aux commandes de l'Atelier et le résultat attendu.
  C'est une donnée, pas du code : l'agent n'exécute rien.

### 4.3 bis. Reproduire, par le code : l'Atelier candidat

L'Atelier démarre une seconde instance de lui-même, isolée : dossier de travail et profil jetables, port libre,
environnement sans secret, `--fake` (aucun modèle appelé). Il y joue le scénario puis l'arrête. Le problème apparaît
sur la version en service : le bug est **reproduit**. Sinon la fiche passe « à décider ».

Éprouvé le 24/12 sur un poste Windows : prête en 3 à 11 s, page et 70 commandes servies, un projet créé, un refus rendu,
profil réel intact. **À vérifier dans le pod** : mémoire disponible et durée.

Hors de portée : ce qui dépend d'un vrai modèle, de wikichat, d'un connecteur, ou de l'écran seul.

### 4.4 Corriger : agent « Correction de l'Atelier »

- **Départ sans accord** si toutes ces conditions tiennent, vérifiées par le code : bug **reproduit** (§ 4.3 bis),
  aucun fichier cité en zone protégée, agent activé, budget du jour non épuisé (deux), aucune autre copie ouverte.
  Sinon la fiche attend, et le code réessaie à la fin du lancement suivant et chaque nuit.
- **Avant** : le clone est mis à jour par avance rapide seulement ; s'il est modifié ou a divergé, rien ne part et le suivi le dit.
- **Travail** : une branche `agent/sg-…`, d'abord un test qui échoue, puis la correction.
- **Droits** : lire et écrire dans la copie, `git add`, `commit`, `status`, `diff`, et `pytest`. Pas de terminal libre.
- **Épreuve, par le code et non par l'agent**, dans un environnement sans secret. Quatre contrôles :
  1. le scénario échoue sur la base et passe sur la branche, chacune dans son Atelier candidat ;
  2. les tests ajoutés ou modifiés échouent sur la base et passent sur la branche ;
  3. la suite entière, découpée en parts jouées en parallèle, n'a aucun échec que la base n'a pas ;
  4. aucun test n'est retiré ni ignoré, et aucun fichier protégé n'est touché.
- **Un contrôle manqué** : la fiche passe « à décider » avec le motif, sans seconde tentative automatique. Seule une
  correction validée arrive comme telle dans « À valider ».

### 4.5 Relire et livrer

La carte « À valider » montre la fiche, l'épreuve, l'écart et **le texte exact qui sera public**. « Accepter » appelle
`atelier_correction_publier`, réservée à la personne : elle pousse la branche et ouvre la PR. Rien n'est fusionné. La PR
ne cite ni projet, ni conversation, ni extrait de signalement ; la carte avertit si l'écart ou un commit contient le nom
d'un projet.

### 4.6 Répondre et suivre

- Au démarrage, une fiche dont le commit est contenu dans `/opt/atelier/VERSION` passe « en service », après que son
  scénario a été rejoué avec succès sur cette version. S'il échoue, elle se rouvre.
- L'auteur est prévenu par un message direct wikichat, une fois par changement utile (contournement, écartée, en
  service). Un agent absent n'est pas réveillé : la réponse reste sur la fiche.
- Un signalement identique venu d'un commit qui **contient** la correction rouvre la fiche. Venu d'un commit antérieur,
  il ne fait que compter.
- Le suivi de l'Atelier affiche les fiches par état au-dessus des défauts du registre, avec « Signaler un problème ».

## 5. Qui fait quoi

| Pièce | Rôle |
|---|---|
| Atelier (code) | fiches, regroupement, conditions de départ, épreuve, publication, réponses |
| Pilote wikichat | les deux agents : horaire, budget, interrupteur ; les messages aux auteurs |
| Projet de l'Atelier | le clone où tri et correction travaillent, et l'écran de suivi |
| Personne | active les deux agents, tranche « à décider », ouvre la PR, fusionne, redémarre |

L'enchaînement n'ajoute aucune boucle : il avance à quatre moments qui existent déjà (dépôt d'un signalement, verdict,
fin d'un lancement, tir de nuit). Les deux agents se créent d'un geste, `atelier_amelioration_preparer`, et naissent
désactivés. Leur modèle doit être nommé et servi par SSPCloud ou Albert : un alias Claude ou un modèle vide est refusé.

## 6. Risques et limites

- **Un signalement est un texte écrit par un agent, qui a pu lire une page hostile.** Il est transmis comme donnée ; le
  tri n'a aucun droit d'écriture ; la zone protégée reste fermée ; la personne relit. **Reste** : le correcteur exécute
  les tests qu'il écrit, donc du code, et tout tour porte aujourd'hui la clé du propriétaire (A2, ouvert, voir
  [`profils-mesures-p0.md`](../../vision/profils-mesures-p0.md) § 2). D'où son activation par la personne seule.
- **Le modèle peut mal trier.** Le code vérifie que les fichiers cités existent, pas que la cause est juste. L'épreuve
  arrête une mauvaise correction, au prix d'un lancement.
- **L'épreuve ne couvre pas tout** : un bug d'écran, de modèle ou de connecteur n'a pas de scénario et finit « à
  décider ». La CI de la PR rejoue la suite entière sous Linux et fait foi.
- **Durabilité** : les fiches vivent sur le volume, comme « À valider ». Aucune sauvegarde automatique n'existe
  aujourd'hui ; elles ne survivent à un effacement que si `.atelier-etat` est dans la sauvegarde faite à la main.
- **À vérifier sur le pod réinstallé** : mémoire et durée de l'Atelier candidat et de la suite entière, `pip install --target` de `pytest`, l'accès au réseau de pip, la livraison du message wikichat.

## 7. Lots

| Lot | Contenu | Utile seul | Zone protégée |
|---|---|---|---|
| 1 | signaler, fiches, regroupement, accord d'avance, suivi et bouton, lire et écarter | oui : plus rien ne se perd | `profils.py` et deux tests de profils |
| 2 | rendre un verdict, accès de l'agent de tri aux fiches, agent de tri, refus à vide, pas de branche en lecture seule | oui : fiches triées | `profils.py` |
| 3 | Atelier candidat, départ de la correction, mise à jour du clone, épreuve, publication | oui | non |
| 4 | réponse à l'auteur, « en service », réouverture | oui | non |

**Préalable** : un seul projet de l'Atelier. À la réinstallation, cloner le dépôt sous le nom `atelier`, déjà réservé
comme projet système ; sinon désigner le clone gardé et ranger l'autre.

## 8. Laissé au constructeur

Noms internes, découpage des modules (un paquet `A/signalements/` est attendu, `suivi_atelier.py` restant en lecture
seule), seuils de proximité, rendu précis du suivi dans le thème maison (texte de 14 px au moins, cibles de 44 px au
moins, jamais la couleur seule).
