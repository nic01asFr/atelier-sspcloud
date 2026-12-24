"""Ce qu'un lanceur peut autoriser à la place de la personne : le projet, pas au-delà."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mcp_gateway.atelier.decisions import Demande
from mcp_gateway.atelier.outils_conversation import OutilsAtelier, _Refus
from mcp_gateway.atelier.perimetre_du_lanceur import hors_perimetre


def _d(outil: str, **arguments: Any) -> Demande:
    return Demande(request_id="r1", session_id="s1", outil=outil, arguments=arguments)


@pytest.fixture()
def racine(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    return tmp_path


@pytest.mark.parametrize(
    "demande",
    [
        _d("Edit", file_path="src/a.py"),
        _d("Write", file_path="nouveau.txt"),
        _d("Read", file_path="src/a.py"),
        _d("Grep", pattern="x"),
        _d("Bash", command="pytest -q 2>&1 | tail -5"),
        _d("Bash", command="python -m lecteur serve"),
        _d("Bash", command="git add -A && git commit -m x"),
        _d("Bash", command="ls -la src && cat src/a.py"),
        _d("Bash", command="mkdir -p out; cp src/a.py out/"),
    ],
)
def test_dans_le_perimetre(demande: Demande, racine: Path) -> None:
    assert hors_perimetre(demande, racine) is None, demande.arguments


def _hors(racine: Path) -> list[Demande]:
    return [
        _d("Edit", file_path="/etc/passwd"),
        _d("Write", file_path=str(racine / ".secrets" / "cle")),
        _d("Edit", file_path=str(racine / ".git" / "config")),
        _d("Read", file_path="../autre/x"),
        _d("Bash", command="curl -s http://exemple.fr"),
        _d("Bash", command="git push origin main"),
        _d("Bash", command="rm -rf src"),
        _d("Bash", command="pip install requests"),
        _d("Bash", command="python -m venv .venv"),
        _d("Bash", command="cat ~/work/.secrets/llm_api_key"),
        _d("Bash", command="cat /etc/hosts"),
        _d("Bash", command="kubectl get pods"),
        _d("Bash", command="ls && curl x"),
        _d("Bash", command="docker ps"),
        _d("WebFetch", url="https://exemple.fr"),
        _d("mcp__onyxia__exec", code="x"),
        Demande(request_id="q", session_id="s", outil="AskUserQuestion", genre="question"),
    ]


def test_hors_du_perimetre_reste_a_la_personne(racine: Path) -> None:
    for demande in _hors(racine):
        assert hors_perimetre(demande, racine), (demande.outil, demande.arguments)


def test_un_lien_ne_fait_pas_sortir_du_projet(racine: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    dehors = tmp_path_factory.mktemp("dehors")
    (racine / "lien").symlink_to(dehors)
    assert hors_perimetre(_d("Write", file_path="lien/x"), racine)


def _outils(rec: Any, racine: Path) -> OutilsAtelier:
    outils = OutilsAtelier(store=None, projects=None, harness=None, apps=None)
    outils.store = SimpleNamespace(get=lambda _id: rec, settings=SimpleNamespace(projects_dir=racine.parent))
    return outils


def test_atelier_decider_applique_le_perimetre_aux_agents_supervises(racine: Path) -> None:
    rec = SimpleNamespace(supervise=True, slug=racine.name)
    outils = _outils(rec, racine)
    outils._garder_le_perimetre_du_lanceur(_d("Edit", file_path="src/a.py"))
    with pytest.raises(_Refus, match="attend la personne"):
        outils._garder_le_perimetre_du_lanceur(_d("Bash", command="git push"))


def test_une_conversation_de_la_personne_n_est_pas_concernee(racine: Path) -> None:
    outils = _outils(SimpleNamespace(supervise=False, slug=racine.name), racine)
    outils._garder_le_perimetre_du_lanceur(_d("Bash", command="git push"))
    _outils(None, racine)._garder_le_perimetre_du_lanceur(_d("Bash", command="git push"))


def _outils_avec_registre(rec: Any, racine: Path, demande: Demande | None) -> OutilsAtelier:
    outils = _outils(rec, racine)
    registre = SimpleNamespace(
        demande=lambda _id: demande,
        demande_tracee=lambda _id: None,
    )
    outils.harness = SimpleNamespace(decisions=registre)
    return outils


def test_une_autorisation_du_lanceur_dans_son_perimetre_se_passe_de_confirmation(racine: Path) -> None:
    supervise = SimpleNamespace(supervise=True, slug=racine.name)
    dedans = _d("Write", file_path="nouveau.txt")
    dehors = _d("Bash", command="curl http://exemple.fr")
    args = {"demande": "r1", "decision": "allow"}
    assert _outils_avec_registre(supervise, racine, dedans).decision_du_lanceur_sans_confirmation(args) is True
    assert _outils_avec_registre(supervise, racine, dehors).decision_du_lanceur_sans_confirmation(args) is False
    # Une règle retenue pour toujours reste le geste de la personne.
    assert _outils_avec_registre(supervise, racine, dedans).decision_du_lanceur_sans_confirmation({**args, "portee": "toujours"}) is False
    # Une conversation de la personne, ou une demande inconnue : jamais.
    ordinaire = SimpleNamespace(supervise=False, slug=racine.name)
    assert _outils_avec_registre(ordinaire, racine, dedans).decision_du_lanceur_sans_confirmation(args) is False
    assert _outils_avec_registre(supervise, racine, None).decision_du_lanceur_sans_confirmation(args) is False


def test_l_allegement_de_atelier_decider_suit_le_perimetre(racine: Path) -> None:
    from mcp_gateway.atelier.commandes.existants import _decider_allegement_du_lanceur
    from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, REVERSIBLE

    supervise = SimpleNamespace(supervise=True, slug=racine.name)
    outils = _outils_avec_registre(supervise, racine, _d("Edit", file_path="a.py"))
    allegement = _decider_allegement_du_lanceur(SimpleNamespace(outils=outils))
    assert allegement({"demande": "r1", "decision": "allow"}) == REVERSIBLE
    assert allegement({"demande": "r1", "decision": "deny"}) == REVERSIBLE
    assert _decider_allegement_du_lanceur(SimpleNamespace(outils=None))({"decision": "allow"}) == ENGAGEANTE


def _catalogue(outils: OutilsAtelier, tmp_path: Path) -> Any:
    from mcp_gateway.atelier.commandes.catalogue import Catalogue
    from mcp_gateway.atelier.commandes.existants import declarer_les_existants
    from mcp_gateway.atelier.commandes.journal import Journal

    catalogue = Catalogue(outils=outils, journal=Journal(tmp_path / "journal"))
    declarer_les_existants(catalogue)
    return catalogue


def _decider(catalogue: Any, **args: Any) -> Any:
    from mcp_gateway.atelier.commandes.modele import ORIGINE_MCP, Contexte

    ctx = Contexte(acteur="modele", origine=ORIGINE_MCP)
    return asyncio.run(catalogue.executer("atelier_decider", {"demande": "r1", "decision": "allow", **args}, ctx))


def test_hors_perimetre_pas_de_carte_mais_un_refus_qui_dit_pourquoi(racine: Path, tmp_path: Path) -> None:
    """Essai réel du 23/12 : une carte « Oui » sans raison, et le « Oui » aurait été refusé ensuite."""
    supervise = SimpleNamespace(supervise=True, slug=racine.name)
    outils = _outils_avec_registre(supervise, racine, _d("Bash", command="curl -s http://exemple.fr"))
    reponse = _decider(_catalogue(outils, tmp_path))
    assert reponse.statut == "refus"
    assert "confirmation" not in reponse.charge, "un « Oui » ne servirait à rien : pas de jeton"
    assert "sort du local" in reponse.charge["erreur"] and "attend la personne" in reponse.charge["erreur"]


def test_la_carte_d_une_autorisation_nomme_l_action(racine: Path, tmp_path: Path) -> None:
    ordinaire = SimpleNamespace(supervise=False, slug=racine.name)
    outils = _outils_avec_registre(ordinaire, racine, _d("Bash", command="git push origin main"))
    catalogue = _catalogue(outils, tmp_path)
    une_fois = _decider(catalogue)
    assert une_fois.charge["confirmation_requise"] is True
    assert une_fois.charge["apercu"]["action"] == "Bash — git push origin main"
    assert une_fois.charge["apercu"]["portee"] == "cette fois seulement"
    assert _decider(catalogue, portee="toujours").charge["apercu"]["portee"] == "toujours"


def test_une_demande_disparue_se_dit_sans_carte(racine: Path, tmp_path: Path) -> None:
    outils = _outils_avec_registre(None, racine, None)
    reponse = _decider(_catalogue(outils, tmp_path))
    assert reponse.statut == "refus" and "demande inconnue" in reponse.charge["erreur"]


def test_le_lanceur_refuse_toujours_mais_n_autorise_que_dans_son_perimetre(racine: Path) -> None:
    """Essai réel du 02/10 : le refus d'un `curl` hors périmètre était lui-même refusé."""
    supervise = SimpleNamespace(supervise=True, slug=racine.name)
    dehors = _d("Bash", command="curl -s http://exemple.fr")
    rendues: list[str] = []
    registre = SimpleNamespace(
        demande=lambda _id: dehors,
        demande_tracee=lambda _id: None,
        repondre=lambda _id, reponse: rendues.append(str(reponse.get("behavior"))) or True,
        clore=lambda _id: None,
        retenir=lambda _regle: None,
    )
    outils = _outils(supervise, racine)
    outils.harness = SimpleNamespace(decisions=registre)
    refus = outils._outil_decider({"demande": "r1", "decision": "deny", "motif": "hors projet"})
    assert refus["decision"] == "deny" and rendues == ["deny"], "un refus passe, même hors périmètre"
    with pytest.raises(_Refus, match="attend la personne"):
        outils._outil_decider({"demande": "r1", "decision": "allow"})
    assert rendues == ["deny"], "l'autorisation hors périmètre n'a rien rendu au CLI"


