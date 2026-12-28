# L'Assistant d'un projet, et les consultations entre Assistants

Statut : à valider par Nicolas. Demandé le 27/12/2026 pendant la conception de la voix (`2026-12-26-service-voix-design.md`), dont ce
travail est indépendant : il sert aussi à l'écrit. Version 2, corrigée après une relecture contre le code (§11).

Marques : **[D]** décidé par Nicolas, **[lu]** lu dans le code de `main` ou dans un document cité, **[P]** proposition, **[V]** à vérifier.
`A/` = `atelier-src/mcp_gateway/atelier/`, `V/` = `docs/vision/`.

## 1. En une phrase

> Un **Assistant de projet** est l'Assistant de l'Atelier, borné à un projet : il en répond, pilote ses agents, et les autres Assistants le
> consultent.

**Pourquoi.** Nicolas veut un point d'entrée par projet, à l'écrit et à la voix, qui garde le fil du projet, et des Assistants capables de se
consulter [D]. Un fil unique mélange les projets ; un agent code est occupé quand il travaille et n'a pas les commandes de l'Atelier.

**C'est réussi quand** : « passe-moi Reconstitution » mène à un interlocuteur qui connaît le projet ; une question sur deux projets reçoit
une réponse des deux ; à tout moment, Nicolas sait qui a demandé quoi à qui.

**Ce serait raté si** : un Assistant gagnait un droit en passant par un autre ; deux Assistants se relançaient sans fin ; un accord de Nicolas
était déduit d'un message d'agent ; l'état d'un projet se trouvait écrit à deux endroits.

**Hors de ce travail** : invités, budget par personne, code de wikichat, capacité courte par conversation (`V/acteurs-et-acces.md` §8).

## 2. Sa place dans le modèle existant

`V/profils-et-espace-atelier.md` §5 [lu] sépare la nature de session, l'espace et le profil. L'Assistant de projet est une combinaison de ces
trois, pas une quatrième notion :

| | Nature de session | Espace | Ce qu'il reçoit |
|---|---|---|---|
| Assistant général | Assistant | tout l'Atelier | inchangé |
| **Assistant de projet** | **Assistant** | **un projet** | **une liste fermée, bornée au projet** |
| Agent code | code | un projet | inchangé |
| Agent lancé | lancé | un projet, sur branche | inchangé |

La règle posée s'applique : **le plus précis ne fait que restreindre.**

## 3. L'Assistant de projet

### Le dossier décide

Aujourd'hui, le serveur déduit le profil d'une conversation de son dossier (`A/commandes/profils.py`) [lu]. On garde ce principe [P] :

```
wikichat-memory/                      CLAUDE.md : le rôle de l'Assistant (existe)
└ assistant/
  ├ sessions/<id>/                    l'Assistant général (existe)
  └ projets/<projet>/
    ├ CLAUDE.md + projet.md           les bornes, la fiche du projet, les lancements (générés avant chaque tour)
    ├ notes.md                        ses engagements
    └ sessions/<id>/                  ses conversations
```

- **Définitif** : une conversation naît dans ce dossier et n'en change pas. Ni rattachement ni détachement, donc rien à contourner ni à
  annuler, et pas de champ de fiche qu'une écriture concurrente effacerait.
- **Le contexte vient tout seul** : Claude Code lit le `CLAUDE.md` du dossier et de ses parents.
- **Une conversation active par projet**, créée à la première demande. En ouvrir une neuve range la précédente.
- **Son nom** dans wikichat : `<projet>-assistant`, par le champ `nom_wikichat`, posé aujourd'hui pour les seuls agents lancés [lu].
- **Une conversation existante** ne se transforme pas. On ouvre l'Assistant du projet, qui peut relire l'ancienne par la mémoire.
- **À l'écran** : « Assistant du projet », première ligne du projet ; dans la vue Assistant, le général d'abord, puis ceux des projets.

### Ce qu'il peut faire

