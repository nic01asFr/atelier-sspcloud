"""L'installateur : met une version figée d'une application dans son propre pod.

C'est la seule pièce qui a des droits dans l'espace Kubernetes. Qui crée un pod
choisit les secrets et le compte de service qu'il monte : ces droits valent donc
presque ceux de la personne. La sûreté vient de ce que ce module ne fait pas :

- il n'exécute aucun code du projet, il ne fait que décrire des pods ;
- un seul modèle de pod, dont varient la commande, les variables, la mémoire et
  l'accès à Internet. Ni image, ni volume, ni compte de service au choix ;
- il ne reprend ni n'efface un objet qui ne porte pas son étiquette.

Une installation suit toujours le même ordre : fermer le réseau, préparer le
code (avec Internet, sans secret), démarrer (l'inverse), attendre que
l'application réponde, et seulement alors lui envoyer les visiteurs. Un échec
efface ce qui a été posé et laisse la version précédente. Voir
`docs/vision/diffusion.md`.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import httpx

from mcp_gateway.atelier.apps.manifeste import DOSSIER_ARTEFACTS, Manifeste

ETIQUETTE_GERE = ("app.kubernetes.io/managed-by", "atelier-diffusion")
E_SERVICE = "atelier-diffusion/service"
E_ROLE = "atelier-diffusion/role"
E_VERSION = "atelier-diffusion/version"
APPLICATION, PREPARATION, SAUVEGARDE = "application", "preparation", "sauvegarde"

PORT = 8080
PORT_APPLICATION = 8765
CODE, DONNEES = "/service", "/donnees"
PREPARATION_MAX_S = 1800
MARGE_DEMARRAGE_S = 180
SAUVEGARDES_GARDEES = 10
RELANCES_MAX = 2
ESSAIS = 4
ENTRE_ESSAIS_S = 2.0

# Ce qu'« Internet » n'ouvre pas : les autres services de l'espace et du cluster.
ADRESSES_INTERNES = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10")

_CHEMINS = {
    "Service": ("api/v1", "services"),
    "Secret": ("api/v1", "secrets"),
    "PersistentVolumeClaim": ("api/v1", "persistentvolumeclaims"),
    "Deployment": ("apis/apps/v1", "deployments"),
    "Job": ("apis/batch/v1", "jobs"),
    "NetworkPolicy": ("apis/networking.k8s.io/v1", "networkpolicies"),
    "Ingress": ("apis/networking.k8s.io/v1", "ingresses"),
}

# Une application écoute souvent sur 127.0.0.1, comme dans l'Atelier : ce relais
# l'ouvre au réseau du pod, que seule la porte peut joindre.
RELAIS = """
import asyncio, sys
ici, la = int(sys.argv[1]), int(sys.argv[2])
async def verser(de, vers):
    try:
        while bloc := await de.read(65536):
            vers.write(bloc)
            await vers.drain()
        vers.write_eof()
    except OSError:
        vers.close()
async def servir(lire, ecrire):
    try:
        lire2, ecrire2 = await asyncio.open_connection("127.0.0.1", la)
    except OSError:
        ecrire.close()
        return
    await asyncio.gather(verser(lire, ecrire2), verser(lire2, ecrire), return_exceptions=True)
    ecrire.close()
    ecrire2.close()
async def tout():
    async with await asyncio.start_server(servir, "0.0.0.0", ici) as s:
        await s.serve_forever()
asyncio.run(tout())
"""

# Le jeton ne vaut que pour cette archive, et une fois : l'étape suivante, qui
# exécute du code venu d'Internet, ne le reçoit pas.
CHERCHER = """
import hashlib, os, tarfile, urllib.request
demande = urllib.request.Request(os.environ["ADRESSE"], headers={"Authorization": "Bearer " + os.environ["JETON"]})
vue = hashlib.sha256()
with urllib.request.urlopen(demande, timeout=60) as recu, open("/tmp/archive", "wb") as sortie:
    while bloc := recu.read(1 << 20):
        vue.update(bloc)
        sortie.write(bloc)
if vue.hexdigest() != os.environ["EMPREINTE"]:
    raise SystemExit("l'archive reçue n'est pas celle qui a été confirmée")
