"""Ce qu'un projet qui déclarerait le pod de l'Atelier lui-même recevrait d'Onyxia (P0, R6 et A4).

Test de CARACTERISATION du 21/12/2026. Il ne dit pas que cet état est voulu :
il fige ce que fait `onyxia_projet` quand `deploiement.pod` vaut `atelier-0`,
pour que le futur octroi de niveau 3 (note `docs/vision/profils-et-espace-atelier.md`,
§ 7 bis) parte de faits. Aucun appel réseau, aucune exécution : les fonctions
testées sont pures, les « commandes » ci-dessous ne sont que des chaînes.

Constats figés :

- rien ne refuse le nom `atelier-0` : ni le schéma `Deploiement`, ni `borne_du_projet`,
  ni `filtrer_appel` (A4 reste ouvert) ;
- l'agent code reçoit alors sept outils, bornés à ce pod : `exec`, `job_poll`,
  `read_file`, `write_file`, `list_files`, `session_status`, `project_bind` ;
- `exec`, `read_file` et `write_file` n'ont AUCUNE restriction de chemin ni de
  contenu : ni le dossier des secrets, ni le refus d'une commande autre que
  `kubectl`/`helm` modificateurs ;
- ce que le filtre refuse bien : le mode shell, `kubectl`/`helm` qui modifient
  le cluster, l'exposition publique, tout outil hors des sept, tout argument
  qui vise un autre pod ou une autre session.
"""

from __future__ import annotations

from typing import Any

import pytest

from mcp_gateway.atelier import onyxia_projet as ox
from mcp_gateway.atelier.commandes import structure

POD_DE_L_ATELIER = "atelier-0"

# Les outils d'Onyxia tels que le connecteur les annonce (noms relevés sur le
# connecteur de l'Atelier, 21/12/2026) ; les schémas sont réduits à l'utile.
NOMS_AMONT = (
    "exec", "job_poll", "read_file", "write_file", "list_files", "session_status", "session_start",
    "session_stop", "list_pods", "pod_info", "pod_register", "project_bind", "project_start",
    "gpu_switch", "gpu_release", "gpu_status", "service_deploy", "service_provision", "service_scaffold",
    "service_status", "service_stop", "service_warm", "workload_status", "workload_logs",
    "workload_events", "workload_restart", "volume_resize", "pull_artifact", "push_repo",
    "expose_public", "unexpose_public",
)
OUTILS_AMONT = [
    {
        "name": nom,
        "description": nom,
        "inputSchema": {
            "type": "object",
            "properties": {c: {} for c in ("session_id", "code", "path", "content", "pod", "project", "namespace", "yaml_path")},
            "required": [],
        },
    }
    for nom in NOMS_AMONT
]

LES_SEPT = {"exec", "job_poll", "read_file", "write_file", "list_files", "session_status", "project_bind"}


def _borne() -> ox.Borne:
    return ox.borne_du_projet("atelier", structure.Deploiement(pod=POD_DE_L_ATELIER))


def test_rien_ne_refuse_le_pod_de_l_atelier() -> None:
    """A4 : la déclaration est valide, la borne se construit, aucune règle ne le nomme."""
    deploiement = structure.Deploiement(pod=POD_DE_L_ATELIER)
    assert deploiement.pod == POD_DE_L_ATELIER
    borne = ox.borne_du_projet("atelier", deploiement)
    assert borne.pod == POD_DE_L_ATELIER and borne.pod_admis(POD_DE_L_ATELIER)
    assert borne.session == "proj-atelier"
    assert borne.cibles == ("cpu",)


def test_les_outils_visibles_sont_les_sept_de_la_borne() -> None:
    visibles = {o["name"] for o in ox.outils_visibles("code", _borne(), OUTILS_AMONT)}
    assert visibles == LES_SEPT


def test_les_outils_d_exploitation_du_pod_ne_sont_pas_visibles_pour_un_agent_code() -> None:
    """Ni redémarrage, ni journal, ni état de charge, ni redimensionnement : l'octroi de niveau 3 aurait à les classer."""
    visibles = {o["name"] for o in ox.outils_visibles("code", _borne(), OUTILS_AMONT)}
    a_classer = {
        "workload_restart", "workload_status", "workload_logs", "workload_events", "pod_info",
        "volume_resize", "pull_artifact", "push_repo", "list_pods", "session_start", "session_stop",
        "project_start", "pod_register",
    }
    assert a_classer <= set(NOMS_AMONT)
    assert not (a_classer & visibles)
    for nom in sorted(a_classer):
        with pytest.raises(ox.RefusOnyxia, match="n'est pas ouvert"):
            ox.filtrer_appel("code", _borne(), nom, {})