| Geste | Général | De projet |
|---|---|---|
| Voir l'état de tous les projets (carte) | oui | oui |
| Lire les conversations et les fichiers | partout | **son projet** ; ailleurs, il consulte |
| Écrire à un agent, démarrer une création, montrer | partout | son projet |
| Lancer un agent | aperçu, puis « Oui » | son projet : aperçu, puis « Oui », toujours supervisé |
| Connecteurs, réglages, nouveaux projets, agents planifiés | selon la classe | non : il renvoie au général |
| Chercher et lire sur le web | oui | oui, par un connecteur déclaré [V] |
| Onyxia, compositions, autres services de la passerelle | oui, cadré | non : il confie à un agent du projet |
| Pousser, fusionner, partager, installer, supprimer | jamais | jamais |

**Comment c'est tenu** : comme pour le profil `code`, par une **liste fermée** d'outils et un projet imposé par le serveur, pas par une règle ajoutée
à un accès complet. Quand une commande désigne plusieurs objets, chacun doit être du projet ; sans projet établi, c'est un refus. Le pont
wikichat reçoit le profil `code` et ce projet, qui le bornent déjà, sans toucher à wikichat [lu]. Les réglages n'ouvrent en lecture que le projet
et son dossier, en écriture que `notes.md`.

**Niveau de garantie** : le même qu'aujourd'hui pour un agent code. Un cadre solide pour un modèle qui se trompe, pas une barrière contre un agent
malveillant : un appel qui tait sa conversation garde l'accès d'avant les profils (`V/acteurs-et-acces.md` §5). Le fermer relève de la capacité
par conversation, déjà prévue.

### Ce qu'il écrit

`ETAT.md` reste **le seul endroit de l'état du projet** (`A/consignes/socle.md`) [lu]. `notes.md` ne porte que **ses engagements envers la personne** :
demandé, promis, en attente d'elle ; une page. Le général lit la carte pour l'état et ces pages pour les engagements. Aucun Assistant de projet
n'écrit dans les notes d'un autre ni dans celles du général.

## 4. Consulter un autre Assistant

La commande `atelier_demander` est conçue (`V/cadrage-des-agents.md` §2.4, lot B) et pas écrite [lu]. Ce travail en réalise la première forme, la
**consultation** : poser une question à l'Assistant d'un projet et recevoir sa réponse.

**Une consultation est un lancement en lecture seule** [P]. Elle reprend la mécanique des agents lancés (`A/lancements.py`) : fiche gardée sur disque,
durée bornée, arrêt, texte final, fin annoncée à celui qui a demandé.

1. L'Assistant A appelle `atelier_demander(projet, question)`. C'est réversible : aucun « Oui ».
2. L'Atelier ouvre une **conversation à part** dans le dossier de l'Assistant B : même rôle, mêmes notes, même projet. Elle ne se mêle pas au
   fil que Nicolas lit, et n'attend pas que B soit libre.
3. Elle **lit et répond**, rien d'autre : ni écrire à un agent, ni lancer, ni décider, ni consulter à son tour. Un outil hors de cette liste est
   refusé, sans rester en attente de quelqu'un.
4. Sa réponse finale est rangée sur la fiche et remise à A. Sans réponse à temps, A reçoit « pas de réponse ».
5. L'échange est visible des deux côtés, replié, avec le nom de qui demande.

**Pas de boucle possible** : une consultation ne peut pas en ouvrir une autre.

**Plafonds de départ** [P], distincts de ceux des agents pour ne pas prendre leur place : trois à la fois, dix minutes chacune, 24 par jour et par
projet qui demande. Le compte est tenu par projet, pas par conversation.

### Faire faire un travail

Consulter ne fait rien faire. Pour un travail, deux chemins qui existent déjà :

- **Le général confie** : il écrit dans la conversation de l'Assistant du projet (`atelier_envoyer`), qui prépare le lancement, le suit et en rend
  compte. L'Assistant du projet pilote ainsi ses agents sur demande.
