# Installer l'Atelier sur SSPCloud

Un utilisateur SSPCloud lance « Atelier » dans le catalogue Onyxia et obtient
le sien : ses conversations, ses projets, ses connecteurs, sa face VS Code —
sur son propre pod, avec sa propre clé de modèles. Rien à saisir : l'adresse,
la clé du modèle et l'identité git viennent de son profil.

## Par le catalogue Onyxia — le chemin normal

1. **Le profil.** Dans Onyxia, *Mon compte › Assistant IA* : la clé d'API de
   `https://llm.lab.sspcloud.fr` et, si vous voulez, le modèle. *Mon compte ›
   Git* : nom et courriel — ce sont eux qui signeront les commits des projets.
2. **Le catalogue.** Ajoutez, une fois, le dépôt de charts de l'Atelier :
   `https://nic01asfr.github.io/atelier-sspcloud`.
   L'ancienne adresse (`…/main/helm-repo` sur `raw.githubusercontent.com`)
   n'est plus servie depuis le chart 0.3.0 : un catalogue qui la porte
   encore doit passer à celle-ci.
3. **Lancer « Atelier ».** Le formulaire est pré-rempli ; la taille du volume
   (10 Go) et les ressources (2 à 8 Go de mémoire) suffisent d'ordinaire.
4. **Ouvrir.** L'adresse est `https://user-<idep>-atelier.user.lab.sspcloud.fr`.
   La page demande la clé owner, lue dans les notes d'installation du service
   (ou, depuis un terminal du pod, `cat ~/work/.secrets/atelier_owner_key`).
5. Écrivez un premier message : le projet naît avec la conversation.

Ce que le chart pose : un pod à partir de l'image `ghcr.io/nic01asfr/atelier`
(même base que le Jupyter du catalogue, avec node, code-server, wikichat et
l'Atelier déjà dedans ; le navigateur et l'extension Claude Code sont
téléchargés au premier démarrage puis gardés sur le volume), un volume
`~/work` qui survit au service, un Secret pour la clé owner et la clé du modèle, l'ingress
avec les délais longs qu'exigent les flux d'événements, un second ingress pour
l'hôte des applications (`user-<idep>-atelier-apps…`, port 8788 : créations,
bureaux, écran du navigateur ; `apps.enabled`, actif par défaut), et une
NetworkPolicy qui ne laisse entrer que l'ingress. L'ingress n'ajoute aucune
authentification : c'est la clé owner qui garde l'entrée (voir `SECURITY.md`).

Mettre à jour : relancer le service (l'image `latest` est tirée à chaque
démarrage). Le volume garde tout.

## Depuis un terminal, sans le catalogue

Depuis un service Onyxia (Jupyter, VS Code) lancé avec *Kubernetes › accès
depuis le service : oui* et *rôle : edit* :

```bash
curl -fsSL https://nic01asfr.github.io/atelier-sspcloud/install.sh | bash
```

Le script ajoute le dépôt Helm, pose l'adresse
`https://user-<idep>-atelier.user.lab.sspcloud.fr`, reprend l'identité git du
service et, si elle est dans l'environnement, la clé du modèle
(`ATELIER_LLM_API_KEY=... bash install.sh`), puis lance
`helm upgrade --install`. Relancé, il met à jour sans perdre ni la clé owner
ni la clé du modèle. Il finit par les notes d'installation et la clé owner.

À la main, c'est la même chose :

```bash
helm repo add atelier https://nic01asfr.github.io/atelier-sspcloud
helm upgrade --install atelier atelier/atelier \
  --set ingress.hostname=user-<idep>-atelier.user.lab.sspcloud.fr \
  --set-string llm.apiKey=<clé de llm.lab.sspcloud.fr>
```

## Le service voix, en option

Parler à l'Assistant et dicter demandent un service à part, dans le même espace : un pod sans carte graphique (2 à
6 processeurs, 4 à 6 Go de mémoire) et un volume de 5 Go. Son chart n'est pas encore dans le catalogue : il s'installe
depuis ce dépôt, avec l'adresse publique de votre Atelier.

