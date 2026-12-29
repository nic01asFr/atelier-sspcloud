"""Écrit dans le projet ce qu'une session ne peut pas deviner.

Une conversation ignore le nom sous lequel elle parle au coordinateur et le
projet dont elle relève : ce sont des décisions de l'Atelier, prises au
lancement. Sans les lui dire, elle appelle un outil pour se situer — ou pire,
travaille à côté, en écrivant ses notes dans un projet qu'elle a deviné.

`--append-system-prompt` semblait la voie naturelle. Mesuré sur le pod : le
drapeau est accepté sans erreur, mais la consigne n'atteint pas le modèle
servi par la passerelle LLM. On passe donc par ce que Claude Code lit de
lui-même à l'ouverture d'un dossier, `CLAUDE.md` — mécanisme prévu pour cela,
lisible par un humain, et qui survit à tout changement de harnais.

Le fichier appartient au projet : on n'y tient qu'une section délimitée, et
on ne touche jamais au reste.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from mcp_gateway.atelier import assistant_projet

log = logging.getLogger("atelier.project_context")

DEBUT = "<!-- atelier:contexte -->"
FIN = "<!-- /atelier:contexte -->"


# Les outils `atelier_*` d'un agent code, lus à la source du filtre (le serveur
# `atelier` en profil `code`) : le contexte ne peut pas annoncer un outil que le
# serveur refuserait.
def _outils_du_profil_code() -> list[str]:
    try:
        from mcp_gateway.atelier.commandes.profils import OUTILS_DU_PROFIL_CODE

        return sorted(OUTILS_DU_PROFIL_CODE)
    except Exception:  # noqa: BLE001 — le contexte s'écrit même si le catalogue manque
        return []


def _lignes_onyxia(chemin: Path, slug: str, pool_a_onyxia: bool = True) -> list[str]:
    """Ce qu'Onyxia donne à CE projet — les outils réellement ouverts, pas une promesse."""
    from mcp_gateway.atelier.onyxia_projet import regles_code, situation_du_deploiement

    borne, raison = situation_du_deploiement(chemin, slug, pool_a_onyxia=pool_a_onyxia)
    if borne is None:
        return [f"- Onyxia : aucun outil. {raison[0].upper()}{raison[1:]}."]
    ouverts = []
    regles = regles_code(borne)
    if borne.pod is not None and borne.gpu:
        ouverts.append(
            f"exécuter du code et lire ou écrire des fichiers dans deux pods : le pod CPU {borne.pod} (par défaut) et "
            f"le pod GPU {borne.pod_de('gpu')} (`cible: \"gpu\"`, une fois lancé par gpu_switch)"
        )
    elif borne.pod is not None:
        ouverts.append(f"exécuter du code et lire ou écrire des fichiers dans le pod {borne.pod}")
    elif borne.gpu:
        ouverts.append(f"exécuter du code et lire ou écrire des fichiers dans le pod GPU {borne.pod_de('gpu')} (lancé par gpu_switch)")
    if borne.service is not None:
        ouverts.append(f"voir, démarrer et arrêter le service {borne.service}")
    if "gpu_switch" in regles:
        ouverts.append("prendre et rendre le GPU du projet, sans préempter celui d'un autre")
    return [
        "- Onyxia, borné au déploiement de ce projet : " + " ; ".join(ouverts) + ". Ni les autres"
        " pods, ni l'exposition publique.",
        "- Un pod du projet éteint (inactivité, suppression) est relancé par l'Atelier quand un appel échoue, et l'appel"
        " est rejoué : ne le relance pas à la main. Seuls `~/work` et ses sous-dossiers survivent à un arrêt : installe"
        " les paquets et garde les données et les poids là.",
    ]