- **Un Assistant de projet propose** : le travail souhaité dans un autre projet figure dans sa réponse. Nicolas ou le général le confie. Un projet
  n'en fait donc pas travailler un autre à son insu.

**Et wikichat ?** Il reste le courrier entre agents : un message y attend le prochain tour, sans réveil dans le profil `code` [lu]. Il informe, il ne donne
ni droit ni accord. Un agent code qui a besoin d'un autre projet écrit à `<projet>-assistant`.

## 5. Réfléchir à plusieurs

**Pas de mécanisme de plus** : l'Assistant à qui Nicolas parle consulte jusqu'à trois projets, en deux tours.

1. **Premier tour** : la même question à chacun, sans montrer les réponses des autres.
2. **Second tour** : les réponses réunies, pour corriger ou compléter.
3. **Conclusion** : accords, désaccords, qui fait quoi. Les travaux restent des propositions.

Nicolas peut intervenir entre les tours et tout arrêter. À la voix, le conducteur parle seul et cite les autres.

**Écarté** : le canal libre où chacun répond quand il veut (relances croisées, fin incertaine) ; un Assistant général qui répond pour tous.

## 6. L'accord de la personne, à fermer d'abord

Une commande engageante passe aujourd'hui dès que la personne a envoyé **n'importe quel message** après l'aperçu (`A/commandes/catalogue.py`,
`_accord_manquant`) [lu]. Le défaut existe déjà à l'écrit ; plusieurs Assistants et la voix l'aggravent. Règle nouvelle [P] :

- **Le bouton « Oui »** vaut toujours accord pour son aperçu.
- **Un « oui » écrit** ne vaut que s'il est clair, sans réserve, et qu'un seul aperçu attend dans cette conversation. Sinon, la question revient.
  Un nouvel aperçu écarte ceux auxquels la personne a déjà répondu autre chose ; « attends » après « oui » retire l'accord.
  Quand plusieurs attendent, « oui les deux » ou « oui tous » vaut pour tous, si le nombre dit est le bon : l'usage reste fluide.
  Plan : `docs/superpowers/plans/2026-12-27-accord-clair.md`, demandé par Nicolas le 27/12.