with tarfile.open("/tmp/archive") as archive:
    archive.extractall("/service", filter="data")
"""

SAUVEGARDER = f"""set -e
cd /volume; mkdir -p donnees sauvegardes
tar -czf "sauvegardes/$NOM.en-cours" donnees; mv "sauvegardes/$NOM.en-cours" "sauvegardes/$NOM.tar.gz"
ls -t sauvegardes/*.tar.gz | tail -n +{SAUVEGARDES_GARDEES + 1} | while read -r ancienne; do rm -f "$ancienne"; done
"""
RESTAURER = """set -e
cd /volume; rm -rf reprise; mkdir reprise
tar -C reprise -xzf "sauvegardes/$NOM.tar.gz"
rm -rf donnees; mv reprise/donnees donnees; rmdir reprise
"""


class ErreurInstallation(RuntimeError):
    """L'installation n'a pas abouti ; le message est lisible par la personne."""


def nom_du_service(projet: str, nom: str) -> str:
    """Un nom court et propre au couple projet et création, valable pour Kubernetes."""
    marque = hashlib.sha256(f"{projet}/{nom}".encode()).hexdigest()[:8]
    return f"pub-{nom[:24].strip('-')}-{marque}"


@dataclass(frozen=True)
class Reglages:
    """Ce qui dépend de l'endroit où l'on est installé, et de rien d'autre."""

    espace: str
    image: str
    hotes: str  # avec {nom}
    adresse: str  # celle du service de diffusion, dans l'espace
    selecteur: dict[str, str]
    selecteur_porte: dict[str, str]
    service_porte: str
    classe_ingress: str = "onyxia"
    # Le résolveur de noms du cluster, seule adresse interne qu'« Internet » ouvre.
    resolveur: str = "169.254.25.10/32"
    volume_code: str = "2Gi"
    volume_donnees: str = "2Gi"


@dataclass(frozen=True)
class Version:
    service: str
    nom: str
    numero: int
    commit: str
    empreinte: str
    manifeste: Manifeste
    preparer: str | None = None
    memoire_mo: int = 1024
    # Le nom dans l'adresse publique ; diffère de `nom` si deux projets ont le même.
    sous_domaine: str = ""

    @property
    def nom_versionne(self) -> str:
        return f"{self.service}-v{self.numero}"


# ── Le modèle de pod ──────────────────────────────────────────────────────


def _objet(genre: str, nom: str, service: str, spec: dict[str, Any] | None = None, **plus: Any) -> dict[str, Any]:
    version = "v1" if genre in ("Service", "Secret", "PersistentVolumeClaim") else _CHEMINS[genre][0].removeprefix("apis/")
    objet: dict[str, Any] = {
        "apiVersion": version,
        "kind": genre,
        "metadata": {"name": nom, "labels": {ETIQUETTE_GERE[0]: ETIQUETTE_GERE[1], E_SERVICE: service}, **plus},
    }
    if spec is not None:
        objet["spec"] = spec
    return objet


def _variables(valeurs: dict[str, str]) -> list[dict[str, Any]]:
    return [{"name": k, "value": v} for k, v in valeurs.items()]


def _conteneur(nom: str, image: str, commande: list[str], *, env: list[dict[str, Any]], memoire_mo: int = 256,
               montages: list[dict[str, Any]] | None = None, **plus: Any) -> dict[str, Any]:
    return {
        "name": nom,
        "image": image,
        "command": commande,
        "env": env,
        "securityContext": {
            "allowPrivilegeEscalation": False,
            "readOnlyRootFilesystem": True,
            "capabilities": {"drop": ["ALL"]},
        },
        "resources": {
            "requests": {"cpu": "50m", "memory": f"{min(memoire_mo, 256)}Mi"},
            "limits": {"cpu": "2", "memory": f"{memoire_mo}Mi"},
        },
        "volumeMounts": [{"name": "tmp", "mountPath": "/tmp"}, *(montages or [])],
        **plus,
    }


def _pod(v: Version, role: str, conteneurs: list[dict[str, Any]], volumes: dict[str, str], *,
         internet: bool, avant: list[dict[str, Any]] | None = None, **plus: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "securityContext": {
            "runAsNonRoot": True, "runAsUser": 10002, "runAsGroup": 10002, "fsGroup": 10002,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "containers": conteneurs,
        "volumes": [
            {"name": "tmp", "emptyDir": {"sizeLimit": "2Gi"}},
            *({"name": k, "persistentVolumeClaim": {"claimName": n}} for k, n in volumes.items()),
        ],
        **plus,
    }
    if avant:
        spec["initContainers"] = avant
    if not internet:
        # Sans réseau, chaque recherche de nom attendrait longtemps : personne
        # n'écoute ici, elle échoue aussitôt.
        spec |= {"dnsPolicy": "None", "dnsConfig": {"nameservers": ["127.0.0.1"]}}
    etiquettes = {ETIQUETTE_GERE[0]: ETIQUETTE_GERE[1], E_SERVICE: v.service, E_ROLE: role, E_VERSION: str(v.numero)}
    return {"metadata": {"labels": etiquettes}, "spec": spec}


def _reseau(r: Reglages, service: str, suffixe: str, roles: list[str], *,
            entree: list[dict[str, Any]], internet: bool, vers: list[dict[str, Any]]) -> dict[str, Any]:
    sortie = list(vers)
    if internet:
        dns = [{"port": 53, "protocol": "UDP"}, {"port": 53, "protocol": "TCP"}]
        sortie += [
            {"ports": dns, "to": [{"ipBlock": {"cidr": r.resolveur}}]},
            {
                "ports": [{"port": 443, "protocol": "TCP"}, {"port": 80, "protocol": "TCP"}],
                "to": [{"ipBlock": {"cidr": "0.0.0.0/0", "except": list(ADRESSES_INTERNES)}}],
            },
        ]
    return _objet("NetworkPolicy", service + suffixe, service, {
        "podSelector": {
            "matchLabels": {E_SERVICE: service},
            "matchExpressions": [{"key": E_ROLE, "operator": "In", "values": roles}],
        },
        "policyTypes": ["Ingress", "Egress"],
        "ingress": entree,
        "egress": sortie,
    })


def reseaux(r: Reglages, v: Version) -> list[dict[str, Any]]:
    """L'application ne parle qu'à la porte ; la préparation, à Internet et au service de diffusion."""
    diffusion = {
        "ports": [{"port": urlsplit(r.adresse).port or 80, "protocol": "TCP"}],
        "to": [{"podSelector": {"matchLabels": r.selecteur}}],
    }
    porte = {
        "from": [{"podSelector": {"matchLabels": r.selecteur_porte}}],
        "ports": [{"port": PORT, "protocol": "TCP"}],
    }
    return [
        _reseau(r, v.service, "", [APPLICATION, SAUVEGARDE], entree=[porte], internet=v.manifeste.internet, vers=[]),
        _reseau(r, v.service, "-preparation", [PREPARATION], entree=[], internet=True, vers=[diffusion]),
    ]


def volume(nom: str, service: str, taille: str) -> dict[str, Any]:
    return _objet("PersistentVolumeClaim", nom, service, {
        "accessModes": ["ReadWriteOnce"], "resources": {"requests": {"storage": taille}},
    })


def _tache(v: Version, suffixe: str, pod: dict[str, Any], delai_s: int) -> dict[str, Any]:
    pod["spec"]["restartPolicy"] = "Never"
    return _objet("Job", f"{v.nom_versionne}-{suffixe}", v.service, {
        "backoffLimit": 0, "activeDeadlineSeconds": delai_s, "ttlSecondsAfterFinished": 3600, "template": pod,
    })


def preparation(r: Reglages, v: Version, jeton: str) -> dict[str, Any]:
    code = [{"name": "code", "mountPath": CODE}]
    chercher = _conteneur(
        "chercher", r.image, ["python3", "-c", CHERCHER], montages=code,
        env=_variables({
            "HOME": "/tmp", "JETON": jeton, "EMPREINTE": v.empreinte,
            "ADRESSE": f"{r.adresse.rstrip('/')}/archives/{v.empreinte}",
        }),
    )
    preparer = _conteneur(
        "preparer", r.image, ["sh", "-c", v.preparer or "true"], montages=code, memoire_mo=max(2048, v.memoire_mo),
        env=_variables({"HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONUNBUFFERED": "1"}), workingDir=CODE,
    )
    pod = _pod(v, PREPARATION, [preparer], {"code": v.nom_versionne}, internet=True, avant=[chercher])
    return _tache(v, "preparation", pod, PREPARATION_MAX_S)


def tache_de_donnees(r: Reglages, v: Version, suffixe: str, commande: str) -> dict[str, Any]:
    conteneur = _conteneur(
        suffixe, r.image, ["sh", "-c", commande], montages=[{"name": "donnees", "mountPath": "/volume"}],
        env=_variables({"HOME": "/tmp", "NOM": f"avant-v{v.numero}"}),
    )
    pod = _pod(v, SAUVEGARDE, [conteneur], {"donnees": f"{v.service}-donnees"}, internet=False)
    return _tache(v, suffixe, pod, PREPARATION_MAX_S)


def dossier_de_travail(v: Version) -> str:
    """`repertoire` du manifeste, dans la copie ; jamais au-dessus d'elle."""
    dossier: list[str] = []
    for morceau in PurePosixPath(DOSSIER_ARTEFACTS, v.nom, v.manifeste.repertoire).parts:
        if morceau != "..":
            dossier.append(morceau)
        elif dossier:
            dossier.pop()
        else:
            raise ErreurInstallation(f"le dossier {v.manifeste.repertoire!r} sort du projet")
    return "/".join([CODE, *dossier])


def hote(r: Reglages, v: Version) -> str:
    return r.hotes.format(nom=v.sous_domaine or v.nom)


def application(r: Reglages, v: Version) -> dict[str, Any]:
    m = v.manifeste
    # `.venv/bin` d'abord, comme dans l'Atelier ; absent, le chemin est ignoré.
    env = {
        "PATH": f"{CODE}/.venv/bin:/opt/python/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        **m.env,
        "PORT": str(PORT_APPLICATION),
        "ATELIER_APP_PREFIX": "",
        "ATELIER_APP_URL": f"https://{hote(r, v)}/",
        "ATELIER_APP_NOM": v.nom,
        "ATELIER_APP_VERSION": f"{v.numero} {v.commit[:12]}",
    }
    montages: list[dict[str, Any]] = [{"name": "code", "mountPath": CODE, "readOnly": True}]
    volumes, avant = {"code": v.nom_versionne}, []
    if m.donnees:
        env["ATELIER_APP_DONNEES"] = DONNEES
        montages.append({"name": "donnees", "mountPath": DONNEES, "subPath": "donnees"})
        volumes["donnees"] = f"{v.service}-donnees"
        avant = [_conteneur(
            "donnees", r.image, ["mkdir", "-p", "/volume/donnees"], env=[],
            montages=[{"name": "donnees", "mountPath": "/volume"}],
        )]
    secrets = [
        {"name": k, "valueFrom": {"secretKeyRef": {"name": v.nom_versionne, "key": k}}} for k in sorted(m.secrets)
    ]
    # Par le relais, comme un visiteur. Sans chemin de santé, on ne sait que
    # voir le port s'ouvrir : dans le pod, puisqu'il n'écoute que là.
    sonde: dict[str, Any] = (
        {"httpGet": {"path": m.sante, "port": PORT}}
        if m.sante
        else {"exec": {"command": ["python3", "-c", f"import socket;socket.create_connection(('127.0.0.1',{PORT_APPLICATION}),2)"]}}
    )
    principal = _conteneur(
        "application", r.image,
        m.arguments(port=PORT_APPLICATION, prefixe="", projet=PurePosixPath(CODE)),  # type: ignore[arg-type]
        env=[*_variables(env), *secrets], memoire_mo=v.memoire_mo, montages=montages,
        workingDir=dossier_de_travail(v),
    )
    relais = _conteneur(
        "relais", r.image, ["python3", "-c", RELAIS, str(PORT), str(PORT_APPLICATION)], memoire_mo=128,
        env=_variables({"HOME": "/tmp"}), ports=[{"name": "http", "containerPort": PORT}],
    )
    # Sur l'application : c'est elle que Kubernetes doit relancer si elle ne répond plus.
    principal["startupProbe"] = {**sonde, "periodSeconds": 2, "timeoutSeconds": 3, "failureThreshold": max(1, m.demarrage_s // 2)}
    principal["readinessProbe"] = {**sonde, "periodSeconds": 10, "timeoutSeconds": 5}
    principal["livenessProbe"] = {**sonde, "periodSeconds": 30, "timeoutSeconds": 5, "failureThreshold": 3}
    pod = _pod(v, APPLICATION, [principal, relais], volumes, internet=m.internet, avant=avant)
    selection = {E_SERVICE: v.service, E_ROLE: APPLICATION, E_VERSION: str(v.numero)}
    return _objet("Deployment", v.nom_versionne, v.service, {
        "replicas": 1, "strategy": {"type": "Recreate"}, "revisionHistoryLimit": 0,
        "selector": {"matchLabels": selection}, "template": pod,
    })


def adresse_interne(v: Version) -> dict[str, Any]:
    return _objet("Service", v.service, v.service, {
        "selector": {E_SERVICE: v.service, E_ROLE: APPLICATION, E_VERSION: str(v.numero)},
        "ports": [{"name": "http", "port": PORT, "targetPort": PORT}],
    })


def adresse_publique(r: Reglages, v: Version) -> dict[str, Any]:
    """L'adresse mène à la porte, jamais à l'application."""
    nom = hote(r, v)
    chemin = {"path": "/", "pathType": "Prefix", "backend": {"service": {"name": r.service_porte, "port": {"number": PORT}}}}
    objet = _objet("Ingress", v.service, v.service, {
        "ingressClassName": r.classe_ingress,
        "rules": [{"host": nom, "http": {"paths": [chemin]}}],
        "tls": [{"hosts": [nom]}],
    })
    objet["metadata"]["annotations"] = {
        "nginx.ingress.kubernetes.io/proxy-buffering": "off",
        "nginx.ingress.kubernetes.io/proxy-request-buffering": "off",
        "nginx.ingress.kubernetes.io/proxy-body-size": "0",
        "nginx.ingress.kubernetes.io/proxy-read-timeout": "3600",
    }
    return objet


# ── Le cluster ────────────────────────────────────────────────────────────


class Kubernetes:
    """Le peu qu'il faut de l'API : lire, appliquer, effacer, relire un journal."""

    def __init__(self, espace: str, client: httpx.AsyncClient, jeton: Callable[[], str]) -> None:
        self.espace = espace
        self._client = client
        self._jeton = jeton  # relu à chaque appel : Kubernetes le renouvelle

    @classmethod
    def du_pod(cls, espace: str) -> Kubernetes:  # pragma: no cover - dans un cluster seulement
        compte = Path("/var/run/secrets/kubernetes.io/serviceaccount")
        client = httpx.AsyncClient(
            base_url="https://kubernetes.default.svc", verify=str(compte / "ca.crt"), timeout=10, trust_env=False
        )
        return cls(espace, client, lambda: (compte / "token").read_text(encoding="utf-8").strip())

    async def _demander(self, methode: str, base: str, suite: str, **k: Any) -> httpx.Response:
        entetes = {"Authorization": f"Bearer {self._jeton()}", **k.pop("headers", {})}
        for essai in range(1, ESSAIS + 1):
            try:
                return await self._client.request(
                    methode, f"/{base}/namespaces/{self.espace}/{suite}", headers=entetes, **k
                )
            except httpx.HTTPError as exc:
                # Lire, appliquer et effacer se répètent sans effet de plus : une
                # coupure passagère ne doit pas défaire une installation.
                if essai == ESSAIS:
                    raise ErreurInstallation(f"le cluster ne répond pas ({type(exc).__name__})") from None
                await asyncio.sleep(ENTRE_ESSAIS_S * essai)
        raise AssertionError("jamais atteint")

    @staticmethod
    def _verifier(r: httpx.Response, quoi: str) -> None:
        if r.status_code >= 300:
            try:
                detail = str(r.json().get("message") or "")
            except ValueError:
                detail = ""
            raise ErreurInstallation(f"{quoi} : refusé par le cluster ({r.status_code}) {detail[:300]}".strip())

    async def lire(self, genre: str, nom: str) -> dict[str, Any] | None:
        base, pluriel = _CHEMINS[genre]
        r = await self._demander("GET", base, f"{pluriel}/{nom}")
        if r.status_code == 404:
            return None
        self._verifier(r, f"{genre} {nom}")
        return r.json()

    async def _le_notre(self, genre: str, nom: str) -> dict[str, Any] | None:
        existant = await self.lire(genre, nom)
        if existant is not None:
            etiquettes = (existant.get("metadata") or {}).get("labels") or {}
            if etiquettes.get(ETIQUETTE_GERE[0]) != ETIQUETTE_GERE[1]:
                raise ErreurInstallation(f"{genre} {nom} existe déjà et n'a pas été posé par la diffusion : rien n'est touché")
        return existant

    async def appliquer(self, objet: dict[str, Any]) -> None:
        genre, nom = objet["kind"], objet["metadata"]["name"]
        await self._le_notre(genre, nom)
        base, pluriel = _CHEMINS[genre]
        r = await self._demander(
            "PATCH", base, f"{pluriel}/{nom}",
            params={"fieldManager": ETIQUETTE_GERE[1], "force": "true"},
            headers={"Content-Type": "application/apply-patch+yaml"},
            content=json.dumps(objet).encode(),
        )
        self._verifier(r, f"{genre} {nom}")

    async def effacer(self, genre: str, nom: str) -> None:
        if await self._le_notre(genre, nom) is None:
            return
        base, pluriel = _CHEMINS[genre]
        r = await self._demander("DELETE", base, f"{pluriel}/{nom}", params={"propagationPolicy": "Background"})
        if r.status_code != 404:
            self._verifier(r, f"{genre} {nom}")

    async def _pods(self, etiquettes: dict[str, str]) -> list[dict[str, Any]]:
        choix = ",".join(f"{k}={v}" for k, v in etiquettes.items())
        r = await self._demander("GET", "api/v1", "pods", params={"labelSelector": choix})
        self._verifier(r, "pods")
        return r.json().get("items") or []

    async def pods(self, **etiquettes: str) -> list[str]:
        return [p["metadata"]["name"] for p in await self._pods(etiquettes)]

    async def redemarrages(self, conteneur: str, **etiquettes: str) -> int:
        """Combien de fois ce conteneur a été relancé."""
        etats = [e for p in await self._pods(etiquettes) for e in (p.get("status") or {}).get("containerStatuses") or []]
        return max((int(e.get("restartCount") or 0) for e in etats if e.get("name") == conteneur), default=0)

    async def journal(self, pod: str, conteneur: str) -> str:
        r = await self._demander("GET", "api/v1", f"pods/{pod}/log", params={"container": conteneur, "tailLines": "40"})
        return r.text.strip()[-3000:] if r.status_code == 200 else ""


# ── L'installation ────────────────────────────────────────────────────────


@dataclass
class Installateur:
    reglages: Reglages
    kube: Kubernetes
    pas_s: float = 2.0
    delai_demarrage_s: float | None = None
    _verrou: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def installer(
        self,
        v: Version,
        *,
        precedente: Version | None = None,
        secrets: dict[str, str] | None = None,
        jeton: str = "",
        preparee: bool = False,
        noter: Callable[[str], None] = lambda _: None,
    ) -> None:
        """Met `v` en service, ou laisse tout comme avant et dit pourquoi."""
        async with self._verrou:
            if v.manifeste.ecoute == "unix":
                raise ErreurInstallation("une application qui écoute sur un socket unix ne se diffuse pas : utilisez {port}")
            dossier_de_travail(v)
            valeurs = await self._secrets(v, secrets or {}, precedente)
            for objet in reseaux(self.reglages, v):
                await self.kube.appliquer(objet)
            if not preparee:
                noter("préparation")
                await self._preparer(v, jeton)
            if v.manifeste.donnees:
                await self.kube.appliquer(volume(f"{v.service}-donnees", v.service, self.reglages.volume_donnees))
            if valeurs:
                # Un par version : la précédente garde les siens, qu'on y revienne ou que celle-ci échoue.
                secret = _objet("Secret", v.nom_versionne, v.service)
                await self.kube.appliquer({**secret, "type": "Opaque", "data": valeurs})
            # Un volume ne s'attache qu'à un pod à la fois, et deux versions
            # n'écrivent pas ensemble dans les mêmes données.
            coupe = precedente is not None and precedente.manifeste.donnees and v.manifeste.donnees
            sauvegarde = False
            try:
                if coupe:
                    noter("sauvegarde des données")
                    await self._arreter(precedente)
                    await self._tache(tache_de_donnees(self.reglages, v, "sauvegarde", SAUVEGARDER), "sauvegarde des données")
                    sauvegarde = True
                noter("démarrage")
                await self._demarrer(v)
                noter("bascule")
                await self.kube.appliquer(adresse_interne(v))
                await self.kube.appliquer(adresse_publique(self.reglages, v))
            except Exception:
                await self._defaire(v, precedente, coupe=coupe, sauvegarde=sauvegarde, preparee=preparee)
                raise

    async def retirer(self, v: Version, *, code: bool) -> None:
        """Retire une version qui ne sert plus ; `code` : de quoi y revenir aussi."""
        await self.kube.effacer("Deployment", v.nom_versionne)
        if code:
            await self.kube.effacer("PersistentVolumeClaim", v.nom_versionne)
            await self.kube.effacer("Secret", v.nom_versionne)

    async def reprendre(self, v: Version, precedente: Version | None, *, preparee: bool, ecrivait: bool) -> None:
        """Défait l'installation de `v` coupée par un arrêt ; `ecrivait` : elle a pu toucher aux données."""
        async with self._verrou:
            for suffixe in ("preparation", "sauvegarde"):
                await self.kube.effacer("Job", f"{v.nom_versionne}-{suffixe}")
            donnees = precedente is not None and precedente.manifeste.donnees and v.manifeste.donnees
            await self._defaire(v, precedente, coupe=True, sauvegarde=donnees and ecrivait, preparee=preparee)

    async def fermer(self, v: Version) -> None:
        """Ferme l'adresse et arrête l'application ; les données restent."""
        await self.kube.effacer("Ingress", v.service)
        await self.kube.effacer("Deployment", v.nom_versionne)

    # ── Étapes ────────────────────────────────────────────────────────

    async def _secrets(self, v: Version, donnes: dict[str, str], precedente: Version | None) -> dict[str, str]:
        """Les secrets demandés, encodés : ceux qu'on donne, sinon les siens, sinon ceux de la version en service."""
        demandes = set(v.manifeste.secrets)
        if en_trop := set(donnes) - demandes:
            raise ErreurInstallation(f"secret que cette version ne demande pas : {', '.join(sorted(en_trop))}")
        connus: dict[str, str] = {}
        if demandes - set(donnes):
            for version in (precedente, v):
                if version is not None:
                    connus |= ((await self.kube._le_notre("Secret", version.nom_versionne)) or {}).get("data") or {}  # noqa: SLF001
        valeurs = {k: base64.b64encode(donnes[k].encode()).decode() if k in donnes else connus.get(k, "") for k in demandes}
        if vides := sorted(k for k, x in valeurs.items() if not x):
            raise ErreurInstallation(f"secret à fournir : {', '.join(vides)}")
        return valeurs

    async def _preparer(self, v: Version, jeton: str) -> None:
        await self.kube.appliquer(volume(v.nom_versionne, v.service, self.reglages.volume_code))
        try:
            await self._tache(preparation(self.reglages, v, jeton), "préparation", ("preparer", "chercher"))
        except Exception:
            await self.kube.effacer("PersistentVolumeClaim", v.nom_versionne)
            raise

    async def _tache(self, tache: dict[str, Any], quoi: str, conteneurs: tuple[str, ...] = ()) -> None:
        nom = tache["metadata"]["name"]
        # Une tâche ne se modifie pas : celle d'un essai précédent s'efface d'abord.
        await self.kube.effacer("Job", nom)
        await self._jusqu_a(lambda: self._absent("Job", nom), 120, f"{quoi} : l'essai précédent ne s'efface pas")
        await self.kube.appliquer(tache)
        delai = asyncio.get_running_loop().time() + tache["spec"]["activeDeadlineSeconds"] + MARGE_DEMARRAGE_S
        try:
            while True:
                etat = ((await self.kube.lire("Job", nom)) or {}).get("status") or {}
                if etat.get("succeeded"):
                    return
                if etat.get("failed") or asyncio.get_running_loop().time() > delai:
                    journal = await self._journal(conteneurs or (tache["spec"]["template"]["spec"]["containers"][0]["name"],), **{"job-name": nom})
                    raise ErreurInstallation(f"{quoi} : échec\n{journal}".strip())
                await asyncio.sleep(self.pas_s)
        finally:
            await self.kube.effacer("Job", nom)

    async def _demarrer(self, v: Version) -> None:
        await self.kube.appliquer(application(self.reglages, v))
        delai = self.delai_demarrage_s
        if delai is None:
            delai = v.manifeste.demarrage_s + MARGE_DEMARRAGE_S

        async def prete() -> bool:
            etat = ((await self.kube.lire("Deployment", v.nom_versionne)) or {}).get("status") or {}
            if etat.get("availableReplicas"):
                return True
            # Pendant ce temps, l'ancienne peut être arrêtée : inutile d'attendre
            # tout le délai de démarrage d'un programme qui plante.
            if await self.kube.redemarrages("application", **self._pods_de(v)) >= RELANCES_MAX:
                raise ErreurInstallation(f"la version {v.numero} s'arrête aussitôt lancée")
            return False

        try:
            await self._jusqu_a(prete, delai, f"la version {v.numero} ne répond pas après {delai:g} s")
        except ErreurInstallation as exc:
            journal = await self._journal(("application",), **self._pods_de(v))
            raise ErreurInstallation(f"{exc}\n{journal}".strip()) from None

    async def _arreter(self, v: Version) -> None:
        await self.kube.effacer("Deployment", v.nom_versionne)

        async def partie() -> bool:
            return not await self.kube.pods(**self._pods_de(v))

        await self._jusqu_a(partie, 120, f"la version {v.numero} ne s'arrête pas")

    async def _defaire(self, v: Version, precedente: Version | None, *, coupe: bool, sauvegarde: bool, preparee: bool) -> None:
        if precedente is None or precedente.numero != v.numero:
            await self.kube.effacer("Deployment", v.nom_versionne)
            if not preparee:
                await self.kube.effacer("PersistentVolumeClaim", v.nom_versionne)
                await self.kube.effacer("Secret", v.nom_versionne)
        if precedente is None:
            return
        if sauvegarde:
            # Elle a pu convertir les données avant d'échouer : la précédente ne saurait plus les lire.
            await self._arreter(v)
            await self._tache(tache_de_donnees(self.reglages, v, "restauration", RESTAURER), "remise des données")
        if coupe:
            await self.kube.appliquer(application(self.reglages, precedente))
        await self.kube.appliquer(adresse_interne(precedente))
        for objet in reseaux(self.reglages, precedente):
            await self.kube.appliquer(objet)

    # ── Attendre ──────────────────────────────────────────────────────

    @staticmethod
    def _pods_de(v: Version) -> dict[str, str]:
        return {E_SERVICE: v.service, E_ROLE: APPLICATION, E_VERSION: str(v.numero)}

    async def _absent(self, genre: str, nom: str) -> bool:
        return await self.kube.lire(genre, nom) is None

    async def _jusqu_a(self, vrai: Callable[[], Any], delai_s: float, sinon: str) -> None:
        fin = asyncio.get_running_loop().time() + delai_s
        while not await vrai():
            if asyncio.get_running_loop().time() > fin:
                raise ErreurInstallation(sinon)
            await asyncio.sleep(self.pas_s)

    async def journal(self, v: Version) -> str:
        """Les dernières lignes de l'application en service."""
        return await self._journal(("application",), **self._pods_de(v))

    async def _journal(self, conteneurs: tuple[str, ...], **etiquettes: str) -> str:
        for pod in (await self.kube.pods(**etiquettes))[:1]:
            for conteneur in conteneurs:
                if texte := await self.kube.journal(pod, conteneur):
                    return texte
        return ""


__all__ = ["ErreurInstallation", "Installateur", "Kubernetes", "Reglages", "Version", "nom_du_service"]
