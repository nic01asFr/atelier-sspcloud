"""Le parcours entier de la diffusion, sur un vrai cluster.

Suppose `kubectl` branché sur un cluster jetable où le chart `diffusion` est
installé (voir `.github/workflows/release.yml`). Rejoue ce que feraient
l'Atelier, la personne et un visiteur, et vérifie ce qu'un faux cluster ne
peut pas dire : que le rôle suffit, que le réseau est vraiment fermé, et
qu'une version ratée laisse la précédente en service avec ses données.

    python scripts/essai-diffusion/essai.py <espace>
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import time
from collections.abc import Iterator
from typing import Any

import httpx

ESPACE = sys.argv[1] if len(sys.argv) > 1 else "default"
PAGE = "https://diffusion.example.org"
HOTE = "pub-compteur.example.org"
ECHECS: list[str] = []

APP = '''
import json, os, pathlib, socket, sys, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
TEXTE = %r
if TEXTE == "casse":
    pathlib.Path(os.environ["ATELIER_APP_DONNEES"], "compte").write_text("999")
    sys.exit("la version casse s'arrete")
COMPTE = pathlib.Path(os.environ["ATELIER_APP_DONNEES"], "compte")
def joint(hote, port):
    try:
        socket.create_connection((hote, port), 3).close()
        return True
    except OSError:
        return False
class G(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/sante":
            corps = {}
        elif self.path.startswith("/sonde?"):
            corps = {c: joint(*(lambda h, p: (h, int(p)))(*c.rsplit(":", 1))) for c in self.path[7:].split(",")}
        else:
            n = int(COMPTE.read_text()) + 1 if COMPTE.exists() else 1
            COMPTE.write_text(str(n))
            prepare = pathlib.Path("prepare.txt").read_text()
            corps = {"texte": TEXTE, "compte": n, "secret": os.environ.get("CLE_API"), "prepare": prepare,
                     "version": os.environ["ATELIER_APP_VERSION"], "uid": os.getuid(),
                     "jeton_k8s": pathlib.Path("/var/run/secrets/kubernetes.io").exists()}
        b = json.dumps(corps).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
HTTPServer(("127.0.0.1", int(sys.argv[1])), G).serve_forever()
'''
# La préparation prouve qu'elle a Internet, et qu'elle n'a pas le secret.
PREPARER = (
    "python3 -c \"import os,urllib.request as u; u.urlopen('https://pypi.org/simple/pip/',timeout=20).read(10); "
    "open('prepare.txt','w').write('internet, secret '+str('CLE_API' in os.environ))\""
)


def dire(quoi: str, vu: Any, attendu: Any) -> None:
    juste = vu == attendu
    print(("OK    " if juste else "ECHEC ") + quoi + ("" if juste else f" : {vu!r}, attendu {attendu!r}"), flush=True)
    if not juste:
        ECHECS.append(quoi)


def kubectl(*args: str, entree: str | None = None, sinon: bool = True) -> str:
    fini = subprocess.run(["kubectl", "-n", ESPACE, *args], capture_output=True, text=True, timeout=240, input=entree)
    if sinon and fini.returncode != 0:
        raise SystemExit(f"kubectl {' '.join(args[:4])} : {fini.stderr[-800:]}")
    return fini.stdout.strip()


def secret(nom: str, cle: str) -> str:
    return base64.b64decode(json.loads(kubectl("get", "secret", nom, "-o", "json"))["data"][cle]).decode()


@contextlib.contextmanager
def tunnel(service: str, port: int, ici: int) -> Iterator[None]:
    p = subprocess.Popen(
        ["kubectl", "-n", ESPACE, "port-forward", f"service/{service}", f"{ici}:{port}"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        assert p.stdout is not None
        if "Forwarding" not in p.stdout.readline():
            raise SystemExit(f"tunnel vers {service}:{port} impossible")
        yield
    finally:
        p.terminate()
        p.wait()


def archive(texte: str) -> bytes:
    manifeste = {
        "version": 1, "titre": "Compteur", "commande": ["python3", "app.py", "{port}"], "repertoire": "../..",
        "sante": "/sante", "demarrage_s": 20, "donnees": True, "secrets": {"CLE_API": "cle"},
    }
    fichiers = {
        "artifacts/compteur/artefact.json": json.dumps(manifeste), "app.py": APP % texte,
        ".atelier/projet.json": json.dumps({"version": 1, "commandes": {"preparer": PREPARER}}),
    }
    sortie = io.BytesIO()
    with tarfile.open(fileobj=sortie, mode="w") as tar:
        for chemin, contenu in fichiers.items():
            info = tarfile.TarInfo(chemin)
            info.size = len(contenu.encode())
            tar.addfile(info, io.BytesIO(contenu.encode()))
    return sortie.getvalue()


class Acteurs:
    """L'Atelier et la personne, chacun par son adresse et avec sa seule clé."""

    def __init__(self) -> None:
        self.atelier = httpx.Client(
            base_url="http://127.0.0.1:18090", timeout=30,
            headers={"Authorization": f"Bearer {secret('atelier-diffusion-acces', 'jeton')}"},
        )
        self.page = httpx.Client(
            base_url="http://127.0.0.1:18091", timeout=30, headers={"Host": PAGE.split("//")[1], "Origin": PAGE}
        )

    def proposer(self, numero: int, texte: str) -> str:
        corps = archive(texte)
        empreinte = hashlib.sha256(corps).hexdigest()
        self.atelier.put(f"/archives/{empreinte}", content=corps).raise_for_status()
        r = self.atelier.post("/propositions", json={
            "projet": "essai", "nom": "compteur", "numero": numero, "commit": f"{numero:040x}", "empreinte": empreinte,
        })
        r.raise_for_status()
        return r.json()["service"]

    def entrer(self) -> None:
        r = self.page.post("/entrer", data={"cle": secret("atelier-diffusion-cles", "cle")})
        dire("la clé de la personne ouvre la page", r.status_code, 303)
        # Le cookie n'est rendu qu'en HTTPS ; ici, le tunnel est en clair.
        self.page.headers["Cookie"] = r.headers["set-cookie"].split(";")[0]

    def geste(self, service: str, geste: str, **champs: Any) -> httpx.Response:
        sceau = re.search(r'name="sceau" value="([0-9a-f]+)"', self.page.get(f"/s/{service}").text)
        if sceau is None:
            raise SystemExit("page de service illisible")
        return self.page.post(f"/s/{service}/{geste}", data={"sceau": sceau[1], **champs})

    def installer(self, service: str, numero: int, **champs: Any) -> dict[str, Any]:
        r = self.geste(service, "installer", numero=numero, memoire_mo=1024, **champs)
        if r.status_code != 303:
            raise SystemExit(f"installation refusée : {r.text[-600:]}")
        debut = time.time()
        while time.time() - debut < 420:
            etat = self.atelier.get("/etat/essai/compteur").json()
            if etat["versions"][str(numero)]["etat"] != "installation":
                print(f"      version {numero} : {etat['versions'][str(numero)]['etat']} en {time.time() - debut:.0f} s", flush=True)
                return etat
            time.sleep(2)
        raise SystemExit(f"version {numero} : toujours en cours, étape {etat['versions'][str(numero)]['etape']!r}")


