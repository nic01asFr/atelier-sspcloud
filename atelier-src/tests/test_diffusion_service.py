"""Le service de diffusion : l'Atelier propose, la personne confirme.

L'installateur est celui de production, devant le faux cluster de
`test_diffusion_installateur` ; la porte est la vraie. Ce qui est vérifié est ce
qu'un agent, muni du jeton de l'Atelier, ne peut pas obtenir, et ce que la
personne voit et obtient.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import tarfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from mcp_gateway.diffusion.installateur import Installateur, Kubernetes, nom_du_service
from mcp_gateway.diffusion.porte import Porte
from mcp_gateway.diffusion.service import COOKIE, Diffusion
from test_diffusion_installateur import REGLAGES, Cluster

JETON, CLE, ADMIN = "j" * 40, "c" * 40, "a" * 40
SERVICE = nom_du_service("demo", "compteur")
MOI = "https://diffusion.exemple.org"
MANIFESTE = {"version": 1, "titre": "Le <b>compteur</b>", "commande": ["python3", "app.py"], "sante": "/"}


def archive(manifeste: dict[str, Any] | None = None, nom: str = "compteur", **fichiers: str) -> bytes:
    contenu = {f"artifacts/{nom}/artefact.json": json.dumps(manifeste or MANIFESTE), "app.py": "", **fichiers}
    sortie = io.BytesIO()
    with tarfile.open(fileobj=sortie, mode="w") as tar:
        for chemin, texte in contenu.items():
            info = tarfile.TarInfo(chemin)
            info.size = len(texte.encode())
            tar.addfile(info, io.BytesIO(texte.encode()))
    return sortie.getvalue()


class Banc:
    def __init__(self, dossier: Path) -> None:
        self.dossier, self.cluster = dossier, Cluster()
        self.porte = Porte(dossier / "porte", jeton_admin=ADMIN)
        self.demarrer()

    def demarrer(self) -> None:
        kube = Kubernetes("user-essai", httpx.AsyncClient(
            transport=httpx.MockTransport(self.cluster.repondre), base_url="https://k8s"), lambda: "jeton-du-pod")
        self.diffusion = Diffusion(
            self.dossier / "diffusion", Installateur(REGLAGES, kube, pas_s=0.001, delai_demarrage_s=0.05),
            jeton_atelier=JETON, cle_personne=CLE, jeton_porte=ADMIN, page=MOI,
            porte=httpx.AsyncClient(transport=httpx.ASGITransport(self.porte.administration), base_url="http://porte:8081"),
        )
        self.atelier = httpx.AsyncClient(
            transport=httpx.ASGITransport(self.diffusion.interne), base_url="http://diffusion:8090",
            headers={"Authorization": f"Bearer {JETON}"},
        )
        self.personne = httpx.AsyncClient(
            transport=httpx.ASGITransport(self.diffusion.publique), base_url=MOI, headers={"Origin": MOI}
        )

    async def proposer(self, numero: int = 1, corps: bytes | None = None, **champs: Any) -> httpx.Response:
        corps = corps if corps is not None else archive()
        empreinte = hashlib.sha256(corps).hexdigest()
        r = await self.atelier.put(f"/archives/{empreinte}", content=corps)
        assert r.status_code == 201, r.text
        return await self.atelier.post("/propositions", json={
            "projet": "demo", "nom": "compteur", "numero": numero, "commit": "a" * 40, "empreinte": empreinte, **champs
        })

    async def entrer(self) -> None:
        r = await self.personne.post("/entrer", data={"cle": CLE})
        assert r.status_code == 303, r.text

    async def page(self) -> str:
        return (await self.personne.get(f"/s/{SERVICE}")).text

    async def geste(self, geste: str, **champs: Any) -> httpx.Response:
        sceau = re.search(r'name="sceau" value="([0-9a-f]+)"', await self.page())
        assert sceau is not None
        r = await self.personne.post(f"/s/{SERVICE}/{geste}", data={"sceau": sceau[1], **champs})
        await self.diffusion.finir()
        return r

    async def servir(self, numero: int = 1, **champs: Any) -> httpx.Response:
        return await self.geste("installer", numero=numero, memoire_mo=1024, **champs)

    def etat(self, numero: int) -> str:
        return self.diffusion.services[SERVICE]["versions"][str(numero)]["etat"]


@pytest.fixture()
def banc(tmp_path: Path) -> Banc:
    return Banc(tmp_path)


# ── Ce que l'Atelier peut et ne peut pas ────────────────────────────────


def test_proposer_ne_pose_rien_et_ne_ouvre_rien(banc: Banc) -> None:
    async def scenario() -> None:
        r = await banc.proposer(resume="la première")
        assert r.status_code == 201 and r.json()["service"] == SERVICE
        assert banc.cluster.objets == {} and banc.diffusion.registre() == {"partages": {}, "acces": []}

    asyncio.run(scenario())


def test_le_jeton_de_l_atelier_n_ouvre_pas_la_page(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        r = await banc.personne.post("/entrer", data={"cle": JETON})
        assert r.status_code == 401
        for chemin in ("/", f"/s/{SERVICE}"):
            r = await banc.personne.get(chemin, headers={"Authorization": f"Bearer {JETON}"})
            assert r.status_code == 303 and r.headers["location"] == "/entrer"
        r = await banc.personne.post(f"/s/{SERVICE}/installer", data={"numero": 1, "memoire_mo": 1024})
        assert r.status_code == 303 and banc.etat(1) == "proposee"

    asyncio.run(scenario())


async def accepte(banc: Banc, geste: str, **champs: str) -> httpx.Response:
    """Un geste que la personne a accepté dans l'Atelier."""
    r = await banc.atelier.post(f"/etat/demo/compteur/gestes/{geste}", json=champs)
    await banc.diffusion.finir()
    return r


