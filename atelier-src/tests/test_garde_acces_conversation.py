"""L'accès du service voix : une seule conversation, trois routes, et rien d'autre."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Iterator

import pytest
from banc_acces import NOTE, Banc, HarnaisTenu, attendre, servir
from fastapi.routing import APIWebSocketRoute
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from mcp_gateway import jetons_agents
from mcp_gateway.atelier import acces_routes
from mcp_gateway.atelier.acces_conversation import DUREE_MAX_S, MESSAGES_PAR_MINUTE, AccesConversation
from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.ligne_sms import ecrire_le_jeton
from mcp_gateway.atelier.vscode_bridge import COOKIE_NAME

LES_TROIS = {
    ("POST", "/v1/acces/message"),
    ("GET", "/v1/acces/live"),
    ("POST", "/v1/acces/interrompre"),
}


@pytest.fixture()
def banc(reglages: AtelierSettings, tmp_path: Path) -> Iterator[Banc]:
    yield from servir(reglages, HarnaisTenu(tmp_path / "decisions"))


class Horloge:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


# -- le registre ----------------------------------------------------------------------------------


def test_un_acces_ouvre_sa_conversation_et_finit_a_l_heure() -> None:
    horloge = Horloge()
    acces = AccesConversation(horloge)
    jeton = acces.ouvrir("c1", 60)
    assert acces.conversation(jeton) == "c1"
    horloge.t += 60
    assert acces.conversation(jeton) is None


def test_un_acces_ne_depasse_jamais_deux_heures() -> None:
    horloge = Horloge()
    acces = AccesConversation(horloge)
    jeton = acces.ouvrir("c1", 10 * DUREE_MAX_S)
    horloge.t += DUREE_MAX_S - 1
    assert acces.conversation(jeton) == "c1"
    horloge.t += 1
    assert acces.conversation(jeton) is None


def test_plusieurs_acces_a_une_conversation_vivent_ensemble() -> None:
    acces = AccesConversation()
    un, deux, ailleurs = acces.ouvrir("c1"), acces.ouvrir("c1"), acces.ouvrir("c2")
    assert len({un, deux, ailleurs}) == 3
    acces.fermer(un)
    acces.fermer(un)
    assert (acces.conversation(un), acces.conversation(deux)) == (None, "c1")
    acces.ouvrir("c1")
    acces.fermer_la_conversation("c1")
    assert (acces.conversation(deux), acces.conversation(ailleurs)) == (None, "c2")


@pytest.mark.parametrize("jeton", [None, "", "faux", "é", "\udcff"])
def test_un_jeton_inconnu_n_ouvre_rien(jeton: str | None) -> None:
    acces = AccesConversation()
    acces.ouvrir("c1")
    assert acces.conversation(jeton) is None
    acces.fermer(jeton)


def test_le_registre_ne_garde_que_l_empreinte() -> None:
    acces = AccesConversation()
    jeton = acces.ouvrir("c1")
    garde = repr(acces) + repr(vars(acces)) + "".join(repr(vars(a)) for a in vars(acces)["_acces"])
    assert jeton not in garde and len(jeton) >= 32


# -- ce que le jeton ouvre ------------------------------------------------------------------------


def _a_plat(routes: Any, prefixe: str = "") -> Iterator[tuple[Any, str]]:
    """Chaque route et son adresse. FastAPI récent garde un routeur inclus d'un bloc, au lieu de recopier ses routes."""
    for route in routes:
        inclus = getattr(route, "original_router", None)
        if inclus is not None:
            yield from _a_plat(inclus.routes, prefixe + route.include_context.prefix)
            continue
        chemin = prefixe + getattr(route, "path", "")
        for nom in getattr(route, "param_convertors", {}):
            chemin = chemin.replace(f"{{{nom}:path}}", "x").replace(f"{{{nom}}}", "x")
        yield route, chemin


def _routes(app: Any) -> Iterator[tuple[str, str]]:
    for route, chemin in _a_plat(app.routes):
        for methode in sorted(getattr(route, "methods", None) or ()):
            yield methode, chemin