```bash
git clone https://github.com/nic01asFr/atelier-sspcloud && cd atelier-sspcloud
helm upgrade --install voix charts/voix --set atelier.url=https://user-<idep>-atelier.user.lab.sspcloud.fr
```

Il crée le Secret `atelier-voix-acces`, que l'Atelier ne lit qu'à son démarrage. Mettez ensuite l'Atelier à jour (son chart
doit connaître ce Secret), puis redémarrez-le s'il ne l'a pas fait de lui-même :

```bash
kubectl rollout restart statefulset -l app.kubernetes.io/name=atelier
```

Le premier démarrage de la voix télécharge 1,6 Go. **Réglages › Voix** dit où elle en est : non installée, disponible,
occupée ou indisponible ; dans ce dernier cas, le journal de l'Atelier dit pourquoi.

La retirer : `helm uninstall voix`, puis redémarrer l'Atelier de la même façon. Ses modèles partent avec elle, rien d'autre
n'y était gardé. Réinstallée, elle a un nouveau jeton : redémarrez l'Atelier encore une fois.

### Appeler l'Assistant depuis un vrai téléphone, en option

Il faut en plus un téléphone Android dédié, avec sa carte SIM et l'application « Ligne » reliée à votre relais, et les SMS ouverts
([`fonctionnalites.md`](fonctionnalites.md) §6.3). Le téléphone rejoint la voix de l'extérieur : donnez-lui une adresse publique, où
seul `/telephone` répond. Mettez d'abord l'Atelier à jour, chart compris : c'est lui qui lit cette adresse.

```bash
helm upgrade --install voix charts/voix --reset-then-reuse-values \
  --set atelier.url=https://user-<idep>-atelier.user.lab.sspcloud.fr \
  --set telephone.hostname=user-<idep>-voix.user.lab.sspcloud.fr
kubectl rollout restart statefulset -l app.kubernetes.io/name=atelier
```

`--reset-then-reuse-values` (helm 3.14) garde vos réglages et prend les valeurs nouvelles du chart ; `--reuse-values` seul est
refusé, faute de ces valeurs. Si vous avez fixé l'image de la voix (`image.tag`), donnez-en une qui connaît les appels.

Puis, dans **Réglages › Appels** :

1. « Relier le téléphone » donne un lien, montré une seule fois. Collez-le dans l'application « Ligne ». Il contient une clé : ne le
   mettez ni dans une conversation, ni dans un message.
2. « Ouvrir les appels ».
3. Saisissez le numéro du téléphone de l'Atelier. Il reste dans votre navigateur : à refaire sur chaque appareil.

Retirer l'adresse publique : la même commande avec `--set telephone.hostname=`, puis redémarrer l'Atelier.

## Sur un Jupyter du catalogue officiel — le chemin de secours

Pour un pod déjà garni, ou sans le chart :

| Réglage du service *Jupyter python* | Valeur |
|---|---|
| Ressources | 2 CPU, 6 Go de mémoire au moins |
| Volume persistant | activé |
| Réseau → port personnalisé | `8787` — exposé sous `https://user-<idep>-<service>.user.lab.sspcloud.fr` |
| Vault | un chemin contenant `ATELIER_LLM_API_KEY` |
| Init → script personnel | `https://raw.githubusercontent.com/nic01asFr/atelier-sspcloud/main/install/atelier-init.sh` |

Le script est rejoué à chaque démarrage et ne refait que ce qui manque :
node et npm, code-server et l'extension Claude Code, le clone de l'Atelier et
son paquet, wikichat, les secrets, les réglages du CLI, puis les cinq
processus : relais LLM, code-server, wikichat, gardiens et Atelier. Il finit par un bilan et l'endroit où lire la clé owner. Pour le
relancer à la main : `bash ~/work/repos/atelier-sspcloud/install/atelier-init.sh` ;
pour relancer seulement l'Atelier : `~/work/bin/atelier-relancer`.

Ce chemin n'expose que le port 8787 : sans second hôte, il n'y a pas d'hôte des
applications, et « Ouvrir » reste grisé pour les créations et les bureaux.

## Réglages (environnement du pod)

