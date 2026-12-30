"""Un faux relais du téléphone, d'après le contrat `ligne/0.1` : de quoi essayer la ligne sans téléphone ni réseau."""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

JETON = "jeton-de-la-ligne-pour-essais"


class FauxRelais:
    def __init__(self, attente_s: float = 0.2) -> None:
        self.attente_s = attente_s
        self.verrou = threading.Condition()
        self.evenements: list[dict[str, Any]] = []
        self.accuses: list[str] = []
        self.envois: list[dict[str, Any]] = []
        self.demandes: list[str] = []
        self.jetons: list[str] = []
        self.releves = 0
        self.releves_en_cours = 0
        self.releves_croisees = 0
        # Ce que rend la prochaine demande d'envoi (les suivantes : 202, ou 200 si déjà vue).
        self.codes_d_envoi: list[int] = []
        self.code_general = 0
        self.taire_les_etats = False
        self.appels_ouverts = False
        self.sonnent: set[str] = set()
        self.ordres: list[dict[str, Any]] = []
        self.refus_d_appel = ""  # donné, le relais répond 409 avec cette phrase
        relais = self

        class Porte(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                return

            def _rendre(self, code: int, corps: Any) -> None:
                brut = json.dumps(corps).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def _entree(self) -> bool:
                jeton = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
                relais.jetons.append(jeton)
                if relais.code_general:
                    self._rendre(relais.code_general, {"error": "refus"})
                    return False
                if jeton != JETON:
                    self._rendre(401, {"error": "jeton"})
                    return False
                return True

            def do_GET(self) -> None:  # noqa: N802
                if self._entree():
                    self._rendre(200, relais.etat())

            def do_POST(self) -> None:  # noqa: N802
                corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not self._entree():
                    return
                if self.path == "/ligne/releve":
                    self._rendre(200, relais.relever())
                elif self.path == "/ligne/accuser" and len(corps["cles"]) > 100:
                    self._rendre(400, {"error": "trop de clés"})
                elif self.path == "/ligne/accuser":
                    self._rendre(200, {"accuses": relais.accuser(corps["cles"])})
                elif self.path == "/ligne/sms":
                    self._rendre(relais.envoyer(corps), {})
                elif self.path == "/ligne/appel":
                    self._rendre(*relais.commander_l_appel(corps))
                else:
                    self._rendre(404, {})

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), Porte)
        self.serveur.daemon_threads = True
        self.adresse = f"http://127.0.0.1:{self.serveur.server_address[1]}"
        threading.Thread(target=self.serveur.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def etat(self) -> dict[str, Any]:
        return {"connecte": True, "batterie": 80, "en_charge": True, "numero_admis": True, "sms_ouvert": True,
                "appels_ouverts": self.appels_ouverts, "retenus": 0, "envois_restants": 30 - len(self.envois)}

    def recevoir(self, identifiant: str, texte: str, recu_a: float | None = None) -> None:
        with self.verrou:
            self.evenements.append({"cle": f"recu:{identifiant}", "type": "sms.recu", "id": identifiant,
                                    "recu_a": int(recu_a or time.time()), "texte": texte})
            self.verrou.notify_all()

    def dire_l_etat(self, identifiant: str, etat: str, raison: str = "") -> None:
        with self.verrou:
            self.evenements.append({"cle": f"etat:{identifiant}:{etat}", "type": "sms.etat", "id": identifiant,
                                    "etat": etat, "raison": raison})
            self.verrou.notify_all()

    def appeler(self, identifiant: str) -> None:
        with self.verrou:
            self.sonnent.add(identifiant)
            self.evenements.append({"cle": f"appel:{identifiant}", "type": "appel.entrant", "id": identifiant,
                                    "recu_a": int(time.time())})
            self.verrou.notify_all()

    def dire_l_appel(self, identifiant: str, etat: str, raison: str = "") -> None:
        with self.verrou:
            self.evenements.append({"cle": f"etat-appel:{identifiant}:{etat}", "type": "appel.etat",
                                    "id": identifiant, "etat": etat, "raison": raison})
            self.verrou.notify_all()

    def commander_l_appel(self, corps: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        assert set(corps) == {"id", "action", "billet"} and corps["action"] == "decrocher", corps
        assert re.fullmatch(r"[A-Za-z0-9_-]{16,256}", corps["billet"]), "billet invalide"
        with self.verrou:
            deja = any(o["id"] == corps["id"] for o in self.ordres)
            self.ordres.append(corps)
        if self.refus_d_appel or corps["id"] not in self.sonnent:
            return 409, {"error": self.refus_d_appel or "appel inconnu"}
        return 200 if deja else 202, {"ok": True}

    def relever(self) -> dict[str, Any]:
        with self.verrou:
            self.releves += 1
            self.releves_en_cours += 1
            if self.releves_en_cours > 1:
                self.releves_croisees += 1
            if not self.evenements:
                self.verrou.wait(self.attente_s)
            self.releves_en_cours -= 1
            return {"evenements": list(self.evenements), "ligne": self.etat()}

    def accuser(self, cles: list[str]) -> int:
        with self.verrou:
            avant = len(self.evenements)
            self.accuses += cles
            self.evenements = [e for e in self.evenements if e["cle"] not in cles]
            return avant - len(self.evenements)

    def envoyer(self, corps: dict[str, Any]) -> int:
        assert set(corps) == {"id", "texte"}, corps
        self.demandes.append(corps["id"])
        if self.codes_d_envoi:
            code = self.codes_d_envoi.pop(0)
            if code not in (200, 202):
                return code
        if any(e["id"] == corps["id"] for e in self.envois):
            return 200
        self.envois.append(corps)
        if not self.taire_les_etats:
            self.dire_l_etat(corps["id"], "envoye")
        return 202

    def fermer(self) -> None:
        self.serveur.shutdown()
        self.serveur.server_close()
