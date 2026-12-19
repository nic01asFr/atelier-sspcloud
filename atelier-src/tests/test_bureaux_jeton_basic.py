"""Un bureau derrière une authentification `Basic` (le bureau d'Unreal).

Le relais préfixait d'office `Bearer` à un en-tête `Authorization` : un service
qui attend `Basic` (nginx devant KasmVNC, `Www-Authenticate: Basic`) recevait
`Bearer Basic …` et refusait. Le jeton déclare maintenant son schéma :

    "jeton": {"depuis": "secret:ue-desktop-bureau", "pose": "entete:Authorization", "schema": "basic"}

Le secret porte `utilisateur:motdepasse` ; le relais en fait l'en-tête, côté
serveur, et ne le rend jamais, ni en clair ni encodé. Sans `schema`, rien ne
change (Bearer pour `Authorization`, valeur brute ailleurs).
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path
from typing import Any, Iterator

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

sys.path.insert(0, str(Path(__file__).parent))

from mcp_gateway.atelier.apps.bureaux import (  # noqa: E402
    Bureaux,
    DeclarationInvalide,
    Jeton,
    caviarder,
    lire_vue,
    motifs_du_jeton,
    poser_jeton,
)
from mcp_gateway.atelier.apps.serveur import construire_app_apps  # noqa: E402
from mcp_gateway.atelier.apps.service import ServiceApps  # noqa: E402
from mcp_gateway.atelier.artifacts import secret_des_jetons  # noqa: E402
from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore  # noqa: E402
from mcp_gateway.atelier.config import AtelierSettings  # noqa: E402
from mcp_gateway.db import connect  # noqa: E402
from test_bureaux import (  # noqa: E402
    ATELIER,
    Monte,
    Serveur,
    client,
    entrer_connecteur,
    lire_le_pool,
    port_libre,
)

SECRET = "utilisateur:mot-de-passe-du-bureau-0123456789"
ENCODE = base64.b64encode(SECRET.encode()).decode()
ENTETE_ATTENDU = f"Basic {ENCODE}"


def _jeton(**plus: Any) -> dict[str, Any]:
    return {"depuis": "secret:ue-desktop-bureau", "pose": "entete:Authorization", "schema": "basic", **plus}


def _vue(jeton: dict[str, Any] | None) -> dict[str, Any]:
    vue: dict[str, Any] = {"nom": "bureau", "genre": "application", "amont": "http://ue-desktop:8080"}
    if jeton is not None:
        vue["jeton"] = jeton
    return vue


# ── La déclaration ─────────────────────────────────────────────────────


def test_un_jeton_basic_se_declare_avec_un_secret_pose_dans_un_en_tete() -> None:
    vue = lire_vue("unreal", _vue(_jeton()))
    assert vue.jeton is not None and vue.jeton.schema == "basic"


def test_le_schema_se_lit_sans_egard_a_la_casse() -> None:
    assert lire_vue("unreal", _vue(_jeton(schema="Basic"))).jeton.schema == "basic"  # type: ignore[union-attr]


def test_sans_schema_le_jeton_garde_son_comportement_d_avant() -> None:
    vue = lire_vue("unreal", _vue({"depuis": "secret:ue-desktop-bureau", "pose": "entete:Authorization"}))
    assert vue.jeton is not None and vue.jeton.schema == ""


@pytest.mark.parametrize(
    "jeton, attendu",
    [
        (_jeton(schema="digest"), "schema"),
        (_jeton(pose="cookie:session"), "basic"),
        (_jeton(pose="requete:token"), "basic"),
        ({"depuis": "entete:Authorization", "pose": "entete:Authorization", "schema": "basic"}, "secret"),
    ],
)
def test_un_schema_qui_n_a_pas_de_sens_est_refuse_en_le_disant(jeton: dict[str, Any], attendu: str) -> None:
    with pytest.raises(DeclarationInvalide, match=attendu):
        lire_vue("unreal", _vue(jeton))


# ── La pose ─────────────────────────────────────────────────────────────


def _posee(schema: str, cle: str = "Authorization", valeur: str = SECRET) -> str:
    entetes, _ = poser_jeton([], "", Jeton("secret", "ref", "entete", cle, schema), valeur)
    return dict(entetes)[cle]


def test_basic_encode_utilisateur_et_mot_de_passe() -> None:
    assert _posee("basic") == ENTETE_ATTENDU


def test_bearer_et_brut_se_demandent_aussi_explicitement() -> None:
    assert _posee("bearer") == f"Bearer {SECRET}"
    assert _posee("brut") == SECRET


def test_sans_schema_authorization_reste_bearer_et_un_autre_en_tete_reste_brut() -> None:
    assert _posee("") == f"Bearer {SECRET}"
    assert _posee("", cle="X-Api") == SECRET


def test_un_basic_pose_remplace_celui_que_le_client_avait_mis() -> None:
    entetes, _ = poser_jeton(
        [("Authorization", "Basic Zm9yZ2U=")], "", Jeton("secret", "ref", "entete", "Authorization", "basic"), SECRET
    )
    assert [v for k, v in entetes if k.lower() == "authorization"] == [ENTETE_ATTENDU]


# ── Le masquage ─────────────────────────────────────────────────────────


def test_les_motifs_du_jeton_couvrent_la_forme_encodee_d_un_basic() -> None:
    jeton = Jeton("secret", "ref", "entete", "Authorization", "basic")
    motifs = motifs_du_jeton(SECRET, jeton)
    assert ENCODE.encode() in motifs
    assert SECRET.encode() in motifs


def test_caviarder_retire_l_en_tete_encode_renvoye_par_un_service() -> None:
    import asyncio

    jeton = Jeton("secret", "ref", "entete", "Authorization", "basic")
    motifs = motifs_du_jeton(SECRET, jeton)

    async def flux():
        yield f"echo Authorization: Basic {ENCODE} fin".encode()

    async def lire() -> bytes:
        return b"".join([m async for m in caviarder(flux(), motifs)])

    sortie = asyncio.run(lire())
    assert ENCODE.encode() not in sortie and sortie.endswith(b"fin")


# ── Par le relais, avec un vrai service en Basic ───────────────────────


def _service_basic() -> Starlette:
    def autorise(request: Request) -> bool:
        return request.headers.get("authorization") == ENTETE_ATTENDU

    async def accueil(request: Request) -> Response:
        if not autorise(request):
            return Response("non autorisé", status_code=401, headers={"WWW-Authenticate": 'Basic realm="Selkies"'})
        # Le pire cas : la page rappelle l'en-tête qu'elle a reçu.
        return Response(f"<title>bureau</title><!-- {request.headers['authorization']} -->", media_type="text/html")

    return Starlette(routes=[Route("/", accueil)])


@pytest.fixture()
def monte_basic(tmp_path: Path) -> Iterator[Monte]:
    amont = Serveur(_service_basic(), port_libre())
    port = port_libre()
    settings = AtelierSettings(work_dir=tmp_path / "work", apps_public_url=f"http://127.0.0.1:{port}", public_url=ATELIER)
    settings.ensure_dirs()
    dossier = settings.secrets_dir / "apps"
    dossier.mkdir(parents=True, exist_ok=True)
    secret = dossier / "ue-desktop-bureau"
    secret.write_text(SECRET + "\n", encoding="utf-8")
    os.chmod(secret, 0o600)
    conn = connect(settings.gateway_db_path)
    try:
        IntegratedMcpStore(conn).upsert(
            "unreal",
            {
                "type": "http",
                "url": "http://ue-desktop:8100/mcp",
                "atelier": {"vues": [{**_vue(_jeton()), "amont": amont.base, "accueil": "/"}]},
            },
        )
    finally:
        conn.close()
    service = ServiceApps(settings)
    service.bureaux = Bureaux(lambda: lire_le_pool(settings), dossier, boucle_locale=True)
    app = construire_app_apps(service, origine_atelier=lambda: ATELIER, secret_artefacts=lambda: secret_des_jetons("cle"))
    hote = Serveur(app, port)
    try:
        yield Monte(service, hote, amont)
    finally:
        hote.fermer()
        amont.fermer()


def test_le_service_en_basic_recoit_son_en_tete_et_la_personne_n_en_voit_rien(monte_basic: Monte) -> None:
    cookie = entrer_connecteur(monte_basic, "unreal")
    with client(cookie) as c:
        r: httpx.Response = c.get(f"{monte_basic.base}/_services/unreal/bureau/")
        assert r.status_code == 200, r.text
        assert "<title>bureau</title>" in r.text
        for forme in (ENCODE, SECRET, ENTETE_ATTENDU):
            assert forme not in r.text, "l'en-tête que la page rappelait doit être caviardé"
            assert forme not in str(r.headers)