- **Un « oui » dit** suit la même règle et ne vaut que pour **lancer un agent**. Les autres commandes engageantes (connecteur, restauration,
  déploiement, autorisation d'un outil) se valident à l'écran, sauf la courte liste de la note voix, §4.2. Il porte une origine « voix » distincte :
  s'il passait pour l'interface, il ouvrirait aussi les commandes réservées.
- **Un message d'agent** ne vaut jamais accord.
- **L'aperçu remonte là où Nicolas parle**, avec le nom du projet. Confirmé, l'agent lancé garde pour lanceur l'Assistant qui l'a proposé
  (`confirmer`) [lu].

## 7. Ce que cela change dans les documents de référence

| Règle actuelle | Devient |
|---|---|
| « Sans second fil » (`assistant-role.md` §3.4) | un fil général et un par projet, même Assistant [D] |
| « Aucun accord à l'oral » (A-8 ; `assistant-role.md` §3.9 ; consigne dans `A/assistant.py`) | accord oral dans le cadre du §6 et de la note voix, §4.2 [D] |
| « Le suivi ne réveille pas l'Assistant » (`assistant-role.md` §3.5) | document en retard : la fin d'un agent supervisé réveille son lanceur [lu] |
| « Pour un autre projet, écris à ses agents par wikichat » (`socle.md`, message du profil `code`) | « à son Assistant, `<projet>-assistant` » |
| Assistant « sans projet à lui » (`acteurs-et-acces.md` §1) | général, ou borné à un projet |

**Inchangé** : un « Oui » par lancement (A-4) ; il refuse seul, n'accepte jamais seul (A-5) ; il n'écrit que dans ses notes (A-6) ; une seule file « À
valider » (S3) ; les mots de l'écran (S2) ; l'état à l'Atelier, la coordination à wikichat (S5). Reporté dans `decisions.md` à l'approbation.

## 8. Approches

| | Pour | Contre |
|---|---|---|
| 1. Un seul Assistant | rien à construire | les projets se mélangent ; ne répond pas à la demande |
| **2. L'Assistant borné à un projet, par son dossier (retenue)** | entre dans le modèle de décembre ; réutilise la liste fermée, les lancements, wikichat | une liste d'outils de plus à tenir |
| 3. Le même, par un champ sur la fiche | on peut rattacher et détacher | un Assistant peut se détacher en « annulant » ; un champ perdu rend tous les droits |
| 4. Un nouveau type « chef de projet » | nom parlant | quatrième nature, à répéter partout |
| 5. Une conversation d'agent code promue | rien à créer | occupée quand elle travaille ; il faudrait élargir ses droits |

## 9. Les lots

| Lot | Contenu | Ce que Nicolas voit |
|---|---|---|
| **AP0** | l'accord clair (§6), à l'écrit | « Oui » demandé à nouveau quand sa réponse est ambiguë |
| **AP1** | l'Assistant de projet : dossier, liste fermée, contexte, nom, place à l'écran | « Assistant du projet » |
| **AP2** | la consultation d'un projet | « Reconstitution répond… » |
| **AP3** | plusieurs projets, deux tours | une question posée à plusieurs projets |

**Avec la voix** : le lot voix 1 a besoin d'AP0, et d'AP1 pour parler à un projet ; sans AP1, « Parler » mène au général. AP2 et AP3 avancent à part.

**Relecture par Nicolas** : AP0, AP1 et AP2 touchent des fichiers protégés (`assistant.py`, `profils.py`, `messages_humains.py`, `mcp_endpoint.py`, et selon
le découpage `harness.py`, `socle.md`). Ce sont des branches de personne, pas d'agent.

## 10. Comment on saura que ça marche

- **AP0** : après un aperçu, « attends », « oui mais pas maintenant » ou une autre question ne lancent rien ; « oui, vas-y » lance ; deux aperçus en
  attente font reposer la question.
- **AP1** : depuis un Assistant de projet, le serveur refuse d'écrire à un agent d'un autre projet, d'y lancer, d'ajouter un connecteur, d'appeler la
  passerelle, de lire un fichier d'un autre projet et d'écrire dans d'autres notes. Une commande à deux projets est refusée si l'un n'est pas le
  sien. Le général n'a rien perdu.
- **AP2** : une consultation reçoit sa réponse pendant que Nicolas parle à l'Assistant consulté, et sa fiche survit à un redémarrage. Elle ne peut rien
  modifier ni consulter à son tour. Un « oui » dans sa réponse ne lance rien.
- **AP3** : trois projets, deux tours, une conclusion qui cite chacun ; « Arrêter » au milieu arrête tout.
- **Avec Nicolas** : une vraie question sur deux de ses projets, à l'écrit puis à la voix.

## 11. Décisions

**Prises par Nicolas le 27/12** : l'interlocuteur est toujours un Assistant ; chaque projet peut avoir le sien ; les Assistants se consultent ;
l'Assistant de projet n'agit que dans son projet.

**À confirmer en validant cette note** : il ne lit en détail que son projet (il voit l'état des autres et les consulte) ; il est attaché à son
projet pour de bon ; une consultation ne fait rien faire ; l'ordre des lots.

**Ce que la relecture a changé** : le dossier remplace le champ de fiche ; une liste fermée remplace une règle au catalogue ; une conversation à part
remplace le tour dans le fil de l'Assistant consulté ; l'accord clair devient un lot, et le premier.

**Laissées à qui construit** : nom des commandes et fichiers, forme exacte de la liste fermée, partage de code avec les lancements.