def test_il_n_ouvre_que_ses_trois_routes(banc: Banc) -> None:
    """Une route publique répond à tous : le jeton n'y change rien. Ailleurs, 401."""
    assert LES_TROIS <= set(_routes(banc.app))
    ouvertes = set()
    essayees = 0
    for methode, chemin in _routes(banc.app):
        if (methode, chemin) in LES_TROIS:
            continue
        essayees += 1
        corps = {"json": {}} if methode in ("POST", "PUT", "PATCH") else {}
        avec = banc.client.request(methode, chemin, headers=banc.porteur(), **corps)
        if avec.status_code == 401:
            continue
        sans = banc.client.request(methode, chemin, headers=banc.porteur("jeton-au-hasard"), **corps)
        assert avec.status_code == sans.status_code, f"{methode} {chemin}"
        ouvertes.add(chemin)
    assert essayees > 200
    assert {c for c in ouvertes if c.startswith("/v1/")} == {
        "/v1/health",
        "/v1/auth/cookie",
        "/v1/internal/vscode-password",
        "/v1/crochets/apres-outil",
        "/v1/artifacts/x/x",
        "/v1/decisions/x/notification",
    }, "celles qui ont leur propre preuve, ou rien à garder"
    assert banc.store.get(banc.sid) is not None


def test_il_n_ouvre_aucun_websocket(reglages: AtelierSettings, tmp_path: Path) -> None:
    app = build_app(settings=reglages, harness=HarnaisTenu(tmp_path / "decisions"), use_fake=True)
    with TestClient(app, base_url="https://testserver") as client:
        jeton = app.state.acces_conversation.ouvrir(app.state.store.create(slug="essai").session_id)
        chemins = [chemin for route, chemin in _a_plat(app.routes) if isinstance(route, APIWebSocketRoute)]
        assert {"/v1/voix/conversation/x", "/v1/voix/dictee"} <= set(chemins), "sans adresse à essayer, l'essai ne prouverait rien"
        for chemin in chemins:
            with pytest.raises(WebSocketDisconnect) as refus:
                with client.websocket_connect(chemin, headers={"Authorization": f"Bearer {jeton}"}) as ws:
                    recu = ws.receive()
                    if chemin.startswith("/v1/voix/"):  # acceptée pour que la page lise le code, fermée sans un mot
                        assert recu["type"] == "websocket.close" and recu["code"] == 4401
                        raise WebSocketDisconnect(recu["code"])
                    raise AssertionError(f"{chemin} s'est ouvert")
            assert refus.value.code != 1000


def test_la_porte_mcp_le_refuse(reglages: AtelierSettings, tmp_path: Path) -> None:
    app = build_app(settings=reglages, harness=HarnaisTenu(tmp_path / "decisions"), use_fake=False)
    jeton = app.state.acces_conversation.ouvrir(app.state.store.create(slug="essai").session_id)
    client = TestClient(app, base_url="https://testserver")

    def appeler(porteur: str) -> int:
        demande = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        return client.post("/mcp", json=demande, headers={"Authorization": f"Bearer {porteur}"}).status_code

    avec_la_cle = appeler(reglages.owner_key_path.read_text(encoding="utf-8").strip())
    assert avec_la_cle == 503, "reconnue ; la passerelle n'est pas démarrée"
    assert appeler(jeton) == appeler("jeton-au-hasard") == 401


def test_ni_la_cle_ni_le_cookie_n_ouvrent_ces_routes(banc: Banc) -> None:
    ouverture = banc.client.post("/v1/auth/cookie", headers=banc.cle)
    sid = ouverture.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    interface = {"Cookie": f"{COOKIE_NAME}={sid}", "X-Atelier-Interface": "1", "Sec-Fetch-Site": "same-origin"}
    assert banc.client.get("/v1/meta", headers=interface).status_code == 200, "le cookie est bon"
    ecrire_le_jeton(banc.reglages, "jeton-du-telephone-0123456789")
    du_telephone = {"Authorization": "Bearer jeton-du-telephone-0123456789"}
    d_un_agent = {"Authorization": f"Bearer {jetons_agents.emettre(banc.app.state.db, 'essai', 'Essai')[0]}"}
    adresse = {"jeton": banc.jeton, "token": banc.jeton, "access_token": banc.jeton}
    for entetes in ({}, banc.cle, interface, du_telephone, d_un_agent):
        for methode, chemin in LES_TROIS:
            corps = {"json": {"texte": "bonjour", "note": ""}} if chemin.endswith("message") else {}
            rendu = banc.client.request(methode, chemin, headers=entetes, params=adresse, **corps)
            assert rendu.status_code == 401, f"{chemin} {sorted(entetes)}"
            assert banc.jeton not in rendu.text
    assert banc.harnais.recus == []


