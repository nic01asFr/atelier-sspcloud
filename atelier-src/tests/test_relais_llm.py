"""Le relais LLM, éprouvé contre un amont qui répond comme la passerelle.

L'amont factice rejoue ce qui a été mesuré le 25 septembre 2026 sur
https://llm.lab.sspcloud.fr/api : un flux `/v1/messages` dont l'usage vaut
zéro, un 404 sur `count_tokens`, et le 400 de litellm au-delà de la fenêtre.
Les deux serveurs sont réels (sockets, HTTP), en boucle locale.
"""

from __future__ import annotations

import base64
import json
import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterator

import httpx
import pytest
import uvicorn

from mcp_gateway.atelier import relais_llm
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.relais_llm import (
    CorrecteurDuFlux,
    RelaisLLM,
    caracteres_de_la_requete,
    effort_le_plus_proche,
    efforts_admis,
    erreur_trop_long,
    jetons_de_la_requete,
)

# Le corps exact de l'erreur relevée sur la passerelle (tronqué comme elle).
ERREUR_LITELLM = (
    "litellm.ContextWindowExceededError: litellm.BadRequestError: "
    "ContextWindowExceededError: OpenAIException - This model's maximum context "
    "length is 131072 tokens. However, you requested 8192 output tokens and your "
    "prompt contains at least 122881 input tokens, for a total of at least 131073 "
    "tokens. Please reduce the length of the input prompt or the number of "
    "requested output tokens."
)


def _flux_mesure() -> list[dict[str, Any]]:
    """Un flux tel que la passerelle le rend : usage à zéro partout."""
    return [
        {
            "type": "message_start",
            "message": {
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "qwen3-6-35b-moe",
                "content": [],
                "usage": {"input_tokens": 0, "output_tokens": 0},
            },
        },
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "a" * 340}},
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"input_tokens": 0, "output_tokens": 0},
        },
        {"type": "message_stop"},
    ]


# Les refus mesurés le 15/12 sur llm.lab.sspcloud.fr, tels quels.
_ADMIS_QWEN4 = ("xhigh", "high", "low", "off")
_ADMIS_QWEN3_8 = ("xhigh", "medium", "low")


def _refus_d_effort(charge: dict[str, Any]) -> str:
    effort = (charge.get("output_config") or {}).get("effort")
    modele = charge.get("model")
    if not effort:
        return ""
    if modele == "qwen4-35b-moe" and effort not in _ADMIS_QWEN4:
        return (
            f"litellm.BadRequestError: OpenAIException - unsupported reasoning_effort value: '{effort}', "
            "expected one of ('xhigh', 'high', 'low', 'off'). Received Model Group=qwen4-35b-moe\n"
            "Available Model Group Fallbacks=None"
        )
    if modele == "qwen3-8-27b" and effort not in _ADMIS_QWEN3_8:
        return (
            f"litellm.BadRequestError: OpenAIException - Unexpected reasoning effort {effort}. "
            "Supported types are xhigh (default), medium, and low.. Received Model Group=qwen3-8-27b\n"
            "Available Model Group Fallbacks=None"
        )
    return ""