| Variable | Rôle | Défaut |
|---|---|---|
| `ATELIER_LLM_API_KEY` | clé de la passerelle, écrite une fois dans `~/work/.secrets/llm_api_key` | — |
| `ATELIER_OWNER_KEY` | clé owner ; tirée au sort sinon | — |
| `ATELIER_GITHUB_TOKEN` | jeton pour publier un projet sur GitHub ; **sert seulement à poser le fichier `github_token` au premier démarrage** (ensuite, c'est le fichier, changé dans Réglages, qui fait foi ; la variable n'est plus transmise aux agents) | — |
| `ATELIER_GITHUB_OWNER` | compte ou organisation GitHub où publier un projet | — |
| `ATELIER_GARDIENS`, `ATELIER_GARDIENS_PORT` | `0` pour ne pas lancer les gardiens ; port de leur API locale | `1`, `8791` |
| `ATELIER_VOIX_URL`, `ATELIER_VOIX_JETON` | le service voix ; posés par le Secret `atelier-voix-acces` quand il est installé, retirés de l'environnement des agents que l'Atelier lance | — |
| `GIT_USER_NAME`, `GIT_USER_EMAIL` | identité git de la machine, si elle n'en a pas | — |
| `ATELIER_WORK` | le volume | `$HOME/work` |
| `ATELIER_DEPOT`, `ATELIER_BRANCHE` | d'où vient l'Atelier ; vide = déjà dans l'image | ce dépôt, `main` |
| `WIKICHAT_DEPOT`, `ATELIER_SANS_WIKICHAT` | d'où vient wikichat ; `1` pour s'en passer | `github.com/nic01asFr/wikichat`, `0` |
| `ANTHROPIC_BASE_URL` | la passerelle de modèles | `https://llm.lab.sspcloud.fr/api` |
| `ATELIER_RELAIS_LLM_PORT` | port du relais LLM (boucle locale), par qui toutes les surfaces parlent au modèle ; `ATELIER_RELAIS_LLM=0` s'en passe (plus de compaction native) | `8790` |
| `ATELIER_MODELE`, `ATELIER_MODELE_OPUS`, `ATELIER_MODELES_DE_REPLI` | modèle principal, créneau opus, replis (le dernier sert aussi haiku) | `qwen4-35b-moe` ; `qwen4-35b-moe` ; `qwen3-8-27b` |
| `CODE_SERVER_VERSION`, `NODE_VERSION` | versions épinglées | `4.135.0`, `22.23.2` |

### Le compte Claude (abonnement)