# Ce que l'Assistant doit savoir d'Onyxia pour l'opérer sans improviser. Le 19/10, faute de ces lignes, il a enchaîné six
# `kubectl scale` par `exec` (tous morts en KERNEL_START_TIMEOUT), ouvert des sessions parasites et conclu « aucun
# pod » sans relister, alors que `gpu_switch` et `atelier_projet_deployer_declarer` étaient les gestes prévus.
LIGNES_ONYXIA_DE_L_ASSISTANT = [
    "",
    "### Onyxia : un geste par besoin",
    "",
    "- **Voir** : `list_pods` (pods et StatefulSets du namespace), `gpu_status` (qui tient le GPU unique ; une session"
    " en argument : `nvidia-smi` de son pod). Relis `list_pods` avant de conclure qu'un pod n'existe pas : un pod GPU"
    " met jusqu'à huit minutes à venir.",
    "- **Donner le GPU à un projet** : `gpu_switch(project=<slug du projet>)`, sans `preempt`. Le GPU est unique : si"
    " un autre projet le tient, dis-le à la personne, qui décide de le libérer (`gpu_release`). Tu ne préemptes pas.",
    "- **Relier un projet à son pod, son service ou son GPU** : `atelier_projet_deployer_declarer` (aperçu, puis accord de"
    " la personne ; `gpu=true` seul pour un projet qui n'a que son pod GPU). Sans cette déclaration, les agents du"
    " projet n'ont aucun outil Onyxia.",
    "- **Jamais** `kubectl`, `helm` ni `scale` qui modifient le cluster, lancés par `exec` : le filtre les refuse. Lire"
    " (`kubectl get`, `describe`, `logs`) est libre.",
    "- Un outil échoue de la même façon trois fois (`KERNEL_START_TIMEOUT`, `POD_UNREACHABLE`…) : arrête, dis à la"
    " personne ce qui échoue et attends sa réponse. Ne cherche pas une autre voie à l'aveugle.",
]


def _bloc_assistant(chemin: Path) -> list[str]:
    return [
        DEBUT,
        "## Ce dossier dans l'Atelier",
        "",
        f"Tu es l'Assistant de l'Atelier, dossier `{chemin}`. Ce texte est le même dans"
        " l'Atelier, dans VS Code et au terminal ; l'Atelier le régénère.",
        "",
        "- Ton profil : toutes les commandes `atelier_*` (projets, conversations, carte,"
        " « À valider », journal), les méta-outils `gateway_find_tools` et"
        " `gateway_call_tool` pour tout le reste, wikichat au complet.",
        "- Tes briefing et courrier arrivent par wikichat, au démarrage et à chaque"
        " message : ils ne sont pas répétés ici.",
        "- Pour agir dans un projet, confie le travail à ses agents plutôt que d'y écrire"
        " toi-même.",
        *LIGNES_ONYXIA_DE_L_ASSISTANT,
        "",
        "_Section tenue par l'Atelier._",
        FIN,
    ]


def _bloc_systeme(chemin: Path, connecteurs: list[str]) -> list[str]:
    """Ce que l'agent doit savoir quand le projet est l'Atelier lui-même.

    Trois couches (`docs/vision/espace-code-atelier.md` § 3), et rien qui change
    d'un tour à l'autre : ce fichier est écrit dans un dépôt, une valeur vivante
    le salirait à chaque message. L'état se lit par les commandes, qu'on nomme ici.
    Aucune valeur secrète : des noms et des chemins seulement.
    """
    protegees: list[str] = []
    try:
        zones = json.loads((chemin / "zones.json").read_text(encoding="utf-8"))
        protegees = [str(p) for p in (zones.get("protegee") or [])][:60]
    except (OSError, ValueError):
        protegees = []
    lignes = [
        "",
        "### Ce projet est l'Atelier lui-même",
        "",
        "Tu améliores l'Atelier que la personne utilise. Tu **proposes** : une branche"
        " `agent/<sujet>` ou la branche qu'on t'a donnée, un test qui aurait vu le défaut,"
        " une description honnête. Tu ne fusionnes pas, tu ne déploies pas, tu ne redémarres"
        " pas le pod : ces gestes sont à la personne.",
        "",
        "**Le noyau (standard).** Lis d'abord `CLAUDE.md` du dépôt, puis `docs/fonctionnalites.md`"
        " (ce qui existe, où est le code, ce qui manque) et `docs/vision/registre-des-defauts.md`"
        " (les défauts connus). `python3 scripts/verifier-zones.py main HEAD` dit dans quelle"
        " zone tombe ton changement avant que tu le proposes.",
    ]
    if protegees:
        lignes += [
            "",
            "Zone protégée (tu n'y touches pas ; décris le changement dans ta réponse) : "
            + ", ".join(f"`{p}`" for p in protegees)
            + ".",
        ]
    lignes += [
        "",
        "**Cette instance (personnalisée).** Ce que la personne a réglé ne se code pas dans le noyau :"
        " profils, consignes de projet, agents planifiés, connecteurs sont des données."
        + (
            " Connecteurs activés : " + ", ".join(f"`{c}`" for c in connecteurs) + "."
            if connecteurs
            else ""
        )
        + " Si une envie exige de toucher au noyau, il manque un point d'extension : propose de l'ajouter une fois.",
        "",
        "**Le suivi (état).** Il change à chaque tour : lis-le au moment voulu, il n'est pas écrit ici."
        " `atelier_carte` (vue d'ensemble), `atelier_lancements` (agents lancés), `atelier_a_valider`"
        " (ce qui attend la personne), `atelier_journal` (qui a fait quoi). Un lancement terminé porte"
        " sa fin et les permissions réglées : c'est ce dont une amélioration se juge.",
    ]
    return lignes


