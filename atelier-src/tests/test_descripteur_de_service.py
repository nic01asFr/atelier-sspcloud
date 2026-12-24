"""Le descripteur d'un service : ce qu'un connecteur dit de lui-même, et ce que l'Atelier en retient.

Un service peut publier, à `/.well-known/atelier-service.json` de son adresse,
les vues qu'il propose au panneau. Ce texte vient d'un serveur qu'on ne maîtrise
pas toujours : il ne peut donc jamais nommer une adresse ni un secret. L'adresse
amont se déduit de celle du connecteur (même hôte, le service ne donne qu'un
port), et le secret porte un nom que l'Atelier calcule. On éprouve ces deux
bornes, la lecture réseau (bornée, tolérante) et la clé `atelier` qui en sort.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from mcp_gateway.atelier.apps.bureaux import vues_du_pool
from mcp_gateway.atelier.apps.descripteur import (
    CHEMIN_DU_DESCRIPTEUR,
    DescripteurInvalide,
    cle_atelier_du_descripteur,
    lire_le_descripteur,
)

URL = "http://ue-desktop:8100/mcp"

BUREAU = {
    "version": 1,
    "vues": [
        {
            "nom": "bureau",
            "genre": "application",
            "titre": "Bureau Unreal",
            "port": 8080,
            "accueil": "/",
            "jeton": {"schema": "basic"},
        }
    ],
}


def _vue(cle: dict[str, Any]) -> dict[str, Any]:
    return cle["vues"][0]


# ── Ce que l'Atelier en retient ─────────────────────────────────────────────


def test_le_descripteur_donne_la_cle_atelier_avec_l_amont_deduit_de_l_adresse() -> None:
    cle = cle_atelier_du_descripteur("unreal", URL, BUREAU)
    vue = _vue(cle)
    assert vue["amont"] == "http://ue-desktop:8080"
    assert vue["nom"] == "bureau" and vue["genre"] == "application"
    assert vue["titre"] == "Bureau Unreal"


def test_le_secret_porte_un_nom_calcule_par_l_atelier() -> None:
    vue = _vue(cle_atelier_du_descripteur("unreal", URL, BUREAU))
    assert vue["jeton"] == {"depuis": "secret:unreal-bureau", "pose": "entete:Authorization", "schema": "basic"}


def test_la_cle_produite_est_lue_par_le_lecteur_de_vues_de_l_atelier() -> None:
    cle = cle_atelier_du_descripteur("unreal", URL, BUREAU)
    vues, erreurs = vues_du_pool({"unreal": {"enabled": True, "atelier": cle}})
    assert erreurs == []
    assert ("unreal", "bureau") in vues
    assert vues[("unreal", "bureau")].jeton.schema == "basic"


def test_sans_jeton_annonce_la_vue_n_a_pas_de_secret() -> None:
    brut = {"vues": [{"nom": "canvas", "genre": "application", "port": 8100, "accueil": "/canvas"}]}
    vue = _vue(cle_atelier_du_descripteur("blender", "http://blender-remote-mcp:8100/mcp", brut))
    assert "jeton" not in vue
    assert vue["amont"] == "http://blender-remote-mcp:8100"


# ── Le jeton du connecteur, réutilisé pour une vue servie au même endroit ────


def _jeton_propose(url: str, port: int, jeton: dict[str, Any]) -> dict[str, Any]:
    brut = {"vues": [{"nom": "page", "genre": "application", "port": port, "jeton": jeton}]}
    return _vue(cle_atelier_du_descripteur("dessin", url, brut))["jeton"]


@pytest.mark.parametrize(
    ("url", "port"), [("http://dessin:8000/mcp", 8000), ("http://dessin/mcp", 80), ("http://DESSIN:8000/mcp", 8000)]
)
def test_une_vue_sur_le_port_du_connecteur_reprend_son_jeton(url: str, port: int) -> None:
    assert _jeton_propose(url, port, {}) == {"depuis": "entete:Authorization", "pose": "entete:Authorization"}


def test_la_pose_demandee_par_le_service_est_gardee() -> None:
    assert _jeton_propose("http://dessin:8000/mcp", 8000, {"pose": "cookie:dessin_token"}) == {
        "depuis": "entete:Authorization",
        "pose": "cookie:dessin_token",
    }


@pytest.mark.parametrize(
    ("url", "port", "jeton"),
    [
        ("http://dessin:8000/mcp", 6080, {}),  # un autre port : le jeton n'y est jamais allé
        ("https://dessin.exemple.fr/mcp", 443, {}),  # l'amont est en http : le jeton partirait en clair
        ("http://dessin:8000/mcp", 8000, {"schema": "basic"}),  # identifiant:mot de passe, pas le jeton du connecteur
    ],
)
def test_ailleurs_ou_en_basic_le_secret_reste_a_part(url: str, port: int, jeton: dict[str, Any]) -> None:
    assert _jeton_propose(url, port, jeton)["depuis"] == "secret:dessin-page"


# ── Ce qu'un service ne peut pas écrire ─────────────────────────────────────


@pytest.mark.parametrize("cle", ["amont", "host", "hote", "url"])
def test_un_service_ne_nomme_jamais_une_adresse(cle: str) -> None:
    brut = json.loads(json.dumps(BUREAU))
    brut["vues"][0][cle] = "http://mcp:8000"
    with pytest.raises(DescripteurInvalide, match=cle):
        cle_atelier_du_descripteur("unreal", URL, brut)


def test_un_service_ne_nomme_jamais_un_secret() -> None:
    brut = json.loads(json.dumps(BUREAU))
    brut["vues"][0]["jeton"] = {"schema": "basic", "depuis": "secret:wikichat-cle"}
    with pytest.raises(DescripteurInvalide, match="depuis"):
        cle_atelier_du_descripteur("unreal", URL, brut)


def test_un_service_ne_declare_ni_projets_ni_autre_cle() -> None:
    brut = {**BUREAU, "projets": {"x": 1}}
    with pytest.raises(DescripteurInvalide, match="projets"):
        cle_atelier_du_descripteur("unreal", URL, brut)


@pytest.mark.parametrize("port", [0, 70000, "8080", True, None, 22.5])
def test_le_port_est_un_entier_de_port(port: Any) -> None:
    brut = json.loads(json.dumps(BUREAU))
    brut["vues"][0]["port"] = port
    with pytest.raises(DescripteurInvalide, match="port"):
        cle_atelier_du_descripteur("unreal", URL, brut)


@pytest.mark.parametrize("url", ["http://127.0.0.1:8100/mcp", "http://localhost:8100/mcp", "stdio://local", ""])
def test_une_adresse_de_connecteur_en_boucle_locale_ou_absente_ne_donne_rien(url: str) -> None:
    with pytest.raises(DescripteurInvalide):
        cle_atelier_du_descripteur("unreal", url, BUREAU)


def test_une_vue_mal_formee_est_refusee_comme_une_declaration_a_la_main() -> None:
    brut = json.loads(json.dumps(BUREAU))
    brut["vues"][0]["genre"] = "pirate"
    with pytest.raises(DescripteurInvalide, match="genre"):
        cle_atelier_du_descripteur("unreal", URL, brut)


def test_pas_de_vue_ou_trop_de_vues() -> None:
    with pytest.raises(DescripteurInvalide):
        cle_atelier_du_descripteur("unreal", URL, {"vues": []})
    trop = {"vues": [{**BUREAU["vues"][0], "nom": f"v{i}"} for i in range(9)]}
    with pytest.raises(DescripteurInvalide):
        cle_atelier_du_descripteur("unreal", URL, trop)


def test_deux_vues_du_meme_nom_sont_refusees() -> None:
    brut = {"vues": [BUREAU["vues"][0], BUREAU["vues"][0]]}
    with pytest.raises(DescripteurInvalide, match="deux fois"):
        cle_atelier_du_descripteur("unreal", URL, brut)


# ── La lecture réseau ───────────────────────────────────────────────────────


def _client(reponse: Any, vus: list[httpx.Request] | None = None) -> httpx.AsyncClient:
    def traiter(requete: httpx.Request) -> httpx.Response:
        if vus is not None:
            vus.append(requete)
        return reponse(requete) if callable(reponse) else reponse

    return httpx.AsyncClient(transport=httpx.MockTransport(traiter))


def _lire(url: str, client: httpx.AsyncClient) -> Any:
    async def faire() -> Any:
        async with client:
            return await lire_le_descripteur(url, client=client)

    return asyncio.run(faire())


def test_la_lecture_va_chercher_le_fichier_a_la_racine_de_l_hote_du_connecteur() -> None:
    vus: list[httpx.Request] = []
    brut = _lire(URL, _client(httpx.Response(200, json=BUREAU), vus))
    assert brut == BUREAU
    assert len(vus) == 1
    assert str(vus[0].url) == "http://ue-desktop:8100" + CHEMIN_DU_DESCRIPTEUR
    assert vus[0].method == "GET"
    assert "authorization" not in {k.lower() for k in vus[0].headers}


@pytest.mark.parametrize(
    "reponse",
    [
        httpx.Response(404),
        httpx.Response(500, text="boum"),
        httpx.Response(200, text="pas du json"),
        httpx.Response(200, json=["une", "liste"]),
        httpx.Response(302, headers={"location": "http://mcp:8000/"}),
        httpx.Response(200, content=b"{" + b" " * 40_000 + b"}"),
    ],
)
def test_une_lecture_qui_echoue_ne_rend_rien_sans_lever(reponse: httpx.Response) -> None:
    assert _lire(URL, _client(reponse)) is None


def test_un_service_injoignable_ne_rend_rien_sans_lever() -> None:
    def tomber(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refusé")

    assert _lire(URL, _client(tomber)) is None


def test_une_adresse_sans_hote_ne_part_pas() -> None:
    vus: list[httpx.Request] = []
    assert _lire("stdio://local", _client(httpx.Response(200, json=BUREAU), vus)) is None
    assert vus == []