Un abonnement Claude se choisit comme source de modèles, conversation par
conversation, à côté de SSPCloud et d'Albert. Le CLI parle alors lui-même à
Anthropic : ni relais, ni clé de SSPCloud. Il lit sa connexion dans un dossier
à part, `~/work/.claude-abonnement`, pour qu'aucun réglage de l'autre source
(adresse du relais, `apiKeyHelper`) ne la masque. La connexion se fait depuis l'Atelier : **Réglages › Compte Claude › Se connecter**.
L'Atelier demande une adresse à Anthropic ; vous l'ouvrez dans votre navigateur,
vous acceptez, puis vous collez ici le code que la page affiche. Le code ne sert
qu'une fois et n'est gardé nulle part ; seule la personne connectée à l'interface
peut le faire (ni la clé du propriétaire, ni un agent). « Déconnecter » efface les
identifiants. (Au terminal, c'est `CLAUDE_CONFIG_DIR=~/work/.claude-abonnement claude login`.)

Les modèles `claude-abonnement-sonnet`, `-opus` et `-haiku` apparaissent alors
dans le sélecteur. Une conversation passe d'un modèle à l'autre, abonnement ou
non, en gardant son historique : ce dossier à part ne porte en propre que la
connexion. Les conversations, les permissions, les crochets, le `CLAUDE.md`, les
skills et les commandes sont ceux de `~/.claude` ; l'adresse du relais, la clé et
le modèle par défaut n'y passent pas.

### Albert API et autres fournisseurs OpenAI

L'API SSPCloud parle le format Anthropic ; Albert, non. Le relais LLM traduit
au passage (requête, réponse, flux, appels d'outils) pour les modèles d'un
fournisseur déclaré. Déposer la clé suffit :

```bash
printf '%s' "<clé Albert>" > ~/work/.secrets/albert_api_key && chmod 600 ~/work/.secrets/albert_api_key
```

Les modèles d'Albert apparaissent alors dans le sélecteur `/model` de Claude
Code (Atelier, VS Code, terminal) et dans le choix du modèle d'un agent, sous
le nom `claude-albert-<modèle>` : Claude Code ne retient que les identifiants
contenant « claude » ou « anthropic », le relais retire le préfixe en
transmettant. Les modèles SSPCloud y figurent aussi (`claude-ssp-<modèle>`). La clé de SSPCloud n'est jamais envoyée à Albert : le
relais utilise la clé du fournisseur. Pas de redémarrage. Un autre fournisseur
au format OpenAI se déclare dans `~/work/.secrets/fournisseurs.json`
(`{"mon-id": {"nom": "…", "base_url": "https://…/v1"}}`, clé dans
`mon-id_api_key`). Pour les modèles dont le fournisseur ne rend pas les appels d'outils en mode
automatique, le relais impose un appel d'outil et reconvertit en texte l'outil
factice `repondre` ; ces réponses arrivent d'un bloc, pas mot à mot. Les
modèles sûrs se listent dans `outils_natifs` (par défaut `gpt-oss-120b`).
Cette voie ne passe pas par les fournisseurs d'Onyxia : leur
clé n'arrive à l'Atelier qu'à l'installation, et un seul modèle avec elle.

**Depuis l'interface** : l'onglet **Réglages** montre SSPCloud, Albert et les fournisseurs déclarés
(adresse, état, modèles), sans jamais afficher une clé (on voit seulement qu'elle est présente). On y
donne la clé d'Albert, et on **ajoute un fournisseur à la main** : un nom, l'adresse de base
(`https://…/v1`) et la clé. « Tester et chercher les modèles » interroge le fournisseur
(`GET <adresse>/models`), garde les modèles de conversation (plongements, voix et reclassement
écartés) et dit pourquoi quand ça ne marche pas : clé refusée, adresse injoignable, pas de liste de
modèles à cette adresse. La clé est écrite dans `<id>_api_key` en 0600, jamais dans
`fournisseurs.json`. Une adresse qui mène au pod ou à son réseau interne est refusée (https
seulement, ni identifiants dans l'adresse, résolution DNS comprise). Seule **la session de la
personne** règle ici : la clé du propriétaire, qu'un agent lit, lit la configuration mais n'écrit
rien. Chaque geste est au journal, sans la clé. Pas de redémarrage : le relais relit les
fournisseurs à chaque appel.

`gemma4-26b-moe` n'est plus proposé à Claude Code (ni créneau opus, ni repli) :
mesuré le 25/09/2026, il échoue dès le premier tour (`'None' has no attribute
'split'`). Un pod installé avant garde son `settings.json` ; l'Atelier l'en
retire à son démarrage (`MODELES_ECARTES`, `write_claude_settings_env`).

Les réglages du service lui-même (`AtelierSettings`, préfixe `ATELIER_`) se
donnent de la même façon : mode de permission par défaut, fenêtre de
compaction, processus gardés, etc.

## Ce que ça ne fait pas

- **Plusieurs personnes sur un même Atelier.** Une clé owner ouvre tout ; c'est
  un pod par personne. Voir `SECURITY.md`.
- **Vos connecteurs.** Un Atelier neuf n'a que ses propres services (dont le
  navigateur des agents, `chrome-devtools-mcp`, déclaré d'office) : les vôtres
  se déclarent dans l'onglet Connecteurs. wikichat tourne sur le pod (`127.0.0.1:3777`) et se
  déclare comme les autres, transport `sse`, adresse `http://127.0.0.1:3777/sse`.
- **La clé du modèle après coup.** Si elle manquait au démarrage, chaque tour
  s'arrête sur « apiKeyHelper script is failing » : renseignez le profil et
  relancez le service, ou écrivez-la dans `~/work/.secrets/llm_api_key`.