class Amont:
    """La passerelle factice. Retient ce qu'on lui a envoyé."""

    def __init__(self) -> None:
        self.recus: list[dict[str, Any]] = []
        self.liberer = threading.Event()
        self.attendre_apres_le_debut = False
        amont = self

        class Gestionnaire(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a: Any) -> None:
                pass

            def _noter(self, corps: bytes) -> dict[str, Any]:
                try:
                    charge = json.loads(corps or b"{}")
                except json.JSONDecodeError:
                    charge = {}
                entree = {
                    "chemin": self.path,
                    "methode": self.command,
                    "entetes": {k.lower(): v for k, v in self.headers.items()},
                    "corps": charge,
                }
                amont.recus.append(entree)
                return charge

            def _json(self, statut: int, corps: Any) -> None:
                donnees = json.dumps(corps).encode()
                self.send_response(statut)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(donnees)))
                self.end_headers()
                self.wfile.write(donnees)

            def do_GET(self) -> None:
                self._noter(b"")
                if self.path.startswith("/api/v1/models"):
                    self._json(200, {"data": [{"id": "qwen3-6-35b-moe"}]})
                else:
                    self._json(404, {"detail": {"detail": "Not Found"}})

            def do_POST(self) -> None:
                corps = self.rfile.read(int(self.headers.get("content-length", 0)))
                charge = self._noter(corps)
                if self.path.startswith("/api/v1/messages/count_tokens"):
                    self._json(404, {"detail": {"detail": "Not Found"}})
                    return
                if not self.path.startswith("/api/v1/messages"):
                    self._json(404, {"detail": "Not Found"})
                    return
                if "DEBORDE" in json.dumps(charge):
                    self._json(400, {"detail": ERREUR_LITELLM})
                    return
                refus = _refus_d_effort(charge)
                if refus:
                    self._json(400, {"error": {"message": refus, "type": None, "param": None, "code": "400"}})
                    return
                if not charge.get("stream"):
                    self._json(
                        200,
                        {
                            "id": "msg_2",
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "text", "text": "b" * 68}],
                            "usage": {"input_tokens": 0, "output_tokens": 0},
                        },
                    )
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream; charset=utf-8")
                self.send_header("cache-control", "no-cache")
                self.send_header("connection", "close")
                self.end_headers()
                for i, ev in enumerate(_flux_mesure()):
                    self.wfile.write(f"event: {ev['type']}\ndata: {json.dumps(ev)}\n\n".encode())
                    self.wfile.flush()
                    if i == 0 and amont.attendre_apres_le_debut:
                        amont.liberer.wait(timeout=10)
                self.close_connection = True

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
        self.port = self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}/api"

    def fermer(self) -> None:
        self.liberer.set()
        self.serveur.shutdown()


def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def amont() -> Iterator[Amont]:
    a = Amont()
    yield a
    a.fermer()


@pytest.fixture()
def relais(amont: Amont) -> Iterator[str]:
    port = _port_libre()
    serveur = uvicorn.Server(
        uvicorn.Config(
            RelaisLLM(amont.base, ratio=3.4), host="127.0.0.1", port=port, log_level="warning"
        )
    )
    fil = threading.Thread(target=serveur.run, daemon=True)
    fil.start()
    fin = time.monotonic() + 10
    while not serveur.started and time.monotonic() < fin:
        time.sleep(0.05)
    assert serveur.started
    yield f"http://127.0.0.1:{port}"
    serveur.should_exit = True
    fil.join(timeout=10)


def _requete(texte: str = "bonjour", stream: bool = True) -> dict[str, Any]:
    return {
        "model": "qwen3-6-35b-moe",
        "max_tokens": 8192,
        "stream": stream,
        "system": [{"type": "text", "text": "tu es un agent"}],
        "tools": [{"name": "Read", "input_schema": {"type": "object"}}],
        "messages": [{"role": "user", "content": texte}],
    }


def _evenements(texte: str) -> list[dict[str, Any]]:
    return [
        json.loads(l[5:].strip())
        for l in texte.splitlines()
        if l.startswith("data:") and l[5:].strip().startswith("{")
    ]


def test_l_usage_nul_du_flux_est_rempli(relais: str) -> None:
    corps = _requete("x" * 3400)
    attendu = int(caracteres_de_la_requete(corps) / 3.4)
    r = httpx.post(relais + "/v1/messages?beta=true", json=corps, timeout=10)
    assert r.status_code == 200
    evs = _evenements(r.text)
    debut = next(e for e in evs if e["type"] == "message_start")
    delta = next(e for e in evs if e["type"] == "message_delta")
    assert debut["message"]["usage"]["input_tokens"] == attendu
    assert delta["usage"]["input_tokens"] == attendu
    # 340 caractères de texte produits, divisés par 3,4.
    assert delta["usage"]["output_tokens"] == 100
    # Le reste du flux passe intact, dans l'ordre.
    assert [e["type"] for e in evs] == [e["type"] for e in _flux_mesure()]
    assert "event: message_start" in r.text