def bloc_contexte(
    slug: str,
    chemin: Path,
    *,
    branche: str = "",
    assistant: bool = False,
    titre: str = "",
    pool_a_onyxia: bool = True,
    systeme: bool = False,
    connecteurs: list[str] | None = None,
    adresse_assistant: str = "",
) -> str:
    """Le contexte de l'Atelier pour ce dossier, tel qu'il doit apparaître.

    `titre` : le nom que la personne a donné au projet. L'agent doit se dire sous
    ce nom, pas sous celui du dossier (`projet-sans-nom-2` pour un projet créé
    sans titre puis renommé « BigStarter »).

    Une seule fonction, et rien qui dépende de la surface : l'Atelier, VS Code,
    le terminal et un agent lancé lisent le même fichier, écrit par elle. Il
    porte ce que seul l'Atelier sait et qui ne change pas d'un tour à l'autre :
    le profil, les outils du projet, où exposer, comment joindre les autres
    projets. Le briefing et le courrier n'y sont jamais : le hook
    `SessionStart` de wikichat en est l'unique canal (lot B).
    """
    if assistant:
        return "\n".join(_bloc_assistant(chemin))
    outils = ", ".join(f"`{o}`" for o in _outils_du_profil_code()) or "(liste indisponible)"
    titre = (titre or "").strip()
    nom = titre if titre and titre != slug else slug
    # Sous son titre, avec le dossier dit à part : c'est le titre qu'on lit dans
    # l'Atelier, et l'identifiant du dossier ne change jamais.
    ou = f"dossier `{chemin}`" if nom == slug else f"dossier `{chemin}`, identifiant `{slug}`"
    lignes = [
        DEBUT,
        "## Ce projet dans l'Atelier",
        "",
        f"Tu travailles sur le projet **{nom}**, {ou}. Ce texte est le même"
        " dans l'Atelier, dans VS Code et au terminal ; l'Atelier le régénère.",
        "",
        "### Ton profil : agent code",
        "",
        "- Claude Code au complet (fichiers, Bash, recherche, sous-agents, WebFetch),"
        " les connecteurs choisis pour ce projet (`/mcp` les montre) et ton propre"
        " navigateur.",
        f"- De l'Atelier, les outils de ton projet seulement : {outils}. Le projet est"
        " celui de la conversation : tu n'as pas à le nommer.",
        "- wikichat, limité à ce projet : son état, ses notes, ta mémoire, la"
        " connaissance, la messagerie.",
        *_lignes_onyxia(chemin, slug, pool_a_onyxia),
        "",
        "### Ton identité et le coordinateur",
        "",
        "- Ton identité wikichat est automatique : n'appelle pas `register`. Ton"
        " briefing et ton courrier arrivent par wikichat, au démarrage et à chaque"
        " message ; ils ne sont pas répétés ici.",
        "- Ce que tu retiens avec `remember` n'appartient qu'à toi.",
        f"- Ce que tu écris avec `add_project_note` est partagé par toutes les"
        f" conversations de **{nom}**.",
        "",
        "### Te faire suivre",
        "",
        "- La personne lit ton déroulé en direct, et le champ `description` de chaque"
        " appel Bash est le libellé de l'étape : écris-le en français, en une courte phrase"
        " qui dit ce que tu fais (« Chercher le mot dans le projet »), pas en anglais.",
        "- Avant une série d'actions, dis en une phrase ce que tu vas faire et pourquoi ;"
        " après un résultat inattendu, ce que tu en conclus. Sans ces phrases, elle ne voit"
        " que des outils.",
        "",
        "### Joindre les autres projets",
        "",
        "Tu ne vois que ce projet. Pour qu'un autre projet voie ou fasse quelque chose,"
        " adresse-toi à ses agents : `list_sessions` montre qui est là,"
        " `contact_agent(target=…, message=…)` ou `send_message(channel=\"@<agent>\")`"
        " leur écrit. Tu ne lances pas d'agent et tu ne crées pas de tâche automatique :"
        " demande-le à la personne.",
        *(
            [
                "",
                f"L'Assistant de ton projet : `{adresse_assistant}`. Il parle à la personne et suit les agents"
                f" du projet : écris-lui (`send_message(channel=\"@{adresse_assistant}\")`) ce qu'elle doit savoir ou"
                " trancher. Sa réponse n'est pas l'accord de la personne.",
            ]
            if adresse_assistant
            else []
        ),
        "",
        "### Montrer ce que tu produis",
        "",
        "Un port ouvert sur le pod n'est joignable par personne : ne cherche pas"
        " d'URL publique, ne lance pas de serveur à la main pour le montrer. Une"
        " création = un dossier `artifacts/<nom>/` = une adresse sur l'hôte des"
        " applications ; `atelier_artefacts` la donne.",
        "",
        "- **Autonome** (fichiers) : `atelier_artefact_creer(nom)`, puis dépose"
        " tes fichiers dans `artifacts/<nom>/` (`index.html` s'ouvre à la racine,"
        " liens relatifs, tout embarqué : bac à sable sans réseau extérieur).",
        "- **Serveur** (processus) : `atelier_artefact_creer(nom, mode=\"serveur\")`,"
        " complète `artifacts/<nom>/artefact.json` (`commande` en liste avec `{port}`,"
        " `sante`, `protocoles`, `repertoire` relatif au dossier), puis"
        " `atelier_artefact_verifier` et `atelier_artefact_demarrer`.",
        "- `atelier_montrer(nom)` l'ouvre dans le panneau de la personne ;"
        " `atelier_navigateur_ouvrir(chemin=\"<nom>/\")` dans ton navigateur. Sans MCP,"
        " `~/work/bin/atelier-app`.",
        "- **Partager une application hors de l'Atelier** (si `atelier_diffusion_proposer`"
        " existe) : c'est toi qui la tiens. Fige une version (`atelier_version_figer`),"
        " propose-la, et suis ce que la réponse demande ; mises à jour, invitations, retour"
        " en arrière et journal passent aussi par `atelier_diffusion_*`. La personne n'a qu'à"
        " dire « Oui » sur la carte : ne lui demande ni clé, ni commande, ni page à ouvrir.",
        "",
        "### Le web",
        "",
        "- WebSearch n'existe pas ici (la passerelle LLM le simulerait) : pour"
        " chercher, ouvre `https://html.duckduckgo.com/html/?q=<mots>` avec ton"
        " navigateur. WebFetch lit une page dont tu as l'adresse.",
        "- Pour lire une longue page, préfère `evaluate_script`"
        " (`() => document.body.innerText.slice(0, 20000)`) à `take_snapshot`.",
    ]
    if systeme:
        lignes += _bloc_systeme(chemin, connecteurs or [])
    if branche:
        lignes += [
            "",
            "### Cette copie de travail",
            "",
            f"Tu es dans une copie du projet, sur la branche `{branche}`, ouverte pour ton"
            " travail (réparation d'un gardien ou tâche automatique). Travaille et commite ici seulement. Ne change pas de branche,"
            " ne touche pas à `main`, ne pousse rien : l'Atelier montre ta proposition"
            " à la personne, qui décide de la fusion.",
        ]
    lignes += ["", "_Section tenue par l'Atelier ; le reste du fichier est à vous._", FIN]
    return "\n".join(lignes)