# Contournements relevés à la relecture du 03/10 : chacun faisait accepter par le
# lanceur une sortie du projet, ou l'accès aux clés.
CONTOURNEMENTS = [
    "cat foo/../../etc/passwd",
    "cat ./../x",
    "cat src/../../x",
    "echo hi >../../x",
    "echo hi >/tmp/x",
    "echo hi > ../x",
    "echo hi &>/tmp/x",
    "cat <../x",
    "cat $HOME/.ssh/id_rsa",
    "cat ${HOME}/x",
    "ls $(echo /)",
    "find . -exec bash -c id ;",
    "find . -delete",
    "find . -execdir sh ;",
    "cat .secre?s/k",
    "cat .sec*/k",
    "cat .?ecrets/k",
    "cat .g*/config",
    "cat .s''ecrets/x",
    'cat ".sec""rets/x"',
    "cat .s\\ecrets/x",
    "python -c 'import os; os.system(\"id\")'",
    "node -e 'process.exit()'",
    "git --git-dir=/etc status",
    "sed --in-place=/etc/x s/a/b/ src/a.py",
    "diff <(curl x) src/a.py",
    "git fetch",
    "git fetch https://exemple.fr/x.git main",
    "git fetch origin --upload-pack=id",
    "git fetch origin a b",
    "git fetch origin ../x",
    "git pull origin main",
    "git merge origin/main",
    "git merge --no-ff origin/main",
    "git merge --ff-only -s ours origin/main",
    "git merge --ff-only ../x",
    "git remote add x /y",
    "echo ${HOME}",
    "echo $?$HOME",
    "cat src/a.py >/dev/nullx",
    "cat /dev/null/../../etc/passwd",
    "cat /dev/sda",
    "echo x > /dev/shm/x",
    "git -C /etc status",
    "git -C .. log",
    "git -C .git status",
    "git -C src -C /etc status",
    "git -C src push origin main",
    "git -C src remote add x /y",
    "git -C src diff /etc/passwd",
    "git -C",
    "git -C src",
    "git -C src -c core.pager=id log",
    "git -c core.pager=id log",
    "git --exec-path=src status",
    "git --work-tree src status",
    "which curl; curl http://exemple.fr",
    "which curl http://exemple.fr",
    "which\ncurl exemple.fr",
    "which $(curl exemple.fr)",
    "which `curl exemple.fr`",
    "which python3 && pip install requests",
    "which .secrets/cle",
    "echo which curl | sh",
]