def test_la_conversation_n_est_pas_dans_l_adresse(banc: Banc) -> None:
    autre = banc.store.create(slug="essai").session_id
    rendu = banc.client.post(
        "/v1/acces/message", params={"session_id": autre}, headers=banc.porteur(), json={"texte": "bonjour"}
    )
    assert rendu.status_code == 200
    banc.libre()
    assert [a["session_id"] for a in banc.harnais.appels] == [banc.sid]


# -- la fin de l'accès ----------------------------------------------------------------------------


def _statuts(banc: Banc, jeton: str | None = None) -> list[int]:
    entetes = banc.porteur(jeton)
    return [
        banc.dire("bonjour", jeton=jeton).status_code,
        banc.client.get("/v1/acces/live", headers=entetes).status_code,
        banc.client.post("/v1/acces/interrompre", headers=entetes).status_code,
    ]


def test_perime_ferme_ou_apres_redemarrage(banc: Banc, tmp_path: Path) -> None:
    perime, ferme = banc.acces.ouvrir(banc.sid, 0), banc.acces.ouvrir(banc.sid)
    banc.acces.fermer(ferme)
    assert _statuts(banc, perime) == _statuts(banc, ferme) == [401, 401, 401]
    suivant = build_app(settings=banc.reglages, harness=HarnaisTenu(tmp_path / "suivant"), use_fake=True)
    assert suivant.state.acces_conversation.conversation(banc.jeton) is None
    suivant.state.db.close()
    assert banc.acces.conversation(banc.jeton) == banc.sid


def test_un_flux_ouvert_se_ferme_avec_son_acces(banc: Banc, caplog: pytest.LogCaptureFixture) -> None:
    autre = banc.acces.ouvrir(banc.sid)
    flux, voisin = banc.suivre(), banc.suivre(jeton=autre)
    assert flux.statut == voisin.statut == 200 and banc.abonnes() == 2
    debut = time.monotonic()
    banc.acces.fermer(banc.jeton)
    assert flux.fini.wait(15) and time.monotonic() - debut < 15
    assert flux.rupture is None, "une fin, pas une coupure"
    attendre(lambda: banc.abonnes() == 1)
    assert not voisin.fini.is_set()
    banc.acces.fermer(autre)
    assert voisin.fini.wait(15)
    attendre(lambda: banc.abonnes() == 0)
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_renouveler_la_cle_ferme_tous_les_acces(banc: Banc) -> None:
    ailleurs = banc.acces.ouvrir(banc.store.create(slug="essai").session_id)
    flux = banc.suivre()
    assert banc.client.post("/v1/auth/rotate", headers=banc.cle).status_code == 200
    assert flux.fini.wait(15) and flux.rupture is None
    assert _statuts(banc) == _statuts(banc, ailleurs) == [401, 401, 401]


def test_un_flux_se_ferme_aussi_pendant_que_l_agent_ecrit(banc: Banc) -> None:
    from mcp_gateway.atelier.events import AtelierEvent

    flux = banc.suivre()
    banc.acces.fermer(banc.jeton)
    limite = time.monotonic() + 15
    while not flux.fini.is_set() and time.monotonic() < limite:
        banc.app.state.diffusion.publier(banc.sid, AtelierEvent(kind="texte", session_id=banc.sid, text="mot"))
        time.sleep(0.01)
    assert flux.fini.is_set() and len(flux.evenements) <= 1


def test_un_client_parti_ne_laisse_pas_d_abonnement(banc: Banc) -> None:
    with banc.client.stream("GET", "/v1/acces/live", headers=banc.porteur()) as reponse:
        assert reponse.status_code == 200 and banc.abonnes() == 1
    attendre(lambda: banc.abonnes() == 0)


