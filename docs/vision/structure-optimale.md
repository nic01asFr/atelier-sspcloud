# Structure optimale : ce qu'il reste à ranger, pas à inventer

> Étude du 03/12. Elle ne définit aucun rôle nouveau : les documents (`architecture-transverse.md`,
> `organisation-cible.md`, `plan-de-finition.md`, `profils-acces.md`) posent déjà l'essentiel.
> Elle mesure l'écart entre cette structure et le code, et propose l'ordre pour le combler.
> Sources : trois lectures, documents d'architecture, passerelle et identité, recouvrements avec
> wikichat (818e940). `[lu]` = vu dans le fichier ; `[déduit]` = interprétation ; `[non vérifié]`.

## 1. Les trois briques tiennent dans les « deux maisons » déjà décidées

Les documents posent deux maisons (S5, `architecture-transverse.md` §0) :

- **L'Atelier** : l'état opérationnel et l'autorité d'exécution. Il contient deux de nos trois briques :
  le **harnais** (`harness.py`, relais LLM, lancements) et la **passerelle** (`mcp_endpoint.py`,
  pool, compositions, profils).
- **wikichat** : la connaissance et la coordination (registre et liens des projets, mémoire de la
  personne, Pilote, fils, hooks).

Donc : trois briques, deux maisons, un contrat par API. Rien à renommer. « Harnais » et « passerelle »
ne sont pas des noms de brique dans les documents, seulement de module : on peut garder le vocabulaire
de la conversation sans toucher aux textes.

## 2. Ce que le code impose déjà (frontières confirmées)

| Sujet | Qui fait foi | Écart constaté |
|---|---|---|
| Existence, titre, archivage, chemin d'un projet | l'Atelier (`projects.py`, `.atelier/projet.json`) [lu] | les documents disent « registre = wikichat » ; le code dit l'inverse. **Corriger le document.** |
| Méta de régie, relations, santé | wikichat | wikichat a deux registres : `registry.json` (scan de `$HOME`) et `state.projects` (déclarés). C'est l'origine du « 4 contre 27 » [déduit]. |
| Conversations, tours, transcripts | l'Atelier | — |
| Identité d'un tour (`<slug>-<session[:6]>`) | calculée deux fois (Python et JS) [lu] | une seule règle : l'Atelier décide, wikichat ne sert la formule qu'hors Atelier |
| Mémoire de la personne | stockage chez wikichat, modèle et acceptation chez l'Atelier | rien : frontière déjà propre |
| Agents planifiés | définition dans le Pilote (wikichat), exécution à l'Atelier | mode de permission résolu deux fois ; plafonds tenus des deux côtés ; **repli `claude -p` de wikichat qui contourne profil, mode et plafonds** [lu] |
| « Ce qui attend la personne » | « À valider » (une vue, plusieurs stockages) | trois files côté Atelier/Pilote, déjà unifiées en lecture : rien à faire |
| `~/.claude/settings.json` | trois auteurs (Atelier, wikichat, Claude Code) | fusion rattrapée après coup, sans verrou : un auteur par fichier à décider |
| Secrets | l'Atelier, par référence | chaque agent reçoit l'environnement complet, clé propriétaire comprise [lu `harness.py:655-706`] |

## 3. Le vrai chantier de structure : la colonne vertébrale des accès

Un seul trou conditionne le reste : **une clé propriétaire unique, lisible par tous les agents**.
Avec elle, un agent peut omettre l'en-tête de conversation (donc obtenir « tout »), prendre le profil
d'une autre conversation, ou l'échanger contre une session « personne » (`/auth/cookie`) [lu].

L'ordre que les documents posent, et que le code confirme :

1. **Capacité courte par conversation** (lot 1 étape 3). Point d'émission : `Harness._env` ; vérification :
   `_autoriser` (`mcp_endpoint.py:84`) ; le modèle de jeton signé existe déjà (`artifacts.py`, `push.py`).
   La charge porte session, projet, profil, échéance ; `profil_effectif` devient une validation.
2. **Environnement en liste blanche** : sans cela, la clé reste lisible et le jeton n'ajoute rien.
3. **Mandataire qui détient les secrets** (lot 2 bis) : la séparation entre agents ne vient pas du jeton seul.
4. **Porte authentifiée côté wikichat** : aujourd'hui loopback sans authentification (`?agent=` n'est pas une preuve).
   Trois points d'entrée à passer sous jeton : le pont, l'entrée SSE du pool, le client Pilote.

Le jeton prouve quelle conversation parle, pas qu'une personne a décidé : un second facteur pour la
session « personne » reste à trancher (A1).