IMPORT_DU_CONTEXTE = "@.atelier/contexte.md"


# Les copies de travail des agents lancés sur une branche (réparations des
# gardiens) : `<projet>/.atelier/reparations/<id>`. Sous `.atelier/`, que le
# gabarit ignore, elles n'apparaissent pas dans l'état du projet.
DOSSIER_DES_COPIES = Path(".atelier") / "reparations"


def dossier_du_contexte(settings: Any, cwd: Path, slug: str) -> Path | None:
    """Le seul dossier où le contexte de `slug` peut s'écrire, ou None.

    Le contexte s'écrivait dans le `cwd` de la conversation, quel qu'il soit.
    Le 24/09, une fiche dont le `cwd` était `/tmp` a produit `/tmp/CLAUDE.md`
    (le bloc de `projet-sans-nom-5`), que chargeait ensuite toute session
    lancée sous `/tmp`. Désormais :

    - un projet : exactement `~/work/projects/<slug>`, et seulement si le `cwd`
      de la conversation est ce dossier ;
    - une copie de travail du projet ouverte par l'Atelier pour un agent lancé
      sur une branche : `~/work/projects/<slug>/.atelier/reparations/<id>` ;
    - l'Assistant : son dossier, ou un sous-dossier de celui-ci ;
    - rien d'autre, jamais.
    """
    if not slug or slug in (".", "..") or "/" in slug or "\\" in slug:
        return None
    try:
        ici = Path(cwd).resolve()
        if slug == settings.assistant_slug:
            racine = Path(settings.assistant_root).resolve()
            ici.relative_to(racine)
            return ici
        attendu = (Path(settings.projects_dir) / slug).resolve()
        if Path(settings.projects_dir).resolve() not in attendu.parents:
            return None
    except (OSError, ValueError):
        return None
    if ici == attendu:
        return attendu
    copies = (attendu / DOSSIER_DES_COPIES).resolve()
    if ici.parent == copies and (ici / ".git").is_file():
        return ici
    return None