@pytest.mark.parametrize("geste", ["ranger", "supprimer"])
def test_conversation_rangee_ou_supprimee(banc: Banc, geste: str, caplog: pytest.LogCaptureFixture) -> None:
    flux = banc.suivre()
    if geste == "ranger":
        assert banc.store.ranger_si_libre(banc.sid)
    else:
        banc.store.delete(banc.sid)
    assert flux.fini.wait(15) and flux.rupture is None
    assert _statuts(banc) == [410, 410, 410]
    assert banc.harnais.recus == []
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


# -- les bornes -----------------------------------------------------------------------------------


def test_plafond(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    horloge = Horloge()
    monkeypatch.setattr(banc.acces, "_horloge", horloge)
    jeton = banc.acces.ouvrir(banc.sid)
    assert MESSAGES_PAR_MINUTE == 20
    assert {banc.dire(f"message {n}", jeton=jeton).status_code for n in range(20)} == {200}
    assert banc.dire("de trop", jeton=jeton).status_code == 429
    horloge.t += 59
    assert banc.dire("de trop", jeton=jeton).status_code == 429
    horloge.t += 1
    assert banc.dire("une minute plus tard", jeton=jeton).status_code == 200
    banc.libre()
    assert not any("de trop" in m for m in banc.harnais.recus)


@pytest.mark.parametrize(
    "corps",
    [
        {"texte": ""},
        {"texte": "  \n"},
        {"texte": "a" * 4001},
        {"texte": "bonjour", "note": "a" * 2001},
        {"note": "seule"},
        {"texte": "bonjour", "mode": "bypassPermissions"},
    ],
)
def test_un_message_vide_ou_trop_long_est_refuse(banc: Banc, corps: dict[str, str]) -> None:
    assert banc.client.post("/v1/acces/message", headers=banc.porteur(), json=corps).status_code == 422
    assert banc.harnais.recus == []


def test_les_plus_longs_admis_passent(banc: Banc) -> None:
    assert banc.dire("a" * 4000, "b" * 2000).json() == {"etat": "parti", "message_id": ""}


def test_le_flux_bat_quand_rien_ne_se_passe(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    assert acces_routes.BATTEMENT_S + acces_routes.CONTROLE_S <= 15
    monkeypatch.setattr(acces_routes, "BATTEMENT_S", 0.1)
    monkeypatch.setattr(acces_routes, "CONTROLE_S", 0.1)
    flux = banc.suivre()
    attendre(lambda: flux.battements >= 2)


# -- ce qui ne fuit pas ---------------------------------------------------------------------------


def test_ni_le_jeton_ni_la_note_ni_le_texte_ne_fuient(banc: Banc, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    def tombe(**_: Any) -> None:
        raise RuntimeError("panne")

    flux = banc.suivre()
    # « retiens » : sinon l'agent factice répète tout ce qu'il a reçu, note comprise.
    assert banc.dire("phrase-dite-un, retiens 5").status_code == 200
    banc.libre()
    banc.harnais.pendant_le_tour = tombe
    assert banc.dire("phrase-dite-deux").status_code == 200
    banc.libre()
    banc.interrompre()
    banc.acces.fermer(banc.jeton)
    banc.dire("phrase-dite-trois")
    assert flux.fini.wait(15)
    journal = caplog.text
    assert "phrase-dite" not in journal and NOTE not in journal and banc.jeton not in journal
    assert "/v1/acces/message" in journal, "les journaux d'accès étaient bien ouverts"
    for fichier in banc.reglages.work_dir.rglob("*"):
        if fichier.is_file():
            brut = fichier.read_bytes()
            assert banc.jeton.encode() not in brut, fichier
            if fichier.suffix != ".jsonl":  # le fil de l'agent, lui, la contient
                assert NOTE.encode() not in brut, fichier
    assert banc.jeton not in repr(banc.acces)


def test_ces_fichiers_sont_proteges() -> None:
    import json

    zones = json.loads((Path(__file__).resolve().parents[2] / "zones.json").read_text(encoding="utf-8"))
    for nom in ("acces_conversation.py", "acces_routes.py"):
        assert f"atelier-src/mcp_gateway/atelier/{nom}" in zones["protegee"]


