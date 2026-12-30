"""Un faux programme de voix, lancé comme le vrai : `GET /health` et `POST /tts`, qui rend un WAV en flux.

Le son d'un texte, ce sont ses octets. Trois textes commandent autre chose : « meurs » arrête le programme au milieu
de la phrase, « lent » ne la finit jamais, « muet » n'envoie plus rien.
"""

from __future__ import annotations

import argparse
import os
import struct
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def son(texte: str) -> bytes:
    octets = texte.encode("utf-8")
    return (octets + bytes(len(octets) % 2)) * 50


def en_tete(cadence: int = 24000) -> bytes:
    """L'en-tête de 44 octets d'un WAV en flux : sa longueur n'est pas connue."""
    return (
        b"RIFF"
        + struct.pack("<I", 0x7FFFFFFF)
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, cadence, cadence * 2, 2, 16)
        + b"data"
        + struct.pack("<I", 0x7FFFFFDB)
    )


class Reponse(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    cadence = 24000

    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def do_POST(self) -> None:
        corps = self.rfile.read(int(self.headers["Content-Length"])).decode("ascii")
        texte = urllib.parse.parse_qs(corps)["text"][0]
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        tete, pcm = en_tete(self.cadence), son(texte)
        # Coupé n'importe où : au milieu de l'en-tête, puis au milieu d'un échantillon.
        self.morceau(tete[:10])
        self.morceau(tete[10:] + pcm[:3])
        if texte == "meurs":
            os._exit(1)
        if texte == "muet":
            time.sleep(3600)
        if texte == "lent":
            while True:
                time.sleep(0.05)
                self.morceau(bytes(64))
        self.morceau(pcm[3:])
        self.wfile.write(b"0\r\n\r\n")

    def morceau(self, octets: bytes) -> None:
        self.wfile.write(b"%x\r\n%s\r\n" % (len(octets), octets))
        self.wfile.flush()
        time.sleep(0.01)


class Serveur(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: object, client_address: object) -> None:
        pass  # un client parti au milieu d'une phrase


if __name__ == "__main__":
    lecture = argparse.ArgumentParser()
    lecture.add_argument("--port", type=int, required=True)
    lecture.add_argument("--cadence", type=int, default=24000)
    arguments = lecture.parse_args()
    Reponse.cadence = arguments.cadence
    Serveur(("127.0.0.1", arguments.port), Reponse).serve_forever()
