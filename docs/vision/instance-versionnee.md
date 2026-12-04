# L'Atelier de la personne, versionné

> Demande du 04/12 : gérer l'Atelier de la personne avec git, pour avoir un historique et pouvoir revenir en arrière,
> proprement et de façon structurée. Cela réalise la deuxième couche de `projet-atelier.md` § 3 (« personnalisation d'instance »).

## Qui s'en sert, et ce qu'il voit

La personne ouvre **Réglages**, en bas : « Historique de ma configuration ». Chaque ligne est un changement de son Atelier,
daté, avec ce qui l'a fait (« PUT /v1/meta », « atelier_projet_ranger »…) et ce qu'il touche (affichage, projets, connecteurs,
fournisseurs). « Revenir à cet état » montre ce qui va changer, puis demande son « Oui ». Défaut sûr : l'état actuel est
enregistré avant de revenir, donc revenir se défait.

## Les trois couches, et ce que git garde de chacune

| Couche | Où | Versionnée ? |
|---|---|---|
| **Noyau** (le code de l'Atelier) | le dépôt `atelier-sspcloud` | oui, par ses branches et PR (`projet-atelier.md`) |
| **Instance** (ce que la personne a réglé) | `~/work/instance/`, un dépôt git **local** | **oui, ici** |
| **Projets** (le travail de la personne) | chaque projet est déjà un dépôt git | oui, déjà |
| **État** (journal, lancements, conversations) | `~/work/.atelier-etat/`, `sessions/`, `transcripts/` | non : c'est de l'historique en soi, pas une configuration |
| **Secrets** | `~/work/.secrets/` | **jamais** |

## Ce qui entre dans l'instance

| Fichier | Contenu | Se remet par « Revenir » ? |
|---|---|---|
| `reglages/ui.json` | l'affichage | oui |
| `projets/index.json` | les projets : titre, rangé, système, connecteurs choisis | oui (rangé, système) |
| `connecteurs/pool.json` | les connecteurs du pool : nom, transport, jamais un réglage | non : on le relit, on le rejoue par `atelier_connecteur_ajouter` |
| `fournisseurs/fournisseurs.json` | les fournisseurs de modèles : nom, adresse, modèles | non : idem |

Deux protections, parce qu'une clé dans un dépôt est une faute qu'on ne rattrape pas :

1. **Liste blanche** : on n'exporte que des champs nommés, on ne copie jamais un fichier. Un fournisseur donne son nom, son
   adresse et ses modèles ; une clé qui s'y trouverait par erreur n'est pas recopiée.
2. **Contrôle avant chaque commit** : les motifs de jeton de `coherence.py` sont cherchés dans tout ce qui va être écrit. S'il y
   en a un, **rien n'est enregistré** et l'erreur est journalisée sans la valeur.

Le dépôt n'a pas de remote : rien ne part du volume. Le pousser quelque part (une sauvegarde, GitHub) serait un geste séparé de la personne.

## Quand un état est enregistré

- à chaque commande qui n'est pas de lecture et qui réussit (le motif est le nom de la commande) ;
- à chaque route de configuration qui réussit (`/v1/projects`, `/v1/fournisseurs`, `/v1/meta`, `/v1/mcp`) ;
- au démarrage de l'Atelier (l'état de départ) ;
- avant une restauration.

S'il n'y a rien de changé, aucun commit. L'historique ne ralentit jamais le geste : l'écriture se fait après la réponse, et un échec ne
casse rien (il est journalisé). `ATELIER_INSTANCE_GIT=0` le coupe.

## Les commandes

- `atelier_instance_historique` (lecture) : les états, du plus récent au plus ancien.
- `atelier_instance_restaurer` (engageante : aperçu avec la différence, puis « Oui ») ; son inverse est elle-même, vers l'état d'avant.

## Ce que cela ne fait pas encore

- **Les agents planifiés** (le Pilote de wikichat) et leurs budgets ne sont pas dans l'instance : ils vivent chez wikichat, et leur
  export passerait par son API. À ajouter.
- **Les consignes et les profils nommés** (`consignes/socle.md`, profils de `couches-d-un-agent.md`) : le socle est dans le dépôt de
  l'Atelier ; les profils nommés n'existent pas encore.
- **Les connecteurs et les fournisseurs ne se remettent pas d'un clic** : à dessein, parce qu'un accord ou un secret ne doit jamais
  revenir par un fichier.
- **La sauvegarde hors du volume** : le dépôt est sur le même volume que le reste ; si le volume est perdu, l'historique l'est aussi.
  Une sauvegarde par un geste de la personne est la suite naturelle.
- **Vu en navigateur sur un Atelier local à harnais factice**, pas sur le pod.
