# La voix dans l'Atelier : ce qui reste de l'étude

Étude du 26/09/2026 (STT et TTS), **remplacée pour l'essentiel** : la voix existe. Le service est dans le dossier
[`voix/`](../../voix) (chart `charts/voix`) ; ce qu'il fait, ses routes dans l'Atelier, ses mesures et ce qui n'est pas vérifié
sont dans [`fonctionnalites.md`](../fonctionnalites.md) §15, l'installation dans [`installer.md`](../installer.md). Cette page ne
garde que ce qui n'est pas construit. L'étude entière se lit dans l'historique git de ce fichier.

## Ce qui a été retenu, et ce qui a changé

| L'étude proposait | Ce qui est construit |
|---|---|
| le son passe par l'origine de l'Atelier (`/v1/voix/…`), avec sa garde et son relais ; le jeton du service reste côté serveur | pareil |
| tout sur processeur, une conversation vocale à la fois | pareil |
| la voix est un projet système de l'Atelier, lancé par son superviseur | un service à part, installé par son propre chart |
| faster-whisper et Kokoro | Nemotron, Parakeet et Pocket TTS |
| le service transcrit et synthétise, l'Atelier mène la conversation | le service mène la conversation ; l'Atelier relaie, et lui ouvre l'accès à une seule conversation |

D'autres documents citent encore les lots et les décisions de l'étude par leur numéro :

| Numéro | Ce qu'il est devenu |
|---|---|
| V0 (brique système), V1 (routes) | remplacés par le service à part et le relais `/v1/voix` |
| V2 (dicter), V4 (parler) | le service et le relais les portent ; les boutons de la page arrivent à part |
| V3 (écouter une réponse), V5 (outils des agents), V6 (plus tard) | pas construits, ci-dessous |
| V-1 (statut), V-2 (où vit le code) | tranchées autrement : un service à part, dans ce dépôt |
| V-3 (chemin du son), V-8 (pas de carte graphique) | retenues |
| V-5 (ordre), V-6 (ressources) | dépassées : dicter et parler arrivent ensemble, et les ressources sont celles du chart |
| V-4 (outils des agents), V-7 (Web Speech), V-9 (visio) | encore à prendre, à la fin de cette page |

## Ce qui n'est pas construit

### Écouter une réponse

- **Contenu** : action « Écouter » sur un message ; découpage en phrases (fonction pure) ; synthèse de la phrase suivante pendant la lecture ; « Arrêter » ; réglage
  « Lire les réponses de l'Assistant » (lecture au fil du tour, même découpage sur les
  `text_delta` reçus par la page).
- **Fichiers** : `services/voix.js`, `views/code-chat.js` (`renderMessageActions`),
  `ui_settings.py` (deux réglages).
- **Tests** : découpage (ponctuation, virgule au-delà de 60 caractères, blocs de code et
  Markdown écartés, nombres et abréviations) ; file de lecture et arrêt net.
- **Fini** : la première phrase d'une réponse se fait entendre moins de 1 s après le clic,
  mesuré.

### Les outils vocaux des agents

- **Contenu** : famille `voix` du serveur `atelier`, profil `code` : `atelier_voix_transcrire`
  et `atelier_voix_synthetiser`, bornés au projet, classe `reversible`, plafonds ; retrait de
  `voice` des `.mcp.json` et de `.atelier/env.json` ; ni port 18920 ni `VOICE_TOKEN` nulle part.
- **Fichiers** : `outils_conversation.py` (ou le module des outils de création du profil
  `code`), `commandes/` (définitions). L'entrée `voice` n'est pas un connecteur du pool : c'est
  une déclaration propre au `.mcp.json` du projet, que `mcp_sync._binding_du_dossier` conserve ;
  elle se retire dans le projet système, avec `.atelier/env.json`.
- **Tests** : un chemin hors du projet est refusé ; aucun contenu audio dans le résultat d'outil
  (un chemin et une durée seulement) ; plafonds ; le vérificateur de cohérence voit la même
  famille sur les trois surfaces.
- **Fini** : un agent code transcrit un enregistrement de son projet ; le vérificateur ne voit
  plus `voice` dans aucun `.mcp.json`.
- **Dépend de** : la décision ci-dessous sur ces outils.

### Plus tard

- Créations qui parlent : capacité `voix:dire` par jeton de capacité, quand il existera.
- Onglet Visio d'`assistant-role.md` (A5), sur l'échange vocal et le panneau.

## Visio et flux

**Réaliste maintenant, et déjà couvert** : ce que `assistant-role.md` appelle « Visio » n'est pas
une visioconférence. C'est une conversation vocale pendant laquelle le panneau montre la
vue dont parle l'Assistant, qui est déjà diffusée : écran du navigateur en JPEG (`ecran.py`),
bureaux noVNC, créations. Aucune caméra, aucun serveur média. Le lot A5 d'`assistant-role.md`
(onglet Visio, sous-titres sur la vignette, désignation d'une zone) se construit sur l'échange vocal et sur le
panneau, sans rien d'autre.

**Plus tard, sous condition** :

- **Plusieurs personnes dans la même conversation vocale** (deux collègues, par exemple) : le même
  WebSocket, un par participant, et un mélange côté Atelier. Suppose d'abord des invités
  (`passerelle-auth`).
- **Visioconférence avec image** (WebRTC, LiveKit, Jitsi) : il faut de l'UDP, ou un TURN en TLS
  sur le port 443 avec un passage direct, qu'un Ingress HTTP n'offre pas. Il faudrait un service
  Onyxia dédié avec un réseau que le namespace ne donne pas aujourd'hui (à confirmer avec
  l'équipe SSPCloud). Un service externe (webconf de l'État, par exemple) ferait sortir le son de
  SSPCloud : exclu par la consigne.

**À ne pas faire maintenant** : ouvrir un port, installer un serveur média ou un TURN,
reprendre `VOICE-AGENT-ARCHITECTURE.md` ou le pipeline abandonné
`atelier-src/mcp_gateway/atelier/voice/` du pod. Le besoin est écrit ici : protocole WebRTC,
débit de 50 à 100 kbit/s par flux audio Opus, latence visée sous 300 ms de bout en bout pour le
son, participants humains authentifiés par l'Atelier.

## Décisions qui restent à prendre

| Question | Recommandation de l'étude |
|---|---|
| Outils vocaux des agents | retirer `dire` et `ecouter` des agents ; famille `voix` sur fichiers du projet pour le profil `code` ; aucun outil vocal pour l'Assistant, dont la voix est un canal |
| API Web Speech du navigateur | interdite (le son partirait chez un tiers) ; règle à ajouter au socle |
| Visio | rien de WebRTC ; « Visio » veut dire voix et panneau ; visioconférence à plusieurs hors de portée tant que l'espace n'a pas d'UDP |
