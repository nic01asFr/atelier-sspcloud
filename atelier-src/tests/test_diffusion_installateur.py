"""L'installateur des services, éprouvé contre une API Kubernetes en mémoire.

Le faux cluster applique, rend et efface de vrais objets, et fait aboutir ou
échouer les tâches et les démarrages : ce qui est vérifié est ce qui resterait
dans l'espace après chaque installation, réussie ou non.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from typing import Any

import httpx
import pytest

from mcp_gateway.atelier.apps.manifeste import lire_manifeste
from mcp_gateway.diffusion.installateur import (
    ETIQUETTE_GERE,
    ErreurInstallation,
    Installateur,
    Kubernetes,
    Reglages,
    Version,
    nom_du_service,
)

REGLAGES = Reglages(
    espace="user-essai", image="registre/atelier:1", hotes="user-essai-{nom}.exemple.org",
    adresse="http://diffusion:8090", selecteur={"app": "diffusion"}, selecteur_porte={"app": "porte"}, service_porte="porte",
)
SERVICE = nom_du_service("demo", "compteur")


def version(numero: int = 1, *, preparer: str | None = "pip install .", **champs: Any) -> Version:
    manifeste = {"version": 1, "commande": ["python3", "app.py", "--port", "{port}"], "repertoire": "../..", "sante": "/sante", **champs}
    return Version(
        service=SERVICE, nom="compteur", numero=numero, commit="a" * 40, empreinte=f"{numero:064x}",
        manifeste=lire_manifeste(manifeste), preparer=preparer,
    )


class Cluster:
    """Ce qu'une API Kubernetes rend, et ce que ses contrôleurs feraient."""

    def __init__(self) -> None:
        self.objets: dict[tuple[str, str], dict[str, Any]] = {}
        self.poses: dict[tuple[str, str], dict[str, Any]] = {}  # même effacés depuis
        self.gestes: list[str] = []
        self.echouent: set[str] = set()
        self.redemarrages = 0
        self.delai_s = 0.05
        self.coupures: list[type[httpx.TransportError]] = []

    def repondre(self, requete: httpx.Request) -> httpx.Response:
        if self.coupures:
            raise self.coupures.pop()("coupure", request=requete)
        assert requete.headers["authorization"] == "Bearer jeton-du-pod"
        morceaux = requete.url.path.split("/namespaces/user-essai/")[1].split("/")
        genre, nom = morceaux[0], (morceaux[1] if len(morceaux) > 1 else "")
        cle = (genre, nom)
        if genre == "pods":
            if len(morceaux) == 3:
                return httpx.Response(200, text="la cause dans le journal")
            choix = dict(e.split("=") for e in requete.url.params["labelSelector"].split(","))
            attendu = ("jobs", choix["job-name"]) if "job-name" in choix else (
                "deployments", f"{SERVICE}-v{choix['atelier-diffusion/version']}"
            )
            return httpx.Response(200, json={"items": [self.pod()] if attendu in self.objets else []})
        if requete.method == "PATCH":
            assert requete.headers["content-type"] == "application/apply-patch+yaml"
            objet = json.loads(requete.content)
            if genre == "jobs":
                objet["status"] = {"failed": 1} if nom in self.echouent else {"succeeded": 1}
            if genre == "deployments":
                objet["status"] = {} if nom in self.echouent else {"availableReplicas": 1}
            self.objets[cle] = self.poses[cle] = objet
            self.gestes.append(f"+{genre}/{nom}")
            return httpx.Response(200, json=objet)
        if cle not in self.objets:
            return httpx.Response(404, json={})
        if requete.method == "DELETE":
            del self.objets[cle]
            self.gestes.append(f"-{genre}/{nom}")
            return httpx.Response(200, json={})
        return httpx.Response(200, json=self.objets[cle])

    def pod(self) -> dict[str, Any]:
        etats = [{"name": "relais", "restartCount": 9}, {"name": "application", "restartCount": self.redemarrages}]
        return {"metadata": {"name": "un-pod"}, "status": {"containerStatuses": etats}}

    def noms(self, genre: str) -> list[str]:
        return sorted(n for g, n in self.objets if g == genre)

    def installer(self, v: Version, **k: Any) -> None:
        self.conduire(lambda i: i.installer(v, **k))

    def conduire(self, geste: Any) -> None:
        async def tout() -> None:
            client = httpx.AsyncClient(transport=httpx.MockTransport(self.repondre), base_url="https://k8s")
            async with client:
                kube = Kubernetes("user-essai", client, lambda: "jeton-du-pod")
                await geste(Installateur(REGLAGES, kube, pas_s=0.001, delai_demarrage_s=self.delai_s))

        asyncio.run(tout())


