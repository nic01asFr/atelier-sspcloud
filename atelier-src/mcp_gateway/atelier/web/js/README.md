# Atelier Hub — frontend JS

Structure modulaire (ES modules, sans bundler).

```
js/
  app.js                 # bootstrap, wiring
  api.js                 # HTTP / SSE
  state.js               # état pur + helpers kind/view
  core/
    dom.js               # $, showBanner
    router.js            # ?view=&slug=&session=
  ui/
    context-menu.js
    modal.js             # modales formulaire ; `showWhen: {name, value|values}` montre ou masque un champ selon la valeur d'un autre
    executions.js        # libellés, liste et chronologie des exécutions de compositions
    cartes-de-pause.js   # une carte par type de pause (question, approbation, attente, pod, agent, fille)
    file-du-gpu.js       # la file d'attente du GPU
    engagements.js       # la fenêtre des engagements à confirmer
    tool-variant.js      # la modale « Personnaliser un outil » : un mode par paramètre (exposé, fixé, caché), le corps envoyé au serveur
    variante-fiche.js    # la fiche d'une variante (tableau des paramètres), la pastille et le bandeau « obsolète », « Reconfirmer »
    zone-executions.js   # la zone « Exécutions » : bandeau, filtres, état de la veille, focus
    empreinte-lecture.js # signature d'une lecture, sans les champs qui bougent seuls (évite de redessiner)
    compositeur/         # le compositeur : définition, références, conditions, formulaires par type d'étape,
                         # vérification en direct, essai d'une étape (voir views/composition-builder.js)
  voix/
    son.js               # le micro et la lecture : un seul AudioContext, né dans le clic
    capture.worklet.js   # le micro en trames de 32 ms, 16 kHz
    lecture.worklet.js   # la voix, jouée et vidée par génération
    cadence.js           # changer de fréquence, PCM 16 bits
    dictee.js            # écrire dans un champ ce qu'on dicte, sans défaire ce que la personne y écrit
    liaison.js           # une conversation ou une dictée avec le service (contrat voix/1), reprises
  services/
    catalog.js           # refresh projects/sessions/mcp
    veille-executions.js # relecture des exécutions affichées (4 s / 15 s), minuterie injectable
    vscode.js            # handoff VS Code
  views/
    shell.js             # login/hub, onglets, dispatch
    code-tree.js         # arbre projets code
    code-chat.js         # thread + composer + barre session
    bande-voix.js        # la bande de voix, à la place du composeur pendant qu'on parle
    dictee.js            # la dictée dans le composeur : son bouton, son état, le provisoire souligné
    appels.js            # « Appels » dans Réglages, et « Appeler l'Assistant » dans l'en-tête ; le numéro reste dans le navigateur
    connectors.js        # liste MCP
    agent.js             # profils gateway (M6/M7)
  controllers/
    auth.js
    projects.js
    sessions.js
    chat.js
    voix.js              # « Parler » et « Dicter » : un seul micro à la fois, éteint dès qu'on quitte la conversation
    connectors.js
    agent.js
```

## Vues shell

| `?view=` | Rôle |
|----------|------|
| `code` (défaut) | Projets `kind=code`, chat Claude Code |
| `assistant` | Le fil de l'Assistant, dans l'écran des conversations (`views/assistant.js`, `state.espace`) ; cartes d'action « Voir », « Annuler », « Oui » (`views/assistant-cartes.js`) |
| `connecteurs` | Admin pool MCP (niveau 1 — catalogue, perso, compositions) |
| `agent` | Tout ce qui agit seul : agents planifiés (pilote), gardiens (`views/gardiens.js`), tâches automatiques |
| `a-valider` | La file unique « À valider » (`views/a-valider.js`, `controllers/validation.js`) ; badge dans la navigation |
| `journal` | Le journal unique en phrases, filtres projet, acteur, source (`views/journal.js`) |

## MCP (trois niveaux)

| Niveau | UI | Persistance |
|--------|-----|-------------|
| 1 — Pool | onglet Connecteurs | `~/work/mcp/` (gateway) |
| 2 — Binding | `.mcp.json` projet ou sous-dossier assistant | fichiers git / repo mémoire |
| 3 — Conversation | composer `+` (Code / Assistant) | `mcp_overlay` session (API, pas git) |

Références : `docs/archives/mcp/atelier-mcp-unified.md`, `docs/archives/mcp/atelier-wikichat-alignment.md` (§11.2 mobile).

## Responsive mobile

La bascule liste ↔ détail est en place, contrairement à ce que ce fichier
annonçait. Vérifié à 501 px : la vue prend `shell-mode-detail`, la barre
latérale se replie à zéro, le panneau principal occupe toute la largeur, sans
débordement horizontal ; le bouton « ← Liste » ramène en `shell-mode-list`, où
c'est l'inverse.

Reste desktop-first : le composeur, les popovers et les onglets
d'administration. Cible d'ensemble : `docs/archives/mcp/atelier-wikichat-alignment.md`
§11.2 et §13.3.

**PJ** : upload → `cwd/.atelier/uploads/` ; le message harness utilise la syntaxe native Claude Code `@chemin/relatif` (pas d’inline custom).
