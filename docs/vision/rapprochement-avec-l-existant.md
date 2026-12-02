# Rapprochement : ce qui existe déjà, et ce que les nouveaux documents n'ont pas à redéfinir

> **État au 02/12/2026.** Les documents [`modes-et-personnalisation.md`](modes-et-personnalisation.md),
> [`atelier-par-domaine.md`](atelier-par-domaine.md) et [`couches-d-un-agent.md`](couches-d-un-agent.md) ont
> été écrits **avant** d'avoir lu `acteurs-et-acces.md`, `cible.md` §1.4 et §1.5, `outils-profils-et-auto-evolution.md`
> §4, `plan-de-finition.md` et `docs/ui/audit.md`. Plusieurs de leurs noms et structures **redoublent** ce que ces
> documents définissent déjà. Ce rapprochement le dit ligne par ligne, et les trois documents sont corrigés en
> conséquence. **Règle : un nom ou une structure déjà posés l'emportent ; ces documents s'y intègrent.**

## 1. Ce qui existe, et fait foi

| Sujet | Où c'est défini | Ce que ça pose |
|---|---|---|
| Les acteurs et leurs droits | [`acteurs-et-acces.md`](acteurs-et-acces.md) §1, §3, §4 | **dix acteurs** (personne, Assistant, agent de projet, agent lancé, agent déclaré, réparateur, sous-agent natif, gardien, application, client externe), l'accès par service, les caractéristiques de chaque rôle, relevé sur le pod du 16/10 |
| L'état visé par acteur | `acteurs-et-acces.md` §8 | refus par défaut, **matrice acteur × service × niveau**, **rôles nommés** pour les agents lancés (lecteur, rédacteur, déployeur, automate, réparateur), **capacités courtes** par conversation, budget partout |
| Les trois sens de « profil » | `acteurs-et-acces.md` §1 | profil d'accès (`code`, `assistant`), profil de la passerelle, profil wikichat : **déjà relevé** |
| Les cas et préréglages | [`cible.md`](cible.md) §1.4 | **six cas** (A agent code simple, B agent code Onyxia, C Assistant, D agent planifié, E gardien, F communication externe) × dix services ; « **un préréglage est un fichier**, que l'Atelier compile vers les mécanismes natifs » ; seuls A et C existent |
| Wikichat et le contexte par couches | `cible.md` §1.5 | identité par session, espace par dossier, contexte d'ensemble par couches, « auto-apprenant » |
| Les profils nommés | [`outils-profils-et-auto-evolution.md`](outils-profils-et-auto-evolution.md) §4 | `local`, `code`, `code-onyxia`, `lecteur`, `mainteneur`, `superviseur` ; `projet.json › profil` et `› outils` ; trois niveaux (service → projet → agent), le plus précis **ne fait que restreindre** ; « ce que l'agent croit = ce qu'il a » |
| Les trois cadres emboîtés | [`plan-de-finition.md`](plan-de-finition.md) §0 | le harnais Claude Code, le croisement wikichat × passerelle, l'Atelier global : **ce sont les trois briques** de base |
| Le kit | [`kit-atelier.md`](kit-atelier.md) | commandes `/reprendre`, `/verifier`, `/fin-de-lot`, `/proposer` ; hooks `PostToolUse` et garde d'édition ; sous-agents ; lots K1 à K4 |
| Les modes de permission, avec leurs libellés | `A/modes_permission.py` ; audit `docs/ui/audit.md` G14 et G15 | `default`, `acceptEdits`, `plan`, `bypassPermissions` ; libellés courts **déjà posés** : « Plan · ne modifie rien », « Demande · chaque geste », « Édite · demande le reste », « Sans garde-fou » |
| L'interface : constats et corrections | [`docs/ui/audit.md`](../ui/audit.md), [`docs/ui/guide-interface.md`](../ui/guide-interface.md) | audit du 26/09 à 1440, 1024 et 390 px : 10 problèmes bloquants, tous corrigés ; une liste « reste ouvert » (§ 6) |
| L'inventaire des fonctionnalités | [`docs/fonctionnalites.md`](../fonctionnalites.md) | ce qui existe, où est le code, son statut : **la source de statut** |

