# La version Atelier de wikichat

Wikichat est une brique de base de l'Atelier, mais **un autre dépôt** (`nic01asFr/Wikichat`), que l'image épingle sur un commit
(`deploy/Dockerfile`, `WIKICHAT_REF`, aujourd'hui `818e940`). Ce dossier garde les changements propres à l'Atelier sous forme de
patch, **tant que le dépôt de la version Atelier n'existe pas**.

| Fichier | Contenu |
|---|---|
| `0001-version-atelier-d86-d87-d88.patch` | D-86 (`fire_trigger` refuse un trigger désactivé), D-87 (les deux orthographes de l'en-tête de projet), D-88 (`CLAUDE.md` à jour), avec leurs tests |

Le détail des changements, et **ce que cette version ne ferme pas**, est dans `docs/atelier-coherence.md` §15 du patch
(voir aussi `docs/vision/registre-des-defauts.md`, D-86 à D-88).

## Ce qui a été vérifié

Sur un clone du commit `818e940`, avec le patch appliqué (`git am`) : `npm run test:profils` (16), `test:lot-w` (19), `test:lancement` (47),
`test:hooks` (16), `test:memoire` (18), et `npm test` de bout en bout contre un serveur isolé (36 vérifications, 0 échec). Les deux tests de
défaut **échouaient** avant la correction. Non essayé sur le pod.

## Créer la version Atelier (un geste, de votre côté)

Cette session n'a pas pu créer de dépôt public sous votre compte (refus du contrôle de permissions). Deux façons :

**A. Une branche dans le dépôt existant** (le plus simple, aucun nouveau dépôt) :

```bash
git clone https://github.com/nic01asFr/wikichat && cd wikichat
git checkout -b atelier 818e940
git am /chemin/vers/deploy/wikichat-atelier/0001-version-atelier-d86-d87-d88.patch
git push -u origin atelier
```

**B. Un dépôt séparé** (`nic01asFr/wikichat-atelier`) : le créer sur GitHub, puis le même `git am`, et
`git push -u <nouveau-dépôt> atelier:main`.

## L'utiliser dans l'image

Le `Dockerfile` accepte déjà `--build-arg WIKICHAT_DEPOT=<url>` et `--build-arg WIKICHAT_REF=<sha>`. Ne changez la valeur par défaut
qu'après un essai sur le pod : le fichier `deploy/Dockerfile` est en zone protégée (`zones.json`), donc relu par la personne.
