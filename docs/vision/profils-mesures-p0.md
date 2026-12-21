# Mesures du lot P0 : R2, R4, R5, R6 et leviers natifs (21/12/2026)

*Statut : relevé. Ce document ne change aucun code. Il consigne ce que fait l'Atelier **aujourd'hui** (branche
`profils-p0-mesures`, partie de `main`), pour que la conception des profils
([`profils-et-espace-atelier.md`](profils-et-espace-atelier.md), § 6 et § 7 bis) parte de faits.
Chaque ligne renvoie à sa preuve : une ligne de code, un test de caractérisation, ou une mesure sur le pod.
R1 (identité d'une étape de composition après une approbation) est mesuré à part, dans
`atelier-src/tests/test_composition_profil_r1.py`.*

**Aucune valeur de secret n'a été lue, affichée ni consignée.** R2 est établi par la lecture du code et par des
tests dont les valeurs sont factices : on ne compare que des **noms** de variables et des droits de fichiers.

Les tests de caractérisation figent l'état du jour ; ils échouent si cet état change. Cet échec n'est pas une
régression : c'est une décision à relire. Chacun a été éprouvé par une mutation du code qu'il décrit, puis
restauré (jeton GitHub laissé dans l'environnement, `delete` retiré du filtre `kubectl`, `agents` ajouté à la
synchronisation : six échecs, tous attendus).

| Fichier | Ce qu'il fige |
|---|---|
| `atelier-src/tests/test_caracterisation_tour_code.py` | R5 et R2 : arguments du CLI, clés de `--settings`, environnement d'un tour (par noms), gardes |
| `atelier-src/tests/test_caracterisation_onyxia_atelier.py` | R6 : ce qu'un `deploiement.pod = atelier-0` exposerait, ce que le filtre laisse passer et refuse |
| `atelier-src/tests/test_caracterisation_synchro_kit.py` | R4 : ce que la synchronisation de `~/.claude` emporte, ce que l'Atelier ne livre pas |

## 1. R5 : ce qu'un tour `code` reçoit réellement

**Verdict : un tour `code` et un tour `assistant` partent avec exactement la même ligne de commande et les mêmes
réglages.** Ce qui les distingue n'est pas dans `--settings` mais dans le seul fichier `--mcp-config`
(en-tête `X-Atelier-Profil` du serveur `atelier`) et dans le `CLAUDE.md` du dossier. Le plafond d'une nature de
session n'est donc posé ni par un drapeau natif, ni par une règle `allow`/`deny` : il vit côté serveur
(`profil_effectif`), et le CLI, lui, ne le sait pas.

| Mesure | Résultat | Preuve | Conséquence pour la note |
|---|---|---|---|
| Arguments du CLI pour `code` et pour `assistant` | Identiques : `-p`, `--input-format`, `--output-format`, `--include-partial-messages`, `--verbose`, `--permission-prompt-tool stdio`, `--permission-mode <mode>`, `--settings <json>`, `--session-id` (ou `--resume`), `--mcp-config <fichier>`, `--strict-mcp-config` ; plus `--effort` et `--model` quand ils sont demandés | `harness.py:1048-1087` ; `test_caracterisation_tour_code.py::test_la_ligne_de_commande_est_la_meme_pour_le_code_et_l_assistant` | § 3 quater confirmé : l'exécution est celle de Claude Code, la nature de session n'y apparaît pas. Un profil devra être **compilé** dans ces arguments ou dans le fichier MCP, il n'a aujourd'hui aucun emplacement natif |
| Clés de `--settings` sans règle imposée | `env` et `permissions` seulement. `permissions.deny` = `WebSearch` + `Read(//<dossier des secrets>/**)` ; `permissions.allow` = les **neuf** lectures du navigateur (`mcp__chrome-devtools-mcp__list_pages`, `take_snapshot`, `take_screenshot`, `wait_for`, `list_console_messages`, `get_console_message`, `list_network_requests`, `get_network_request`, `get_css_styles`). Ni `hooks`, ni `defaultMode`, ni `additionalDirectories` | `harness.py:847-868`, `navigateur.py:286-345` ; `…::test_les_reglages_d_un_tour_sans_regle_imposee` | La note disait « `allow`/`deny` réels à lister » : les voici. Aucune règle d'outil natif (`Bash`, `Edit`, `Write`) n'est posée pour un agent code : tout passe par le **mode** de permission et par le pont de décision |
| `--settings` pour `code` contre `assistant` | **Égaux** | `…::test_les_reglages_sont_les_memes_pour_le_code_et_l_assistant` | `reglages_du_profil` (Assistant) ne passe pas par le tour : l'écart R5 de la note est réel, et plus large que dit : même l'Assistant n'a pas de réglage propre dans le tour |
| `env` dans `--settings` | `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_MAX_CONTEXT_TOKENS`, et selon les réglages `CLAUDE_CODE_MAX_OUTPUT_TOKENS`, `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY`. Aucune clé | `harness.py:621-646` ; `…::test_les_cles_de_env_dans_les_reglages` | Un profil peut y poser des variables, mais il n'y en a aucune de nature à restreindre |
| Règles d'un agent lancé | `regles_imposees` s'ajoutent à `allow` (après les neuf lectures) et à `deny` (après WebSearch et secrets). C'est la **seule** voie d'un `allow` d'outil natif, et elle ne sert qu'aux agents lancés | `harness.py:1621-1636` ; `…::test_les_regles_imposees_a_un_agent_lance_rejoignent_allow_et_deny` | La voie existe pour les agents lancés : un profil d'outils peut la réutiliser sans rien inventer. Pour une conversation de code, il faudrait la brancher sur `profil_effectif` |
| Hooks | Aucun hook n'est passé par `--settings`. Les gardes viennent de `~/work/.claude/settings.json` (lien depuis `~/.claude/`), posées par l'exécuteur des gardiens au démarrage : `garde_bash` (matcher `Bash`) et `garde_navigation`, plus ceux de wikichat | `gardiens/__main__.py:96-108`, `claude_home.py:111-186` ; `…::test_il_n_y_a_que_deux_gardes_a_ecrire_hors_de_bash_et_de_la_navigation` | Un tour dépend donc du fichier global, et de la présence du service des gardiens, pour ses gardes (`couches-d-un-agent.md` § 3 confirmé). Si l'octroi de niveau 3 est livré, ses refus ne peuvent pas reposer seulement sur ces hooks globaux |
| Mode de permission | `--permission-mode` = choix de la conversation, sinon défaut du projet, sinon défaut du service ; `--permission-prompt-tool stdio` pour que le CLI demande à l'Atelier | `harness.py:1057-1060` ; `sessions.py:1717-1723` | Le mode est un levier natif employé ; il est partagé par les deux natures |

## 2. R2 : A1, A2, A3, A8 (lecture du code, valeurs jamais lues)

**Verdict : A1 partiel, A2 ouvert, A3 non requalifié ici, A8 ouvert.** La condition d'arrêt de P5 (octroi de
niveau 3 non livré tant que R2 n'est pas levé) **tient toujours**.

| Constat | État du 21/12 | Preuve | Conséquence pour la note |
|---|---|---|---|
| **A1** : l'agent voit la clé propriétaire, le jeton GitHub, la clé du modèle | **Partiel.** Le **jeton GitHub** n'est plus dans l'environnement d'un tour (retiré, git le lit par un fichier et un `credential helper`). **Restent** : `ATELIER_OWNER_KEY` et `ATELIER_LLM_API_KEY` (le chart les monte dans le service ; le tour part d'une copie de l'environnement), `ANTHROPIC_API_KEY` (posée depuis `llm_api_key`), et `ATELIER_MCP_KEY` (= la clé propriétaire) | `harness.py:655-658`, `:680-682`, `:703` ; `charts/atelier/templates/statefulset.yaml:87-101` ; `env_secrets.py:45-56` ; `…::test_l_environnement_d_un_tour_porte_la_cle_proprietaire_et_la_cle_du_modele` | Un agent code qui lance `printenv` lit la clé propriétaire. Le profil `mainteneur` et l'octroi de niveau 3 restent conditionnés à la sortie des secrets de l'environnement du tour |
| Le fichier d'environnement des secrets | `~/work/.secrets/claude-env.sh`, écrit en **0600** : protégé des autres utilisateurs Unix, **pas de l'agent**, qui est le même utilisateur. Il porte les valeurs de toutes les références (clé propriétaire, base du pool, secrets des projets) | `env_secrets.py:100-125` ; `…::test_le_fichier_d_environnement_des_secrets_est_protege_en_0600` (sous Linux) | Le 0600 n'apporte rien contre un agent. La seule protection est le refus d'outil ci-dessous, qui est partiel |
| Lecture de `~/work/.secrets/` par l'agent | **Fermée pour l'outil `Read`** (règle `deny` de chaque tour) **et pour une commande `Bash` qui nomme le dossier** (hook `garde_bash`, quand le service des gardiens a posé le hook). **Ouverte** pour une commande qui n'en nomme pas le chemin : `printenv`, `env`, `echo "$ATELIER_OWNER_KEY"`, `/proc/self/environ` | `navigateur.py:247-255` ; `garde_bash.py:47-52` ; `…::test_le_hook_du_socle_refuse_le_dossier_des_secrets_mais_pas_l_environnement`, `…::test_le_refus_du_dossier_des_secrets_ne_porte_que_sur_l_outil_read` | Les deux protections se contournent par l'environnement : fermer A1 passe par **retirer** les variables du tour, pas par ajouter des refus |
| **A2** : la clé propriétaire sert de clé d'agent | **Ouvert.** Le fichier MCP de chaque tour envoie `Authorization: Bearer ${ATELIER_MCP_KEY}` ; la référence se résout dans l'environnement du tour en la clé propriétaire (`ATELIER_MCP_KEY == ATELIER_OWNER_KEY`). Le profil voyage par un en-tête que l'agent peut omettre ou changer | `mcp_sync.py:793-795` ; `env_secrets.py:56` ; `…::test_la_cle_du_serveur_atelier_est_celle_du_service`, `…::test_seul_le_fichier_mcp_distingue_le_code_de_l_assistant` | Le résolveur côté serveur (`profil_effectif`) tient la frontière tant que l'agent ne retire pas l'en-tête de **restriction** ; mais un agent qui a la clé peut appeler `/mcp` hors de son processus. Le jeton par conversation reste le préalable de P5 |
| **A3** : « réservé » n'est appliqué que dans le mandataire Onyxia | **Inchangé** : `OUTILS_RESERVES` (`expose_public`, `unexpose_public`) n'est lu que par `onyxia_projet.py`. La classe `RESERVEE` des commandes `atelier_*` est, elle, appliquée par le catalogue (`ctx.est_la_personne`) | `onyxia_projet.py:62`, `:322` ; `commandes/catalogue.py:550` ; `…::test_l_exposition_publique_est_refusee` | Non requalifié sur le pod (lecture du code seulement). Un appel `gateway_call_tool` vers le pool d'un nom réservé n'a pas été rejoué ici |
| **A8** : `chemins_proteges` jamais appliqué | **Ouvert.** Le champ est validé dans le schéma `ProjetJson` et lu **nulle part ailleurs** ; il n'existe aucun hook sur `Write`/`Edit` (seuls `garde_bash` et `garde_navigation` existent). `kit-atelier.md` § 3 prévoit ce hook, il n'est pas livré | `commandes/structure.py:157`, `:176` ; `…::test_il_n_y_a_que_deux_gardes_a_ecrire_hors_de_bash_et_de_la_navigation` | Un agent code peut éditer les garde-fous qui le cadrent. Le profil `mainteneur` ne peut pas se reposer sur `chemins_proteges` |
| Sortie du jeton GitHub | **Fermée** dans l'environnement du tour. Le fichier `github_token` est lisible de l'agent par `Bash` sans nommer `.secrets` (`cat "$HOME/work/.sec"*`) : non éprouvé ici, à ne pas supposer fermé | `harness.py:655-664` ; `…::test_l_environnement_d_un_tour_porte_la_cle_proprietaire_et_la_cle_du_modele` | Ne pas déclarer A1 fermé sur la seule foi du retrait de la variable |

## 3. R4 : skills, commandes, sous-agents, plugins

**Verdict : l'Atelier ne pose rien de lui-même ; il recopie seulement `skills` et `commands` entre le volume et le `HOME`.**

| Mesure | Résultat | Preuve | Conséquence pour la note |
|---|---|---|---|
| Ce que `claude_home` synchronise | `projects`, `sessions`, `session-env`, `skills`, `commands`, dans les **deux** sens. `agents` et `plugins` : **jamais**. Les réglages ne sont pas recopiés : un seul fichier, `settings.json`, lien vers le volume | `claude_home.py:20` ; `…::test_les_dossiers_synchronises`, `…::test_skills_et_commandes_passent_dans_les_deux_sens` | Une livraison de profil en **sous-agents** ou en **plugin** ne survit pas à un redémarrage du pod : le `HOME` repart de l'image |
| Redémarrage du pod | Les `skills` reviennent, les `agents` non | `…::test_apres_un_redemarrage_les_agents_ne_reviennent_pas` (HOME simulé neuf, rien n'est supprimé) | `agents` doit rejoindre `_SYNC_DIRS` (ou le kit être posé à chaque démarrage) avant tout lot P7 sur les sous-agents |
| `<projet>/.claude/` | N'entre pas dans la synchronisation (le CLI le lit de lui-même depuis le dossier) | `…::test_le_dossier_claude_d_un_projet_n_entre_pas_dans_la_synchronisation` | Les skills **de projet** sont la voie sans code : elles vivent dans le dépôt du projet, chargées par le CLI sur chaque surface (mesuré : listées en `-p`, `kit-atelier.md` § 1, CLI 2.1.287) |
| Kit livré par l'Atelier | **Aucun.** `atelier-src/kit/` n'existe pas ; aucun module n'écrit dans `~/.claude/{commands,skills,agents}` | `…::test_l_atelier_ne_livre_aucun_kit`, `…::test_aucun_module_ne_pose_de_commande_de_skill_ni_de_sous_agent` | Les commandes `/verifier`, `/reprendre`, `/fin-de-lot`, `/proposer` annoncées par `structure-projet.md` sont toujours absentes |
| Vérificateur de cohérence | `coherence._config_temporaire` copie `commands`, `skills`, `plugins` et `agents` dans la configuration d'essai : il verrait des sous-agents que le tour de l'Atelier ne retrouverait pas après un redémarrage | `coherence.py:483-486` ; `…::test_le_verificateur_de_coherence_copie_les_quatre_familles` | La preuve de conformité C0 doit lire **ce que le tour reçoit**, pas ce que le vérificateur copie |
| Effet de `--strict-mcp-config` sur les sous-agents | **Non mesuré.** La documentation de Claude Code dit qu'un sous-agent n'hérite ni de `--settings` ni de `--strict-mcp-config` ; `kit-atelier.md` § 1 le note à tester | `kit-atelier.md:27-29` | Tant que ce n'est pas mesuré, aucun sous-agent ne reçoit un outil à garde |

## 4. R6 : Onyxia pour le pod de l'Atelier

**Verdict : rien ne refuse `atelier-0` (A4 ouvert), mais `exec`, `read_file`, `write_file` n'y fonctionnent pas
aujourd'hui, faute de Jupyter dans ce pod.** La protection actuelle est donc **un fait d'infrastructure**, pas une règle :
elle tombe si l'on active le mode shell d'Onyxia ou si le pod reçoit un pont d'exécution.

| Mesure | Résultat | Preuve | Conséquence pour la note |
|---|---|---|---|
| Un `deploiement.pod = "atelier-0"` est-il refusé ? | **Non** : le schéma l'accepte, la borne se construit, `pod_admis("atelier-0")` est vrai. Aucune règle ne nomme ce pod | `commandes/structure.py:105-143`, `onyxia_projet.py:138-181` ; `…onyxia_atelier::test_rien_ne_refuse_le_pod_de_l_atelier` | A4 reste ouvert. Le niveau 3 n'est pas « le niveau 1 avec ce pod » : il faut une règle qui **nomme** ce pod |
| Outils visibles pour un agent code lié à ce pod | **Sept** : `exec`, `job_poll`, `read_file`, `write_file`, `list_files`, `session_status`, `project_bind` | `onyxia_projet.py:199-259`, `:389-436` ; `…::test_les_outils_visibles_sont_les_sept_de_la_borne` | La liste du niveau 1 est celle-ci, sans service ni GPU (le pod est déclaré seul) |
| Arguments imposés | `project_bind` : `session_id=proj-atelier`, `pod=atelier-0`, `project=atelier`, `namespace` absent. Les six autres : `session_id` de la session du projet, déduite de la cible | `…::test_les_arguments_imposes`, `…::test_la_session_est_imposee_et_un_autre_pod_est_refuse` | Un argument qui vise un autre pod ou une autre session est refusé |
| Chemins et commandes | **Aucune restriction de chemin ni de contenu** : `read_file`/`write_file`/`list_files` passent sur `~/work/.secrets/…` et `~/work/.claude/settings.json` ; `exec` passe `printenv`, `ls ~/work/.secrets`, `kill -TERM 1` | `…::test_aucun_chemin_n_est_protege_en_lecture_ni_en_ecriture`, `…::test_exec_passe_toute_commande_qui_n_est_pas_un_pilotage_du_cluster` | **Si** l'exécution devenait possible sur ce pod, un agent y lirait la clé propriétaire et pourrait réécrire les garde-fous. L'octroi de niveau 3 doit **ajouter** un filtre de chemins et de commandes, absent du niveau 1 |
| Ce que le filtre refuse bien | `kubectl`/`helm` modificateurs (scale, delete, apply, patch, rollout, upgrade, …, y compris coupés par `\`) ; mode `shell` (`session_start`, `project_bind`, `project_start`, `exec`) ; `expose_public`/`unexpose_public` ; tout outil hors des sept ; `kubectl get/describe/logs` et `auth can-i` passent | `onyxia_projet.py:267-310` ; `…::test_kubectl_et_helm_modificateurs_sont_refuses_par_exec`, `…::test_le_mode_shell_est_refuse` | Les « refusés même octroyé » du § 7 bis (mode shell, `kubectl`/`helm`, exposition) **existent déjà** ; la lecture de `~/work/.secrets/` n'existe pas |
| **Mesure sur le pod** : exécuter dans `atelier-0` | `exec` sur une session attachée à `atelier-0` (`atelier-push`) → `NOT_A_JUPYTER_POD` : « le pod `atelier-0` n'exécute pas Jupyter : exec, read_file, write_file, list_files, job_poll et push_repo n'y fonctionnent pas ». Le seul chemin proposé est `session_start(mode='shell')` « si `SHELL_MODE_ENABLED` est actif », que la passerelle refuse (`_refuser_le_mode_shell`). Quatre sessions Onyxia sont pourtant **attachées** à ce pod (`gs-atelier`, `gs-atelier2`, `atelier-push`, `lecteur-lecture`), ouvertes par un connecteur Onyxia (auteur non établi) | appel `exec` du 21/12/2026 par le connecteur Onyxia de l'Atelier, sans autre effet | Pour un projet « Atelier » au niveau 3, **exec, lecture, écriture ne fonctionnent pas** sans changer le pod (Jupyter ou pont) ou ouvrir le mode shell. C'est un deuxième préalable, à décider par la personne, avant d'écrire l'octroi : il engage la surface d'attaque du pod qui porte la clé |
| Ce qu'un octroi de niveau 3 aurait à classer | **Outils visibles à classer** : `exec`, `write_file` (engageants), `read_file`, `list_files`, `job_poll`, `session_status` (réversibles, lecture). **Outils absents aujourd'hui, à ajouter ou à écarter** : `workload_restart` (engageant), `workload_status`, `workload_logs`, `workload_events`, `pod_info` (lecture ; logs et événements peuvent contenir des secrets : à filtrer), `volume_resize`, `pull_artifact`, `push_repo`, `project_start`, `pod_register`, `session_start`, `session_stop`, `list_pods` | `…::test_les_outils_d_exploitation_du_pod_ne_sont_pas_visibles_pour_un_agent_code`, `onyxia_projet.py:199-259` | § 7 bis dit « exec, écriture, redémarrage engageants » : il faut aussi trancher `workload_logs`/`workload_events` (lecture, mais ils peuvent répéter des secrets) et ne **pas** ouvrir `volume_resize`/`pull_artifact`/`push_repo` sans décision |

## 5. Leviers natifs de Claude Code

Deux sources : l'aide du CLI **local** (`claude --help`, version **2.1.86**, très en retard sur celui du pod,
2.1.28x), et ce que les documents de l'Atelier ont déjà **mesuré sur le pod**.
**La version du CLI du pod n'a pas pu être mesurée ce jour** : `exec` n'y fonctionne pas (`NOT_A_JUPYTER_POD`,
§ 4) et je n'ai pas contourné ce refus. Les colonnes « appliqué » ne sont donc **pas** établies pour la version actuelle du pod.

| Levier | Accepté (aide locale 2.1.86) | Employé par l'Atelier | Appliqué / ignoré, mesuré sur le pod | Conséquence pour la note |
|---|---|---|---|---|
| `--tools <liste>` | oui (`""` = aucun outil natif, `default`) | **non** (`harness.py` ne le passe pas) | non mesuré ; `etat-des-lieux-et-roles.md:177-180` le liste parmi les essais à faire | Candidat naturel pour poser **l'ensemble** des outils natifs d'un profil ; à mesurer avant d'écrire le code |
| `--disallowedTools` | oui | **non** | **Appliqué** pour `WebSearch` : « l'outil disparaît de la liste du modèle » (`navigateur-atelier.md:237`), version non datée ; l'Atelier emploie `permissions.deny` pour le même effet | Équivalent d'un `deny` ; rien à gagner à l'employer s'il reste dans `--settings` |
| `--allowedTools` | oui | **non** (les `allow` passent par `--settings`) | non mesuré | Même effet qu'un `allow` ; sans `dontAsk`, ne ferme rien |
| `--agents <json>` | oui | **non** | non mesuré ; `harnais-et-serveur-mcp.md:138` le range « au plus haut rang après la politique gérée » | Voie de livraison d'un sous-agent **sans fichier** : contourne le défaut R4 (`agents` non synchronisé). À mesurer |
| `--add-dir` | oui | **non** | non mesuré | Sans objet pour un profil ; utile pour ouvrir un second dossier |
| `--plugin-dir` | oui (« pour cette session seulement ») | **non** | non mesuré (`kit-atelier.md:29`) | Une livraison **par tour**, donc compatible avec un profil choisi par session ; ne vaut pas pour VS Code ni le terminal |
| `--append-system-prompt` | oui | **non, délibérément** | **Accepté sans effet** : « le drapeau est accepté sans erreur mais la consigne n'atteint pas le modèle servi par la passerelle LLM » (mesuré sur le pod, `harness.py:1074-1077`) | Les consignes d'un profil passent par `CLAUDE.md`, pas par ce drapeau |
| `--system-prompt` | oui | non | non mesuré, mais même chaîne que le précédent : à tenir pour **sans effet** jusqu'à mesure | Ne pas s'y appuyer |
| `--setting-sources` | oui (`user`, `project`, `local`) | **non** | non mesuré | Permettrait d'ignorer le `settings.json` global (et ses hooks) : à mesurer avant d'écrire un profil qui ne doit pas en dépendre |
| `--settings` | oui (fichier ou JSON) | **oui**, un seul par tour | **Appliqué** : `permissions` et `env` ; `env` prime sur `~/.claude/settings.json` mesuré en 2.1.281 (`harness.py:621-631`). `PostToolUse` « se déclenche avec `--settings` » (`kit-atelier.md`, 2.1.287) **contredit** « les hooks passés par `--settings` ne sont pas pris » (`couches-d-un-agent.md:151`) | **À re-mesurer** : si les hooks par `--settings` s'appliquent, un profil peut porter ses gardes **par session** au lieu de dépendre du fichier global |
| `--mcp-config` + `--strict-mcp-config` | oui | **oui** | **Appliqué** (c'est le canal du profil d'accès) ; les références `${…}` y sont développées par le CLI (mesuré 2.1.281) | Le fichier MCP est aujourd'hui **le seul** porteur de la nature de session |
| `--permission-mode`, `--permission-prompt-tool stdio` | oui | **oui** | **Appliqué** (contrôle de `system/init` et des contrôles par `faux_claude`) | Levier déjà employé |
| `--resume`, `--session-id`, `--model`, `--effort` | oui | **oui** | **Appliqué** (mesures d'effort du 16/09 : `test_effort_partout.py`) | Employés |
| Réglages gérés (`/etc/claude-code/managed-settings.json`, `managed-mcp.json`) | sans objet (fichier, pas un drapeau) | **non** : aucun fichier de ce genre dans le dépôt, le chart ni les scripts d'installation | **non mesuré** : « le CLI lancé en `-p --input-format stream-json` lit-il les réglages gérés ? » est la question 2 de `harnais-et-serveur-mcp.md` § 13 ; le pod a-t-il un `root` pour y écrire hors de portée des agents (question 1) : non établi | C'est l'emplacement que la note donne au **plafond** (« réglages gérés »). **Non confirmé** : la note ne doit pas le présenter comme acquis |
| Hooks par session | via `--settings`, voir plus haut | **non** (hooks globaux seulement) | contradiction relevée plus haut | À re-mesurer |
| Commandes, skills, sous-agents **de projet** (`<projet>/.claude/…`) | sans objet (dossier) | **non posés**, mais lus par le CLI | **Appliqué** : « listés (`skills`, `agents`), commandes exécutées » en `-p` (`kit-atelier.md` § 1, CLI 2.1.287) | La voie de livraison **sans code** : un fichier dans le dépôt du projet |

## 6. Ce que P0 change dans la note de conception

À reporter dans `profils-et-espace-atelier.md`, **sans que ce relevé le fasse** (note sur une autre branche) :

1. **§ 3 quater, § 5 bis, R5** : la nature de session n'apparaît ni dans les arguments du CLI ni dans `--settings` ;
   elle est dans le fichier MCP et dans le serveur. Un profil d'outils devra donc **écrire** ces emplacements
   (aujourd'hui vides pour les outils natifs) : `permissions.allow`/`deny`, éventuellement `--tools`.
2. **R2** : la condition d'arrêt de P5 est confirmée. Précision : la fermeture d'A1 passe par le **retrait** des
   variables du tour (`ATELIER_OWNER_KEY`, `ATELIER_LLM_API_KEY`, `ATELIER_MCP_KEY`, `ANTHROPIC_API_KEY`) et leur
   remplacement par un jeton par conversation ; un refus de plus ne suffit pas. A8 est un préalable de plus pour
   `mainteneur`.
3. **R4** : `agents` (et `plugins`) ne survivent pas à un redémarrage. Prérequis de P7 si les sous-agents sont livrés
   par fichier ; sinon `--agents` (à mesurer).
4. **R6 / § 7 bis** : le niveau 3 a **deux** préalables en plus de R2 : (a) un filtre de chemins et de commandes sur
   ce pod, inexistant aujourd'hui ; (b) un moyen d'exécuter dans ce pod, qui **n'existe pas** (pas de Jupyter,
   mode shell refusé). Sans (b), l'octroi serait vide ; en le résolvant, la personne choisit la surface du pod qui
   porte la clé.
5. **Leviers natifs** : le seul levier **dont l'effet est prouvé sur le pod** et qui n'est pas employé est
   `--disallowedTools` (équivalent d'un `deny`). `--tools`, `--agents`, `--plugin-dir`, `--setting-sources`, les hooks par
   `--settings` et les réglages gérés restent à mesurer **sur le pod**, par un faux tour contrôlé par `lire_init`
   (`coherence.py:401`), quand l'accès à un pod Jupyter portant le même CLI sera donné.

## 7. Ce qui n'a pas pu être mesuré

- **La version et les drapeaux du CLI du pod** : `exec` sur `atelier-0` est refusé (`NOT_A_JUPYTER_POD`). Aucun autre
  chemin n'a été tenté (le mode shell est un geste de la personne ; un autre pod ne porte pas forcément le même CLI).
- **A3 sur le pod** (un nom réservé du pool atteint par `gateway_call_tool`) : lecture du code seulement.
- **Le comportement des hooks passés par `--settings`** et **des réglages gérés** en `-p` : contradiction ou question
  ouverte dans les documents, aucun essai ce jour.
- **L'héritage de `--strict-mcp-config` par un sous-agent.**
- **Le contenu réel du `~/work/.claude/settings.json` du pod** (hooks posés) : non lu, par prudence sur les secrets de
  l'environnement qu'il porte pour VS Code (`claudeCode.environmentVariables`) ; seule la fabrique du fichier a été lue.
- **Windows** : le test sur le 0600 de `claude-env.sh` est ignoré hors Linux.
