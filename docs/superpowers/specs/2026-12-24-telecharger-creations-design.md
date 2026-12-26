# Télécharger une création depuis le panneau

Approuvé par Nicolas le 24/12/2026. Petit changement : la conception et le plan tiennent dans cette note.

## Pourquoi

Le panneau montre une création, la recharge, la détache, mais ne la donne pas. Pour la garder ou l'envoyer, il
fallait VS Code ou un agent.

## Ce que voit la personne

- Un bouton « Télécharger » dans la barre de l'onglet (entre « Recharger » et « Détacher ») et sur la fiche du
  catalogue.
- Un seul fichier : il est donné tel quel, au nom de la création (`rapport.html`). Plusieurs : `rapport.zip`, tout sous
  un dossier `rapport/`.
- Les fichiers d'origine, sans conversion.
- Pas de bouton sur une création « serveur » ou au manifeste invalide, ni sur un bureau, le navigateur, « Agents ».
- Un échec se dit : sur la fiche, ou dans la note du panneau.

## Règles

- Écartés : noms cachés (`.auteur`, `.corpus`, `.git`), `node_modules`, `__pycache__`, `artefact.json`, écritures en
  cours (`*.en-cours`), liens symboliques, tout ce qui n'est pas un fichier ordinaire.
- `server.js`, que l'index masque, est gardé : une page peut s'en servir, et l'écarter la casserait sans le dire.
- Session de l'Atelier exigée ; réponse toujours en pièce jointe, `application/octet-stream` ou `application/zip`, avec
  `nosniff` : un HTML d'agent ne s'ouvre jamais dans l'origine de l'Atelier.
- L'archive est un fichier temporaire anonyme, qui disparaît même si le navigateur coupe.

## Approches

1. **L'Atelier prépare le fichier (retenue).** Une route, un clic.
2. Le navigateur assemble l'archive : une requête par fichier et une bibliothèque de plus.
3. La page affichée se donne elle-même : elle est isolée du panneau, et n'a pas accès à ses fichiers d'origine.

## Hors de ce changement

Fichiers posés directement dans `artifacts/` et dossiers au nom refusé (absents du catalogue), partage à d'autres,
export PDF, archive de tout un projet.

## Plan

1. `apps/telechargement.py` : `fichiers_a_donner(dossier) -> list[Path]`, `preparer(racine, nom) -> Telechargement`.
   Route `GET /v1/apps/{slug}/{nom}/telecharger`. Tests : `tests/test_apps_telecharger.py`.
2. `panneau.py` : la vue rendue porte `serveur: bool`, calculé à la lecture et jamais enregistré.
3. `api.js` : `telechargerApp(slug, nom) -> {nom, blob}` ; `ui/telechargement.js` : `enregistrerSurLePoste(fichier)`.
4. Boutons dans `views/applications.js` et `views/panneau.js`, icône `telecharger`. Tests : suites JS.
5. `docs/fonctionnalites.md`, `CHANGELOG.md`, essai dans un vrai navigateur.
