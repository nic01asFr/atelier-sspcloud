# Journal des modifications

Ce journal suit les étapes du projet plutôt que des versions : le service est
publié en continu (image `ghcr.io/nic01asfr/atelier:latest`, tirée à chaque
démarrage du pod). Depuis la 0.3.0, le service (`/v1/health`), le paquet
Python et le chart Helm portent le même numéro, écrit à un seul endroit
(`atelier-src/mcp_gateway/atelier/__init__.py`) ; jusque-là, seul le chart en
avait un. Chaque étape renvoie au chart qui l'a accompagnée quand il y en a un. Le détail des vagues
est dans [`docs/archives/vision/plan-implementation.md`](docs/archives/vision/plan-implementation.md)
§5 ; celui de chaque fonctionnalité, dans [`docs/fonctionnalites.md`](docs/fonctionnalites.md).

Les dates sont celles de l'intégration dans le dépôt, en 2026.

## Version 0.3.0 : publication (non publiée)

- **Parler à un Assistant** : quand le service voix est installé, un bouton « Parler » apparaît à côté d'« Envoyer ». Une bande
  prend la place de la zone de saisie, dit si la voix écoute, réfléchit ou parle, et permet de couper le micro, de la faire
  taire, d'arrêter le travail ou de terminer. La réponse s'écrit dans la conversation, et un accord se donne toujours à l'écran.
  Un travail demandé à la voix ne tourne jamais en mode libre. Dans une conversation de code, le bouton mène à l'Assistant du
  projet. *Essayé dans la page avec une vraie voix, à deux reprises ; pas encore sur un téléphone.*
- **Des réponses plus rapides à la voix** : l'agent répond à une phrase dite sans raisonner, tant qu'il n'a rien à chercher
  (premier mot en 0,4 s au lieu de 4 s avec Qwen 4 ; une question à plusieurs recherches reste longue). La copie des
  conversations (32 s) se fait dès le démarrage de l'Atelier, et n'attend plus la première question. À une demande de liste,
  il dit combien il y en a et en cite trois. Couper une réponse ne fait plus perdre la demande d'accord qui la suivait. *Mesuré avec le vrai agent et des questions écrites ; pas encore à la voix.*