def test_l_atelier_transmet_les_gestes_de_la_personne(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        # Rien ne s'ouvre avant d'être en service.
        for geste, champs in (("acces", {"nom": "Marie", "sorte": "invitation", "jours": "7"}), ("public", {"public": "oui", "par_jour": "10"})):
            r = await accepte(banc, geste, **champs)
            assert r.status_code == 409 and "en service" in r.json()["erreur"]
        assert (await accepte(banc, "installer", numero="1", mises_a_jour="agents")).status_code == 200
        assert banc.etat(1) == "en_service"
        r = await accepte(banc, "acces", nom="Marie", sorte="invitation", jours="7")
        assert "#ati_" in r.json()["valeur"] and [a["nom"] for a in r.json()["acces"]] == ["Marie"]
        assert "empreinte" not in json.dumps(r.json())
        # Le plafond du public ne se saute pas, quel que soit le demandeur.
        assert (await accepte(banc, "public", public="oui")).status_code == 409
        vu = (await banc.atelier.get("/etat", params={"projet": "demo"})).json()["applications"]
        assert [(a["nom"], a["mises_a_jour"], a["partage"]["public"]) for a in vu] == [("compteur", "agents", False)]
        assert (await banc.atelier.get("/etat", params={"projet": "autre"})).json() == {"applications": []}
        assert (await accepte(banc, "effacer")).status_code == 404
        r = await banc.atelier.post("/etat/demo/compteur/gestes/installer", json={"numero": 1})
        assert r.status_code == 409

    asyncio.run(scenario())


def test_une_mise_a_jour_permise_passe_seule(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await accepte(banc, "installer", numero="1", mises_a_jour="agents")
        r = await banc.proposer(2, archive(**{"app.py": "# deux"}))
        await banc.diffusion.finir()
        assert r.json()["etat"] == "installation" and r.json()["de_plus"] == [] and banc.etat(2) == "en_service"
        # Revenir à une version gardée aussi.
        r = await banc.proposer(1)
        await banc.diffusion.finir()
        assert r.json()["etat"] == "installation" and banc.etat(1) == "en_service"
        # La personne reprend la main : la suivante attend.
        await accepte(banc, "mises-a-jour", mises_a_jour="personne")
        assert (await banc.proposer(3, archive(**{"app.py": "# trois"}))).json()["etat"] == "proposee"

    asyncio.run(scenario())


@pytest.mark.parametrize("de_plus,dit", [
    ({"internet": True}, "Internet"), ({"secrets": {"CLE_API": "autre"}}, "CLE_API"), ({"secrets": {"CLE_API": "cle", "B": "b"}}, "secret B"),
])
def test_une_version_qui_demande_plus_attend_l_accord(banc: Banc, de_plus: dict[str, Any], dit: str) -> None:
    async def scenario() -> None:
        base = {**MANIFESTE, "secrets": {"CLE_API": "cle"}}
        await banc.proposer(1, archive(base))
        await accepte(banc, "installer", numero="1", mises_a_jour="agents", **{"secret:CLE_API": "valeur"})
        assert banc.etat(1) == "en_service"
        r = await banc.proposer(2, archive({**base, **de_plus}))
        await banc.diffusion.finir()
        assert r.json()["etat"] == "proposee" and dit in " ".join(r.json()["de_plus"]) and banc.etat(2) == "proposee"

    asyncio.run(scenario())


def test_deux_mises_a_jour_ne_se_croisent_pas(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await accepte(banc, "installer", numero="1", mises_a_jour="agents")
        feu, installer = asyncio.Event(), banc.diffusion.installateur.installer

        async def lente(*a: Any, **k: Any) -> None:
            await feu.wait()
            await installer(*a, **k)

        banc.diffusion.installateur.installer = lente  # type: ignore[method-assign]
        await banc.proposer(2, archive(**{"app.py": "# deux"}))
        r = await banc.proposer(3, archive(**{"app.py": "# trois"}))
        assert r.json()["etat"] == "proposee" and "en cours" in r.json()["attente"]
        feu.set()
        await banc.diffusion.finir()
        # Redemandée ensuite, elle passe.
        await banc.proposer(3, archive(**{"app.py": "# trois"}))
        await banc.diffusion.finir()
        assert banc.etat(3) == "en_service"

    asyncio.run(scenario())


def test_sans_jeton_l_adresse_interne_refuse(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        for methode, chemin in (("PUT", f"/archives/{'0' * 64}"), ("GET", f"/archives/{'0' * 64}"), ("POST", "/propositions"),
                                ("GET", "/etat/demo/compteur"), ("POST", "/etat/demo/compteur/fermer"), ("GET", "/etat?projet=demo"),
                                ("GET", "/etat/demo/compteur/journal"), ("POST", "/etat/demo/compteur/gestes/installer")):
            r = await banc.atelier.request(methode, chemin, headers={"Authorization": ""})
            assert r.status_code == 401, chemin

    asyncio.run(scenario())


def test_ce_qui_ne_se_propose_pas(banc: Banc) -> None:
    async def scenario() -> None:
        cas = [
            (archive({"version": 1, "type": "statique"}), {}, "serveur"),
            (archive({"version": 1, "commande": []}), {}, "manifeste"),
            (archive(nom="autre"), {}, "pas dans l'archive"),
            (archive({**MANIFESTE, "repertoire": "../../.."}), {}, "sort du projet"),
            (b"pas une archive", {}, "illisible"),
            (None, {"projet": "../x"}, "projet"),
            (None, {"numero": "1"}, "numero"),
            (None, {"commit": "HEAD"}, "commit"),
            (None, {"resume": "x" * 301}, "resume"),
        ]
        for corps, champs, raison in cas:
            r = await banc.proposer(corps=corps, **champs)
            assert r.status_code == 422 and raison in r.json()["erreur"], (champs, r.text)
        r = await banc.atelier.put(f"/archives/{'0' * 64}", content=b"x")
        assert r.status_code == 422
        assert banc.diffusion.services == {} or banc.diffusion.services[SERVICE]["versions"] == {}

    asyncio.run(scenario())


def test_un_numero_ne_change_pas_de_contenu(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        assert (await banc.proposer()).status_code == 201
        r = await banc.proposer(corps=archive(**{"app.py": "autre"}))
        assert r.status_code == 422 and "existe déjà" in r.json()["erreur"]

    asyncio.run(scenario())


# ── La page ─────────────────────────────────────────────────────────────


def test_la_page_montre_ce_qui_sera_installe_et_echappe_tout(banc: Banc) -> None:
    async def scenario() -> None:
        manifeste = {**MANIFESTE, "internet": True, "secrets": {"CLE_API": "ref"}}
        corps = archive(manifeste, **{".atelier/projet.json": json.dumps({"commandes": {"preparer": "pip install <x>"}})})
        await banc.proposer(corps=corps, resume="<script>alert(1)</script>", tests="réussis", changements=["abc <i>un</i>"])
        await banc.entrer()
        page = await banc.page()
        assert "<script>" not in page and "&lt;script&gt;" in page and "<b>compteur</b>" not in page and "<i>un</i>" not in page
        assert "pip install &lt;x&gt;" in page and "CLE_API" in page and "<dt>Internet</dt><dd>oui" in page
        r = await banc.personne.get("/")
        assert "attend votre accord" in r.text
        csp = r.headers["content-security-policy"]
        assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp and "script-src" not in csp
        assert (await banc.personne.get("/theme/maison.css")).status_code == 200

    asyncio.run(scenario())


def test_mettre_en_service_puis_inviter(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await banc.entrer()
        assert (await banc.servir()).status_code == 303
        assert banc.etat(1) == "en_service"
        registre = json.loads((banc.dossier / "porte" / "registre.json").read_text(encoding="utf-8"))
        hote = "user-essai-compteur.exemple.org"
        # En service ne veut pas dire ouvert : personne n'entre encore.
        assert registre["partages"][hote]["public"] is False and registre["acces"] == []

        r = await banc.geste("acces", nom="Zoé", sorte="invitation", jours=7)
        lien = re.search(rf"https://{hote}/~porte/entrer#(ati_[\w-]+)", r.text)
        assert lien is not None and lien[1] not in await banc.page()
        assert lien[1] not in (banc.dossier / "diffusion" / "etat.json").read_text(encoding="utf-8")
        visiteur = httpx.AsyncClient(transport=httpx.ASGITransport(banc.porte.publique), base_url=f"https://{hote}")
        r = await visiteur.post("/~porte/entrer", data={"jeton": lien[1]}, headers={"Origin": f"https://{hote}"})
        assert r.status_code == 303

        acces = banc.diffusion.services[SERVICE]["acces"][0]["id"]
        await banc.geste("revoquer", acces=acces)
        r = await visiteur.post("/~porte/entrer", data={"jeton": lien[1]}, headers={"Origin": f"https://{hote}"})
        assert r.status_code != 303

    asyncio.run(scenario())


def test_ouvrir_a_tous_demande_un_plafond_et_l_atelier_peut_couper(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await banc.entrer()
        await banc.servir()
        assert (await banc.geste("public", public="oui", par_jour="")).status_code == 409
        await banc.geste("public", public="oui", par_jour=50)
        partage = next(iter(banc.diffusion.registre()["partages"].values()))
        assert (partage["public"], partage["par_jour"], partage["ouvert"]) == (True, 50, True)
        r = await banc.atelier.post("/etat/demo/compteur/fermer")
        assert r.json() == {"ouvert": False, "porte_prevenue": True}
        assert json.loads((banc.dossier / "porte" / "registre.json").read_text(encoding="utf-8"))["partages"][
            "user-essai-compteur.exemple.org"]["ouvert"] is False
        await banc.geste("rouvrir")
        assert banc.diffusion.services[SERVICE]["partage"]["ouvert"] is True

    asyncio.run(scenario())


@pytest.mark.parametrize("defaut", ["sceau", "origine"])
def test_une_demande_venue_d_ailleurs_est_refusee(banc: Banc, defaut: str) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await banc.entrer()
        if defaut == "origine":
            banc.personne.headers["Origin"] = "https://voisin.exemple.org"
            assert (await banc.servir()).status_code == 403
        else:
            r = await banc.personne.post(f"/s/{SERVICE}/installer", data={"numero": 1, "memoire_mo": 1024, "sceau": "0"})
            assert r.status_code == 403
        assert banc.etat(1) == "proposee"

    asyncio.run(scenario())


def test_des_mauvaises_cles_n_enferment_personne_dehors_et_la_session_expire(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        for _ in range(20):
            assert (await banc.personne.post("/entrer", data={"cle": "x"})).status_code == 401
        await banc.entrer()
        assert (await banc.personne.get("/")).status_code == 200
        plus_tard = time.time() + 3700
        monkeypatch.setattr("mcp_gateway.diffusion.service.time.time", lambda: plus_tard)
        vieux = {"Cookie": f"{COOKIE}={banc.personne.cookies.get(COOKIE)}"}
        assert (await banc.personne.get("/", headers=vieux)).status_code == 303

    asyncio.run(scenario())


# ── Les versions suivantes ──────────────────────────────────────────────


def test_changer_revenir_puis_retirer_l_ancienne(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.entrer_apres_deux_versions()
        assert (banc.etat(1), banc.etat(2)) == ("gardee", "en_service")
        assert banc.cluster.noms("deployments") == [f"{SERVICE}-v1", f"{SERVICE}-v2"]
        await banc.diffusion.vider()
        assert len(banc.cluster.noms("deployments")) == 2, "elle finit ses connexions"
        banc.diffusion.services[SERVICE]["versions"]["1"]["vider_le"] = 0
        await banc.diffusion.vider()
        assert banc.cluster.noms("deployments") == [f"{SERVICE}-v2"]
        assert f"{SERVICE}-v1" in banc.cluster.noms("persistentvolumeclaims"), "de quoi y revenir"
        assert "Y revenir" in await banc.page()
        await banc.servir(1)
        assert (banc.etat(1), banc.etat(2)) == ("en_service", "gardee")

    async def deux() -> None:
        await banc.proposer()
        await banc.entrer()
        await banc.servir()
        await banc.proposer(2, archive(**{"app.py": "deux"}))
        await banc.servir(2)

    banc.entrer_apres_deux_versions = deux  # type: ignore[attr-defined]
    asyncio.run(scenario())


def test_un_echec_se_lit_et_garde_la_precedente(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await banc.entrer()
        await banc.servir()
        await banc.proposer(2, archive(**{"app.py": "deux"}))
        banc.cluster.echouent.add(f"{SERVICE}-v2")
        await banc.servir(2)
        assert (banc.etat(1), banc.etat(2)) == ("en_service", "echec")
        assert "la cause dans le journal" in await banc.page()
        r = (await banc.atelier.get("/etat/demo/compteur")).json()
        assert r["en_service"] == 1 and "la cause" in r["versions"]["2"]["raison"]

    asyncio.run(scenario())


def test_une_installation_ratee_se_reessaie_sans_refiger(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await banc.entrer()
        banc.cluster.echouent.add(f"{SERVICE}-v1-preparation")
        await banc.servir()
        assert banc.etat(1) == "echec"
        for archive in (banc.dossier / "diffusion" / "archives").iterdir():
            os.utime(archive, (0, 0))
        await banc.diffusion.vider()
        banc.cluster.echouent.clear()
        assert "Réessayer" in await banc.page()
        await banc.servir()
        assert banc.etat(1) == "en_service"
        # Installée, son archive ne sert plus.
        await banc.diffusion.vider()
        assert list((banc.dossier / "diffusion" / "archives").iterdir()) == []

    asyncio.run(scenario())


def test_les_secrets_vont_au_cluster_et_nulle_part_ailleurs(banc: Banc) -> None:
    async def scenario() -> None:
        manifeste = {**MANIFESTE, "secrets": {"CLE_API": "ref"}}
        await banc.proposer(corps=archive(manifeste))
        await banc.entrer()
        r = await banc.servir()
        assert r.status_code == 409 and "CLE_API" in r.text and banc.etat(1) == "proposee"
        await banc.proposer(2, archive(manifeste, **{"app.py": "deux"}))
        await banc.servir(2, **{"secret:CLE_API": "tres-secret"})
        assert banc.etat(2) == "en_service"
        assert "tres-secret" not in (banc.dossier / "diffusion" / "etat.json").read_text(encoding="utf-8")
        assert "tres-secret" not in await banc.page()
        assert "tres-secret" not in (await banc.atelier.get("/etat/demo/compteur")).text

    asyncio.run(scenario())


def test_l_archive_ne_se_lit_qu_une_fois_avec_le_jeton_du_pod(banc: Banc) -> None:
    async def scenario() -> None:
        corps = archive()
        await banc.proposer(corps=corps)
        chemin = f"/archives/{hashlib.sha256(corps).hexdigest()}"
        assert (await banc.atelier.get(chemin)).status_code == 401, "ni avec celui de l'Atelier"
        banc.diffusion._jetons[hashlib.sha256(corps).hexdigest()] = "u" * 43
        pod = {"Authorization": "Bearer " + "u" * 43}
        assert (await banc.atelier.get(chemin, headers=pod)).content == corps
        assert (await banc.atelier.get(chemin, headers=pod)).status_code == 401

    asyncio.run(scenario())


def test_un_arret_au_milieu_remet_la_version_en_service(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await banc.entrer()
        await banc.servir()
        await banc.proposer(2, archive(**{"app.py": "deux"}))
        banc.diffusion.services[SERVICE]["versions"]["2"]["etat"] = "installation"
        banc.diffusion._garder()
        banc.cluster.objets.pop(("deployments", f"{SERVICE}-v1"))
        banc.demarrer()
        await banc.diffusion.reprendre()
        await banc.diffusion.finir()
        assert (banc.etat(1), banc.etat(2)) == ("en_service", "echec")
        assert f"{SERVICE}-v1" in banc.cluster.noms("deployments")

    asyncio.run(scenario())


def test_une_coupure_pendant_un_retour_garde_la_version_gardee(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        await banc.entrer()
        await banc.servir()
        await banc.proposer(2, archive(**{"app.py": "deux"}))
        await banc.servir(2)
        banc.diffusion.services[SERVICE]["versions"]["1"]["etat"] = "installation"
        banc.diffusion._garder()
        banc.demarrer()
        await banc.diffusion.reprendre()
        await banc.diffusion.finir()
        assert (banc.etat(1), banc.etat(2)) == ("gardee", "en_service")
        assert f"{SERVICE}-v1" in banc.cluster.noms("persistentvolumeclaims")

    asyncio.run(scenario())


def test_revenir_ne_redemande_pas_un_secret_que_la_suivante_n_avait_plus(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer(corps=archive({**MANIFESTE, "secrets": {"ANCIEN": "ref"}}))
        await banc.entrer()
        await banc.servir(**{"secret:ANCIEN": "a"})
        await banc.proposer(2)
        await banc.servir(2)
        assert banc.etat(2) == "en_service"
        await banc.servir(1)
        assert banc.etat(1) == "en_service"

    asyncio.run(scenario())


def test_seul_le_secret_ajoute_est_dit_nouveau(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer(corps=archive({**MANIFESTE, "secrets": {"DEJA": "ref"}}))
        await banc.entrer()
        await banc.servir(**{"secret:DEJA": "a"})
        await banc.proposer(2, archive({**MANIFESTE, "secrets": {"AJOUT": "ref", "DEJA": "ref"}}))
        page = await banc.page()
        assert "AJOUT <strong>(nouveau)</strong>" in page and "DEJA <strong>" not in page

    asyncio.run(scenario())


def test_deux_projets_au_meme_nom_ont_deux_adresses(banc: Banc) -> None:
    async def scenario() -> None:
        await banc.proposer()
        assert (await banc.proposer(projet="Mon_Projet.2")).status_code == 201
        adresses = {banc.diffusion._adresse(i) for i in banc.diffusion.services}
        assert len(adresses) == 2

    asyncio.run(scenario())


def test_un_nom_qui_ne_tient_pas_dans_une_adresse_est_refuse(banc: Banc) -> None:
    async def scenario() -> None:
        hotes = "user-un-identifiant-assez-long-pub-{nom}.exemple.org"
        banc.diffusion.installateur.reglages = replace(REGLAGES, hotes=hotes)
        long = "a" * 40
        r = await banc.proposer(corps=archive(nom=long), nom=long)
        assert r.status_code == 422 and "trop long" in r.json()["erreur"]
        assert banc.diffusion.services == {}
        assert (await banc.proposer()).status_code == 201

    asyncio.run(scenario())


def test_les_trois_cles_sont_distinctes_et_longues(tmp_path: Path) -> None:
    for jeton, cle in (("c" * 40, "c" * 40), ("j" * 31, CLE), (JETON, "c" * 19)):
        with pytest.raises(ValueError):
            Diffusion(tmp_path, None, jeton_atelier=jeton, cle_personne=cle, jeton_porte=ADMIN, page=MOI, porte=httpx.AsyncClient())  # type: ignore[arg-type]