def visiter(chemin: str = "/", cle: str = "") -> httpx.Response:
    entetes = {"Host": HOTE, **({"Authorization": f"Bearer {cle}"} if cle else {})}
    return httpx.get(f"http://127.0.0.1:18080{chemin}", headers=entetes, timeout=60)


def visiter_quand_c_est_pret(cle: str) -> dict[str, Any]:
    """Une bascule met un instant à se voir partout."""
    for _ in range(20):
        r = visiter(cle=cle)
        if r.status_code == 200:
            return r.json()
        time.sleep(1)
    raise SystemExit(f"l'application ne répond pas par la porte : {r.status_code} {r.text[:300]}")


def voisin(nom: str, etiquettes: str, *cibles: str) -> dict[str, bool]:
    """Ce qu'un autre pod de l'espace peut joindre."""
    code = (
        "import socket,json,sys\nr={}\nfor c in sys.argv[1:]:\n h,p=c.rsplit(':',1)\n try:\n"
        "  socket.create_connection((h,int(p)),4).close(); r[c]=True\n except OSError: r[c]=False\nprint(json.dumps(r))"
    )
    image = kubectl("get", "deployment", "atelier-porte", "-o", "jsonpath={.spec.template.spec.containers[0].image}")
    kubectl("delete", "pod", nom, "--ignore-not-found", "--wait")
    kubectl("run", nom, f"--image={image}", f"--labels={etiquettes}", "--restart=Never", "--command", "--", "python3", "-c", code, *cibles)
    kubectl("wait", f"pod/{nom}", "--for=jsonpath={.status.phase}=Succeeded", "--timeout=90s")
    return json.loads(kubectl("logs", nom))


def droits() -> None:
    qui = f"--as=system:serviceaccount:{ESPACE}:atelier-diffusion"
    for verbe, objet, attendu in (
        ("create", "deployments.apps", "yes"), ("patch", "secrets", "yes"), ("list", "secrets", "no"), ("create", "pods", "no"),
        ("create", "pods/exec", "no"), ("create", "roles.rbac.authorization.k8s.io", "no"), ("list", "nodes", "no"),
    ):
        dire(f"droit de l'installateur : {verbe} {objet}", kubectl("auth", "can-i", verbe, objet, qui, sinon=False), attendu)