## 4. La version Atelier de wikichat : un « pont » délimité

D'après le tri des fichiers : une vingtaine de fichiers de wikichat sont génériques, une dizaine
spécifiques à l'Atelier, et quelques-uns mixtes. Frontière proposée, sans réécriture :

- **Module « pont Atelier »** : `lanceur-atelier.mjs`, `projet-fichiers.mjs`, `memoire/atelier.mjs`, l'étape Atelier de
  `conversations.mjs`, la partie Atelier de `hooks-serveur.mjs`. Les fichiers mixtes (`tools.mjs`, `lancement.mjs`,
  `sampler.mjs`) reçoivent ces crochets par injection.
- Côté Atelier, le miroir existe déjà par le préfixe `wikichat_*`.
- Les trois correctifs du patch (D-86 : `fire_trigger` sans `enabled`, projet annoncé, etc.) deviennent les premiers
  commits de cette branche. Le repli `claude -p` se coupe par `WIKICHAT_LANCEUR_REPLI=0`, sans code.

## 5. Les extensions (canaux, voix, visio) ont déjà leur place

Rien de structurel à ajouter, seulement des projets système et des prises existantes :

- `atelier-voix` (proposé, décisions V-1 à V-9 de `voix.md`), `atelier-canaux` (alternative non tranchée :
  « Colaig v3 rattaché comme service »), `atelier-gardiens` (décidé).
- Les cinq prises fermées d'une extension (vue, connecteur, compositions, agents, commandes) ; hooks interdits.
- La visio passe par le panneau contextuel de la conversation ; son contenu est de la donnée, pas de la consigne
  (règles de `atelier-par-domaine.md`).
- Dépendances : `atelier-canaux` suppose les lots 1, 2 bis, 3 bis et 3 ter : donc après la colonne vertébrale du §3.

## 6. Ordre proposé

| Étape | Contenu | Zone | Statut |
|---|---|---|---|
| 0 | Protéger `main` ; appliquer le patch wikichat ; couper le repli `claude -p` | réglages GitHub / wikichat | gestes de la personne |
| 1 | Capacité courte + refus de `/auth/cookie` et `/auth/rotate` aux porteurs de conversation | **protégée** (authentification) | à proposer à la personne, pas à faire par un agent |
| 2 | Environnement en liste blanche, puis clé propriétaire retirée des agents | protégée | idem |
| 3 | Un seul calcul d'identité ; un seul auteur de `settings.json` ; un seul résolveur de mode | cadrée | faisable en lots courts |
| 4 | Registre wikichat lu depuis le dossier des projets (fin du scan de `$HOME`) | wikichat | branche Atelier |
| 5 | Porte authentifiée côté wikichat | wikichat | après 1 |
| 6 | Profils nommés, affichage Simple/Standard/Expert, perception de séance | cadrée | `couches-d-un-agent.md` |
| 7 | Voix, canaux, visio | projets système | après 1 à 3 |

Les étapes 1 et 2 touchent la zone protégée : un agent `agent/*` ne peut pas les livrer. Elles se décrivent,
se relisent, et la personne les fait ou les valide explicitement.

## 7. Divergences à corriger dans les documents

- `architecture-transverse.md` §1.3 : « projets = wikichat » ; code : l'Atelier fait foi sur l'existence.
- `organisation-cible.md` (`~/.wikichat` hors volume) contre T23 (réglé au 25/09) : une des deux dates est périmée [à vérifier sur le pod].
- `fonctionnalites.md` : 7 vues listées, 8 onglets dans le code.

## 8. Décisions

Tranchée par la personne (03/12) :

- **`atelier-canaux` est une brique propre** : l'Atelier est autonome et complet. Colaig v3 reste une source
  de contrat et d'adaptateurs, pas un service rattaché. (Reporté dans `atelier-par-domaine.md`,
  `plan-de-finition.md`, `modes-et-personnalisation.md`.)

Déléguées (« le projet et les specs sont assez détaillés ») ; je retiens la lecture la plus prudente, à corriger si elle
ne convient pas :

- **`settings.json`** : un seul auteur, l'Atelier ; wikichat lui demande ses hooks au lieu d'écrire le fichier.
- **Fork de wikichat** : branche `atelier` dans le dépôt existant (patch déjà prêt).
- **Sécurité avant pouvoirs** : les étapes 1 et 2 du §6 passent avant tout nouveau pouvoir donné aux agents.
- **A1 (second facteur)** : reste ouvert ; c'est une décision de sécurité sur la session « personne », que je ne
  prends pas à la place de la personne. Il bloque seulement l'étape 1.