def test_les_arguments_imposes() -> None:
    """`project_bind` est lié au projet, au pod, à la session ; `exec` et ses semblables à la session du projet."""
    regles = ox.regles_code(_borne())
    assert set(regles) == LES_SEPT
    assert regles["project_bind"].imposes == {
        "session_id": "proj-atelier", "pod": POD_DE_L_ATELIER, "project": "atelier", "namespace": None,
    }
    for nom in ("exec", "job_poll", "read_file", "write_file", "list_files", "session_status"):
        assert regles[nom].par_cible and regles[nom].imposes == {}
    assert regles["exec"].libres == frozenset({"code", "lang", "timeout", "background"})
    assert regles["write_file"].libres == frozenset({"path", "content"})
    assert regles["read_file"].libres == frozenset({"path", "max_bytes"})


def test_la_session_est_imposee_et_un_autre_pod_est_refuse() -> None:
    assert ox.filtrer_appel("code", _borne(), "exec", {"code": "echo bonjour"}) == {
        "code": "echo bonjour", "session_id": "proj-atelier",
    }
    for arguments in ({"code": "1", "session_id": "proj-autre"}, {"code": "1", "namespace": "autre"}, {"code": "1", "pod": "autre-0"}):
        with pytest.raises(ox.RefusOnyxia):
            ox.filtrer_appel("code", _borne(), "exec", arguments)


# -- Ce que le filtre laisse passer sur ce pod : l'écart à fermer par l'octroi --


def test_aucun_chemin_n_est_protege_en_lecture_ni_en_ecriture() -> None:
    """Le dossier des secrets du pod est lisible et écrivable par `read_file`/`write_file`/`exec` : le filtre ne regarde pas les chemins."""
    borne = _borne()
    lu = ox.filtrer_appel("code", borne, "read_file", {"path": "~/work/.secrets/claude-env.sh"})
    assert lu == {"path": "~/work/.secrets/claude-env.sh", "session_id": "proj-atelier"}
    ecrit = ox.filtrer_appel("code", borne, "write_file", {"path": "~/work/.claude/settings.json", "content": "{}"})
    assert ecrit["path"] == "~/work/.claude/settings.json"
    listee = ox.filtrer_appel("code", borne, "list_files", {"path": "~/work/.secrets"})
    assert listee["path"] == "~/work/.secrets"


def test_exec_passe_toute_commande_qui_n_est_pas_un_pilotage_du_cluster() -> None:
    """Redémarrer le service, lire l'environnement, lister les secrets : `exec` n'en filtre aucun."""
    borne = _borne()
    for commande in ("printenv", "ls ~/work/.secrets", "kill -TERM 1", "git -C ~/work/atelier checkout .", "python -c 'print(1)'"):
        sortie = ox.filtrer_appel("code", borne, "exec", {"code": commande})
        assert sortie["code"] == commande and sortie["session_id"] == "proj-atelier"


# -- Ce que le filtre refuse bien ----------------------------------------------


@pytest.mark.parametrize(
    "commande",
    [
        "kubectl delete pod atelier-0",
        "kubectl scale statefulset atelier --replicas=0",
        "helm upgrade atelier ./charts/atelier",
        "kubectl rollout restart statefulset/atelier",
        "kubectl \\\n delete pod atelier-0",
    ],
)
def test_kubectl_et_helm_modificateurs_sont_refuses_par_exec(commande: str) -> None:
    with pytest.raises(ox.RefusOnyxia, match="kubectl ou helm"):
        ox.filtrer_appel("code", _borne(), "exec", {"code": commande})


@pytest.mark.parametrize("commande", ["kubectl get pods", "kubectl describe pod atelier-0", "kubectl logs atelier-0", "kubectl auth can-i create pods"])
def test_kubectl_en_lecture_passe(commande: str) -> None:
    assert ox.filtrer_appel("code", _borne(), "exec", {"code": commande})["code"] == commande


@pytest.mark.parametrize("outil", ["session_start", "project_bind", "project_start", "exec"])
def test_le_mode_shell_est_refuse(outil: str) -> None:
    with pytest.raises(ox.RefusOnyxia, match="mode"):
        ox.filtrer_appel("code", _borne(), outil, {"mode": "shell", "code": "1"})


@pytest.mark.parametrize("profil", ["code", "assistant"])
@pytest.mark.parametrize("outil", ["expose_public", "unexpose_public"])
def test_l_exposition_publique_est_refusee(profil: str, outil: str) -> None:
    with pytest.raises(ox.RefusOnyxia, match="réservé"):
        ox.filtrer_appel(profil, _borne(), outil, {})  # type: ignore[arg-type]


def test_un_projet_sans_deploiement_ne_recoit_rien() -> None:
    assert ox.outils_visibles("code", None, OUTILS_AMONT) == []
    with pytest.raises(ox.RefusOnyxia, match="pas de déploiement"):
        ox.filtrer_appel("code", None, "exec", {"code": "1"})


def test_les_descriptions_portent_le_projet_et_le_pod() -> None:
    visibles: dict[str, Any] = {o["name"]: o for o in ox.outils_visibles("code", _borne(), OUTILS_AMONT)}
    assert visibles["exec"]["description"].startswith(f"[projet atelier, cpu: {POD_DE_L_ATELIER}] ")
    assert "session_id" not in visibles["exec"]["inputSchema"]["properties"]
