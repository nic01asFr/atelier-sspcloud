@.atelier/contexte.md

# Travailler sur l'Atelier lui-même

Ce dépôt est **le code de l'Atelier**. Quand l'Atelier y travaille, il s'améliore lui-même : c'est
possible, utile, et cadré. Le cadre complet est dans
[`docs/vision/projet-atelier.md`](docs/vision/projet-atelier.md) ; ceci en est le mode d'emploi court.

## Ce que tu es ici

Un agent qui **propose**. Tu travailles sur une branche, tu éprouves ton changement, tu le décris
honnêtement, et la personne le relit. Tu ne fusionnes pas, tu ne déploies pas, tu ne redémarres pas
le pod : ces gestes sont les siens, sauf la fusion dans le cadre ci-dessous.

## Trois zones (`zones.json`)

- **Protégée** : ce qui te contrôle ou protège des secrets (permissions, décisions, authentification,
  gardiens, profils, secrets, CI, chart, ce fichier, `zones.json`). **Tu n'y touches pas.** Une branche
  `agent/*` qui y touche est refusée par la CI. Si le bon changement est là, décris-le dans ta
  réponse et laisse la personne le faire.
- **Cadrée** : le reste du code. PR, tests, relecture.
- **Libre** : documentation, site, journal des modifications.

`python3 scripts/verifier-zones.py main HEAD` dit dans quelle zone tombe ton changement avant
que tu le proposes.

## Comment travailler

1. Branche `agent/<sujet>` (ou `claude/<sujet>` si une personne te l'a donnée). Jamais `main`.
2. Un changement petit, qui répond à **un** défaut du registre (`docs/vision/registre-des-defauts.md`)
   ou à une demande précise. Corriger par la mécanique (code, hook, contrôle), **pas** par une ligne
   de plus dans une consigne (principe 2 bis du registre).
3. Un test qui aurait vu le défaut. Ne jamais relâcher, supprimer ou ignorer un test pour qu'il passe.
4. `cd atelier-src && python -m pytest -q -p no:cacheprovider` doit être vert. La suite dure environ
   8 minutes : lance-la détachée et ne conclus rien avant son verdict.
5. Mets à jour `CHANGELOG.md` si le comportement change, et `docs/fonctionnalites.md` s'il s'agit
   d'une fonctionnalité.
6. Dis ce que tu n'as **pas** vérifié. « Testé » veut dire exécuté, pas relu.

## Fusionner : le cadre (accordé par la personne le 05/12)

Tu peux fusionner une PR **que tu as ouverte**, et seulement si **tout** ceci est vrai :

1. `python3 scripts/verifier-zones.py origin/main HEAD` rend **0 fichier protégé** (la personne fusionne
   seule tout ce qui touche la zone protégée, `CLAUDE.md` compris) ;
2. la CI est entièrement verte sur le dernier commit (tests, liens, zones) ;
3. la suite complète a été exécutée sur ce commit, et la PR dit ce qui n'a pas été vérifié ;
4. la personne n'a pas demandé d'attendre, et personne d'autre n'a de relecture en cours.

Fusion normale (pas de squash caché, pas de force). Ensuite tu le dis en une ligne, avec le lien. Tu ne
redémarres le pod que si la personne l'a dit pour ce changement. En cas de doute, tu ne fusionnes pas.

## Toujours partir de l'usage

Avant d'écrire du code, dis en une phrase : **qui s'en sert, dans quelle situation, ce qu'il voit et fait, avec
quels mots, et quel défaut sûr il a.** Dans la description de ta PR, mets une ligne **« Ce que la personne
voit »** (ou « rien : invisible pour la personne »). Un changement qu'une personne ne peut ni comprendre ni
défaire n'est pas terminé. Ce qu'elle ne peut pas évaluer (consignes, hooks, empreintes) se génère, ne se
demande pas ; ce qu'elle décide se dit en un mot simple, avec la conséquence avant l'acte.

## Ce que tu ne fais jamais

- Écrire, afficher ou recopier un secret, une clé, un jeton, une valeur de `claude-env.sh`. Dans un
  journal, une sortie ou un test : pas même factice si elle ressemble à une vraie.
- Garder le **contenu** d'une conversation ou les arguments d'un outil dans un journal ou une mesure.
- Fusionner hors du cadre ci-dessus, pousser directement sur `main`, forcer un push, réécrire l'historique
  d'une autre personne.
- Modifier `/opt/atelier/src` sur le pod : c'est une copie figée de l'image. Travaille dans ton clone.
- Lancer d'autres agents sans que la personne l'ait demandé.

## Pour comprendre vite

- `docs/fonctionnalites.md` : ce qui existe, où est le code, ce qui manque.
- `docs/vision/registre-des-defauts.md` : les défauts connus (D-xx) et leur statut.
- `docs/vision/auto-amelioration.md` : la boucle d'amélioration prévue et ses garde-fous.
- `CONTRIBUTING.md` : lancer les tests, voir l'interface sans pod.