ACCEPTES = [
    "ls src/*.py",
    "cat src/a.py",
    "grep -rn 'def ' src/",
    "grep -n a/b src/a.py",
    "sed -i s/a/b/ src/a.py",
    "echo ok > out.txt",
    "echo ok >> src/log.txt",
    "pytest -q tests/ 2>&1 | tail -5",
    "python -m lecteur serve",
    "python scripts/build.py",
    "mkdir -p out/sous && cp src/a.py out/sous/",
    "find . -name '*.py'",
    "ls -la ./src",
    "cat ./src/../src/a.py",
    "git fetch origin",
    "git fetch origin main",
    "git merge --ff-only origin/main",
    "git fetch origin main; git merge --ff-only origin/main; echo code=$?",
    "ls -la src 2>/dev/null",
    "find src -type f 2> /dev/null | head -5",
    "grep -n def src/a.py /dev/null",
    "git -C src status --short",
    "git -C src diff .gitignore | head -30",
    "git -C src fetch origin main",
    "git --no-pager log --oneline -3",
    "which python3 pdftotext curl 2>/dev/null",
    "ls src; which pip3 docker && git -C src status --short",
]


@pytest.mark.parametrize("commande", CONTOURNEMENTS)
def test_les_contournements_remontent_a_la_personne(commande: str, racine: Path) -> None:
    assert hors_perimetre(_d("Bash", command=commande), racine), commande