def test_le_flux_n_est_pas_retenu(relais: str, amont: Amont) -> None:
    """La première ligne arrive avant que l'amont ait fini : aucun tampon."""
    amont.attendre_apres_le_debut = True
    lu_avant_la_fin = False
    with httpx.stream("POST", relais + "/v1/messages", json=_requete(), timeout=15) as r:
        for ligne in r.iter_lines():
            if ligne.startswith("data:") and "message_start" in ligne:
                # L'amont est encore bloqué : s'il y avait un tampon, on ne
                # lirait rien avant la fin.
                lu_avant_la_fin = not amont.liberer.is_set()
                amont.liberer.set()
    assert lu_avant_la_fin


def test_l_erreur_de_fenetre_devient_prompt_too_long(relais: str) -> None:
    r = httpx.post(relais + "/v1/messages", json=_requete("DEBORDE"), timeout=10)
    assert r.status_code == 400
    assert r.json() == {
        "type": "error",
        "error": {
            "type": "invalid_request_error",
            "message": "prompt is too long: 131073 tokens > 131072 maximum",
        },
    }


def test_count_tokens_repond_par_l_estimation(relais: str, amont: Amont) -> None:
    corps = _requete("y" * 680, stream=False)
    corps.pop("stream")
    r = httpx.post(relais + "/v1/messages/count_tokens?beta=true", json=corps, timeout=10)
    assert r.status_code == 200
    assert r.json() == {"input_tokens": int(caracteres_de_la_requete(corps) / 3.4)}
    assert not [x for x in amont.recus if "count_tokens" in x["chemin"]], "l'amont répond 404 : inutile d'y aller"


def test_une_reponse_non_streamee_est_completee(relais: str) -> None:
    corps = _requete("z" * 34, stream=False)
    r = httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    usage = r.json()["usage"]
    assert usage["input_tokens"] == int(caracteres_de_la_requete(corps) / 3.4)
    assert usage["output_tokens"] == 20


def test_le_reste_passe_tel_quel(relais: str) -> None:
    # La liste des modèles n'est plus transmise brute : c'est le catalogue du
    # relais (identifiants `claude-ssp-…` que Claude Code retient).
    r = httpx.get(relais + "/v1/models", timeout=10)
    assert r.status_code == 200 and r.json()["data"][0]["id"] == "claude-ssp-qwen3-6-35b-moe"
    r = httpx.post(relais + "/v1/autre", json={}, timeout=10)
    assert r.status_code == 404


def test_l_authentification_passe_telle_quelle(relais: str, amont: Amont) -> None:
    httpx.post(
        relais + "/v1/messages",
        json=_requete(),
        headers={"x-api-key": "cle-de-l-appelant", "authorization": "Bearer cle-de-l-appelant"},
        timeout=10,
    )
    recu = [x for x in amont.recus if x["chemin"].startswith("/api/v1/messages")][-1]
    assert recu["entetes"]["x-api-key"] == "cle-de-l-appelant"
    assert recu["entetes"]["authorization"] == "Bearer cle-de-l-appelant"
    assert recu["corps"] == _requete(), "le corps part intact"


def test_le_journal_ne_porte_ni_contenu_ni_cle(relais: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="atelier.relais_llm")
    httpx.post(
        relais + "/v1/messages",
        json=_requete("CONTENU-CONFIDENTIEL"),
        headers={"x-api-key": "CLE-SECRETE"},
        timeout=10,
    )
    texte = "\n".join(r.getMessage() for r in caplog.records)
    assert "CONTENU-CONFIDENTIEL" not in texte
    assert "CLE-SECRETE" not in texte
    assert "/v1/messages" in texte, "le journal dit quand même ce qui est passé"


def test_un_amont_qui_compte_garde_la_main() -> None:
    """Si la passerelle se met à compter, ses chiffres priment sur les nôtres."""
    c = CorrecteurDuFlux(500, 3.4, 131072)
    debut = {"type": "message_start", "message": {"usage": {"input_tokens": 42, "output_tokens": 3}}}
    assert json.loads(c.ligne("data: " + json.dumps(debut))[5:])["message"]["usage"]["input_tokens"] == 42
    delta = {"type": "message_delta", "usage": {"output_tokens": 7}}
    usage = json.loads(c.ligne("data: " + json.dumps(delta))[5:])["usage"]
    assert usage == {"output_tokens": 7, "input_tokens": 42}


