"""La porte des partages, éprouvée devant une vraie application ASGI en mémoire.

L'application de derrière rend ce qu'elle a reçu : ce qui est vérifié est ce
qu'elle voit, pas ce que la porte croit lui envoyer.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from mcp_gateway.diffusion import porte as P

HOTE = "demo.exemple.org"
AUTRE = "autre.exemple.org"
CLE = "atp_" + "c" * 43
INVITATION = "ati_" + "i" * 43
CLE_AUTRE = "atp_" + "x" * 43
ADMIN = "a" * 40


def empreinte(valeur: str) -> str:
    return hashlib.sha256(valeur.encode()).hexdigest()


async def amont(requete: Request) -> Response:
    corps = await requete.body()
    if requete.url.path == "/cookies":
        r = Response("ok")
        r.raw_headers += [
            (b"set-cookie", b"sien=1; Domain=exemple.org; Path=/"),
            (b"set-cookie", b"__Host-porte=vole; Path=/; Secure"),
            (b"service-worker-allowed", b"/"),
        ]
        return r
    if requete.url.path == "/ailleurs":
        return Response(status_code=302, headers={"location": "http://appli:8080/suite?x=1"})
    return JSONResponse(
        {
            "chemin": requete.scope["raw_path"].decode(),
            "requete": requete.url.query,
            "entetes": [[k, v] for k, v in requete.headers.items()],
            "octets": len(corps),
        }
    )


APPLI = Starlette(routes=[Route("/{reste:path}", amont, methods=["GET", "POST", "DELETE"])])


def registre(**partage: Any) -> dict[str, Any]:
    demain = time.time() + 86400
    return {
        "partages": {
            HOTE: {"nom": "Démo", "amont": "http://appli:8080", "ouvert": True, "public": False, **partage},
            AUTRE: {"nom": "Autre", "amont": "http://autre:8080", "ouvert": True, "public": False},
        },
        "acces": [
            {"id": "k1", "hote": HOTE, "sorte": "cle", "empreinte": empreinte(CLE), "expire_le": demain},
            {"id": "i1", "hote": HOTE, "sorte": "invitation", "empreinte": empreinte(INVITATION), "expire_le": demain},
            {"id": "k2", "hote": AUTRE, "sorte": "cle", "empreinte": empreinte(CLE_AUTRE), "expire_le": demain},
        ],
    }


class Banc:
    def __init__(self, dossier: Path) -> None:
        self.dossier = dossier
        self.porte = P.Porte(dossier, jeton_admin=ADMIN, transport=httpx.ASGITransport(app=APPLI))
        self.client = self._client(self.porte.publique, f"https://{HOTE}")
        self.admin = self._client(self.porte.administration, "http://porte:8081")

    @staticmethod
    def _client(app: Any, base: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base)

    async def poser(self, reg: dict[str, Any]) -> httpx.Response:
        return await self.admin.put("/registre", json=reg, headers={"Authorization": f"Bearer {ADMIN}"})


@pytest.fixture()
def banc(tmp_path: Path) -> Banc:
    return Banc(tmp_path / "porte")


pytestmark = pytest.mark.anyio


@pytest.fixture()
def anyio_backend() -> str:
    return "asyncio"


def bearer(cle: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {cle}"}


def vus(r: httpx.Response) -> dict[str, str]:
    return {k: v for k, v in r.json()["entetes"]}


# ── Qui entre ──────────────────────────────────────────────────────────


async def test_sans_registre_personne_n_entre(banc: Banc) -> None:
    assert (await banc.client.get("/", headers=bearer(CLE))).status_code == 404


async def test_un_partage_prive_refuse_sans_cle(banc: Banc) -> None:
    await banc.poser(registre())
    r = await banc.client.get("/v1/truc")
    assert r.status_code == 401
    assert r.headers["www-authenticate"].startswith("Bearer")
    page = await banc.client.get("/", headers={"Accept": "text/html"})
    assert page.status_code == 401 and "text/html" in page.headers["content-type"]


async def test_une_cle_ouvre_et_l_application_ne_la_voit_pas(banc: Banc) -> None:
    await banc.poser(registre())
    r = await banc.client.get("/v1/truc?a=1", headers={**bearer(CLE), "X-Atelier-Acces": "proprietaire"})
    assert r.status_code == 200
    assert r.json()["chemin"] == "/v1/truc" and r.json()["requete"] == "a=1"
    recus = vus(r)
    assert "authorization" not in recus
    assert CLE not in r.text
    assert recus["x-atelier-acces"] == "cle" and recus["x-atelier-visiteur"] == "k1"


async def test_la_cle_d_un_autre_partage_n_ouvre_pas(banc: Banc) -> None:
    await banc.poser(registre())
    assert (await banc.client.get("/", headers=bearer(CLE_AUTRE))).status_code == 401


async def test_une_invitation_ne_sert_pas_de_cle(banc: Banc) -> None:
    await banc.poser(registre())
    assert (await banc.client.get("/", headers=bearer(INVITATION))).status_code == 401


@pytest.mark.parametrize("changement", [{"revoque": True}, {"expire_le": 1.0}])
async def test_revoquee_ou_perimee_la_cle_tombe_aussitot(banc: Banc, changement: dict[str, Any]) -> None:
    reg = registre()
    await banc.poser(reg)
    assert (await banc.client.get("/", headers=bearer(CLE))).status_code == 200
    reg["acces"][0].update(changement)
    await banc.poser(reg)
    assert (await banc.client.get("/", headers=bearer(CLE))).status_code == 401


async def test_ferme_le_partage_n_existe_plus_pour_personne(banc: Banc) -> None:
    await banc.poser(registre(ouvert=False, public=True))
    assert (await banc.client.get("/", headers=bearer(CLE))).status_code == 404


async def test_perime_le_partage_public_se_ferme(banc: Banc) -> None:
    await banc.poser(registre(public=True, expire_le=1.0))
    assert (await banc.client.get("/")).status_code == 404


async def test_public_sans_cle(banc: Banc) -> None:
    await banc.poser(registre(public=True))
    r = await banc.client.get("/")
    assert r.status_code == 200 and vus(r)["x-atelier-acces"] == "public"


async def test_public_une_cle_fausse_est_dite_fausse(banc: Banc) -> None:
    await banc.poser(registre(public=True))
    assert (await banc.client.get("/", headers=bearer("atp_faux"))).status_code == 401


# ── L'invitation d'une personne ────────────────────────────────────────


async def entrer(banc: Banc, jeton: str = INVITATION, origine: str = f"https://{HOTE}") -> httpx.Response:
    return await banc.client.post("/~porte/entrer", data={"jeton": jeton}, headers={"Origin": origine})


async def test_l_invitation_donne_une_session_que_l_application_ne_voit_pas(banc: Banc) -> None:
    await banc.poser(registre())
    r = await entrer(banc)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("__Host-porte=")
    for attribut in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
        assert attribut in cookie
    assert "Domain" not in cookie and INVITATION not in cookie
    suite = await banc.client.get("/", headers={"Cookie": cookie.split(";")[0] + "; sien=1"})
    assert suite.status_code == 200
    assert vus(suite)["cookie"] == "sien=1"
    assert vus(suite)["x-atelier-visiteur"] == "i1"


async def test_revoquer_l_invitation_ferme_les_sessions_ouvertes(banc: Banc) -> None:
    reg = registre()
    await banc.poser(reg)
    cookie = (await entrer(banc)).headers["set-cookie"].split(";")[0]
    reg["acces"][1]["revoque"] = True
    await banc.poser(reg)
    assert (await banc.client.get("/", headers={"Cookie": cookie})).status_code == 401


async def test_une_session_ne_vaut_pas_sur_un_autre_partage(banc: Banc) -> None:
    reg = registre()
    await banc.poser(reg)
    cookie = (await entrer(banc)).headers["set-cookie"].split(";")[0]
    r = await banc.client.get("/", headers={"Cookie": cookie, "Host": AUTRE})
    assert r.status_code == 401


async def test_une_session_retouchee_est_refusee(banc: Banc) -> None:
    await banc.poser(registre())
    nom, valeur = (await entrer(banc)).headers["set-cookie"].split(";")[0].split("=", 1)
    ident, fin, signature = valeur.split(".")
    for faux in (f"{ident}.{int(fin) + 9}.{signature}", f"k1.{fin}.{signature}", "x", "a.b.c", f"{ident}.é.{signature}"):
        r = await banc.client.get("/", headers={"Cookie": f"{nom}={faux}".encode()})
        assert r.status_code == 401, faux


async def test_un_cookie_bancal_a_cote_ne_fait_pas_perdre_la_session(banc: Banc) -> None:
    await banc.poser(registre())
    cookie = (await entrer(banc)).headers["set-cookie"].split(";")[0]
    r = await banc.client.get("/", headers={"Cookie": f'a b="c; x@y={{1}}; {cookie}'})
    assert r.status_code == 200


async def test_une_cle_ne_donne_pas_de_session(banc: Banc) -> None:
    await banc.poser(registre())
    r = await entrer(banc, CLE)
    assert r.status_code == 401 and "set-cookie" not in r.headers


async def test_l_entree_postee_d_un_autre_site_est_refusee(banc: Banc) -> None:
    await banc.poser(registre())
    assert (await entrer(banc, origine=f"https://{AUTRE}")).status_code == 403


async def test_la_page_d_entree_ne_laisse_partir_le_jeton_nulle_part(banc: Banc) -> None:
    await banc.poser(registre())
    r = await banc.client.get("/~porte/entrer")
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "form-action 'self'" in csp and "unsafe-inline" not in csp
    # `no-referrer` ferait envoyer `Origin: null` par le navigateur, et la porte refuserait son propre
    # formulaire (vu dans Chrome le 28/12). Le jeton, après le `#`, n'est jamais dans un `Referer`.
    assert r.headers["referrer-policy"] == "same-origin" and r.headers["cache-control"] == "no-store"


async def test_une_origine_nulle_est_refusee_par_une_page_lisible(banc: Banc) -> None:
    await banc.poser(registre())
    r = await banc.client.post(
        "/~porte/entrer", data={"jeton": INVITATION}, headers={"Origin": "null", "Accept": "text/html"}
    )
    assert r.status_code == 403 and "text/html" in r.headers["content-type"]


async def test_ecrire_avec_une_session_depuis_un_voisin_est_refuse(banc: Banc) -> None:
    await banc.poser(registre())
    cookie = (await entrer(banc)).headers["set-cookie"].split(";")[0]
    voisin = {"Cookie": cookie, "Origin": f"https://{AUTRE}", "Sec-Fetch-Site": "same-site"}
    assert (await banc.client.post("/", headers=voisin)).status_code == 403
    ici = {"Cookie": cookie, "Origin": f"https://{HOTE}", "Sec-Fetch-Site": "same-origin"}
    assert (await banc.client.post("/", headers=ici)).status_code == 200


# ── Les limites ────────────────────────────────────────────────────────


async def test_un_corps_trop_gros_est_refuse_annonce_ou_non(banc: Banc) -> None:
    await banc.poser(registre(corps_max=10))
    assert (await banc.client.post("/", content=b"x" * 11, headers=bearer(CLE))).status_code == 413

    async def flux():
        for _ in range(4):
            yield b"xxxxx"

    assert (await banc.client.post("/", content=flux(), headers=bearer(CLE))).status_code == 413
    assert (await banc.client.post("/", content=b"x" * 10, headers=bearer(CLE))).json()["octets"] == 10


async def test_le_debit_par_minute_puis_par_jour(banc: Banc) -> None:
    await banc.poser(registre(par_minute=2))
    codes = [(await banc.client.get("/", headers=bearer(CLE))).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    reg = registre(par_minute=100)
    reg["acces"][0]["par_jour"] = 4
    await banc.poser(reg)
    codes = [(await banc.client.get("/", headers=bearer(CLE))).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_le_compte_du_jour_survit_a_un_redemarrage(banc: Banc) -> None:
    reg = registre()
    reg["acces"][0]["par_jour"] = 1
    await banc.poser(reg)
    assert (await banc.client.get("/", headers=bearer(CLE))).status_code == 200
    neuf = Banc(banc.dossier)
    assert (await neuf.client.get("/", headers=bearer(CLE))).status_code == 429


async def test_public_chaque_visiteur_a_son_debit(banc: Banc) -> None:
    await banc.poser(registre(public=True, par_minute=1))
    un, deux = {"X-Forwarded-For": "9.9.9.9, 1.1.1.1"}, {"X-Forwarded-For": "9.9.9.9, 2.2.2.2"}
    assert (await banc.client.get("/", headers=un)).status_code == 200
    assert (await banc.client.get("/", headers=un)).status_code == 429
    assert (await banc.client.get("/", headers=deux)).status_code == 200


async def test_public_le_partage_entier_a_un_plafond_par_jour(banc: Banc) -> None:
    await banc.poser(registre(public=True, par_jour=1))
    assert (await banc.client.get("/", headers={"X-Forwarded-For": "1.1.1.1"})).status_code == 200
    assert (await banc.client.get("/", headers={"X-Forwarded-For": "2.2.2.2"})).status_code == 429


# ── Ce qui revient de l'application ────────────────────────────────────


async def test_l_application_ne_pose_ni_cookie_de_domaine_ni_le_notre(banc: Banc) -> None:
    await banc.poser(registre())
    r = await banc.client.get("/cookies", headers=bearer(CLE))
    assert r.headers.get_list("set-cookie") == ["sien=1; Path=/"]
    assert "service-worker-allowed" not in r.headers
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-robots-tag"] == "noindex"


async def test_une_redirection_vers_l_interieur_reste_a_la_porte(banc: Banc) -> None:
    await banc.poser(registre())
    r = await banc.client.get("/ailleurs", headers=bearer(CLE))
    assert r.headers["location"] == "/suite?x=1"


async def test_une_application_arretee_se_dit(tmp_path: Path) -> None:
    def panne(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("appli:8080 refuse")

    banc = Banc(tmp_path / "p")
    banc.porte = P.Porte(tmp_path / "p2", jeton_admin=ADMIN, transport=httpx.MockTransport(panne))
    banc.client = banc._client(banc.porte.publique, f"https://{HOTE}")
    banc.admin = banc._client(banc.porte.administration, "http://porte:8081")
    await banc.poser(registre())
    r = await banc.client.get("/", headers=bearer(CLE))
    assert r.status_code == 502 and "appli:8080" not in r.text


# ── Le registre ────────────────────────────────────────────────────────


async def test_l_administration_exige_sa_cle(banc: Banc) -> None:
    for entetes in ({}, bearer("faux"), bearer(CLE), {"Authorization": "Bearer é".encode()}):
        assert (await banc.admin.put("/registre", json=registre(), headers=entetes)).status_code == 401
        assert (await banc.admin.get("/usage", headers=entetes)).status_code == 401


async def test_l_administration_n_est_pas_sur_l_adresse_publique(banc: Banc) -> None:
    await banc.poser(registre(public=True))
    r = await banc.client.put("/registre", json=registre(), headers=bearer(ADMIN))
    assert r.status_code in (401, 404, 405)


@pytest.mark.parametrize(
    "champ, valeur",
    [
        ("amont", "http://10.0.0.1:80"),
        ("amont", "https://exemple.org"),
        ("amont", "http://appli:8080/chemin"),
        ("amont", "http://moi@appli:8080"),
        ("amont", "http://metadata.google.internal:80"),
        ("corps_max", -1),
        ("par_minute", "beaucoup"),
        ("public", "non"),
        ("inconnu", 1),
    ],
)
async def test_un_registre_douteux_est_refuse_et_l_ancien_reste(banc: Banc, champ: str, valeur: Any) -> None:
    await banc.poser(registre())
    assert (await banc.poser(registre(**{champ: valeur}))).status_code == 422
    assert (await banc.client.get("/", headers=bearer(CLE))).status_code == 200


async def test_le_registre_survit_a_un_redemarrage_sans_aucune_valeur_de_cle(banc: Banc) -> None:
    await banc.poser(registre())
    await banc.client.get("/v1/x?jeton=secret", headers=bearer(CLE))
    neuf = Banc(banc.dossier)
    assert (await neuf.client.get("/", headers=bearer(CLE))).status_code == 200
    for fichier in banc.dossier.iterdir():
        contenu = fichier.read_bytes()
        assert CLE.encode() not in contenu and b"jeton=secret" not in contenu


async def test_un_registre_abime_ferme_tout(banc: Banc) -> None:
    await banc.poser(registre(public=True))
    (banc.dossier / "registre.json").write_text("{", encoding="utf-8")
    neuf = Banc(banc.dossier)
    assert (await neuf.client.get("/")).status_code == 404


async def test_l_usage_dit_qui_quoi_combien_sans_adresse_ip(banc: Banc) -> None:
    await banc.poser(registre())
    await banc.client.get("/v1/x?jeton=s", headers={**bearer(CLE), "X-Forwarded-For": "7.7.7.7"})
    await banc.client.get("/v1/x")
    r = await banc.admin.get("/usage", headers=bearer(ADMIN))
    assert r.json()["aujourd_hui"] == {HOTE: {"k1": 1}}
    derniere = r.json()["journal"][-2]
    assert (derniere["hote"], derniere["acces"], derniere["chemin"], derniere["code"]) == (HOTE, "k1", "/v1/x", 200)
    assert "7.7.7.7" not in json.dumps(r.json()) and "jeton=s" not in json.dumps(r.json())


def test_memes_retraits_que_le_relais_de_l_atelier() -> None:
    """La porte tourne seule, sans le reste de l'Atelier : ses listes sont une copie, tenue ici."""
    from mcp_gateway.atelier.apps import proxy

    assert P.SAUT == proxy.SAUT
    assert proxy.RETIRES_ENTREE <= P.RETIRES_ENTREE
    assert set(proxy.PREFIXES_RETIRES_ENTREE) <= set(P.PREFIXES_RETIRES_ENTREE)