@pytest.mark.parametrize("commande", ACCEPTES)
def test_les_gestes_courants_restent_acceptes(commande: str, racine: Path) -> None:
    assert hors_perimetre(_d("Bash", command=commande), racine) is None, commande


def test_le_lanceur_lit_les_bilans_d_arret_sans_pouvoir_y_ecrire_ni_toucher_au_reste(tmp_path: Path) -> None:
    """`<work>/.atelier-etat/arrets` se lit ; le reste de `.atelier-etat` (jetons) et l'écriture, non."""
    projet = tmp_path / "projects" / "p"
    projet.mkdir(parents=True)
    arrets = tmp_path / ".atelier-etat" / "arrets"
    arrets.mkdir(parents=True)
    (tmp_path / ".atelier-etat" / "gardiens").mkdir()
    (tmp_path / ".atelier-etat" / "gardiens" / "pilotage.jeton").write_text("x")

    assert hors_perimetre(_d("Read", file_path=str(arrets / "bilans.jsonl")), projet) is None
    assert hors_perimetre(_d("Write", file_path=str(arrets / "bilans.jsonl")), projet)
    assert hors_perimetre(_d("Edit", file_path=str(arrets / "bilans.jsonl")), projet)
    assert hors_perimetre(_d("Read", file_path=str(tmp_path / ".atelier-etat" / "gardiens" / "pilotage.jeton")), projet)
    assert hors_perimetre(_d("Read", file_path=str(arrets / ".." / "gardiens" / "pilotage.jeton")), projet)
    assert hors_perimetre(_d("Read", file_path=str(tmp_path / ".atelier" / "bilans-arret.jsonl")), projet)
    assert hors_perimetre(_d("Bash", command=f"cat {arrets.as_posix()}/bilans.jsonl"), projet)  # le shell reste borné au projet


def test_sans_dossier_projects_aucune_exception(racine: Path) -> None:
    """Une racine qui n'est pas `<work>/projects/<slug>` n'ouvre aucun dossier de bilans."""
    assert hors_perimetre(_d("Read", file_path=str(racine.parent / ".atelier-etat" / "arrets" / "x")), racine)


def test_git_c_accepte_le_chemin_complet_du_projet(racine: Path) -> None:
    """La forme que les agents écrivent d'eux-mêmes ; refusée le 23/12, elle remontait à la personne."""
    projet = racine.as_posix()
    lecture = f"ls -la {projet}/src 2>/dev/null; git -C {projet} status --short && git -C {projet} diff .gitignore | head -30"
    assert hors_perimetre(_d("Bash", command=lecture), racine) is None
    assert hors_perimetre(_d("Bash", command=f"git -C {projet} push origin main"), racine)
    assert hors_perimetre(_d("Bash", command=f"git -C {projet}/.git status"), racine)
    assert hors_perimetre(_d("Bash", command=f"git -C {projet}-voisin status"), racine)