def test_l_erreur_sans_total_depasse_quand_meme_le_maximum() -> None:
    texte = "ContextWindowExceededError: maximum context length is 131072 tokens"
    message = erreur_trop_long(texte, 131072)["error"]["message"]
    assert message == "prompt is too long: 131073 tokens > 131072 maximum"
    assert erreur_trop_long("autre erreur", 131072) is None


def test_la_base_des_tours_suit_la_presence_du_relais(reglages: AtelierSettings, monkeypatch) -> None:
    monkeypatch.setattr(relais_llm, "relais_en_service", lambda s, **k: True)
    assert relais_llm.base_url_des_tours(reglages) == f"http://127.0.0.1:{reglages.relais_llm_port}"
    monkeypatch.setattr(relais_llm, "relais_en_service", lambda s, **k: False)
    assert relais_llm.base_url_des_tours(reglages) == reglages.anthropic_base_url


def test_la_sonde_trouve_un_relais_qui_ecoute(reglages: AtelierSettings, relais: str) -> None:
    reglages.relais_llm_port = int(relais.rsplit(":", 1)[1])
    relais_llm.oublier_la_sonde()
    assert relais_llm.relais_en_service(reglages)
    reglages.relais_llm = False
    assert not relais_llm.relais_en_service(reglages), "désactivé, il n'est jamais pris"
    relais_llm.oublier_la_sonde()


def test_la_sante_repond_sans_aller_a_l_amont(relais: str, amont: Amont) -> None:
    r = httpx.get(relais + relais_llm.CHEMIN_SANTE, timeout=5)
    assert r.json()["ok"] is True
    assert not amont.recus


def test_une_liste_d_outils_vide_ne_part_pas(relais: str, amont: Amont) -> None:
    """WebFetch appelle le petit modèle avec `"tools": []`, que litellm refuse
    (400 « `tools` must not be an empty array », mesuré le 25 septembre) : le
    relais retire la liste vide, et `tool_choice` avec elle."""
    corps = {**_requete(stream=False), "tools": [], "tool_choice": {"type": "auto"}}
    r = httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    assert r.status_code == 200
    recu = [x for x in amont.recus if x["chemin"].startswith("/api/v1/messages")][-1]
    assert "tools" not in recu["corps"] and "tool_choice" not in recu["corps"]
    assert recu["corps"]["messages"] == corps["messages"]


_IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}


