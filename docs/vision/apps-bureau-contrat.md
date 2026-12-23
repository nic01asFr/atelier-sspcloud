# Applications de bureau par projet — le contrat

Ce que l'Atelier attend d'un service de bureau (Blender, QGIS, n8n) qui veut
travailler projet par projet. Le pourquoi est dans `apps-bureau-standard.md`.
Un connecteur qui ne déclare rien de ce qui suit garde le comportement
d'aujourd'hui, sans changement.

## 1. La déclaration, dans l'entrée du pool

Sous la clé `atelier` de l'entrée (elle n'est jamais écrite dans un `.mcp.json`) :

```json
"atelier": {
  "projets": {
    "amont": "http://blender-remote-mcp:8100",
    "echange": "/v1/projets/{slug}/fichiers",
    "lourds_au_dela_mo": 50,
    "jeton": {"depuis": "entete:Authorization", "pose": "entete:Authorization"}
  },
  "vues": [
    {"nom": "bureau", "genre": "bureau", "amont": "http://blender-remote-mcp:6080", "par_projet": true}
  ]
}
```

- `amont` : adresse interne du namespace, jamais ce pod. Mêmes règles que pour les vues.
- `echange` : chemin chez l'amont, avec `{slug}` une seule fois.
- `lourds_au_dela_mo` : 50 par défaut. Un fichier plus gros n'est rapatrié que sur demande nominative.
- `jeton` : où l'Atelier prend le jeton du connecteur et où il le pose. La valeur n'est jamais écrite.
- `par_projet: true` sur une vue : le service sert un bureau par projet.

## 2. Le projet sur chaque requête MCP

Dans un projet, l'Atelier ajoute `X-Atelier-Projet: <slug>` à chaque requête MCP
vers un connecteur déclarant. Le service travaille alors dans `/projets/<slug>/`.

## 3. L'échange de fichiers

Chemins relatifs au dossier du projet chez le service, `/` comme séparateur,
ni `..`, ni chemin absolu, ni nom vide.

| Requête | Réponse |
|---|---|
| `GET {echange}` | `{"fichiers": [{"chemin": "...", "taille": 123, "sha256": "..."}]}` |
| `GET {echange}/{chemin}` | le contenu, en flux |
| `PUT {echange}/{chemin}` | écrit en flux ; le service vérifie l'en-tête `X-Sha256` |

Le jeton du connecteur authentifie chaque requête.

`GET {echange}` enregistre d'abord le document ouvert du projet, s'il a changé.
Avec `?enregistrer=non`, le service rend la liste des fichiers déjà sur son
disque, sans solliciter l'application : l'Atelier s'en sert pendant un tour,
quand un script peut l'occuper. Un service qui ne connaît pas ce paramètre
l'ignore.

## 4. Où vont les fichiers côté Atelier

- Rapatriés dans `<dossier du projet>/apps/<connecteur>/`, et nulle part ailleurs.
- Ce dossier est un **miroir** : le service gagne. Une modification locale y est écrasée au rapatriement suivant.
- Pour donner un fichier au service, l'agent le **dépose** (commande `atelier_app_deposer`).
- `apps/` est ajouté au `.gitignore` du projet au premier rapatriement (choix provisoire).
- Synchronisation, à trois moments :
  - **pendant le tour**, après chaque outil du connecteur : un hook `PostToolUse` (`apps/apres_outil.py`) recopie
    les images et les fichiers jusqu'à 10 Mo, puis donne à l'agent le chemin de ceux qui ont changé. L'agent
    reprend une fois la copie faite, sous-agents compris ; un service en panne ne retient pas le tour ;
  - à la fin de chaque tour, en arrière-plan, pour tout le reste ;
  - sur demande (`atelier_app_rapatrier`).
- Le service ne voit jamais le volume de l'Atelier : il ne reçoit que ce que l'Atelier lui dépose.

## 5. Le bureau du projet

L'Atelier relaie `/_services/<c>/<vue>/p/<slug>/…` vers `/projets/<slug>/…` chez l'amont.
Le panneau ouvre le bureau du projet de la conversation.

Un service à instance unique (Blender aujourd'hui) garde un bureau commun et ouvre
la scène du projet : quand le bureau s'ouvre depuis une conversation d'un projet,
l'Atelier appelle `POST <amont>/v1/projets/{slug}/ouvrir` (l'adresse de l'échange,
`/fichiers` remplacé par `/ouvrir`), avec le jeton de l'échange.

- `200` : la scène du projet est ouverte ; le bureau commun la montre.
- `409` avec `occupe_par` et `reessayer_dans_s` : un autre projet a la main. Rien
  n'a changé ; la personne en est prévenue et peut ouvrir le bureau quand même.
- Le service enregistre la scène quittée avant toute bascule et n'écrase jamais
  le travail d'un autre projet (côté Blender : `src/scene_projet.py`).