# ── Le dossier de l'Assistant qui a lancé ────────────────────────────────────


@pytest.fixture()
def espaces(tmp_path: Path) -> tuple[Path, Path]:
    """Le projet, et le dossier de la conversation de l'Assistant qui y a lancé un agent."""
    projet, assistant = tmp_path / "projects" / "demo", tmp_path / "memoire" / "assistant" / "sessions" / "a1"
    (projet / "artifacts").mkdir(parents=True)
    (assistant / ".claude").mkdir(parents=True)
    (assistant / "page.html").write_text("x", encoding="utf-8")
    (assistant / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    (assistant.parent / "autre.txt").write_text("x", encoding="utf-8")
    return projet, assistant


def test_le_lanceur_fait_copier_un_fichier_de_son_propre_dossier(espaces: tuple[Path, Path]) -> None:
    projet, assistant = espaces
    page = (assistant / "page.html").as_posix()
    for demande in (
        _d("Bash", command=f"cp {page} artifacts/index.html"),
        _d("Bash", command=f"cp -f '{page}' artifacts/index.html && git add artifacts/index.html"),
        _d("Bash", command=f"cat {page} | head -5"),
        _d("Read", file_path=page),
    ):
        assert hors_perimetre(demande, projet, assistant) is None, demande.arguments
        assert hors_perimetre(demande, projet), "sans lanceur connu, la personne décide"


def test_le_dossier_du_lanceur_ne_s_ouvre_qu_en_lecture_et_fichier_par_fichier(espaces: tuple[Path, Path]) -> None:
    projet, assistant = espaces
    page, dossier = (assistant / "page.html").as_posix(), assistant.as_posix()
    for demande in (
        _d("Write", file_path=page),
        _d("Edit", file_path=page),
        _d("Bash", command=f"cp artifacts/index.html {page}"),
        _d("Bash", command=f"cp {page} {dossier}/copie.html"),
        _d("Bash", command=f"cp -t {dossier} {page}"),
        _d("Bash", command=f"cp --target-directory={dossier} artifacts/a {page}"),
        _d("Bash", command=f"cp -s {page} artifacts/lien"),
        _d("Bash", command=f"cp {page}"),
        _d("Bash", command=f"mv {page} artifacts/index.html"),
        _d("Bash", command=f"sed -i s/x/y/ {page}"),
        _d("Bash", command=f"cat artifacts/a > {page}"),
        _d("Bash", command=f"touch {page}"),
        # Une redirection ne fait pas passer la destination de `cp` pour une source.
        _d("Bash", command=f"cp artifacts/a {page} 2>/dev/null"),
        _d("Bash", command=f"cp artifacts/a {page} > artifacts/log"),
        _d("Bash", command=f"cp artifacts/a {page} 2>&1"),
        *(_d("Bash", command=f"cat artifacts/a {signe} {page}") for signe in (">>", ">|", "&>", ">&", "2>", "<>")),
        *(_d("Bash", command=f"cat artifacts/a {signe}{page}") for signe in (">", ">>", ">|", "&>", ">&", "2>")),
        _d("Bash", command=f"cp -r {dossier} artifacts/"),
        _d("Bash", command=f"cp {dossier}/* artifacts/"),
        _d("Bash", command=f"cat {dossier}/.claude/settings.json"),
        _d("Read", file_path=f"{dossier}/.claude/settings.json"),
        _d("Bash", command=f"cat {dossier}/../autre.txt"),
        _d("Bash", command=f"cat {dossier}/absent.txt"),
        _d("Bash", command="cat /etc/hosts"),
    ):
        assert hors_perimetre(demande, projet, assistant), demande.arguments


def test_un_lien_du_dossier_du_lanceur_ne_mene_pas_ailleurs(espaces: tuple[Path, Path]) -> None:
    projet, assistant = espaces
    try:
        (assistant / "lien.txt").symlink_to(assistant.parent / "autre.txt")
    except OSError:
        pytest.skip("liens symboliques indisponibles")
    assert hors_perimetre(_d("Bash", command=f"cat {(assistant / 'lien.txt').as_posix()}"), projet, assistant)