def _apres_lecture_d_image(resultat: list[dict[str, Any]], suite: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Un tour où l'agent a lu une image avec Read : la forme que Claude Code envoie."""
    return {
        "model": "qwen4-35b-moe",
        "max_tokens": 100,
        "messages": [
            {"role": "user", "content": "lis l'image"},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "a.png"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": resultat}, *(suite or [])]},
        ],
    }


def test_l_image_d_un_resultat_d_outil_part_hors_du_resultat(relais: str, amont: Amont) -> None:
    """Mesuré le 15/12 : OpenWebUI perd l'image placée dans un `tool_result`
    (qwen4-35b-moe lit « PIVOINE 47 » dans un message, répond « AUCUNE IMAGE »
    quand la même image vient de Read). Le relais la met juste après le
    résultat, dans le même message, où l'amont la transmet."""
    corps = _apres_lecture_d_image([_IMAGE])
    r = httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    assert r.status_code == 200
    recu = [x for x in amont.recus if x["chemin"].startswith("/api/v1/messages")][-1]["corps"]
    dernier = recu["messages"][-1]["content"]
    resultat = dernier[0]
    assert resultat["type"] == "tool_result" and resultat["tool_use_id"] == "t1"
    assert all(b.get("type") != "image" for b in resultat["content"])
    assert any("image" in b.get("text", "") for b in resultat["content"])
    assert dernier[-1] == _IMAGE
    assert recu["messages"][:2] == corps["messages"][:2]


def test_le_texte_d_un_resultat_reste_avec_le_resultat(relais: str, amont: Amont) -> None:
    corps = _apres_lecture_d_image(
        [{"type": "text", "text": "avant"}, _IMAGE], suite=[{"type": "text", "text": "et alors ?"}]
    )
    httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    dernier = [x for x in amont.recus if x["chemin"].startswith("/api/v1/messages")][-1]["corps"]["messages"][-1]["content"]
    assert dernier[0]["content"][0] == {"type": "text", "text": "avant"}
    assert dernier[1] == {"type": "text", "text": "et alors ?"}
    assert dernier[-1] == _IMAGE


def test_un_resultat_sans_image_part_intact(relais: str, amont: Amont) -> None:
    corps = _apres_lecture_d_image([{"type": "text", "text": "contenu"}])
    httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    recu = [x for x in amont.recus if x["chemin"].startswith("/api/v1/messages")][-1]["corps"]
    assert recu["messages"] == corps["messages"]


def _efforts_recus(amont: Amont) -> list[str]:
    return [
        (x["corps"].get("output_config") or {}).get("effort")
        for x in amont.recus
        if x["chemin"].startswith("/api/v1/messages")
    ]


@pytest.mark.parametrize("stream", [True, False])
def test_un_effort_refuse_est_ajuste_et_rejoue(relais: str, amont: Amont, stream: bool) -> None:
    """Mesuré le 15/12 : le CLI envoie l'effort « medium » ; qwen4-35b-moe le
    refuse (400) et le CLI bascule en silence sur son modèle de secours. Le
    relais rejoue une fois avec le niveau admis le plus proche."""
    corps = {**_requete(stream=stream), "model": "qwen4-35b-moe", "output_config": {"effort": "medium"}}
    r = httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    assert r.status_code == 200
    assert _efforts_recus(amont) == ["medium", "high"]


def test_l_effort_admis_est_retenu_pour_le_modele(relais: str, amont: Amont) -> None:
    corps = {**_requete(stream=False), "model": "qwen4-35b-moe", "output_config": {"effort": "medium"}}
    httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    assert _efforts_recus(amont) == ["medium", "high", "high"]


def test_l_autre_format_de_refus_est_compris(relais: str, amont: Amont) -> None:
    corps = {**_requete(stream=False), "model": "qwen3-8-27b", "output_config": {"effort": "high"}}
    r = httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    assert r.status_code == 200
    assert _efforts_recus(amont) == ["high", "xhigh"]


def test_un_effort_admis_part_sans_detour(relais: str, amont: Amont) -> None:
    corps = {**_requete(stream=False), "model": "qwen3-8-27b", "output_config": {"effort": "medium"}}
    httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    assert _efforts_recus(amont) == ["medium"]


def test_efforts_admis_lus_dans_les_deux_formats() -> None:
    assert efforts_admis(_refus_d_effort({"model": "qwen4-35b-moe", "output_config": {"effort": "max"}})) == ["xhigh", "high", "low"]
    assert efforts_admis(_refus_d_effort({"model": "qwen3-8-27b", "output_config": {"effort": "high"}})) == ["xhigh", "medium", "low"]
    assert efforts_admis("litellm.BadRequestError: autre chose") is None


def test_le_niveau_le_plus_proche_monte_en_cas_d_egalite() -> None:
    assert effort_le_plus_proche("medium", ["xhigh", "high", "low"]) == "high"
    assert effort_le_plus_proche("high", ["xhigh", "medium", "low"]) == "xhigh"
    assert effort_le_plus_proche("max", ["xhigh", "high", "low"]) == "xhigh"
    assert effort_le_plus_proche("low", ["xhigh", "high", "low"]) == "low"


def test_une_liste_d_outils_pleine_part_intacte(relais: str, amont: Amont) -> None:
    outil = {"name": "lire", "description": "", "input_schema": {"type": "object"}}
    corps = {**_requete(stream=False), "tools": [outil]}
    httpx.post(relais + "/v1/messages", json=corps, timeout=10)
    recu = [x for x in amont.recus if x["chemin"].startswith("/api/v1/messages")][-1]
    assert recu["corps"]["tools"] == [outil]


# -- le poids d'une image -------------------------------------------------


def _png(largeur: int, hauteur: int, octets: int = 200_000) -> str:
    entete = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + largeur.to_bytes(4, "big") + hauteur.to_bytes(4, "big")
    return base64.b64encode(entete + b"\x08\x02\x00\x00\x00" + b"\x00" * octets).decode()


def _jpeg(largeur: int, hauteur: int, octets: int = 200_000) -> str:
    app0 = b"\xff\xe0" + (16).to_bytes(2, "big") + b"\x00" * 14
    sof = b"\xff\xc0" + (17).to_bytes(2, "big") + b"\x08" + hauteur.to_bytes(2, "big") + largeur.to_bytes(2, "big")
    return base64.b64encode(b"\xff\xd8" + app0 + sof + b"\x00" * octets).decode()


def _bloc_image(donnees: str, genre: str = "image/png") -> dict[str, Any]:
    return {"type": "image", "source": {"type": "base64", "media_type": genre, "data": donnees}}


def _jetons_d_image(bloc: dict[str, Any], *, dans_un_resultat: bool = False) -> int:
    def requete(blocs: list[dict[str, Any]]) -> dict[str, Any]:
        if dans_un_resultat:
            blocs = [{"type": "tool_result", "tool_use_id": "t1", "content": blocs}]
        return {"messages": [{"role": "user", "content": blocs}]}

    return jetons_de_la_requete(requete([bloc]), 3.4) - jetons_de_la_requete(requete([]), 3.4)


@pytest.mark.parametrize("dans_un_resultat", [False, True])
@pytest.mark.parametrize(
    ("bloc", "mesure"),
    [
        (_bloc_image(_png(1024, 1024)), 1026),
        (_bloc_image(_jpeg(1365, 1534), "image/jpeg"), 2066),
        (_bloc_image(_jpeg(2048, 1024), "image/jpeg"), 2050),
    ],
)
def test_une_image_pese_ses_pixels_pas_son_encodage(bloc: dict[str, Any], mesure: int, dans_un_resultat: bool) -> None:
    """Mesuré le 23/12 sur qwen4-35b-moe, en non streamé. Comptée en caractères, la même façade
    pesait 77 000 jetons : un agent qui regardait deux photos perdait sa mémoire au profit d'un résumé."""
    assert mesure <= _jetons_d_image(bloc, dans_un_resultat=dans_un_resultat) <= mesure + 60


def test_une_image_illisible_a_un_poids_borne() -> None:
    bloc = _bloc_image(base64.b64encode(b"inconnu" * 40_000).decode(), "image/webp")
    assert 1_000 < _jetons_d_image(bloc) < 5_000
    assert _jetons_d_image(_bloc_image("pas du base64 !")) < 5_000


def test_l_usage_rapporte_compte_l_image_par_ses_pixels(relais: str) -> None:
    corps = _apres_lecture_d_image([_bloc_image(_png(1024, 1024, 400_000))])
    r = httpx.post(relais + "/v1/messages/count_tokens", json=corps, timeout=10)
    assert r.json()["input_tokens"] < 1_500


# -- une phrase dite : répondre sans raisonner d'abord ------------------------

DITE = "<note-voix>\nReçu à la voix.\n</note-voix>\n\nliste les projets"
_ADMIS_AUJOURD_HUI = ("none", *_ADMIS_QWEN4)  # `none` : mesuré le 30/12, de 0,6 à 0,9 s au lieu de 4


def _demande(*messages: dict[str, Any], effort: str = "low") -> dict[str, Any]:
    return {
        "model": "qwen4-35b-moe",
        "max_tokens": 100,
        "stream": True,
        "output_config": {"effort": effort},
        "messages": list(messages),
    }


def _dit(role: str, *blocs: dict[str, Any] | str) -> dict[str, Any]:
    return {"role": role, "content": [{"type": "text", "text": b} if isinstance(b, str) else b for b in blocs]}


APPEL = {"type": "tool_use", "id": "t1", "name": "lire", "input": {}}
RESULTAT = {"type": "tool_result", "tool_use_id": "t1", "content": "contenu"}


@pytest.mark.parametrize(
    "messages",
    [
        [{"role": "user", "content": DITE}],
        [_dit("user", "<system-reminder>rappel</system-reminder>", DITE)],
        [_dit("user", DITE, "<system-reminder>rappel</system-reminder>")],
        [_dit("user", "écrit avant"), _dit("assistant", "oui"), _dit("user", DITE)],
        [_dit("user", "écrit", "[Request interrupted by user]", DITE)],
        [_dit("user", "lis"), _dit("assistant", APPEL), _dit("user", RESULTAT), _dit("assistant", "lu"), _dit("user", DITE)],
    ],
    ids=["texte", "rappel avant", "rappel après", "après un écrit", "réunie à un écrit", "après un travail"],
)
def test_une_phrase_dite_part_sans_raisonnement(
    relais: str, amont: Amont, monkeypatch: pytest.MonkeyPatch, messages: list[dict[str, Any]]
) -> None:
    monkeypatch.setitem(globals(), "_ADMIS_QWEN4", _ADMIS_AUJOURD_HUI)
    assert httpx.post(f"{relais}/v1/messages", json=_demande(*messages)).status_code == 200
    assert _efforts_recus(amont) == ["none"]


@pytest.mark.parametrize(
    "messages",
    [
        [_dit("user", "écrit")],
        [_dit("user", DITE), _dit("assistant", "Il y en a trois."), _dit("user", "détaille à l'écrit")],
        [_dit("user", DITE), _dit("assistant", "ok"), _dit("user", "lis"), _dit("assistant", APPEL), _dit("user", RESULTAT)],
        [_dit("user", "que veut dire <note-voix> ?")],
        [_dit("user", "lis"), _dit("assistant", APPEL), _dit("user", {**RESULTAT, "content": DITE})],
        # Dès qu'un outil a répondu : sans raisonner, l'agent lisait mal ce qu'il rend, et l'inventait.
        [_dit("user", DITE), _dit("assistant", APPEL), _dit("user", RESULTAT)],
        [_dit("user", "écrit"), _dit("assistant", APPEL), _dit("user", RESULTAT, DITE)],
        # Le CLI réunit les messages qui se suivent : le dernier texte est celui auquel l'agent répond.
        [_dit("user", DITE, "[Request interrupted by user]", "écrit ensuite")],
        [_dit("user", DITE, "Résume la conversation.")],
    ],
    ids=["écrit", "écrit après une phrase dite", "outil d'un message écrit", "balise citée", "balise dans un fichier",
         "phrase dite, après un outil", "phrase dite en plein travail", "écrit réuni à une phrase dite", "résumé demandé par le CLI"],
)
def test_ailleurs_l_agent_garde_son_raisonnement(relais: str, amont: Amont, messages: list[dict[str, Any]]) -> None:
    assert httpx.post(f"{relais}/v1/messages", json=_demande(*messages)).status_code == 200
    assert _efforts_recus(amont) == ["low"]


def test_un_modele_qui_raisonne_toujours_garde_son_effort(relais: str, amont: Amont) -> None:
    """Refusé une fois, `none` ne se redemande plus : la phrase dite part quand même."""
    demande = _demande({"role": "user", "content": DITE})
    assert httpx.post(f"{relais}/v1/messages", json=demande).status_code == 200
    assert _efforts_recus(amont) == ["none", "low"]
    assert httpx.post(f"{relais}/v1/messages", json=demande).status_code == 200
    assert _efforts_recus(amont) == ["none", "low", "low"]


def test_un_refus_sans_rapport_avec_l_effort_ne_retient_rien(relais: str, amont: Amont, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(globals(), "_ADMIS_QWEN4", _ADMIS_AUJOURD_HUI)
    trop = httpx.post(f"{relais}/v1/messages", json=_demande({"role": "user", "content": DITE + "DEBORDE"}))
    assert trop.status_code == 400 and "prompt is too long" in trop.text
    assert _efforts_recus(amont) == ["none", "low"]
    httpx.post(f"{relais}/v1/messages", json=_demande({"role": "user", "content": DITE}))
    assert _efforts_recus(amont)[-1] == "none"