def branche_de_la_copie(dossier: Path) -> str:
    """La branche d'une copie de travail (`git worktree`), lue sans lancer git.

    Une copie porte un fichier `.git` (« gitdir: … ») ; son `HEAD` dit la
    branche. Un dossier de projet ordinaire (`.git` est un dossier) n'en a pas :
    le contexte ne dépend alors de rien d'autre que du projet.
    """
    marque = Path(dossier) / ".git"
    if not marque.is_file():
        return ""
    try:
        texte = marque.read_text(encoding="utf-8").strip()
        if not texte.startswith("gitdir:"):
            return ""
        gitdir = Path(texte.partition(":")[2].strip())
        if not gitdir.is_absolute():
            gitdir = (Path(dossier) / gitdir).resolve()
        tete = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    prefixe = "ref: refs/heads/"
    return tete[len(prefixe):] if tete.startswith(prefixe) else ""


def contexte_attendu(settings: Any, cwd: Path, slug: str) -> tuple[Path, str] | None:
    """Où le contexte de ce dossier s'écrit, et ce qu'il doit dire.

    Seule source du contenu, pour toutes les surfaces : l'Atelier avant un tour,
    le démarrage du service, un lancement. Rien ici ne dépend de qui demande.
    """
    dossier = dossier_du_contexte(settings, cwd, slug)
    if dossier is None:
        return None
    assistant = slug == settings.assistant_slug
    titre = ""
    if not assistant:
        try:
            from mcp_gateway.atelier.projects import ProjectStore

            titre = ProjectStore(settings).titre_choisi(slug)
        except Exception:  # noqa: BLE001 — le contexte s'écrit sans titre plutôt que de ne pas s'écrire
            titre = ""
    pool_a_onyxia = True
    if not assistant:
        try:
            from mcp_gateway.atelier.mcp_sync import _pool_enabled
            from mcp_gateway.atelier.onyxia_projet import SERVEUR_DU_POOL

            pool_a_onyxia = SERVEUR_DU_POOL in _pool_enabled(settings)
        except Exception:  # noqa: BLE001 — dans le doute, on suit la fiche du projet
            pool_a_onyxia = True
    systeme = False
    connecteurs: list[str] = []
    if not assistant:
        try:
            from mcp_gateway.atelier.carte import lire_pool
            from mcp_gateway.atelier.projects import ProjectStore

            fiche = next((p for p in ProjectStore(settings).list_projects() if p.slug == slug), None)
            systeme = bool(fiche and fiche.systeme)
            connecteurs = lire_pool(settings) if systeme else []
        except Exception:  # noqa: BLE001 — sans cette section, le contexte reste celui d'un projet ordinaire
            systeme, connecteurs = False, []
    bloc = bloc_contexte(
        slug,
        dossier,
        branche="" if assistant else branche_de_la_copie(dossier),
        assistant=assistant,
        titre=titre,
        pool_a_onyxia=pool_a_onyxia,
        systeme=systeme,
        connecteurs=connecteurs,
        adresse_assistant="" if assistant else assistant_projet.adresse_connue(settings, slug),
    )
    return dossier, bloc