- **À la voix, moins de bruits pris pour des phrases** : les bouts d'anglais qu'un bruit fait lire (« So she », « There's ») ne partent
  plus à l'agent, ni seuls ni collés à la fin de votre phrase, et un « stop » lu « T. » est réécouté. La voix dit « Pardon, je n'ai
  pas compris. » deux fois de suite au plus. Une longue énumération de noms s'arrête au troisième, le reste est à
  l'écran. L'Assistant a sous les yeux les derniers travaux, et un seul nombre de projets actifs. *Écrit d'après un essai à
  vraie voix et rejoué sur ses phrases ; pas encore réessayé à la voix. Une voix en français dans la pièce passe toujours.*
- **Appeler l'Assistant depuis un vrai téléphone** : reliez le téléphone dédié dans Réglages, « Appels », puis appuyez sur « Appeler
  l'Assistant ». Il décroche dans les deux minutes, dit qu'il est une intelligence artificielle, et vous parlez à l'Assistant.
  Une coupure du réseau de 10 s ne met pas fin à l'appel, et rien ne s'accorde au téléphone. Coupé au départ : il
  faut donner une adresse publique au service voix. *Essayé avec un faux téléphone et un faux relais ; jamais encore avec un vrai appel.*
- **Dicter un message** : un bouton « Dicter », dans toute conversation. Ce que vous dites s'écrit dans la zone de saisie ; vous
  relisez, corrigez même pendant la dictée, et envoyez vous-même. *Mêmes limites d'essai que « Parler ».*
- **Le service voix** s'installe à part (dossier `voix/`, chart `voix`, image `atelier-voix`). Il écoute, transcrit et parle en
  français sans carte graphique ; aucun son n'est conservé. Il ne parle qu'à l'Atelier, avec un accès limité à la conversation
  ouverte, qui tombe à la fin de l'échange. L'agent est réveillé dès que le micro s'ouvre, et Réglages › Voix dit l'état du
  service. *Mesuré sur un pod avec un faux agent et une voix de synthèse : le texte arrive 0,7 à 1,3 s après la fin de la
  phrase, pour 0,6 s visé ; le gain du réveil n'est pas mesuré.* Détail : [`docs/fonctionnalites.md`](docs/fonctionnalites.md) §15.
- **Deux réponses à la même demande endormie n'en font plus qu'une** : répondre à l'écran et depuis une notification au même
  moment relançait l'agent deux fois. La première compte, la seconde lit que la demande est déjà réglée. Une
  autorisation affichée dans le fil se ferme aussi sur vos autres écrans ouverts ; une question, ou une demande retirée, y
  reste jusqu'à ce que le fil soit relu. *Essayé en faisant se croiser les deux réponses, avec un faux agent.*
- **Écrire à l'Assistant par SMS** : reliez le téléphone de l'Atelier dans Réglages, « Messages par SMS », puis écrivez à son
  numéro. L'Assistant reçoit le message dans une conversation à part, « Messages du téléphone », et sa réponse vous revient
  par SMS, en 480 caractères au plus et 30 fois par jour au plus. Il ne répond qu'à votre numéro, et un SMS ne vaut jamais
  accord : ce qui demande un « Oui » se confirme à l'écran. Coupé au départ. *Essayé avec un vrai téléphone et un vrai modèle
  (Qwen 4) sur quelques messages ; pas encore téléphone verrouillé longtemps, ni avec un accord à donner.*
- **Des réponses par SMS qui se lisent d'un coup d'œil** : la réponse d'abord, puis trois points au plus, un par ligne, avec une
  ligne vide entre les parties ; les sujets sont nommés au lieu d'être comptés, et les heures sont les vôtres. *Consigne
  essayée avec Qwen 4 ; un petit modèle peut encore s'en écarter.*
- **« Qu'est-ce qui m'attend ? » par SMS : tous les projets, avec leur sujet.** L'Atelier relève lui-même, à chaque message, ce
  qui attend votre réponse (questions d'agents, travaux à accepter, points « À décider » de chaque projet) et le donne à
  l'Assistant, qui n'en citait qu'une partie. *Essayé avec Qwen 4 sur une liste de sept projets.*
- **Par SMS, l'Assistant ne modifie plus rien sans votre accord à l'écran.** Un numéro de téléphone se falsifie : un faux SMS pouvait
  jusqu'ici lui faire écrire à un agent, en lancer un, changer un projet ou se servir d'un connecteur. Il lit toujours vos projets
  et répond seul ; le reste attend votre accord dans l'Atelier. *Essayé avec le vrai Claude Code, un faux téléphone et un faux
  modèle ; pas encore avec un vrai SMS.*

- **Partager une création hors de l'Atelier** : vos agents la tiennent (versions, mises à jour, invitations, retour en
  arrière, journal), et vous répondez « Oui » dans la conversation ou dans le nouvel onglet « Partage » du panneau. Une mise à
  jour qui ne demande rien de plus passe seule, si vous le permettez. Chaque application tourne dans son propre
  pod, sans accès aux autres services. S'installe à part, par le chart `diffusion` ([`docs/vision/diffusion.md`](docs/vision/diffusion.md)).
- **Le connecteur dit la vérité d'un message envoyé en plein travail** : il annonçait « Tour lancé » alors que le message
  avait rejoint le tour en cours, puis perdait la vue de ce tour. Il répond maintenant « en file », garde la vue, et
  montre le moment où l'agent lit le message. La fin d'un tour n'y est plus répétée.
- **L'écran de connexion au design system maison** : une carte, la marque, l'étiquette du champ, et où trouver la clé. Une
  clé refusée se dit en clair et le curseur revient dans le champ. Un Atelier qui redémarre dit qu'il ne répond pas, au
  lieu d'accuser la clé, et une session expirée dit qu'elle a expiré.
- **Un Assistant par projet** : il répond de son projet, en suit et en lance les agents (toujours un aperçu,
  puis votre « Oui »), et garde ses engagements envers vous dans une page de notes. Il ne lit ni les fichiers ni les
  conversations des autres projets, et n'écrit rien dans le sien. Il se sert du téléphone de l'Atelier à son tour, et
  de la recherche web si elle est branchée. Il est la première ligne de son projet, « Assistant du projet », et un bouton
  de sa fiche. *Essayé à l'écran avec un vrai modèle (Qwen 4), sur un seul projet.*
- **La vue Assistant montre aussi ceux des projets** : une recherche par nom ou par sujet, les Assistants ouverts, puis les
  conversations du général. Quand le général trouve le projet dont vous parlez, un bouton « Ouvrir » vous mène à son Assistant ;
  rien ne bascule seul, et le général ne lui transmet pas encore ce qui vient d'être dit.
- **Trouver le bon Assistant** : dites à l'Assistant général « celui qui s'occupe des panoramas », ou un nom mal écrit ; il
  retrouve le projet, et vous demande lequel si deux se ressemblent.
- **Une conversation rangée, ouverte par son adresse, garde son nom et son interlocuteur** : l'Assistant s'y affichait comme
  « Claude », avec des réglages qui ne sont pas les siens.
- **Un agent lancé sans projet n'atteint plus un connecteur réservé** : il naît dans le dossier de l'Assistant et passait
  pour lui. Le téléphone est désormais aux seules sessions Assistant, pas aux agents qu'elles lancent.
- **Une adresse de messagerie par conversation, même pour un nom de projet long** : au-delà de 32 caractères, wikichat
  coupait le nom, et deux conversations d'un même projet pouvaient recevoir le courrier l'une de l'autre.

- **Un connecteur réservé à vos sessions Assistant** : sur sa fiche, onglet « Réglages », « Réserver aux sessions
  Assistant ». Les projets ne le reçoivent plus et son secret ne sort plus de la passerelle. Les sessions Assistant s'en
  servent une à la fois : la main se libère dès que l'une a fini de répondre, ou après deux minutes sans action, et celle
  qui attend vous dit que le service est pris. Le journal dit laquelle s'en est servie, jamais ce qu'elle a saisi ou vu. C'est fait pour un appareil unique,
  comme un téléphone.
- **Un secret accordé sert tout de suite** : la passerelle se reconnecte au service dès que vous accordez ou renouvelez un
  secret, ou au prochain appel si vous changez sa valeur dans Réglages, sans passer par « Actualiser ».

- **Un accord est un vrai « oui »** : quand l'Assistant montre un aperçu, « attends » ou une question ne lance plus rien.
  « Oui », « vas-y » ou « ça me convient » lancent l'action ; « attends » juste après la retient, si elle n'est pas partie.
  Un « non » ferme l'aperçu, et reprendre son message ou cliquer « Arrêter » retire l'accord. Pour plusieurs aperçus : « oui les deux », « oui tous », ou le bouton de chacun. Le bouton « Oui » ne change pas.

- **Un panneau à votre largeur** : la poignée entre le fil et le panneau le règle, à la souris ou au clavier, et l'Atelier
  s'en souvient sur cet appareil. Un bouton l'affiche en pleine largeur. Les gestes de la page tiennent dans la rangée
  des onglets, pour laisser plus de place à la page.
- **« Demander un changement » sur la page affichée** : votre message s'ouvre avec la création déjà citée. Ce que vous
  aviez commencé à écrire reste, et rien ne part sans vous.

- **Un onglet « En cours » dans le panneau** : ce que fait l'agent de la conversation, sans remonter le fil. L'étape et
  sa durée, son plan, les fichiers qu'il écrit (« Montrer » ouvre une création), vos messages en attente, et les accords
  à donner. On l'arrête d'ici. Au repos, l'onglet garde le bilan du dernier tour. Il remplace l'onglet « Agents » :
  l'équipe est en bas. Il n'ouvre jamais le panneau : c'est le bouton « Panneau » qui dit qu'un agent travaille.

- **Télécharger une création depuis le panneau** : un bouton « Télécharger », dans l'onglet et sur la fiche du catalogue,
  enregistre ses fichiers sur votre poste. Un seul fichier est donné tel quel, plusieurs font une archive. Une
  application serveur ne se télécharge pas : son code peut être ailleurs dans le projet.

- **Un agent lancé n'annonce plus un accord que personne ne peut donner** : arrêter, classer ou supprimer la conversation
  d'un agent endormi effaçait sa demande, mais il restait « Attend un accord » pour toujours, sans carte où répondre. Il
  est maintenant arrêté avec elle, et le dit. Ceux qui étaient déjà bloqués se débloquent au démarrage de l'Atelier.
- **L'Assistant accorde à ses agents la lecture de son propre dossier** : il préparait un fichier, lançait un agent pour
  le copier dans un projet, et n'avait pas le droit de l'y autoriser. Il le peut, fichier par fichier, en lecture ;
  écrire hors du projet, déplacer, ou lire ailleurs reste à la personne. Il voit aussi les demandes endormies.

- **Un seul jeton pour un service et sa page** : quand un connecteur propose une vue servie à sa propre adresse, elle
  reprend le jeton qu'on lui a accordé, au lieu d'en demander une copie sous un autre nom. Un autre port ou une
  authentification par mot de passe garde son secret à part. Si le jeton manque, la page dit où le donner.
  Une proposition déjà en attente dans « À valider » suit la même règle : au démarrage, l'ancienne est écartée et la
  bonne prend sa place. L'accepter suffit, sans retoucher la vue ensuite.

- **Les agents d'un projet, dans la liste et sur sa fiche** : un agent déclaré sur un projet a sa ligne sous lui, avec son
  icône et ses propres conversations. « + » ouvre une nouvelle conversation avec lui : vous écrivez votre demande, il la
  reçoit après sa consigne, dans le contexte du projet. Sur la fiche, une carte « Agents » permet aussi de reprendre sa
  dernière conversation. Ses limites (lancements par jour, pause) restent tenues.

- **Une copie tronquée de l'extension Claude Code ne laisse plus l'Atelier sans `claude`** : volume plein, le démarrage
  reprenait bien la version d'avant, mais code-server l'effaçait aussitôt, et aucun tour ne partait. Le démarrage remet le
  registre des extensions d'accord avec les dossiers, et ne garde plus une copie incomplète.

- **Une conversation qui suit son agent sans se perdre** : une réponse finie restait « en réponse » pendant que le
  processus se rangeait (jusqu'à une minute), et un message écrit à ce moment restait « en attente » sans jamais partir.
  La réponse est maintenant finie dès que l'agent le dit, et le rangement se fait à part. Un message écrit pendant que
  l'agent travaille lui parvient entre deux outils, ou ouvre le tour suivant ; il ne se perd plus. « Arrêter » se voit
  au clic et garde le processus de l'agent ; un second clic force l'arrêt. Changer de conversation, recharger la page ou
  perdre le réseau en plein tour reprend le fil où il en était : texte, outil en cours, autorisation et file d'attente.
- **Ouvrir une conversation n'attend plus** : le service relisait ses certificats pour des adresses internes, et se
  figeait pour tout le monde pendant ce temps.

- **Un onglet « Agents » dans le panneau** : quand un agent en fait travailler d'autres, l'onglet montre toute l'équipe,
  ses sous-agents comme les agents qu'il a lancés dans un projet : mission, modèle, état, dernière étape, réponse. Un
  agent qui finit sans répondre, qui échoue ou qui n'écrit plus se voit. Les accords attendus sont en tête, avec qui les
  demande et qui peut répondre, et se donnent sur place. Un agent lancé s'arrête et s'ouvre d'ici.
- **Les paroles d'un sous-agent ne passent plus pour celles de l'agent** : elles s'affichaient dans le fil, et sa
  consigne comme un message de la personne. Elles se lisent maintenant dans son propre fil, depuis l'onglet « En cours ».

- **Une longue conversation n'arrête plus l'Atelier** : la page redemandait un fil de 60 Mo, relu en entier à chaque
  fois ; tout le service se figeait plusieurs secondes, jusqu'à être relancé en plein travail. Le fil part maintenant
  allégé (sans les octets des images, et un résultat d'outil s'arrête à 100 000 caractères, en le disant), et seule sa
  suite est relue. Les WebSockets, dont VS Code, partent sans compression, pour la même raison.

- **Plus de carte « Oui » sans issue** : quand un agent essaie d'autoriser à la place de la personne une action qui
  sort du projet, l'Atelier le lui dit aussitôt, avec la raison. Avant, une carte « Oui » apparaissait, et le « Oui »
  était refusé. Une carte d'autorisation nomme maintenant l'action et sa portée. `which curl` reste une lecture.

- **Un accord donné au moment où l'agent s'endort n'est plus perdu** : sans réponse pendant dix minutes, un tour se met
  en veille ; une réponse tombée dans cette seconde était enregistrée, mais l'agent ne repartait jamais.
- **Interroger un autre modèle marche dès le redémarrage** : `atelier_modele_demander` lit la liste des modèles à la
  source, au lieu d'une liste gardée en mémoire et encore vide.

- **Les agents signalent ce qui ne va pas dans l'Atelier** : un outil qui plante ou une fonction qui manque se signale en
  un appel (`atelier_signaler`), sans accord à donner. Un même problème fait une seule fiche, qui compte ses
  occurrences. Vous les lisez, les écartez et en ajoutez depuis le « Suivi de l'Atelier », sous son projet.

- **Un agent qui en pilote un autre répond aux lectures courantes** : `git -C <projet> status` et une commande finie
  par `2>/dev/null` remontaient à la personne, alors qu'elles restent dans le projet. Le lanceur y répond maintenant
  lui-même. En échange, une option de `git` capable de lancer un programme (`-c`, `--exec-path`) remonte toujours.

- **Confier une question à un autre modèle** : `atelier_modele_demander` pose une question à un modèle choisi, avec au
  besoin des images d'un projet. Sa tâche « repérer » situe des objets sur une photo et rend leurs positions
  vérifiées : sur une façade de 18 fenêtres, `inkling2-mini` les place toutes à 4 cm près, `qwen4-35b-moe` 14 sur 18 à
  18 cm. L'Assistant et un client distant l'ont déjà ; les agents de projet passent, eux, par un sous-agent.

- **Une image compte pour ce qu'elle est** : une photo regardée par un agent pesait jusqu'à 128 000 jetons dans son
  compteur, au lieu de 2 000. Deux images suffisaient à déclencher un résumé de plusieurs minutes. Le relais compte
  maintenant leurs pixels, comme le modèle.

- **Un agent voit ses rendus tout de suite** : après chaque outil de Blender (ou d'une autre application de bureau
  qui travaille par projet), les images et les fichiers légers qu'elle vient d'écrire sont recopiés dans le projet, et
  l'agent reçoit leur chemin. Jusqu'ici, la copie attendait la fin du tour : un agent jugeait l'image d'avant.

- **Un profil d'outils par projet** : sur la page d'un projet, « Profil d'outils » limite ses conversations et ses
  agents aux outils du profil et leur applique ses accords. Un agent qui a ses propres profils ne dépasse pas celui
  du projet. Seule la session de la personne le pose. Il ne vaut pas encore pour VS Code ni le terminal.

- **Un agent lancé garde ses règles quand un message lui arrive ensuite** : ses accords donnés d'avance, les
  interdits de ses profils et les gardes de sa branche tombaient dès le deuxième message. Seuls la personne, son
  délégué et l'Atelier font jouer les accords donnés d'avance ; un autre agent ne s'en sert pas en lui écrivant.

- **Des limites à la mesure d'une équipe** : un agent lancé par la personne, son délégué ou un agent peut travailler
  deux heures (30 minutes auparavant ; un automate garde 30 minutes), et une réponse peut faire 16 384 jetons
  (8 192 auparavant : des sous-agents étaient coupés en plein script).

- **Un agent autonome échange des fichiers avec les applications de bureau sans demander** : déposer un script dans
  Blender ou reprendre un fichier attendait un accord, alors que l'agent pilote déjà l'application.

- **Calculs numpy** : sur un serveur à la mémoire fragmentée, une allocation prenait 13,8 s au lieu de 0,05 s ; les
  agents et les applications des projets n'utilisent plus les grandes pages mémoire.

- **Un agent lancé à la demande peut travailler deux heures** ; un agent à horaire garde 30 minutes.

- **Réglages d'un connecteur** : « Demander ou exécuter » passe au-dessus de la suppression, qui ferme l'onglet.

- **Passer une conversation d'un modèle à un modèle Claude, et inversement** : l'envoi répondait « No conversation
  found ». Le compte Claude partage désormais avec les autres modèles les conversations, les permissions, les hooks
  de garde, le `CLAUDE.md`, les skills et les commandes ; seuls ses identifiants restent à part.

- **Un agent échange lui-même des fichiers avec Blender et QGIS** : `atelier_app_deposer` donne un fichier de son
  projet à l'application, `atelier_app_rapatrier` en reprend un. Jusque-là, seuls l'Assistant et la personne le pouvaient.

- **La page Connecteurs montre les clients distants dès son ouverture** : la liste n'arrivait qu'après une action
  sur un connecteur.

- **Demander ou exécuter, outil par outil** : sur la fiche d'un connecteur (Réglages) et dans un profil d'outils,
  chaque service ou outil se règle « sans demander » ou « demander » ; un geste libère les outils qu'un service
  déclare en lecture seule. Les agents lancés reçoivent les règles. Accorder demande la session de la personne.

- **`autonome` reçu en texte compte** : un client qui garde l'ancienne description de l'outil envoie `"true"`,
  que le lancement ignorait sans le dire.

- **Un client distant peut être désigné comme délégué** (Connecteurs, Clients distants) : par `/mcp`, il répond
  à toute demande à la place de la personne, y compris hors du projet, et voit les arguments de ce qu'il accorde.
  Il peut lancer un agent `autonome`, dont les connecteurs du projet sont autorisés d'avance. Désactivé par
  défaut, réservé à la session de la personne, perdu au renouvellement de la clé.

- **Les modèles du compte Claude apparaissent dès la connexion**, sans recharger la page : le sélecteur gardait
  la liste lue à l'ouverture. Il la relit aussi après la déconnexion du compte et après un changement de
  fournisseur.

- **Le pied du composeur ne montre que des icônes par défaut** : « Connecteurs », le modèle et le mode par défaut,
  à toute largeur. Un autre modèle ou un autre mode s'écrit en toutes lettres ; le nom reste dans l'infobulle.

- **Le résumé d'une compaction ne s'affiche plus dans la conversation** : il y était recopié en entier, en
  anglais, comme un message. Une ligne dit désormais « Contexte résumé pour continuer. », et une relance
  répétée de l'Atelier ne s'écrit qu'une fois.

- **La conversation reste en place pendant qu'une réponse s'écrit.** La zone de raisonnement était recréée à
  chaque fragment (défilement remis en haut) et le fil ramenait la personne là où elle n'était plus. Le bas n'est
  suivi que tant qu'on ne l'a pas quitté, un bouton « Aller en bas » le reprend, le raisonnement n'a plus son
  propre défilement, et les rendus s'espacent quand ils deviennent coûteux.

- **Un agent porte un profil.** `atelier_agent_creer` et `atelier_agent_modifier` acceptent `profils` (des boîtes
  à outils de la passerelle). À chaque lancement, ce que le profil ne donne pas est retiré à l'agent
  (`permissions.deny`), y compris la porte vers tous les outils (`gateway_call_tool`). Sans profil, rien ne change.
  La fiche d'un profil ne dit plus qu'un client distant le choisit lui-même.

- **Les secrets des bureaux restent lisibles après un redémarrage.** Le démarrage appliquait `chmod 600` à tout
  `.secrets/*`, sous-dossier `apps` compris, qui devenait impossible à traverser ; les fichiers y restaient aussi
  lisibles par le groupe, donc refusés. Les dossiers gardent maintenant leur traversée et tout est à la personne seule.

- **L'Atelier porte la marque à quatre briques**, avec l'orange d'Anthropic en haut à gauche et trois briques
  bleues dont une atténuée. La même marque, sur fond blanc, remplace l'ancien « A » des icônes d'onglet et
  d'application installée, et s'ajoute en favicon (`/favicon.ico` et SVG ; `scripts/generer-icones.py`).

- **Un client distant peut lier sa session à un profil perso, et la limite d'outils l'atteint.** Essai sur le
  pod : un profil limité à `webtools` et activé laissait un client distant à 421 outils, car
  `gateway_use_profile` réécrivait le profil de l'interface au lieu de lier la session du client. La session se
  lie maintenant au profil, sous le même plafond que les presets, sans toucher au profil du propriétaire ; le
  choix suit le client à ses reconnexions, un preset choisi ensuite le remplace, un profil supprimé ou élargi
  au-delà du plafond ramène au preset. Un profil écrit par le formulaire n'ayant aucun méta-outil, le client lié
  garde ceux de son preset et de quoi en sortir. La fiche d'un profil dit ce que « Activer » règle
  (l'interface). Le test du port attribué, instable sur Linux (`TIME_WAIT`), est corrigé.

- **Les profils d'outils se règlent par service, par outil et par composition.** La passerelle savait déjà
  limiter un profil à une liste d'outils (`tool_allowlist`), mais l'interface ne la montrait qu'en lecture.
  Le formulaire d'un profil déplie maintenant chaque connecteur choisi en cases d'outils (« Outils : 1 sur 3 »,
  « Tout cocher », « Tout décocher ») et liste à part les compositions promues. Décocher un outil fait naître la
  limite, tout recocher la lève ; sous limite, un service ajouté est proposé en entier et un service retiré
  emporte ses outils ; ce que l'écran ne connaît pas (un agent exposé en outil) est conservé à l'enregistrement.
  La fiche dit « Mémoire : 1 sur 3 » et « Compositions : 1 sur 3 ». Aucun changement côté passerelle.

- **La fiche d'un projet se range en colonnes.** Avec les vraies données du pod, sur un écran de 769 px de haut,
  la grille laissait des vides sous les cartes courtes et la page défilait de 71 px. Les cartes se rangent
  maintenant en colonnes sans trous (trois sur un bureau, deux sur un écran moyen, une sur un téléphone), et
  la rangée « Créations » d'un projet sans création tient sur une ligne : la fiche fait 411 px pour 520 visibles.

- **La fiche d'un projet tient sur un écran et met les créations en avant.** La section « Conversations »
  disparaît (le panneau de gauche les liste déjà). Les créations passent en tête, une carte chacune avec un
  « Ouvrir » de 44 px. Le reste (configuration, dépôt, structure et déploiement, bureaux et pages, projets
  liés) se range en cartes courtes, dans un ordre qui suit la structure du projet : une application montre
  d'abord son déploiement et ses bureaux, un service MCP son déploiement, un projet de données ou un document
  son dépôt. « À traiter » se lit à côté de « Nouvelle conversation ». Mesuré à 1280×900 et 1280×1080 : aucun
  défilement ; sur un écran plus court ou un téléphone, la page défile et passe à une colonne.

- **Un secret refusé par le système se dit au lieu de casser l'écran.** Ouvrir le bureau Unreal dans le panneau
  répondait « Internal Server Error » : `lire_secret` n'attendait que « fichier absent » et laissait passer
  `PermissionError` quand le service ne pouvait pas traverser `.secrets/apps`. Le refus devient « secret X :
  accès refusé dans … » (jamais la valeur). La cause des droits sur le pod reste à régler à la main (voir la PR).
  « Connecteurs » garde aussi son libellé quand le panneau est ouvert, et la fiche « Panneau » ne promet plus de
  ne « jamais montrer l'adresse » : elle ne l'envoie pas à la page du panneau, mais la montre à son propriétaire.

- **Le lien « VS Code » ouvre de nouveau Claude Code sur la conversation courante.** L'extension de
  passage (`atelier-ouvre-claude`) était posée sur le disque mais absente du registre `extensions.json` de
  code-server, qui ne charge que les extensions qu'il nomme : personne ne lisait la consigne. Chaque passage
  de main la pose et la déclare (`vscode_extension_passage.py`) ; voir
  [`docs/atelier-vscode-passage-de-main.md`](docs/atelier-vscode-passage-de-main.md).

- **Défauts de style de l'interface, d'après l'audit du 20 décembre** (`atelier-src/mcp_gateway/atelier/web/`) : l'auteur d'une réponse de l'agent se lit au-dessus du texte (le nom du modèle, une fois par réponse) ; le bloc de code du fil n'a plus le gris appuyé en thème clair ; la fenêtre du choix du modèle a un champ de recherche dès 8 modèles (au clavier aussi : Entrée choisit le premier, les flèches sautent les options masquées) ; quand la rangée de pastilles du compositeur ne tient plus sur une ligne, « Modèle par défaut » et « Défaut du projet » ne gardent que leur icône (requête de conteneur, nom accessible et infobulle gardés, « Connecteurs » garde son libellé) ; des cibles de 44 px là où l'audit en avait trouvé de plus petites ; la **fiche d'un projet** dit aussi son dépôt, sa structure et son pod déclaré, les bureaux de ses connecteurs et ses projets liés, avec les lectures déjà existantes (aucune route nouvelle).
- **L'onglet Connecteurs réorganisé pour se lire d'un coup d'œil** (`atelier-src/mcp_gateway/atelier/web/`) : la fiche d'un connecteur du registre empilait cinq boutons, les infos, la déclaration du panneau, les outils et les compositions sur une même page. Elle se range maintenant en quatre onglets qui répondent chacun à une question : « Aperçu » (en marche ? que fournit-il ?), « Accès » (quels secrets a-t-il reçus ? seulement les noms des champs, jamais une valeur ; accorder, renouveler), « Panneau » (bureaux, pages, échange de fichiers, avec leur nombre) et « Réglages » (adresse ou transport, et la suppression, à part dans une zone sensible). L'en-tête ne garde qu'un geste : activer ou désactiver. Dans la colonne de gauche, « Mes connecteurs » vient d'abord ; « Connecteurs de l'Atelier » (le socle, qui demande rarement de l'attention) passe en dernier et se replie, sauf si on y est. Les onglets se parcourent aux flèches. `views/fiche-connecteur.js`, `fiche-connecteur.suite.mjs`.
- **Bureaux et pages d'un connecteur déclarés sans JSON (fin du lot 5)** (`atelier-src/mcp_gateway/atelier/web/`) : la déclaration de l'Atelier d'un connecteur (ce qu'il montre dans le panneau, et l'échange de fichiers par projet) ne s'écrit plus à la main dans une zone de JSON. La fiche d'un connecteur a une section « Bureaux et pages dans le panneau » : une fiche par vue (titre, bureau ou page web, un par projet ou commun, service, jeton en mots), « Modifier », « Retirer », « Ajouter un bureau ou une page », et « Échange de fichiers par projet ». Les formulaires disent les choses en mots (Ce que c'est, Qui s'en sert, Jeton du service) et n'affichent que les champs qui comptent pour le choix fait ; le jeton se choisit parmi les cas courants et ne se saisit jamais (un secret se nomme, il ne s'écrit pas). Chaque geste passe par `atelier_connecteur_modifier`, qui valide : un refus (adresse de ce pod, jeton mal désigné) se lit dans la fenêtre. Les clés qu'un formulaire ne gère pas sont conservées, et « Édition avancée (JSON) » garde la déclaration brute. `ui/declaration-atelier.js`, `views/bureaux-du-connecteur.js`, `controllers/bureaux-connecteur.js`, `declaration-atelier.suite.mjs`.

- **Vue Agents : trois onglets et « Lancer un agent » (fin du lot 6)** (`atelier-src/mcp_gateway/atelier/web/`) : la vue d'ensemble, une page très longue (planificateur, file à valider, agents lancés, tâches automatiques), se range en trois onglets au clavier (← → Début Fin) : « En cours et récents » (avec le nombre d'agents qui tournent ou attendent), « Tâches automatiques », « Planificateur ». Le geste manquant arrive : « Lancer un agent » ouvre une fenêtre (projet, mission, ce qu'il a le droit de faire, copie du projet ou direct, durée, supervision), puis montre l'aperçu du service en phrases (droits, branche `agent/…`, durée, avertissements) ; rien ne part avant « Lancer l'agent ». C'est la commande `atelier_lancer_agent` de l'Assistant, avec son accord : la route des lancements reste réservée à la clé du lanceur, et un refus (projet rangé, plafond atteint) se lit dans la fenêtre. L'agent lancé par la personne se lit « Lancé par vous ». `ui/onglets-de-page.js`, `ui/lancer-un-agent.js`, `controllers/lancer-agent.js`, `lancer-agent.suite.mjs`.

- **Accueil « Par où commencer ? » : des structures et vos dépôts GitHub, à la place des départs génériques** (`atelier-src/mcp_gateway/atelier/web/`) : sans projet choisi, l'accueil de Code propose une carte par structure que l'Atelier sait cadrer (projet sur un pod Onyxia, application intégrée, artefact, widget Grist, projet QGIS, projet Blender), puis, si le compte GitHub est connecté, la recherche et les cinq dépôts les plus récents : « Ouvrir comme projet », ou « Reprendre le projet » si le dépôt est déjà ouvert. Choisir une structure demande le nom, crée le projet avec la commande `atelier_projet_creer` (même journal que l'Assistant, « Annuler » le range), l'ouvre, et pose le premier message dans le champ sans l'envoyer. Un connecteur supposé mais absent du catalogue n'empêche pas la création : la carte le dit, et si le service le refuse le projet se crée sans, avec une note. Les quatre départs génériques (« Explore ce projet… », « Trouve la cause de ce bug »…) ne restent que dans un projet déjà choisi, et disparaissent quand son premier message est prêt. `ui/structures-de-depart.js`, `controllers/accueil.js`, `accueil-structures.suite.mjs`.

- **Panneau et applications : défauts relevés sur un panneau garni (lot 7)** (`atelier-src/mcp_gateway/atelier/web/`) : une fiche met son nom sur toute la largeur, son état en pastille (un mot, jamais la couleur seule) puis ses gestes dessous, au lieu d'écraser le nom (« Tabl… ») dans la colonne étroite ; les bureaux ont la même fiche, avec leur portée (un par projet, commun, qui suit le projet). Un démarrage ou un arrêt qui échoue le dit sur la fiche au lieu de disparaître ; un manifeste invalide n'offre plus de Démarrer ni d'Ouvrir et dit pourquoi ; « Copier l'URL » confirme. Onglets aux flèches, onglet activé visible, « Ouverture de … » pendant le chargement, cibles de 44 px (Replier, « + », croix d'onglet, gestes du panneau, y compris sur téléphone). Avec le panneau ouvert, le composeur tient sur une rangée : pastilles à leur valeur par défaut et « Connecteurs » réduits à leur icône.

- **Modèle et mode du composeur : deux pastilles avec leur fenêtre de choix** (`atelier-src/mcp_gateway/atelier/web/`) : les deux sélecteurs permanents (« Modèle par défaut », « Défaut du projet »), qui prenaient une rangée du composeur, deviennent deux pastilles comme « Connecteurs » : une icône, la valeur, un chevron. Chacune ouvre une fenêtre de choix : le modèle rangé par fournisseur, avec le défaut nommé (« Aujourd'hui : qwen3-6-35b-moe ») ; le mode avec une ligne qui dit ce que fait chaque option, « Sans garde-fou » marqué, et « Retenir pour le projet » en pied. Flèches, Échap, focus rendu à la pastille ; une seule fenêtre ouverte à la fois. Sur téléphone, les pastilles se réduisent à leur icône (« Sans garde-fou » garde son mot) et la fenêtre devient une feuille. Les identifiants des anciens sélecteurs disparaissent (`composer-model`, `composer-mode`) ; le test du HTML lit maintenant la liste des quatre modes dans `ui/reglages-du-message.js`.

- **Les cinq piliers passent dans la barre du haut** (`atelier-src/mcp_gateway/atelier/web/`) : Code, Assistant, Agents, Connecteurs et Mémoire quittent le rail de 88 px à gauche et rejoignent la barre, entre la marque et « À traiter » ; les vues prennent toute la largeur. Sous 1 100 px, seul le pilier ouvert garde son nom (les autres : icône, infobulle, nom pour les lecteurs d'écran), sous 900 px la marque perd aussi son nom. Sur téléphone, les piliers restent en bas, en barre fixe avec tous leurs libellés. Au passage : le bouton « ⋯ » d'une conversation débordait de la colonne de gauche (44 px de cible dans 28 px de colonne) et se cachait hors de la liste ; sa colonne fait maintenant 44 px.

- **Écrans des compositions : défauts relevés sur des écrans garnis (lot 7)** (`atelier-src/mcp_gateway/atelier/web/`) : relevé sur une instance locale jetable dont les routes des compositions, des exécutions, des outils et du GPU sont simulées. (1) Une composition « validated » (l'état que le moteur écrit) tombait dans « Brouillons » avec le mot anglais brut : l'écran ne connaissait que « tested », que le moteur n'écrit pas ; elle se range maintenant sous « Validées » et se dit « validée » (« tested », l'ancien nom, y est rangé aussi). (2) Dans le compositeur, la rangée d'une entrée (nom, type, description) tenait sur trois colonnes de 70 px dans la colonne de détail : étiquettes coupées en « Descriptio / n de l'entrée », champs de 4 caractères ; les mises en page du compositeur se règlent sur la largeur de leur colonne (`@container`), pas sur celle de la fenêtre. (3) La fiche d'une composition disait « wait_until », « elicit », « approval » deux fois par étape sans outil ; elle les dit en français (« Attendre la fin d'un job », « Demander », « Approbation »). (4) Une date d'exécution au format ISO s'affichait brute ; elle se lit comme celle de la base. (5) La description d'une composition se saisit à la police de l'écran, avec correcteur, et non en police fixe. (6) Une entrée de la file du GPU sans projet ne s'écrit plus « undefined ». Les deux listes de filtres des exécutions se replient au lieu de couper « Toutes les compositions ». `compositions-ecrans.suite.mjs`.

- **« À traiter » : une entrée pour tout ce qui attend la personne (lot 7, début)** (`atelier-src/mcp_gateway/atelier/web/`) : l'entrée « À valider » de la barre devient « À traiter » et réunit trois files qui n'avaient pas de vue commune : « À valider » (les propositions, la file existante), « Réponses attendues » (les exécutions de composition suspendues sur une question, une approbation ou une décision sur le pod, avec leur carte de pause : on répond sur place, sans quitter l'écran, ou on ouvre la composition) et « Agents en attente » (les agents lancés par l'Atelier qui attendent la personne, avec « Arrêter »). Le badge de la barre en est la somme. Une attente qui se règle seule (job, agent, file du GPU) ne compte pas ; une attente que la personne laisse courir (« Continuer d'attendre ») sort du compte. Chaque source se lit à part et toutes les 30 secondes : l'une en panne ne cache pas l'autre. Le contenu d'un onglet n'est reconstruit que s'il change, pour qu'une réponse en cours de frappe garde son focus. Les autorisations d'un fil restent dans leur conversation. `ui/a-traiter.js`, `views/a-traiter.js`, `controllers/a-traiter.js`, `a-traiter.suite.mjs`.

- **Journal et mémoire, plus lisibles (lot 6, début)** (`atelier-src/mcp_gateway/atelier/web/`) : le Journal se lit par jour (« Aujourd'hui », « Hier », puis la date), et une même chose répétée de suite tient en une ligne (« 3 fois », de 19:56 à 22:15) ; la source « Actions », présente sur presque toutes les lignes, n'est plus redite. Une action qui a une inverse et qui n'a pas été défaite offre « Annuler » (avec confirmation, par la commande d'annulation) ; une action défaite se dit « annulée ». Dans « Ma mémoire », l'erreur n'est plus « wikichat : HTTP 404 » mais une phrase avec « Réessayer », et la personne peut écrire elle-même ce qu'on retient sur elle (« Ajouter » dans « Qui vous êtes » et « Vos préférences »). Le refus d'un geste (annuler, retenir) reste lisible après la relecture, qui l'effaçait. `ui/journal-groupe.js`, `journal-groupe.suite.mjs`, `memoire-ecrire.suite.mjs`.

- **Ajouter un connecteur sans écrire de JSON (lot 5)** (`atelier-src/mcp_gateway/atelier/web/`) : « Nouveau connecteur » propose trois façons : une adresse (nom, adresse, jeton d'accès masqué si besoin), un programme local (nom, commande, arguments un par ligne) ou, comme avant, une déclaration collée. L'Atelier construit le bloc à la place de la personne et refuse avec une phrase claire ce qui manque (nom, adresse en https, commande). Un refus de la passerelle se dit dans le formulaire, la saisie est gardée pour être corrigée ; après l'ajout ou l'annulation, le jeton ne reste plus en mémoire de la page. `ui/ajout-connecteur.js`, `ajout-connecteur.suite.mjs`.

- **Les profils d'outils se gèrent dans Connecteurs (lot 5)** (`atelier-src/mcp_gateway/atelier/web/`) : un bloc « Profils d'outils » dans la liste de Connecteurs montre les profils de l'organisation et les siens, avec le profil actif. Chaque profil a sa fiche (connecteurs proposés, limite d'outils en lecture) avec « Activer ce profil » ; les siens se créent (« Nouveau profil »), se modifient et se suppriment (avec confirmation). Un refus de la passerelle se dit tel quel et le formulaire garde la saisie ; modifier un profil ne touche pas à sa limite d'outils. Ces gestes existaient dans l'API sans écran. `ui/profils-outils.js`, `controllers/profils-outils.js`, `profils-outils.suite.mjs`.

- **L'arbre des projets et la fiche, complétés (lot 4)** (`atelier-src/mcp_gateway/atelier/web/`) : le projet dont la fiche est ouverte se marque dans l'arbre (fond, trait et `aria-current`, pas la couleur seule) ; chaque projet a un bouton « … » qui ouvre son menu au clavier et au toucher, où le clic droit était le seul chemin, avec une entrée « Ouvrir la fiche du projet ». Le menu contextuel (projets et conversations) se manie au clavier : focus sur le premier geste, flèches, Début et Fin, Échap rend le focus, Tab ferme, rôle `menuitem` ; le clic qui l'ouvre ne le referme plus. Dans la fiche, une création se nomme par son titre, dit son mode et son état en clair et offre « Ouvrir » quand l'hôte des applications existe. `arbre-projets.suite.mjs`, `menu-contextuel.suite.mjs` et `fiche-projet.suite.mjs` les tiennent.

- **Réglages et profils, mis d'équerre (lot 5, début)** (`atelier-src/mcp_gateway/atelier/web/`) : la carte du fournisseur de l'Atelier ne redit plus que sa clé se règle à l'installation quand le détail le dit déjà ; les profils d'outils se nomment partout de la même façon (libellé, sinon identifiant lu comme un nom) et se rangent en « Profils de l'organisation » et « Mes profils » dans la création d'un agent (`ui/profils.js`). `reglages-fournisseurs.suite.mjs` et `profils.suite.mjs` les tiennent. Le vocabulaire se range : ce qu'on branche s'appelle « connecteur » partout (« Connecteurs du projet », « Connecteurs de l'Atelier »), plus « service ».

- **L'accueil d'une conversation et la fiche d'un projet (lot 3, suite)** (`atelier-src/mcp_gateway/atelier/web/`) : sans conversation ouverte, le fil montre « Par où commencer ? » avec quatre départs qui remplissent le champ sans l'envoyer, et le choix du projet y est posé, avec son libellé, au lieu d'un menu sans nom dans la barre. Un clic sur le nom d'un projet ouvre sa fiche : dossier, dates, conversations (une ligne chacune, ouverte d'un clic), mode de travail, connecteurs, créations ; une lecture qui échoue se dit « Non lu » plutôt que de se taire. Ce que la personne voit : le projet devient une page, et plus seulement une ligne de l'arbre. `ui/accueil.js`, `ui/fiche-projet.js`, `controllers/fiche-projet.js` ; `accueil.suite.mjs` et `fiche-projet.suite.mjs` les tiennent.

- **La conversation, premiers gestes (lot 3)** (`atelier-src/mcp_gateway/atelier/web/`) : la barre de la conversation tient sur une rangée (titre, projet dessous, gestes à droite ; le retour mobile s'y loge) ; le compositeur se range en une rangée (deux sur téléphone) au lieu de s'empiler, avec un bouton « Connecteurs » en prise et son libellé ; le champ s'appelle « Message… » au lieu de « Message Claude Code… » ; les modèles se nomment par leur nom, groupés par fournisseur, avec le rôle à part (`descriptionDuModele`, `nomAffiche`).

- **La coque de l'interface (lot 2)** (`atelier-src/mcp_gateway/atelier/web/`) : l'interface prend le gabarit de la fenêtre commune du design system : une barre de 56 px (marque, « À valider », thème, notifications, menu « Moi » avec Journal, Réglages, Quitter) et un rail de cinq piliers à gauche (Code, Assistant, Agents, Connecteurs, Mémoire) au lieu de huit onglets à plat. Le menu s'appuie sur un menu déroulant commun (`ui/menu-deroulant.js`, clavier complet). Le panneau de gauche se replie et se déplie (bouton de la barre, choix retenu sur l'appareil). Sur téléphone, le rail passe sous le contenu, tous les libellés visibles. `tests/js/coque.suite.mjs` tient l'ensemble.

- **L'interface prend le design system maison (lot 1 : le socle)** (`atelier-src/mcp_gateway/atelier/web/`) : le paquet maison (variables `--kit-*`, polices Atkinson Hyperlegible et Figtree servies avec la page, rayons, anneau de focus) est copié dans `css/maison/` et chargé avant les jetons ; les jetons de l'Atelier y renvoient au lieu de porter leurs couleurs (accent bleu maison, clair et sombre), `data-mode` se pose avec `data-theme`. Plus aucun texte sous 14 px (environ 80 déclarations relevées), plus aucune hauteur déclarée sous 44 px hors des lignes denses nommées, plancher général de cible pour les boutons, listes, champs et sommaires. `tests/js/maison.suite.mjs` garde le socle ; `jetons.suite.mjs` exclut la copie du paquet et ne demande de pendant clair qu'aux jetons écrits en dur. Audit : `docs/ui/audit-design-system-2026-12-20.md`.

- **La vitrine prend le design system maison** (`site/`) : en-tête commun des vitrines du hub (marque nic01asFr vers le hub, puis l'Atelier), polices Atkinson Hyperlegible et Figtree servies avec la page (plus de Google Fonts), couleurs en jetons `--kit-*`. Les captures montrent toujours l'interface telle qu'elle est. Ce que la personne voit : la page publique, aux couleurs et polices des autres vitrines ; rien dans l'Atelier lui-même.

- **La vitrine suit le thème maison et le ton commun des vitrines** (`site/`) : plus aucun texte sous 14 px, formulations impersonnelles en français et en anglais, nombre de vues relu dans le code (8, et non plus « sept » écrit à la main), le cas « lecteur de données » ne promet plus la voix. La vitrine publie aussi `apercu.json`, d'où le hub reprend sa capture principale. Ce que la personne voit : la page publique, plus lisible ; rien dans l'Atelier lui-même.

- **La fusion peut être déléguée à l'agent, dans un cadre étroit** (`CLAUDE.md`) : seulement ses propres PR, sans fichier protégé, CI verte, suite complète exécutée. Tout ce qui touche la zone protégée reste à la personne. Ce que la personne voit : moins de fusions à faire elle-même pour les changements courants ; le redémarrage du pod reste à elle.

- **Le dépôt de l'Atelier ne se salit plus quand l'Atelier y travaille** : `CLAUDE.md` importe `@.atelier/contexte.md` (ignoré par git) au lieu de recevoir la section de l'Atelier. Avant, cette section arrivait dans un `CLAUDE.md` non suivi qui faisait échouer une mise à jour du clone. Ce que la personne voit : rien, sauf que la mise à jour du projet passe sans renommer de fichier.

- **Un lanceur peut accepter la mise à jour du clone** (`perimetre_du_lanceur.py`) : `git fetch origin [branche]` et `git merge --ff-only [origin/]branche` entrent dans son périmètre ; `$?` aussi. Rien d'autre côté réseau (`pull`, `push`, autre dépôt, options, vraie fusion). Ce que la personne voit : moins de demandes à valider pour mettre un clone à jour ; le reste lui est toujours posé.

- **Une dépendance bornée** (`opentelemetry-api<1.46`) : la version 1.46.0, avec fastapi 0.165.1, faisait échouer toute requête ; la CI (suite de tests) échouait donc, et l'image n'était plus construite
  (le pod restait sur l'ancienne). Ce que la personne voit : rien, sauf que les mises à jour arrivent de nouveau.

- **Un diagnostic en lecture seule** (`GET /v1/diagnostic`, clé du propriétaire) : version, empreinte de l'interface, mode d'écoute (`--releve`, sonde), Ateliers qui tournent sur le port, temps écoulé,
  délai d'arrêt, tours en cours. Aucune valeur d'environnement ni chemin de secret. Sert à contrôler une relève sans shell dans le pod. Ce que la personne voit : rien pour l'instant.

- **Le conteneur permet la relève** (`install/atelier-init.sh`, chart) : l'Atelier se lance avec `--releve`, le conteneur reste vivant tant qu'un Atelier tourne et relaie l'arrêt ;
  le chart laisse 330 s à l'arrêt pour que les tours finissent. **Zone protégée : à relire avec attention.** Ce que la personne voit : rien, jusqu'à la première relève.

- **Le script de relève** (`docs/exploitation/relever-atelier.py`, mode d'emploi `relever.md`) : lance la nouvelle version à l'écart avec l'environnement de l'ancienne, vérifie `/health`,
  bascule, puis laisse l'ancienne finir ses tours ; si la nouvelle ne répond pas, elle est retirée et rien n'est perdu. Geste de la personne, pas encore branché au lancement du pod.

- **La relève : une version plus récente prend la suite sans couper les tours** (`app --releve`, `--sonde-port`, `SIGUSR1`) : l'Atelier peut écouter sur des
  prises partagées ; le suivant démarre à l'écart, se vérifie, puis prend les nouvelles connexions pendant que l'ancien finit les siennes. Désactivée par défaut ;
  le lancement du pod (zone protégée) reste à adapter, voir [`deploiement-sans-coupure.md`](docs/vision/deploiement-sans-coupure.md). Ce que la personne voit : rien pour l'instant.

- **À l'arrêt, les tours en cours finissent avant l'extinction** (`drain.py`, réglage `ATELIER_ARRET_ATTENTE_S`, 300 s par défaut, 0 = couper tout de suite) :
  un redémarrage ne coupe plus d'emblée ce qu'un agent faisait ; passé le délai, ce qui est coupé est journalisé. Ce que la personne voit : rien, sauf
  qu'un agent en plein travail a le temps de finir. Plan complet et ce qui reste (bascule bleu/vert, zone protégée) : [`deploiement-sans-coupure.md`](docs/vision/deploiement-sans-coupure.md).

- **L'interface prévient quand une version plus récente est servie** (`/v1/ui/version`, empreinte des fichiers de `web/`) : une bannière « Recharger »
  s'affiche une fois, la page ne se recharge jamais seule et la saisie en cours n'est pas coupée. Ce que la personne voit : une bannière, quand l'interface
  change sur le pod. Étape 1 d'un déploiement sans coupure ; les agents détachés du service et la bascule bleu/vert restent à faire.

- **Un projet « Atelier » en tête de la vue Code** : un projet peut être désigné système (`systeme`, réversible ; `atelier` et
  `atelier-gardiens` le sont d'office) ; la vue Code le montre en tête, en gras, avec « · Atelier ». La carte et la vue lisent la même liste.
  Ce que la personne voit : le dépôt de l'Atelier en haut de ses projets. Premier pas de [`espace-code-atelier.md`](docs/vision/espace-code-atelier.md).

- **L'historique de la configuration de l'Atelier** ([`instance-versionnee.md`](docs/vision/instance-versionnee.md)) : un dépôt git local, `~/work/instance/`, garde chaque changement de
  l'affichage, des projets (rangé, système), des connecteurs du pool et des fournisseurs de modèles, sans aucune clé (liste blanche de champs, puis contrôle des motifs de jeton
  avant chaque commit). Ce que la personne voit : Réglages, « Historique de ma configuration », avec « Revenir à cet état » (la différence, puis son « Oui » ; l'état d'avant est
  gardé). Commandes `atelier_instance_historique` et `atelier_instance_restaurer`. Coupé par `ATELIER_INSTANCE_GIT=0`. Agents planifiés et sauvegarde hors du volume : pas encore.

- **Le suivi de l'Atelier dans la vue Code** : sous le projet de l'Atelier, un bloc « Suivi de l'Atelier » (replié par défaut, lu à l'ouverture) dit ce qui attend la personne,
  les branches prêtes à proposer, les agents lancés et les défauts du registre, du plus grave au moins grave. « Corriger » ou « Vérifier » ouvre une conversation dans le projet
  avec la mission déjà écrite : la personne la relit et l'envoie, rien n'est lancé d'ici. Un menu du projet permet de le désigner (ou non) comme celui de l'Atelier.
  Commande `atelier_suivi_atelier` (lecture seule). Vu dans un navigateur sur un Atelier local à harnais factice, pas sur le pod.

- **Proposer un changement de l'Atelier** (`atelier_proposer_changement`) : un agent décrit sa branche (commits, fichiers, zone de chacun, ce qu'il a vérifié et non vérifié)
  et la dépose dans « À valider ». Ce que la personne voit : une carte « Changement proposé » à relire. La commande ne pousse, ne fusionne et ne teste rien ;
  une branche `agent/*` qui touche la zone protégée est refusée ; l'inverse retire la proposition. Pas encore offerte aux agents du profil `code` : cela demande
  une ligne dans `commandes/profils.py` (zone protégée), à faire par la personne.

- **L'agent qui travaille sur l'Atelier sait ce qu'il fait** : quand le projet est désigné système, son contexte ajoute une section à trois couches
  (le noyau et ses zones protégées, l'instance et ses connecteurs, où lire le suivi), sans valeur vivante ni secret. La carte reconnaît aussi
  les projets que tu désignes. Rien de nouveau à l'écran ; l'agent est mieux orienté.

- **Une seule règle pour le nom d'une conversation côté wikichat** (`identite_wikichat.py`) : elle était écrite à trois endroits,
  avec trois listes de noms génériques différentes. Un nom `session-…` ou non développé (`${…}`) donné à la passerelle est maintenant
  remplacé comme chez wikichat ; `WIKICHAT_NOMS_GENERIQUES` est suivi partout. Rien de visible pour la personne.

- **La version Atelier de wikichat** (`deploy/wikichat-atelier/`, patch sur le commit épinglé `818e940`) : `fire_trigger` ne fait plus tourner un
  trigger désactivé (registre D-86, décision J-b), l'en-tête de projet est lu sous ses deux orthographes (D-87), `CLAUDE.md` à jour (D-88).
  Testé sur un clone, pas encore sur le pod ; le dépôt de cette version reste à créer (voir le README du dossier).
- **Le dépôt de l'Atelier devient un projet système cadré** ([`docs/vision/projet-atelier.md`](docs/vision/projet-atelier.md)) :
  `zones.json` classe le dépôt en zones protégée, cadrée et libre ; `scripts/verifier-zones.py` et la CI
  « Zones » disent dans quelle zone tombe chaque PR et refusent une branche `agent/*` qui touche la zone
  protégée ; `CLAUDE.md` est la consigne des agents qui travaillent sur l'Atelier. Une proposition à
  amender, pas une barrière complète : `main` n'est pas protégée et la fusion « jamais un agent » reste
  une consigne tant qu'une seconde identité GitHub n'existe pas.
- **Le délai d'attente d'une permission se mesure** (registre D-58, lot 2 de
  [`docs/vision/auto-amelioration.md`](docs/vision/auto-amelioration.md) §5) : quand une question de
  permission est réglée, une ligne `permission.reglee` va au journal unique avec l'outil, le projet, le
  genre, si elle était en veille, l'issue (`accordee`, `refusee`, `abandonnee`) et le délai depuis la
  question (`cout.secondes`). Une question en veille répondue des jours plus tard garde son vrai délai :
  la date vient de sa trace. Jamais les arguments de l'outil. La décision elle-même n'est pas touchée :
  le crochet `RegistreDesDecisions.au_reglement` n'est qu'un témoin, et une erreur de mesure ne remonte jamais.
- **La raison de fin du CLI est gardée** (registre D-09, lot 1 de
  [`docs/vision/auto-amelioration.md`](docs/vision/auto-amelioration.md) §5) : chaque lancement porte un
  champ `fin` (sous-type et `terminal_reason` du `result`, code de sortie, outils dont l'autorisation a
  été refusée avec leur nombre, jamais leurs arguments). Enregistré tel que le CLI le dit, sans
  l'interpréter : les indicateurs liront ces faits. S'y ajoutent les mesures du `result` quand le CLI
  les donne : durée, tours, coût rapporté (sa base de calcul est « inconnue » sur le pod : un ordre de
  grandeur), jetons dont le cache lu (un `cache_lu` à 0 est gardé comme un zéro : c'est le défaut D-41),
  modèles servis. Aucun contenu n'est gardé, seulement des nombres et des noms de modèles. Vide pour
  un lancement antérieur ou un tour sans `result`. Le délai d'attente d'une permission (D-58) reste à
  garder.
- **Le mode shell d'Onyxia reste un geste de la personne** : `onyxia_projet.filtrer_appel` refuse tout
  argument `mode` autre que `jupyter` (ou absent), pour tous les outils et tous les profils. Le mode
  `shell` de `session_start` (sspcloud_mcp) ouvre un `kubectl exec` dans un pod sans Jupyter,
  `atelier-0` compris ; le profil `assistant` transmet les arguments tels quels et l'aurait obtenu dès
  l'activation de `SHELL_MODE_ENABLED` côté Onyxia. À déployer AVANT d'activer ce réglage.
- **Durcissement** : `is_internal_request` n'accepte plus que `172.16.0.0/12` (et non tout `172.*`) ;
  les agents ne peuvent plus lire le dossier des secrets avec l'outil `Read` (refus posé sur toutes
  les surfaces) ; wikichat est épinglé sur un commit dans l'image ; le chart pose un contexte de
  sécurité au conteneur (`security.containerSecurityContext`). Les pistes restantes et leur étude :
  [`docs/vision/plan-d-etude-ameliorations.md`](docs/vision/plan-d-etude-ameliorations.md).
- **Des fins qui disent vrai** (registre D-09, D-10, D-11, D-14, D-16, D-21, D-22, D-34, D-35) :
  une conversation dont le tour finit sur une erreur du CLI est « en échec » (elle restait « au
  repos » parce que le processus gardé rend 0), et un agent lancé dans ce cas est « échec », pas
  « fini » ; interrompre une conversation au repos ne la marque plus « interrompue » et dit
  « rien à interrompre » ; un lancement arrêté ou coupé garde son motif ; un agent qui n'a rien
  livré dépose « Rien n'a été livré » ou « Travail non commité » au lieu de proposer de fusionner
  une branche vide ; l'aperçu d'un lancement sur branche avertit des chemins absolus que la mission
  cite ; le motif d'un geste de gardien refusé est écrit au journal ; les résumés de compaction et
  les messages de l'Atelier ne sont plus comptés ni mémorisés comme des paroles de la personne ;
  les quasi-doublons de la mémoire se fusionnent dans « À valider » ; les outils de conversation
  acceptent l'identifiant court.
- **Notifications et application installable (PWA)** : l'Atelier a un manifeste, des icônes et un
  service worker, et prévient la personne quand un agent a besoin d'elle, application fermée. Une
  cloche dans l'en-tête ouvre un panneau simple : activer cet appareil, choisir ce qui compte
  (accord attendu, question, agent bloqué, agent terminé, alerte grave), heures calmes sans son,
  discrétion sur l'écran verrouillé, essai honnête, liste des appareils. Une demande d'accord arrive
  avec **Autoriser** et **Refuser** : la réponse part de la notification, sans ouvrir l'application,
  avec un jeton signé qui ne vaut que pour cette question. S'appuie sur la veille (`harness.avis`) et
  sur `pywebpush` (nouvelle dépendance) ; le crochet `Lanceur.avis` prévient quand un agent lancé a
  fini ou s'est bloqué.
- **Onyxia, mise à jour du 11/10** : le service plafonne désormais un `exec` synchrone à
  40 s (le `timeout` au-delà est ignoré). L'Atelier ajoute aux résultats d'un `exec`
  trop long ou coupé l'indice « relancez avec `background=true`, puis `job_poll` », pour
  que l'agent n'en conclue pas que le pod est lent ou en panne. Les arguments des
  autres outils sont inchangés ; le catalogue d'outils mis en cache par la passerelle
  de l'Atelier doit être rafraîchi (Connecteurs → actualiser) pour voir la nouvelle
  description.
- **Attendre sans refuser** (`docs/vision/attendre-sans-refuser.md`) : une question à la
  personne n'est plus jamais un refus. Quand personne ne répond à temps (10 minutes par
  défaut, `veille_apres_s`), ou quand personne ne regarde le tour (agent lancé, client
  distant), le tour **s'endort** : le processus est rendu, la question reste posée, rien
  n'est répondu au modèle. La réponse, quand elle vient (même après un redémarrage),
  **relance le travail** avec un message de l'Atelier (« Tu attendais l'accord de la
  personne pour : … »), et « pour cette fois » devient une règle à usage unique qui se
  consomme. Les agents lancés prennent l'état **« en attente de vous »** (jamais « fini »)
  et repartent sous le même lancement ; la liste des conversations dit « en attente de
  vous ». « Classer » une demande ne réveille pas l'agent. Avant : un refus « Personne n'a
  répondu à temps » au bout d'une heure, qui faisait conclure à l'agent que l'outil était
  en panne (registre des défauts D-01, D-03, D-09).
- `docs/vision/registre-des-defauts.md` : registre des défauts relevés (revue de code,
  essais sur le pod, étude de ~110 conversations réelles), synthèse en sept causes,
  et principe de correction par le natif de Claude Code et le harnais de l'Atelier ;
- `docs/vision/etat-des-lieux-et-roles.md` : état des lieux du 11/10 et plan de
  dispensation par rôle (un rôle = une définition compilée vers les mécanismes
  natifs de Claude Code, preuve à chaque tour, plancher dans l'image, jeton par
  conversation, kit) ;
- « Nouveau projet » ouvre une fenêtre qui demande le nom : rien n'est créé avant
  sa validation (plus de `projet-sans-nom-8`), un nom vide ou déjà pris est
  refusé dans la fenêtre, et le projet créé s'ouvre avec le composeur prêt, où le
  premier message fait naître la conversation. Le bouton ne créait rien de
  visible : il ajoutait un dossier sans nom dont le nom passait en édition dans la
  liste. La reprise du projet vide, ajoutée la veille, est retirée ; un projet
  « sans nom » déjà existant prend toujours le nom de son premier message ;
- « Nouveau projet » : le projet créé sans nom prend le nom du premier message
  (il gardait « Projet sans nom », d'où des `projet-sans-nom-8`), et un clic de
  plus reprend le projet sans nom resté vide au lieu d'en créer un autre ;
- un lancement qui reprend une conversation déjà occupée n'est plus marqué
  « fini » (son message partait en file, rien ne tournait) : il passe en échec et
  le dit ; un message resté en file quand le tour s'arrête se signale
  (`messages_abandonnes`) au lieu de disparaître en silence ;
- les erreurs s'affichent en français et disent quoi faire : « Failed to fetch »,
  « SSE connection error », « Internal Server Error », « Bearer owner key
  required » ou un détail JSON brut deviennent une phrase (connexion perdue,
  session expirée, réessayer) ; les autres messages passent tels quels
  (`ui/messages-erreur.js`, appliqué au point unique `setError`) ;
- GPU : chaque appel `gpu_*` laisse une ligne dans `logs/gpu.jsonl` (qui, quoi,
  réponse d'Onyxia), `gpu_switch` n'impose plus `session_id` à un projet sans pod,
  l'Assistant ne peut plus préempter le GPU d'un autre (geste de la personne), et
  un `gpu_switch` refusé dit à l'agent quoi faire. Pas de relâchement automatique :
  sans lire l'état réel du GPU, il pourrait faire perdre un GPU légitimement
  tenu ; le nettoyage reste celui du courtier (`docs/vision/gpu-arbitrage.md` §7) ;
- le contexte de l'agent code dit les outils Onyxia qu'il a vraiment (pod,
  service, GPU), ne les promet plus si Onyxia n'est pas dans le pool, distingue
  une fiche `projet.json` invalide d'une absence de déploiement (la liste des
  services le dit aussi), et la façon de déclarer un déploiement est dite d'une
  seule manière ;
- relecture du 03/10, noyau des conversations : une conversation ne joue plus
  qu'un tour à la fois (la réservation se prend à l'entrée de `send`, y compris
  pendant le démarrage du tour : un double envoi lançait deux processus sur le
  même identifiant) ; la fin d'un tour n'écrase plus que l'état du tour (un
  renommage, un changement de modèle ou un archivage faits pendant ce temps
  survivent, une conversation supprimée ne ressuscite plus) ; supprimer une
  conversation en cours arrête son tour ; l'historique ne dédoublonne plus un
  « oui » répété dans un même registre ;
- l'image n'est étiquetée `latest` et `main` qu'après son test de fumée (seule
  l'étiquette du commit part d'abord), et les tests tournent aussi sur les
  demandes de fusion qui touchent `charts/` ou `install/` ;
- relecture de sécurité du 03/10, trois abus corrigés, chacun avec son test :
  le périmètre du lanceur laissait passer les chemins relatifs (`a/../../b`),
  les variables, les redirections collées, les jokers sur `.secrets`, les
  guillemets qui recollent un nom, `find -exec/-delete` et `python -c` (20 des 26
  contournements essayés passaient) ; une référence de `.atelier/env.json` ou de
  manifeste d'application pouvait désigner `atelier_owner_key` : les clés de
  l'Atelier sont réservées dans `lire_secret` ; une image `![](…/events?message=)`
  dans une bulle lançait un tour (le GET qui agit exige maintenant une
  destination `empty` ou `document`, et le rendu ne charge plus cette adresse) ;
- la case Onyxia du « + » compte pour l'Assistant : le profil l'imposait même
  décochée (la sélection du dossier était écrite, mais ignorée) ; il n'est plus
  écarté que si le dossier l'a explicitement décoché, par défaut il reste donné ;
- connecteurs réglables avant le premier message : le « + » d'une conversation
  neuve (projet ou Assistant) montre ce qu'elle recevra (`GET /v1/mcp/apercu`,
  sans rien créer) ; les cases cochées attendent côté écran et sont appliquées à
  la naissance de la conversation, donc valent dès le premier tour ;
- fil : le verdict d'une autorisation ne se perdait plus à l'abandon de
  l'événement, mais deux relectures du journal assignaient les messages
  directement (sans réappliquer les verdicts), et une relecture arrivée avant
  l'événement emportait la carte, donc l'identifiant de l'outil. Les relectures
  passent par `setMessages`, et l'outil de chaque demande est retenu au moment
  où elle est posée ;
- « Services du projet » dit ce que l'agent reçoit : Onyxia, coché dans le choix
  du projet, n'était livré à aucun agent sans déploiement déclaré (constaté sur
  `depth-models` : « aucun outil Onyxia »). La ligne est maintenant éteinte et
  désactivée, avec la raison et la marche à suivre ; un service refusé à
  l'authentification de même. Le choix déjà écrit est gardé pour le jour où le
  service est livré ;
- fil : le verdict d'une demande trouvée déjà posée n'était pas rattaché à son
  outil (au Chrome du pod : l'événement « décision rendue » arrivait sans tour
  ouvert et était abandonné) ; il l'est, et il se retient pour que la relecture
  du journal, qui ne le contient pas, ne l'efface pas ;
- fil : une autorisation trouvée déjà posée à l'ouverture (agent lancé ailleurs,
  autre onglet) se retire du bas une fois tranchée — par la personne ou par un
  lanceur — et son verdict (« autorisé » / « refusé ») rejoint la ligne de
  l'outil ; constaté au Chrome du pod : la carte disparaissait sans laisser
  de trace ;
- agents : le contexte demande aussi d'écrire en français le champ `description`
  de chaque commande, qui sert de libellé d'étape (mesuré : l'agent le remplit
  toujours, mais en anglais, et ne commente rien entre ses outils) ;
- agents : le contexte du projet demande de dire en une phrase ce que l'on fait
  avant une série d'actions (constaté : un agent sur un modèle de raisonnement
  enchaînait 22 outils sans un mot, et la personne ne voyait que des étapes) ;
- supervision : le lanceur peut toujours *refuser* une demande de l'agent qu'il
  supervise, même hors de son périmètre (le périmètre ne borne que les
  autorisations) ; constaté à l'essai réel : le refus d'un `curl` était refusé ;
- fil : une autorisation tranchée rejoint le geste qui l'a demandée (« autorisé »
  ou « refusé » sur sa ligne, dans le pli des étapes) au lieu de s'empiler sous
  le pli et de couper le fil de la réflexion ; seules celles à trancher restent
  en bas, là où l'on répond ;
- Assistant : passer d'une conversation de projet à l'Assistant pendant un tour
  ne laisse plus le champ désactivé avec « Arrêter » affiché (l'état « occupé »
  de la conversation quittée était emporté) ;
- supervision : une autorisation du lanceur dans son périmètre ne repasse plus
  par le « Oui » de la personne (constaté au premier essai de bout en bout :
  `atelier_decider(allow)` était engageante, donc chaque décision revenait à
  la personne) ; hors périmètre ou en règle « toujours », elle le reste ;
- lancements supervisés : `atelier_lancer_agent(supervise=true)` fait poser les
  demandes d'autorisation de l'agent lancé (elles étaient refusées sans bruit) ;
  son lanceur les lit dans `atelier_lancements › en_attente` et y répond par
  `atelier_decider`, dans un périmètre tenu par l'Atelier (le projet, les
  commandes locales) ; le reste attend la personne ; l'aperçu avertit d'un
  lancement sans branche ;
- création d'artefact sans erreur inutile : `atelier_artefact_creer` sur un
  nom pris rend l'artefact existant (`existe_deja`) ; « projet requis » dit
  quoi passer ; l'Assistant ne voit plus l'outil qu'il se verrait refuser ;
- gardes : `~/work/.secrets/` est refusé aux commandes des agents, et
  `expose_public` / `unexpose_public` ne passent plus par `gateway_call_tool`
  (gestes de la personne) ;
- une seule version pour le service, le paquet et le chart (0.3.0) ;
- image redistribuable : le navigateur sans écran et l'extension Claude Code
  sont téléchargés depuis leur source au premier démarrage, puis gardés sur
  le volume ; seules les bibliothèques système du navigateur restent dans
  l'image ;
- retrait de `deploy-patches/`, `wikichat-atelier/` et du miroir de transition
  `helm-repo/` : le dépôt Helm n'est plus servi que par GitHub Pages ;
- fil : le raisonnement n'occupe plus une ligne quand son affichage est coupé,
  et les preuves des cartes d'action se lisent sans JSON brut ; celui-ci reste
  disponible sous « Détails techniques » ;
- panneau : la politique CSP autorise le widget Atlas servi par
  `https://nic01asfr.github.io` dans une iframe, tout en continuant d'interdire
  l'encapsulation de l'Atelier par un autre site ;
- panneau : la même politique nomme aussi l'hôte des applications dans
  `frame-src`. Sans lui, le navigateur refusait le 302 de `/v1/apps/…/ouvrir`
  et le cadre des créations et de l'écran du navigateur restait vide, alors
  que le service répondait ;
- agents et créations : l'Assistant montre la création d'un autre projet
  (`atelier_montrer(projet, nom)`) ; il n'écrit pas de fichiers, donc
  `atelier_artefact_creer` et `atelier_navigateur_ouvrir` lui sont refusés avec
  la voie à suivre (déléguer à un agent code), au lieu de laisser un dossier
  vide ; `atelier_artefact_verifier` et `atelier_montrer` rendent des
  `avertissements` pour une page autonome (index absent, fichier introuvable,
  chemin absolu, ressource externe bloquée) ; les consignes disent qu'il n'y a
  aucun bouton « Exposer » ;
- panneau de l'Assistant : son catalogue (« + ») liste les créations de tous les
  projets, rangées par projet, au lieu d'échouer sur « projet inconnu :
  wikichat-memory » ; la personne peut en montrer une, comme l'agent ; les onglets
  d'un autre projet disent leur projet ; l'épingle « au projet » n'est plus
  proposée pour eux (elle échouait avec un message obscur) ; le catalogue d'une
  conversation ne reste plus affiché dans la suivante, et une note d'erreur ne
  survit plus à une action réussie ;
- VS Code : l'extension `atelier-ouvre-claude`, qui ouvre la conversation courante, n'était
  posée par rien depuis le retrait de `deploy-patches/` : le lien « VS Code » rouvrait la
  dernière conversation. Le script de démarrage l'installe désormais à chaque démarrage ;
  la consigne porte sa date et l'extension jette une consigne de plus d'une demi-heure ;
  le lien existe aussi dans l'Assistant, pour sa conversation.
- choix du modèle : la liste ajoute les modèles que l'API du modèle annonce
  (`/v1/models`, cache de 5 min, panne tolérée), après les créneaux des
  réglages ; les préréglages, plongements et modèles écartés n'y figurent pas.
- fournisseurs OpenAI : Albert API (et d'autres, déclarés dans
  `fournisseurs.json`) s'utilisent comme SSPCloud. Le relais LLM traduit
  Anthropic ⇄ OpenAI (messages, outils, flux), appelle le fournisseur avec sa
  propre clé, et le choix du modèle les liste (`albert/<modèle>`). Il suffit
  de déposer `~/work/.secrets/albert_api_key`.
  Les modèles d'Albert qui n'analysent pas bien les appels d'outils (deepseek,
  gemma, qwen3-coder, mistral : réponse vide ou appel écrit en texte) sont
  contraints : le relais leur impose d'appeler un outil, avec un outil
  `repondre` qu'il reconvertit en texte ; gpt-oss-120b reste en direct.
- sélecteur `/model` de Claude Code : le relais sert `GET /v1/models`, le catalogue
  filtré (sans embeddings, lecture de documents ni modèles écartés) des modèles
  SSPCloud et des fournisseurs, et Claude Code le lit
  (`CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY`, posé pour l'Atelier, VS Code et
  le terminal). Claude Code ne retient que les identifiants contenant `claude` ou
  `anthropic` : le relais publie `claude-ssp-<modèle>` et `claude-albert-<modèle>`
  et retire le préfixe en transmettant ; les noms nus restent valables.
- conversation : un sélecteur de modèle dans la barre du message, comme `/model` de
  Claude Code (avant le premier message ou ensuite ; `PATCH /v1/sessions/{id}`
  accepte `model`), et les commandes `/model` et `/model <nom>` dans le fil ;
  les fichiers se joignent avant le premier message (ils partent à la création de
  la conversation) et se lisent par leur nom plutôt que par leur chemin.
- conversation, plusieurs conversations à la fois : « occupé », le bouton « Arrêter » et
  la file d'attente sont ceux de la conversation affichée. Mesuré au banc (agent
  factice lent) : pendant qu'une conversation tournait, une autre s'ouvrait en
  « Mettre en file » avec un bouton Arrêter, le flux de la première écrivait dans le fil
  de la seconde, l'arrêt de la seconde devenait impossible quand la première finissait,
  un message envoyé à une conversation que l'écran croyait occupée réapparaissait
  « en attente » dans une autre, sans identifiant, et un arrêt laissait à l'écran les
  messages que le service avait abandonnés. Chaque flux n'écrit plus que dans sa
  conversation (en y revenant, le suivi en direct reprend), la file se relit du service
  à la fin ou à l'arrêt d'un tour, la liste se relit jusqu'au repos, et « Arrêter »,
  « Modifier » et « Relancer » suivent l'état de la conversation affichée, y compris
  pour un tour lancé ailleurs ;
