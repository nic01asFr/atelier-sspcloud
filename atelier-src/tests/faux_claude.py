"""Un `claude -p` de carton, pour éprouver le harnais sans passerelle.

Il lit des messages `stream-json` sur son entrée et répond à chacun comme le
vrai : une ligne `system/init` au premier, puis `assistant` et `result`. Il
signe ses réponses de son PID — c'est ainsi qu'un test sait si deux tours ont
été servis par le même processus. Il vit tant que son entrée reste ouverte,
exactement comme le vrai.

Mots reconnus dans le message : `crash` écrit une erreur sur la sortie
d'erreur ; `dors N` met N secondes à répondre ; `outil N` lance un outil de N
secondes, puis répond ; `bavard N` écrit N réponses d'affilée avant de
conclure, pour éprouver ce qui compte le poids d'un tour ; `mode ?` répond le
mode de permission en vigueur (celui de `--permission-mode`, changé par un
`control_request` `set_permission_mode`, que le faux consigne dans
`FAUX_CLAUDE_CONTROLES` s'il est posé) ; `demande OUTIL commande...` pose une
demande d'autorisation sur sa sortie, comme le vrai, puis attend la réponse sur
son entrée : `fait:commande` si on l'accorde, `refuse:commande:motif` sinon.

Ce qu'on lui écrit pendant qu'il travaille est traité comme le fait le vrai
(mesuré le 26 décembre 2026, version 2.1.86) : un message est pris juste après
l'outil en cours, ou une fois la réponse finie ; il le répète alors sur sa
sortie avec `isReplay` ; `cancel_async_message` retire un message pas encore
pris ; `interrupt` arrête le travail en cours et passe à la suite.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time


class Interrompu(Exception):
    pass


def _texte(contenu: object) -> str:
    if isinstance(contenu, str):
        return contenu
    if isinstance(contenu, list):
        for bloc in contenu:
            if isinstance(bloc, dict) and bloc.get("type") == "text":
                return str(bloc.get("text") or "")
    return ""


def _mode_de_depart(argv: list[str]) -> str:
    for a, b in zip(argv, argv[1:]):
        if a == "--permission-mode":
            return b
    return "?"


class FauxClaude:
    def __init__(self) -> None:
        # Le mode du processus : celui de sa ligne de commande, puis ce qu'un
        # `set_permission_mode` lui dit, comme le vrai (2.1.282, entrée stream-json).
        self.mode = _mode_de_depart(sys.argv[1:])
        self.repete = "--replay-user-messages" in sys.argv
        self.entree: queue.Queue[dict | None] = queue.Queue()
        self.messages: list[dict] = []
        self.verdicts: list[dict] = []
        self.ferme = False
        self.premier = True

    # -- entrée et sortie --------------------------------------------------

    def dire(self, objet: dict) -> None:
        # Compact, comme le vrai : le harnais reconnaît ses lignes à la lettre.
        print(json.dumps(objet, separators=(",", ":")), flush=True)

    def lire(self) -> None:
        for ligne in sys.stdin:
            try:
                self.entree.put(json.loads(ligne))
            except ValueError:
                continue
        self.entree.put(None)

    def ecouter(self, delai: float | None) -> None:
        """Traite une ligne reçue, ou rien si `delai` passe avant."""
        try:
            objet = self.entree.get(timeout=delai)
        except queue.Empty:
            return
        if objet is None:
            self.ferme = True
        elif objet.get("type") == "user":
            self.messages.append(objet)
        elif objet.get("type") == "control_response":
            self.verdicts.append((objet.get("response") or {}).get("response") or {})
        elif objet.get("type") == "control_request":
            self.obeir(objet)

    def obeir(self, objet: dict) -> None:
        requete = objet.get("request") or {}
        trace = os.environ.get("FAUX_CLAUDE_CONTROLES")
        if trace:
            with open(trace, "a", encoding="utf-8") as f:
                f.write(json.dumps(requete) + chr(10))
        genre = requete.get("subtype")
        rendu: dict = {"mode": self.mode}
        if genre == "set_permission_mode":
            self.mode = str(requete.get("mode") or self.mode)
            rendu = {"mode": self.mode}
        elif genre == "cancel_async_message":
            avant = len(self.messages)
            self.messages = [m for m in self.messages if m.get("uuid") != requete.get("message_uuid")]
            rendu = {"cancelled": len(self.messages) < avant}
        self.dire(
            {
                "type": "control_response",
                "response": {"subtype": "success", "request_id": objet.get("request_id"), "response": rendu},
            }
        )
        if genre == "interrupt":
            raise Interrompu

    def travailler(self, duree: float) -> None:
        fin = time.monotonic() + duree
        while (reste := fin - time.monotonic()) > 0:
            if self.ferme:
                time.sleep(reste)
                return
            self.ecouter(reste)

    # -- un tour -----------------------------------------------------------

    def prendre(self) -> str:
        message = self.messages.pop(0)
        if self.repete and message.get("uuid"):
            self.dire({**message, "isReplay": True})
        return _texte((message.get("message") or {}).get("content"))

    def repondre(self, texte: str) -> None:
        if texte == "mode ?":
            texte = f"mode:{self.mode}"
        if self.premier:
            self.dire({"type": "system", "subtype": "init", "mcp_servers": []})
            self.premier = False
        if texte.startswith("demande "):
            texte = self.demander(texte)
        if texte.startswith("dors "):
            self.travailler(float(texte.split()[1]))
        if texte.startswith("outil "):
            self.outil(float(texte.split()[1]))
            while self.messages:
                texte += " + " + self.prendre()
        if texte.startswith("bavard "):
            # De quoi faire grossir la conversation sans jamais conclure :
            # c'est ainsi qu'on éprouve le plafond de contexte.
            for numero in range(int(texte.split()[1])):
                self.dire(
                    {
                        "type": "assistant",
                        "message": {"content": [{"type": "text", "text": str(numero) + " " + "x" * 400}]},
                    }
                )
                time.sleep(0.01)
        if texte == "crash":
            sys.stderr.write("Error: boom" + chr(10))
            sys.stderr.flush()
        reponse = f"pid:{os.getpid()} echo:{texte}"
        self.dire({"type": "assistant", "message": {"content": [{"type": "text", "text": reponse}]}})
        self.dire({"type": "result", "subtype": "success", "result": reponse})

    def outil(self, duree: float) -> None:
        self.dire(
            {
                "type": "assistant",
                "message": {"content": [{"type": "tool_use", "id": "outil-1", "name": "Bash", "input": {}}]},
            }
        )
        self.travailler(duree)
        self.dire(
            {
                "type": "user",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "outil-1", "content": "ok"}]},
            }
        )

    def demander(self, texte: str) -> str:
        _, outil, *reste = texte.split(" ", 2)
        commande = reste[0] if reste else ""
        self.dire(
            {
                "type": "control_request",
                "request_id": "q" + str(os.getpid()),
                "request": {
                    "subtype": "can_use_tool",
                    "tool_name": outil,
                    "input": {"command": commande},
                    "description": commande,
                    "tool_use_id": "t1",
                },
            }
        )
        while not self.verdicts:
            if self.ferme:
                sys.exit(0)
            self.ecouter(None)
        verdict = self.verdicts.pop(0)
        if verdict.get("behavior") == "allow":
            return f"fait:{commande}"
        return f"refuse:{commande}:{verdict.get('message', '')}"

    def vivre(self) -> None:
        threading.Thread(target=self.lire, daemon=True).start()
        while self.messages or not self.ferme:
            try:
                if not self.messages:
                    self.ecouter(None)
                    continue
                self.repondre(self.prendre())
            except Interrompu:
                self.dire(
                    {
                        "type": "user",
                        "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]},
                    }
                )
                self.dire({"type": "result", "subtype": "error_during_execution", "is_error": False})


if __name__ == "__main__":
    FauxClaude().vivre()