@pytest.fixture()
def cluster() -> Cluster:
    return Cluster()


def _pod(cluster: Cluster, genre: str, nom: str) -> dict[str, Any]:
    return cluster.poses[(genre, nom)]["spec"]["template"]["spec"]


def _tous_les_pods(cluster: Cluster) -> list[dict[str, Any]]:
    return [_pod(cluster, g, n) for g, n in cluster.poses if g in ("jobs", "deployments")]


# ── Ce qui est posé ─────────────────────────────────────────────────────


def test_une_installation_pose_tout_puis_ouvre_l_adresse(cluster: Cluster) -> None:
    etapes: list[str] = []
    cluster.installer(version(), noter=etapes.append)
    assert cluster.noms("deployments") == [f"{SERVICE}-v1"]
    service = cluster.objets[("services", SERVICE)]["spec"]
    assert service["selector"]["atelier-diffusion/version"] == "1"
    regle = cluster.objets[("ingresses", SERVICE)]["spec"]["rules"][0]
    assert regle["host"] == "user-essai-compteur.exemple.org"
    assert regle["http"]["paths"][0]["backend"]["service"]["name"] == "porte"
    # Le réseau se ferme avant que quoi que ce soit ne tourne.
    premier = min(i for i, g in enumerate(cluster.gestes) if g.startswith(("+jobs", "+deployments")))
    assert {g for g in cluster.gestes[:premier] if "networkpolicies" in g} == {
        f"+networkpolicies/{SERVICE}", f"+networkpolicies/{SERVICE}-preparation"
    }
    assert etapes == ["préparation", "démarrage", "bascule"]