- créer une conversation valide le projet : un `slug` qui sort de `projects/`
  (`../x`), avec espace ou majuscule est refusé (400) au lieu de créer un dossier hors
  de `projects/` ou un projet de plus ; une conversation de l'Assistant garde toujours son
  propre projet ;
- panneau : les onglets portent leur croix, « Replier » a sa flèche, le « + » est un bouton
  collé aux onglets, la barre d'outils a des icônes (Épingler, Recharger, Détacher ; seules
  sur téléphone) et se masque dans le catalogue, qui dit d'où l'on vient (« Retour à … »)
  et présente chaque création en fiche (nom, mode, boutons) au lieu de colonnes brutes.
- agents : ils se disent sous le nom que la personne a donné au projet. Un projet créé sans
  titre (dossier `projet-sans-nom-2`) puis renommé « BigStarter » s'affichait ainsi dans
  l'Atelier, mais l'agent répondait « sur le projet projet-sans-nom-2 » : son contexte
  (`CLAUDE.md`) ne portait que le nom du dossier. Il porte maintenant le titre, avec le
  dossier dit à part (« identifiant `projet-sans-nom-2` »), et se régénère au renommage au
  lieu d'attendre le prochain tour. Le dossier ne change jamais : il est la clé du projet et
  de ses conversations.

