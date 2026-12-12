"""Aucun fichier du dépôt n'écrit d'un seul tenant une chaîne en forme de jeton.

Le gardien sécurité lit les projets de l'instance, dont les copies de ce
dépôt. Une valeur factice écrite en toutes lettres dans un test y ouvrait une
alerte qui ne se refermait jamais, et une vraie fuite se serait perdue dedans.
Un test qui a besoin d'une telle valeur la compose : "sk-" + "...".
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from mcp_gateway.gardiens.controles.securite import MOTIFS_FORTS

DEPOT = Path(__file__).resolve().parents[2]


def test_aucun_motif_de_jeton_dans_les_fichiers_suivis() -> None:
    suivis = subprocess.run(
        ["git", "ls-files", "-z"], cwd=DEPOT, capture_output=True, check=True
    ).stdout.decode("utf-8")
    trouves = []
    for nom in filter(None, suivis.split("\0")):
        chemin = DEPOT / nom
        if not chemin.is_file():
            continue
        texte = chemin.read_bytes().decode("utf-8", errors="ignore")
        for motif in MOTIFS_FORTS:
            for m in motif.finditer(texte):
                trouves.append(f"{nom}:{texte.count(chr(10), 0, m.start()) + 1}")
    assert not trouves, "motif de jeton écrit d'un seul tenant : " + ", ".join(sorted(set(trouves)))
