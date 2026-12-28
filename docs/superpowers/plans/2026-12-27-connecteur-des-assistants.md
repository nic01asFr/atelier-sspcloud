# Un connecteur réservé aux Assistants : plan

> **Pour les agents :** exécution dans la session (superpowers:executing-plans), test rouge d'abord, une relecture
> indépendante à la fin.

**But :** la personne peut réserver un connecteur (un téléphone, par exemple) à toutes les sessions Assistant et à elles
seules ; elles s'en servent chacune leur tour.

**Principe :** la marque vit dans `_metadata.atelier.reserve` de l'entrée du pool, avec les accords de secrets. Un
connecteur réservé ne sort jamais de la passerelle : ni `.mcp.json`, ni `claude-env.sh`. Chaque appel traverse une garde
posée sur `UpstreamPool.call`, le seul passage vers un connecteur.

**Conception :** `docs/superpowers/specs/2026-12-27-assistants-de-projet-design.md` (les Assistants), complétée par la
décision du 27/12 : « toutes les sessions Assistant, elles seules ; un connecteur, un jeton, un tour de rôle ».

## Règles

- Qui passe : profil `assistant` **et** une conversation nommée. Tout le reste est refusé : agent code, client distant,
  interface, composition reprise par le planificateur.
- Le tour : 120 s après la dernière action, un tour par connecteur. `device_status` ne prend pas le tour. Un appel qui
  échoue le garde ; un service qui répond « occupé par un autre » ne le donne ni ne le prolonge.
- Après un changement de main, l'Assistant qui revient est arrêté une fois, avant d'agir : il doit relire l'état.
- Le journal garde qui, quel connecteur, quel outil, quand. Jamais les arguments ni la réponse.
- Un modèle peut demander la réservation en ajoutant un connecteur. La lever, ou réserver un connecteur existant, revient
  à la personne.
- Aucun fichier de la zone protégée. Aucun nom de service tiers dans le code.

- Une vue du connecteur dans le panneau reste possible : c'est la personne qui l'ouvre. L'échange de fichiers par projet,
  lui, ne l'atteint pas.
- Seul un service distant se réserve : la passerelle ne lance pas les serveurs locaux.

## Limite à dire

La clé de la porte est lisible par tous les agents du pod, et la conversation est un en-tête, pas une preuve. La
réservation est une règle entre agents du même propriétaire, pas une frontière contre un agent malveillant.

## Tâches

1. **Marque et distribution** (`atelier/reserve_assistant.py`, `atelier/gateway_mcp.py`, `atelier/instance_git.py`) :
   `est_reserve(config)`, `avec_reserve(config, bool)` ; `enabled_mcp_servers()` écarte les réservés ;
   `connecteurs_reserves()` ; une réécriture (`upsert`, import) garde la marque ; la sauvegarde les cite avec leur marque.
2. **Garde et tour** (`upstream/pool.py`, `mcp/gateway.py`, `tools_exposure.py`, `atelier/gateway_runtime.py`) :
   `AppelRefuse`, `UpstreamPool.garde`, `motif_de_refus(nom)`, `masque(entree)` ; `TourDeRole`, `GardeDesAssistants`.
   Outils réservés absents de la liste et de la recherche hors Assistant ; refus dit en clair.
3. **Commandes** (`atelier/commandes/connecteurs.py`) : `ajouter(reserve_assistant)`, incompatible avec `projets` ; `choisir` l'explique ; `modifier(reserve_assistant)` pour la personne ; accorder ou renouveler un secret
   reconnecte la passerelle.
4. **Écran** (`fiche-connecteur.js`, `connectors.js`, `accords.js`, `tool-picker.js`, `journal.js`) :
   pastille « Réservé aux Assistants », bouton pour réserver ou rouvrir, retiré du choix d'outils des agents.
5. **Documents** : `CHANGELOG.md`, `docs/fonctionnalites.md`, `docs/vision/profils-acces.md`.

## À surveiller à la relecture

- Un secret accordé avant la réservation a pu être lu par les agents : l'écran doit dire de le renouveler.
- Deux appels simultanés du même Assistant ; un appel plus long que 120 s.
- Une composition lancée par un Assistant, puis reprise plus tard sans lui.
- Une réponse avec une image (capture d'écran) doit passer telle quelle.
- Un connecteur qui change de nom ou de préfixe.