def ecrire_contexte(cwd: Path, slug: str, settings: Any = None) -> bool:
    """Pose ou met à jour le contexte du projet.

    Là où le projet l'attend : `.atelier/contexte.md` si son `CLAUDE.md`
    l'importe (structure type), sinon la section délimitée de `CLAUDE.md`.
    Rien n'est écrit hors du dossier du projet (voir `dossier_du_contexte`).

    Retourne True si un fichier a changé. Rien n'est réécrit quand le contenu
    est déjà le bon : le fichier est souvent sous git, une modification sans
    objet salirait l'état du dépôt à chaque tour.
    """
    if settings is None:
        from mcp_gateway.atelier.config import get_settings

        settings = get_settings()
    if slug == settings.assistant_slug:
        # L'Assistant a son propre gabarit, à la racine de son dossier, que
        # toutes ses conversations lisent (`assistant.py`).
        from mcp_gateway.atelier.assistant import preparer_le_tour

        return preparer_le_tour(settings, cwd)
    if assistant_projet.projet_du_dossier(settings, cwd) == slug:
        return assistant_projet.preparer(settings, slug, cwd)
    attendu = contexte_attendu(settings, cwd, slug)
    if attendu is None:
        log.warning("contexte de %s non écrit : %s n'est pas le dossier du projet", slug, cwd)
        return False
    dossier, bloc = attendu
    chemin = dossier / "CLAUDE.md"
    try:
        ancien = chemin.read_text(encoding="utf-8") if chemin.is_file() else ""
    except OSError as exc:
        log.info("CLAUDE.md illisible dans %s : %s", dossier, exc)
        return False

    if ancien.lstrip().startswith(IMPORT_DU_CONTEXTE):
        return _ecrire_si_change(dossier / ".atelier" / "contexte.md", bloc + "\n")

    if DEBUT in ancien and FIN in ancien:
        avant, _, reste = ancien.partition(DEBUT)
        _, _, apres = reste.partition(FIN)
        nouveau = avant + bloc + apres
    elif ancien.strip():
        nouveau = ancien.rstrip() + "\n\n" + bloc + "\n"
    else:
        nouveau = bloc + "\n"
    if nouveau == ancien:
        return False
    return _ecrire_si_change(chemin, nouveau)


def importe_le_contexte(dossier: Path) -> bool:
    """Le `CLAUDE.md` du dossier commence-t-il par l'import du contexte ?"""
    try:
        return (Path(dossier) / "CLAUDE.md").read_text(encoding="utf-8").lstrip().startswith(IMPORT_DU_CONTEXTE)
    except OSError:
        return False


def ecrire_tous_les_contextes(settings: Any) -> int:
    """Régénère `.atelier/contexte.md` de chaque projet à la structure type.

    Au démarrage du service : VS Code et le terminal lisent le fichier sans
    qu'un tour de l'Atelier l'ait écrit avant eux. Seuls les projets qui
    importent le contexte sont touchés — le fichier y est ignoré par git. Un
    projet d'avant la structure garde sa section, réécrite à son prochain tour :
    le faire ici salirait d'un coup tous les `CLAUDE.md` suivis. Rend le nombre
    de fichiers changés.
    """
    racine = Path(settings.projects_dir)
    n = 0
    if not racine.is_dir():
        return 0
    for dossier in sorted(racine.iterdir()):
        if not dossier.is_dir() or dossier.is_symlink() or dossier.name.startswith("."):
            continue
        if not importe_le_contexte(dossier):
            continue
        if ecrire_contexte(dossier, dossier.name, settings):
            n += 1
    return n


def _ecrire_si_change(chemin: Path, contenu: str) -> bool:
    try:
        if chemin.is_file() and chemin.read_text(encoding="utf-8") == contenu:
            return False
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(contenu, encoding="utf-8")
    except OSError as exc:
        log.info("%s non écrit : %s", chemin, exc)
        return False
    return True