## 2. Ce que j'avais proposé, et ce que j'en fais

| Ce que j'avais écrit | Ce qui existait | Décision |
|---|---|---|
| **« Trois types : Code, Assistant, Agent »** avec un tableau de droits | les dix acteurs et leurs droits (`acteurs-et-acces.md` §1, §3, §4) | **Réduit à un regroupement d'usage** : Code = acteur 3 ; Assistant = acteur 2 ; Agent = acteurs 4, 5, 6 (et le gardien 8, du code sans modèle). **Le tableau de droits est supprimé** ; `acteurs-et-acces.md` fait foi. Les chiffres divergent d'un document à l'autre (41 ou 52 outils pour l'Assistant) : on relit à la source |
| **« Un profil d'agent unique », fichier de données à cinq sections** | « un préréglage est un fichier » et le tableau cas × services (`cible.md` §1.4) ; `projet.json › profil` (`outils-profils-…` §4) ; rôles nommés (`acteurs-et-acces.md` §8) | **Supprimé.** On parle de *préréglage du cas* et de *rôle nommé*. Je n'ajoute que trois points (voir § 3) |
| **« Trois mots : profil, jeu d'outils, parcours »** | trois sens de « profil » déjà relevés (`acteurs-et-acces.md` §1) | **Supprimé comme décision.** Reste une **question ouverte** : renommer « profil de la passerelle » |
| **« Parcours »** (`parcours/*.json`, champ `famille` rebaptisé) | cas A à F (`cible.md` §1.4) ; gabarits (`structure.py`) ; champ `famille` inutilisé | **Renommé** : côté personne, une **intention** qui choisit **un cas et un gabarit**. **Pas de nouvel objet** : le préréglage du cas est le fichier |
| **« Autonomie : Prudent · Équilibré · Autonome »** | les modes du composeur et leurs libellés courts (audit G14, G15), `modes_permission.py` | **Supprimé.** On garde les libellés existants. Reste une question de copie, pas de concept |
| **« Affichage : Simple · Standard · Expert »** | `fil_raisonnement` et `fil_actions` (« Détails techniques ») dans `ui.json` ; S2 (lexique), A-3 (« Code » devient « Projets ») ; aucun document ne prévoit un mode simple | **Vraiment nouveau, mais greffé** sur `ui.json` et les détails techniques existants |
| **« Canaux » / « Réglages › Canaux »** | lot 3 sexies, point 6 : « interface : liaisons de canaux, état, plafonds » ; lot 3 ter | **Déjà prévu.** Je n'ajoute que la visio, la voix et le contexte de séance |
| **« Cinq niveaux de préférence »** | trois niveaux pour les profils (`outils-profils-…` §4) ; chaîne conversation → projet → service pour le mode | **Réduit** à : service → compte (`ui.json`, préférences d'affichage seulement) → projet → conversation ou lancement |
| **`atelier_couches` et « Ce que cet agent peut faire »** | `bloc_contexte` (`project_context.py`) dit **déjà à l'agent** ce qu'il a ; `atelier_carte` ; `coherence.py` | **Étendu, pas inventé** : la vue en phrases **réutilise** `bloc_contexte` comme source |
| **`atelier_conversation_regler`** | `PATCH /v1/sessions/{id}`, `/v1/projets/{slug}/mode`, `atelier_projet_modifier` | **Supprimé.** À reconsidérer seulement quand un geste unique manquera vraiment |
| **Lots Q3 et Q4** (champ `profil`, profils nommés) | lot 3 de `plan-de-finition.md` ; `outils-profils-…` §4 ; `acteurs-et-acces.md` §8 | **Renvoi** à ces lots. Mon apport : le champ doit entrer dans l'empreinte du harnais |
| **Lot Q7** (kit) | `kit-atelier.md` K1 à K4 | **Renvoi** |
| **Lot Q8** (jeton par conversation) | lot 1 et 2 bis ; `acteurs-et-acces.md` §8, principe 3 | **Renvoi** |
| **Les 30 fiches par domaine** | `docs/fonctionnalites.md` (inventaire et statut) | **Complément, pas remplacement** : la grille ajoute l'*usage* et les *points d'extension*. Le statut vient de `fonctionnalites.md`, que **je n'ai pas relu en entier** |
| **Mes constats d'interface** | `docs/ui/audit.md` | **Corrigés** (§ 4) |

## 3. Ce qui reste vraiment nouveau

Après rapprochement, il reste cinq apports, tous **greffés** sur de l'existant :
1. **La visio qui perçoit** : le contexte de séance (transcription attribuée, partage, participants) et le niveau de parole. Prolonge `voix.md` §5 et A5.
2. **Le champ de profil dans l'empreinte** du harnais, pour que `projet.json › profil` (déjà proposé) s'applique à une conversation en cours sans la perdre.
3. **L'affichage Simple / Standard / Expert**, greffé sur `ui.json`.
4. **La vue en phrases « Ce que cet agent peut faire »**, qui rend à la personne ce que `bloc_contexte` dit déjà à l'agent.
5. **L'usage de chaque domaine** : la règle « toujours partir de l'usage » et la ligne par domaine de `atelier-par-domaine.md`.

## 4. Mes constats d'interface, relus avec l'audit

| Ce que j'avais écrit | Ce que dit l'audit | Correction |
|---|---|---|
| « Sur mobile, les onglets débordent : Agents est coupé » | **B9, corrigé** : la navigation passe sur sa propre ligne avec un fondu à droite | **Ce n'est pas un défaut nouveau** : c'est la correction de B9. Reste vrai : quatre onglets sur huit sont visibles sans faire défiler |
| « Deux listes énigmatiques dans le composeur » | **G14, G15, corrigés** : libellés courts des modes ; « Retenir pour le projet » | Les libellés sont **déjà retravaillés**. Reste vrai : le mot « Défaut du projet » ne dit pas quel est ce défaut |
| « Aucun champ de saisie à l'arrivée sur mobile » | l'interface a un **mode liste / détail** sur mobile | **À vérifier** : c'est peut-être voulu ; je l'ai lu sur une instance vide |
| « Vue Agents : états vides empilés » | **§ 6, point 6 : « la vue Agents mêle agents planifiés, gardiens, tâches automatiques et lancements en une seule page très longue »** | Déjà noté, avec une proposition d'onglets |
| « Emplacement du micro » | **§ 6, point 8** : réservé dans le composeur, icône prête | Déjà noté |
| « Journal : acteurs illisibles » | **G19**, non corrigé, proposition au § 6 | Déjà noté |

Ce qui est confirmé par mes captures et **n'est pas dans l'audit** : la phrase affichée deux fois dans Réglages
(`reglages.js` ligne 146 et `fournisseurs_gestion.py` ligne 265), le chargement de 79 requêtes, et l'absence de test de
parcours. L'audit mesurait d'autres temps (ouverture d'une conversation, 25 ms).

## 4 bis. Ce que la lecture de `fonctionnalites.md` et du dépôt de wikichat a changé

**`docs/fonctionnalites.md`, lu en entier.** Statuts officiels : *en service*, *intégré*, *pas fait* (« proposition » n'en est pas un).
Elle recense **53 commandes** `atelier_*` en quatre classes. Sur mes douze affirmations : confirmées (partage des artefacts non fait,
vue Agents mêlée, Web Push sans hors-ligne, Onyxia sans vue) ; **nuancées** (voix : « pas intégrée », sans trancher sur le code ; bureaux : la clé
`atelier.vues` se pose dans l'entrée du pool par la personne, le « script Python » vient de `panneau.md`) ; non traitées par ce document (langue,
canaux, lot 6 des applications, mode simple). **Un écart de documentation** : elle liste **sept** vues et ne cite « Réglages » qu'au détour du
jeton GitHub, alors que le code et les captures montrent **huit** onglets.
Ce que j'avais **omis** et que je dois réutiliser : la **carte d'action** de l'Assistant (titre, résumé, preuve, « Voir », « Annuler », « non
vérifié », aperçu puis « Oui ») ; `atelier_rappel` ; les codes de passage et leurs portées ; « Épingler au projet » ; « Échanges » ; les boutons
Autoriser / Refuser des notifications. **Vocabulaire officiel** : on dit « création » (pas « artefact »), « application » pour une création
serveur, « Prendre la main », « Navigateur de l'agent », « Tâches automatiques », « En cours et récents ».

**Le dépôt de wikichat, au commit épinglé par l'image (`818e940`), lu.** JavaScript, 58 fichiers sous `src/`.
- Il **possède** : 53 outils MCP (`src/tools.mjs`), la mémoire (fiches de conversation, mémoire de la personne, connaissance, sous `~/.wikichat/`),
  la messagerie (canaux, fils, courrier), le Pilote (triggers cron qui lancent des sessions, routines, file d'approbation), le registre de projets.
- Ses **hooks** sont un script unique `scripts/wikichat-hook.mjs` (SessionStart, UserPromptSubmit, Stop, SessionEnd, plus un guetteur) ; il
  injecte de lui-même 2 500, 2 000 et 3 000 caractères au plus, bien sous la limite de 10 000 de Claude Code.
- Ses **profils** : `code` (26 outils, projet imposé), `assistant` (noyau de 10) ; sans profil, les 53 outils.
- **Aucun** code de Matrix, Tchap, Telegram, WebRTC, visio ni voix dans son dépôt non plus.
- Le contrat avec l'Atelier est **bidirectionnel** : wikichat appelle `POST /v1/lancements` et `/v1/memoire/*` avec la clé du lanceur ; l'Atelier
  appelle `/api/cartographie`, `/api/conversations`, `/api/fils`, `/api/memoire/*`.
- **Constats de sécurité** consignés en D-86 : `fire_trigger` n'exige pas que le trigger soit activé, le Pilote accepte un `permission_mode` brut sur
  une porte sans authentification, et seule une connexion sans profil (la passerelle) voit tous les outils. **Lus, non reproduits.**

## 5. Comment travailler maintenant

1. **Avant de proposer un nom, une structure ou un lot**, chercher dans ces documents : `acteurs-et-acces.md`,
   `cible.md`, `outils-profils-…`, `plan-de-finition.md`, `kit-atelier.md`, `docs/ui/audit.md`, `docs/fonctionnalites.md`.
2. **Citer le lot ou le numéro existant** (lot 3, K1, G14, D-58) plutôt que créer une lettre ou un nom nouveau.
3. **Dire « étend X » ou « nouveau »** à chaque proposition, avec le chemin de X.
4. **Ne pas recopier** un tableau d'un autre document : le citer, car les chiffres divergent déjà.

## 6. Ce que ce rapprochement ne couvre pas

- Je n'ai pas relu en entier `docs/fonctionnalites.md` (997 lignes), `docs/ui/guide-interface.md`, `distribution-des-acces.md`,
  `profils-acces.md`, `ecosysteme.md` ni `synthese.md` : d'autres redoublements sont possibles.
- Les numéros des lots existants (« lot 3 », « K1 », « J8 ») viennent de documents dont **les numérotations se
  chevauchent** (la série J-a à J-i de `decisions.md`, J1 à J11 ailleurs). Il faut les citer avec le fichier.