def test_aucun_pod_n_a_de_privilege_ni_de_jeton_kubernetes(cluster: Cluster) -> None:
    cluster.installer(version(donnees=True))
    cluster.installer(version(2, donnees=True), precedente=version(donnees=True))
    pods = _tous_les_pods(cluster)
    assert len(pods) >= 3
    for pod in pods:
        assert pod["automountServiceAccountToken"] is False and pod["enableServiceLinks"] is False
        assert pod["securityContext"]["runAsNonRoot"] is True
        assert pod["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}
        for c in [*pod.get("initContainers", []), *pod["containers"]]:
            assert c["securityContext"] == {
                "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}
            }
            assert c["resources"]["limits"]["memory"]


def test_la_preparation_a_internet_mais_pas_les_secrets_et_l_application_l_inverse(cluster: Cluster) -> None:
    cluster.installer(version(secrets={"CLE_API": "ref"}), secrets={"CLE_API": "valeur-secrete"})
    preparation = json.dumps(cluster.poses[("jobs", f"{SERVICE}-v1-preparation")])
    assert "CLE_API" not in preparation and "valeur-secrete" not in preparation
    application = json.dumps(cluster.objets[("deployments", f"{SERVICE}-v1")])
    assert "CLE_API" in application and "valeur-secrete" not in application
    pose = cluster.objets[("secrets", f"{SERVICE}-v1")]["data"]
    assert {k: base64.b64decode(v).decode() for k, v in pose.items()} == {"CLE_API": "valeur-secrete"}

    ferme = cluster.objets[("networkpolicies", SERVICE)]["spec"]
    assert ferme["policyTypes"] == ["Ingress", "Egress"] and ferme["egress"] == []
    assert ferme["ingress"][0]["from"] == [{"podSelector": {"matchLabels": {"app": "porte"}}}]
    atelier = cluster.objets[("networkpolicies", f"{SERVICE}-preparation")]["spec"]
    assert atelier["ingress"] == [] and atelier["egress"]


def test_le_code_est_en_lecture_seule_et_l_archive_verifiee(cluster: Cluster) -> None:
    cluster.installer(version())
    application = _pod(cluster, "deployments", f"{SERVICE}-v1")["containers"][0]
    assert {"name": "code", "mountPath": "/service", "readOnly": True} in application["volumeMounts"]
    chercher = _pod(cluster, "jobs", f"{SERVICE}-v1-preparation")["initContainers"][0]
    env = {e["name"]: e["value"] for e in chercher["env"]}
    assert env["EMPREINTE"] == f"{1:064x}" and env["ADRESSE"].startswith("http://diffusion:8090/")
    preparer = _pod(cluster, "jobs", f"{SERVICE}-v1-preparation")["containers"][0]
    assert "JETON" not in {e["name"] for e in preparer["env"]}


def test_internet_ne_s_ouvre_que_demande_et_jamais_vers_l_interieur(cluster: Cluster) -> None:
    cluster.installer(version(internet=True))
    sortie = cluster.objets[("networkpolicies", SERVICE)]["spec"]["egress"]
    blocs = [t["ipBlock"] for regle in sortie for t in regle["to"] if "ipBlock" in t]
    (tout,) = [b for b in blocs if b["cidr"] == "0.0.0.0/0"]
    assert {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10"} <= set(tout["except"])


def test_l_application_lit_ce_que_l_atelier_lui_donnait(cluster: Cluster) -> None:
    cluster.installer(version(3, donnees=True, env={"MODE": "sobre"}, repertoire="."))
    application = _pod(cluster, "deployments", f"{SERVICE}-v3")["containers"][0]
    env = {e["name"]: e.get("value") for e in application["env"]}
    assert env["ATELIER_APP_VERSION"] == "3 aaaaaaaaaaaa" and env["ATELIER_APP_DONNEES"] == "/donnees"
    assert env["MODE"] == "sobre" and env["ATELIER_APP_PREFIX"] == ""
    assert env["ATELIER_APP_URL"] == "https://user-essai-compteur.exemple.org/"
    assert application["command"] == ["python3", "app.py", "--port", env["PORT"]]
    assert application["workingDir"] == "/service/artifacts/compteur"


# ── Changer de version ──────────────────────────────────────────────────


def test_sans_donnees_la_nouvelle_est_prete_avant_que_l_ancienne_parte(cluster: Cluster) -> None:
    cluster.installer(version())
    cluster.gestes.clear()
    cluster.installer(version(2), precedente=version())
    assert cluster.objets[("services", SERVICE)]["spec"]["selector"]["atelier-diffusion/version"] == "2"
    # L'ancienne finit ses connexions : c'est le service de diffusion qui la retire plus tard.
    assert cluster.noms("deployments") == [f"{SERVICE}-v1", f"{SERVICE}-v2"]
    assert not any(g.startswith("-deployments") for g in cluster.gestes)


def test_avec_donnees_l_ancienne_s_arrete_puis_on_sauvegarde(cluster: Cluster) -> None:
    un = version(donnees=True)
    cluster.installer(un)
    cluster.gestes.clear()
    cluster.installer(version(2, donnees=True), precedente=un)
    ordre = [cluster.gestes.index(g) for g in (
        f"-deployments/{SERVICE}-v1", f"+jobs/{SERVICE}-v2-sauvegarde", f"+deployments/{SERVICE}-v2", f"+services/{SERVICE}"
    )]
    assert ordre == sorted(ordre)
    application = _pod(cluster, "deployments", f"{SERVICE}-v2")["containers"][0]
    # Les sauvegardes sont dans le même volume, hors de portée de l'application.
    assert {"name": "donnees", "mountPath": "/donnees", "subPath": "donnees"} in application["volumeMounts"]


@pytest.mark.parametrize("donnees", [False, True])
def test_une_version_qui_ne_demarre_pas_laisse_la_precedente(cluster: Cluster, donnees: bool) -> None:
    un = version(donnees=donnees)
    cluster.installer(un)
    cluster.echouent.add(f"{SERVICE}-v2")
    with pytest.raises(ErreurInstallation, match="ne répond pas") as exc:
        cluster.installer(version(2, donnees=donnees), precedente=un)
    assert "la cause dans le journal" in str(exc.value)
    assert cluster.noms("deployments") == [f"{SERVICE}-v1"]
    assert cluster.objets[("services", SERVICE)]["spec"]["selector"]["atelier-diffusion/version"] == "1"
    assert (f"+jobs/{SERVICE}-v2-restauration" in cluster.gestes) is donnees


def test_une_version_qui_plante_en_boucle_n_attend_pas_tout_le_delai(cluster: Cluster) -> None:
    v1 = version(donnees=True)
    cluster.installer(v1)
    cluster.echouent.add(f"{SERVICE}-v2")
    cluster.redemarrages = 2
    cluster.delai_s = 30
    debut = time.monotonic()
    with pytest.raises(ErreurInstallation, match="s'arrête aussitôt lancée(?s:.*)la cause dans le journal"):
        cluster.installer(version(2, donnees=True), precedente=v1)
    assert time.monotonic() - debut < 5


def test_une_coupure_passagere_ne_fait_pas_echouer_l_installation(cluster: Cluster, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mcp_gateway.diffusion.installateur.ENTRE_ESSAIS_S", 0.001)
    cluster.coupures = [httpx.ConnectTimeout, httpx.ReadTimeout]
    cluster.installer(version())
    assert cluster.noms("deployments") == [f"{SERVICE}-v1"]
    # Une vraie panne se dit, sans attendre sans fin.
    cluster.coupures = [httpx.ConnectTimeout] * 1000
    with pytest.raises(ErreurInstallation, match="le cluster ne répond pas"):
        cluster.installer(version(2))


def test_une_preparation_ratee_ne_coupe_rien(cluster: Cluster) -> None:
    un = version(donnees=True)
    cluster.installer(un)
    cluster.gestes.clear()
    cluster.echouent.add(f"{SERVICE}-v2-preparation")
    with pytest.raises(ErreurInstallation, match="préparation"):
        cluster.installer(version(2, donnees=True), precedente=un)
    assert not any("deployments" in g for g in cluster.gestes)
    assert cluster.noms("persistentvolumeclaims") == [f"{SERVICE}-donnees", f"{SERVICE}-v1"]


def test_revenir_a_une_version_deja_preparee_ne_la_refait_pas(cluster: Cluster) -> None:
    cluster.installer(version())
    cluster.installer(version(2), precedente=version())
    cluster.gestes.clear()
    cluster.installer(version(), precedente=version(2), preparee=True)
    assert not any("jobs" in g for g in cluster.gestes)


# ── Garde-fous ──────────────────────────────────────────────────────────


def test_un_objet_qui_n_est_pas_a_nous_n_est_ni_repris_ni_efface(cluster: Cluster) -> None:
    cluster.objets[("services", SERVICE)] = {"metadata": {"name": SERVICE, "labels": {"app": "autre"}}}
    with pytest.raises(ErreurInstallation, match="existe déjà"):
        cluster.installer(version())
    assert cluster.objets[("services", SERVICE)]["metadata"]["labels"] == {"app": "autre"}


def test_un_secret_deja_pose_n_est_pas_redemande(cluster: Cluster) -> None:
    v = version(secrets={"CLE_API": "ref"})
    cluster.installer(v, secrets={"CLE_API": "valeur"})
    cluster.installer(version(2, secrets={"CLE_API": "ref"}), precedente=v)
    assert _secret(cluster, 2) == {"CLE_API": "valeur"}


def _secret(cluster: Cluster, numero: int) -> dict[str, str]:
    donnees = cluster.objets[("secrets", f"{SERVICE}-v{numero}")]["data"]
    return {k: base64.b64decode(v).decode() for k, v in donnees.items()}


def test_chaque_version_garde_ses_secrets(cluster: Cluster) -> None:
    v1 = version(secrets={"ANCIEN": "ref", "CLE": "ref"})
    cluster.installer(v1, secrets={"ANCIEN": "a", "CLE": "un"})
    v2 = version(2, secrets={"CLE": "ref"})
    cluster.installer(v2, precedente=v1, secrets={"CLE": "deux"})
    assert (_secret(cluster, 1), _secret(cluster, 2)) == ({"ANCIEN": "a", "CLE": "un"}, {"CLE": "deux"})
    # Y revenir ne redemande rien, et rend les siens.
    cluster.installer(v1, precedente=v2, preparee=True)
    assert _secret(cluster, 1) == {"ANCIEN": "a", "CLE": "un"}
    env = _pod(cluster, "deployments", f"{SERVICE}-v1")["containers"][0]["env"]
    assert {e["valueFrom"]["secretKeyRef"]["name"] for e in env if "valueFrom" in e} == {f"{SERVICE}-v1"}


def test_les_secrets_d_une_version_partent_avec_elle(cluster: Cluster) -> None:
    v1 = version(secrets={"CLE": "ref"})
    cluster.installer(v1, secrets={"CLE": "un"})
    cluster.echouent.add(f"{SERVICE}-v2")
    with pytest.raises(ErreurInstallation):
        cluster.installer(version(2, secrets={"CLE": "ref"}), precedente=v1, secrets={"CLE": "deux"})
    assert cluster.noms("secrets") == [f"{SERVICE}-v1"] and _secret(cluster, 1) == {"CLE": "un"}
    cluster.conduire(lambda i: i.retirer(v1, code=True))
    assert cluster.noms("secrets") == []


@pytest.mark.parametrize("ecrivait", [False, True])
def test_reprendre_apres_une_coupure(cluster: Cluster, ecrivait: bool) -> None:
    v1, v2 = version(donnees=True), version(2, donnees=True)
    cluster.installer(v1)
    cluster.installer(v2, precedente=v1)
    cluster.poses.clear()
    cluster.conduire(lambda i: i.reprendre(v2, v1, preparee=False, ecrivait=ecrivait))
    assert cluster.noms("deployments") == [f"{SERVICE}-v1"]
    assert cluster.objets[("services", SERVICE)]["spec"]["selector"]["atelier-diffusion/version"] == "1"
    # Les données ne reviennent en arrière que si la nouvelle a pu y écrire.
    assert (("jobs", f"{SERVICE}-v2-restauration") in cluster.poses) is ecrivait


def test_le_relais_porte_une_vraie_requete() -> None:
    import subprocess
    import sys
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from socket import socket
    from threading import Thread

    from mcp_gateway.diffusion.installateur import RELAIS

    class Page(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            corps = self.rfile.read(int(self.headers["content-length"]))
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *a: Any) -> None: ...

    derriere = HTTPServer(("127.0.0.1", 0), Page)
    Thread(target=derriere.serve_forever, daemon=True).start()
    with socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    relais = subprocess.Popen([sys.executable, "-c", RELAIS, str(port), str(derriere.server_port)])
    try:
        with httpx.Client(trust_env=False, transport=httpx.HTTPTransport(retries=5)) as client:
            corps = b"x" * 3_000_000
            assert client.post(f"http://127.0.0.1:{port}/", content=corps, timeout=10).content == corps
    finally:
        relais.kill()
        relais.wait()
        derriere.shutdown()


def test_un_secret_manquant_ou_en_trop_est_refuse_avant_tout(cluster: Cluster) -> None:
    for secrets in ({}, {"CLE_API": ""}, {"CLE_API": "x", "AUTRE": "y"}):
        with pytest.raises(ErreurInstallation, match="secret"):
            cluster.installer(version(secrets={"CLE_API": "ref"}), secrets=secrets)
    assert cluster.objets == {}


def test_un_socket_unix_ne_se_diffuse_pas(cluster: Cluster) -> None:
    v = version(commande=["app", "{socket}"], ecoute="unix")
    with pytest.raises(ErreurInstallation, match="unix"):
        cluster.installer(v)


def test_un_dossier_de_travail_hors_du_projet_est_refuse(cluster: Cluster) -> None:
    with pytest.raises(ErreurInstallation, match="sort du projet"):
        cluster.installer(version(repertoire="../../.."))
    assert cluster.objets == {}


def test_le_nom_reste_un_nom_kubernetes_et_distingue_les_projets() -> None:
    long = nom_du_service("p" * 90, "a" * 40)
    assert len(f"{long}-v9999-restauration") <= 63
    assert nom_du_service("demo", "compteur") != nom_du_service("autre", "compteur")


def test_tout_ce_qui_est_pose_porte_notre_etiquette(cluster: Cluster) -> None:
    cluster.installer(version(donnees=True))
    assert all(ETIQUETTE_GERE[0] in o["metadata"]["labels"] for o in cluster.objets.values())