def main() -> None:
    droits()
    a = Acteurs()
    with tunnel("atelier-diffusion", 8090, 18090), tunnel("atelier-diffusion", 8091, 18091), tunnel("atelier-porte", 8080, 18080):
        dire("sans jeton, on ne propose pas", httpx.post("http://127.0.0.1:18090/propositions", json={}).status_code, 401)
        service = a.proposer(1, "un")
        dire("proposer n'installe rien", kubectl("get", "deployments", "-l", "app.kubernetes.io/managed-by=atelier-diffusion", "-o", "name"), "")
        a.entrer()

        etat = a.installer(service, 1, **{"secret:CLE_API": "valeur"})
        dire("la version 1 est en service", etat["en_service"], 1)
        if etat["en_service"] != 1:
            raise SystemExit(etat["versions"]["1"]["raison"])
        dire("en service, mais fermée", visiter().status_code, 401)
        cle = re.search(r"atp_[\w-]+", a.geste(service, "acces", nom="Programme", sorte="cle", jours=7).text)
        assert cle is not None
        vu = visiter_quand_c_est_pret(cle[0])
        dire("avec la clé, l'application répond", (vu["texte"], vu["compte"], vu["secret"]), ("un", 1, "valeur"))
        dire("préparée avec Internet, sans le secret", vu["prepare"], "internet, secret False")
        dire("sans jeton Kubernetes ni privilège", (vu["jeton_k8s"], vu["uid"]), (False, 10002))

        visiter("/?code=confidentiel", cle[0])
        dire("le journal de la porte ne garde pas les paramètres", "confidentiel" in kubectl("logs", "deployment/atelier-porte"), False)

        api = kubectl("get", "endpoints", "kubernetes", "-n", "default", "-o", "jsonpath={.subsets[0].addresses[0].ip}:{.subsets[0].ports[0].port}")
        ip = {s: kubectl("get", "service", s, "-o", "jsonpath={.spec.clusterIP}") for s in (service, "atelier-diffusion", "atelier-porte")}
        interdits = [f"{ip['atelier-diffusion']}:8090", f"{ip['atelier-porte']}:8081", api, "1.1.1.1:443"]
        dire("depuis l'application, tout est fermé", visiter("/sonde?" + ",".join(interdits), cle[0]).json(), dict.fromkeys(interdits, False))
        internes = [f"{ip[service]}:8080", f"{ip['atelier-diffusion']}:8090", f"{ip['atelier-porte']}:8081"]
        dire("un pod voisin ne joint rien", voisin("voisin", "app=voisin", *internes), dict.fromkeys(internes, False))
        dire(
            "l'Atelier joint l'adresse interne, et elle seule",
            voisin("faux-atelier", "app.kubernetes.io/name=atelier", *internes), dict(zip(internes, (False, True, False))),
        )

        a.proposer(2, "casse")
        debut = time.time()
        etat = a.installer(service, 2)
        dire("sa panne se voit en moins de deux minutes", time.time() - debut < 120, True)
        dire("la version ratée est refusée", (etat["en_service"], etat["versions"]["2"]["etat"]), (1, "echec"))
        dire("et sa raison se lit", "s'arrete" in etat["versions"]["2"]["raison"], True)
        vu = visiter_quand_c_est_pret(cle[0])
        dire("la précédente a repris, avec ses données et son secret", (vu["texte"], vu["compte"], vu["secret"]), ("un", 3, "valeur"))

        a.proposer(3, "trois")
        dire("la version 3 est en service", a.installer(service, 3)["en_service"], 3)
        vu = visiter_quand_c_est_pret(cle[0])
        dire("avec les données et le secret d'avant", (vu["texte"], vu["compte"], vu["secret"]), ("trois", 4, "valeur"))
        dire("revenir à la version 1", a.installer(service, 1)["en_service"], 1)
        dire("elle répond", visiter_quand_c_est_pret(cle[0])["texte"], "un")

        dire("l'Atelier coupe", a.atelier.post("/etat/essai/compteur/fermer").json(), {"ouvert": False, "porte_prevenue": True})
        dire("plus personne n'entre", visiter(cle=cle[0]).status_code, 404)
        a.geste(service, "rouvrir")
        dire("la personne rouvre", visiter(cle=cle[0]).status_code, 200)

    kubectl("rollout", "restart", "deployment/atelier-diffusion", "deployment/atelier-porte")
    for d in ("atelier-diffusion", "atelier-porte"):
        kubectl("rollout", "status", f"deployment/{d}", "--timeout=120s")
    with tunnel("atelier-diffusion", 8090, 18090), tunnel("atelier-porte", 8080, 18080):
        dire("après un redémarrage, la version est connue", a.atelier.get("/etat/essai/compteur").json()["en_service"], 1)
        dire("et la clé ouvre toujours", visiter_quand_c_est_pret(cle[0])["texte"], "un")

    print(f"\n{len(ECHECS)} échec(s)")
    raise SystemExit(1 if ECHECS else 0)


if __name__ == "__main__":
    main()