Préparation de la publication du dépôt :

- vitrine refaite (capacités, cas d'usage pas à pas, associations entre
  briques, captures réelles dans les deux thèmes), README en français et en
  anglais, index de la documentation ;
- traces de travail rangées sous `docs/archives/`, adresses de pod et chemins
  personnels neutralisés dans la documentation et les captures ;
- `SECURITY.md` remis d'accord avec le code, signalement privé des failles ;
- `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.editorconfig`, vérification des
  liens de la documentation en CI ;
- `install.sh` rangé dans `install/` (l'adresse publiée ne change pas).

## Vague 4 : socle, voix, interface (26 septembre)

- **Interface reprise** : thèmes clair et sombre sur une table de jetons unique,
  fil en étapes lisibles (« Voir les étapes »), ouverture d'une conversation en
  25 ms au lieu de 4 s, navigation mobile, contrastes AA, aucun emoji
  ([`docs/ui/audit.md`](docs/ui/audit.md), [`docs/ui/guide-interface.md`](docs/ui/guide-interface.md)).
- **Socle des agents** allégé et posé par le code à chaque démarrage, avec copie
  datée d'un fichier modifié à la main.
- **Contrôle quotidien de cohérence** : le gardien Cohérence lance le
  vérificateur des surfaces une fois par jour.
- **Mémoire** : plafond de sortie du résumé relevé à 1 200 jetons.
- **Voix** : étude d'intégration ([`docs/vision/voix.md`](docs/vision/voix.md)) ;
  rien n'est encore dans l'interface.

## Vague 3 : Assistant, navigateur en direct, mémoire (26 septembre)

- **L'Assistant** : profil `assistant`, méta-outils `gateway_find_tools` et
  `gateway_call_tool`, contexte toujours présent (carte, commandes, « À
  valider »), cartes d'action construites par les commandes, délégation par
  `atelier_lancer_agent` (engageante).
- **Navigateur de l'agent en direct** : Chrome possédé par l'Atelier, écran
  dans le panneau, « Prendre la main », refus d'une action devenue obsolète.
- **Mémoire** : fiches de conversation, `atelier_rappel` et `atelier_fiche`,
  recherche par le sens, résumé direct par l'Atelier, « Ma mémoire », filtre
  des secrets dans les transcripts.

## Vague 2 : relier (26 septembre)

- Gardiens montrés comme des agents spécifiques dans la vue Agents ; toutes
  les tâches automatiques dans la même vue ; écrans « À valider » et Journal.
- Carte de l'Atelier (`GET /v1/carte`, `atelier_carte`), assemblée avec la
  cartographie de wikichat.
- Lancements d'agents par l'Atelier pour wikichat et les gardiens, avec
  plafonds ; réparateurs des gardiens sur branche.
- Commandes de création : agents, connecteurs, liens entre projets.
- Bureaux du namespace (QGIS, Blender, n8n) relayés dans le panneau.

## Lot « profils » (26 septembre)

- Profils d'accès filtrés à la source (`code`, `assistant`) ; mêmes outils sur
  toutes les surfaces (interface, VS Code, terminal) ; Onyxia lié au
  déploiement déclaré d'un projet ; vérificateur de cohérence des surfaces.

## Vague 1 : fondations (25 septembre)

- Catalogue de commandes à classes (lecture, réversible, engageante, réservée)
  et inverses ; journal unique ; file « À valider ».
- Structure type d'un projet (`projet.json`, `ETAT.md`, `CLAUDE.md`).
- Panneau à côté du fil, vues encadrables, `atelier_montrer`.
- Exécuteur des gardiens (santé, sécurité, entretien) et hook du socle qui
  refuse `pkill -f` et l'écoute sur `0.0.0.0`.
- wikichat : données sous `~/.wikichat`, cartographie publiée par API.

## Chart 0.2.0 : applications et catalogue (24 septembre)

- Hôte des applications sur un second Ingress : créations des projets servies
  en autonome ou en serveur, derrière la connexion de l'Atelier, sur une autre
  origine.
- L'Atelier comme connecteur MCP d'un client distant (OAuth, consentement par
  la clé) ; une conversation reçoit ses propres outils.
- Secrets des connecteurs gardés hors des fichiers de projet.
- Clé owner affichée là où Onyxia la copie ; dépôt Helm et vitrine publiés sur
  GitHub Pages.

## Chart 0.1.0 : entrée au catalogue Onyxia (16 septembre)

- Image `ghcr.io/nic01asfr/atelier` (node, code-server, extension Claude Code,
  wikichat), formulaire rempli depuis le profil Onyxia, volume `~/work`,
  NetworkPolicy qui ne laisse entrer que l'ingress.
- Même CLI et même mode pour une conversation, dans l'Atelier et dans VS Code.

## Août et début septembre : le service

- **Conversations** : un processus par conversation gardé entre les tours,
  messages mis en file pendant un tour, plusieurs écrans sur une même
  conversation, compaction par le relais LLM.
- **Autorisations** : le CLI demande à l'Atelier au lieu de refuser, cartes
  « Autoriser / Refuser » et questions à choix dans le fil, modes de travail
  par conversation.
- **Projets** : chaque projet est un dépôt git, publication sur GitHub par
  l'API.
- **VS Code** : la même conversation s'ouvre dans code-server, dans les deux
  sens.
- **Connecteurs** : pool MCP unifié, compositions à plusieurs étapes,
  descriptions lisibles.
- **Sécurité** : cookie de session sans la clé, clé renouvelable, clé du modèle
  hors des fichiers de réglages, point d'entrée interne gardé par un secret,
  images tierces non chargées ; licence Apache-2.0 et modèle de menace
  (31 août).
