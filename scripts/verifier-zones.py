#!/usr/bin/env python3
"""Dit dans quelle zone tombe chaque fichier d'une modification (docs/vision/projet-atelier.md).

    python scripts/verifier-zones.py <base> <tete> [--branche NOM]

Trois zones, lues dans `zones.json` : « protegee » l'emporte sur « libre », qui l'emporte sur
« cadree » (tout le reste). Une branche d'agent (`agent/*`) qui touche la zone protégée est refusée
(code 1) : un agent propose, il ne modifie pas ce qui le contrôle. Toute autre branche passe, mais
la sortie le dit, pour que la personne relise ces fichiers avec attention.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def _regex(motif: str) -> re.Pattern[str]:
    """`**` traverse les dossiers, `*` reste dans un nom : comme un .gitignore, en plus simple."""
    sortie, i = "", 0
    while i < len(motif):
        if motif.startswith("**", i):
            sortie += ".*"
            i += 2
        elif motif[i] == "*":
            sortie += "[^/]*"
            i += 1
        else:
            sortie += re.escape(motif[i])
            i += 1
    return re.compile(f"^{sortie}$")


def charger(chemin: Path | None = None) -> dict[str, list[re.Pattern[str]]]:
    brut = json.loads((chemin or RACINE / "zones.json").read_text(encoding="utf-8"))
    return {nom: [_regex(m) for m in brut.get(nom, [])] for nom in ("protegee", "libre")}


def classer(chemin: str, zones: dict[str, list[re.Pattern[str]]]) -> str:
    chemin = chemin.strip()
    while chemin.startswith("./"):  # pas lstrip("./") : il mangerait le point de « .github »
        chemin = chemin[2:]
    for nom in ("protegee", "libre"):
        if any(r.match(chemin) for r in zones[nom]):
            return nom
    return "cadree"


def verifier(fichiers: list[str], branche: str, zones: dict[str, list[re.Pattern[str]]]) -> tuple[int, str]:
    par_zone: dict[str, list[str]] = {"protegee": [], "cadree": [], "libre": []}
    for f in fichiers:
        par_zone[classer(f, zones)].append(f)
    lignes = [f"{len(fichiers)} fichier(s) : {len(par_zone['protegee'])} protégé(s), {len(par_zone['cadree'])} cadré(s), {len(par_zone['libre'])} libre(s)"]
    for nom, titre in (("protegee", "ZONE PROTÉGÉE"), ("cadree", "cadrée"), ("libre", "libre")):
        for f in sorted(par_zone[nom]):
            lignes.append(f"  [{titre}] {f}")
    if par_zone["protegee"]:
        if branche.startswith("agent/"):
            lignes.append("REFUSÉ : une branche d'agent ne touche pas la zone protégée (zones.json).")
            return 1, "\n".join(lignes)
        lignes.append("ATTENTION : la zone protégée est touchée : relecture attentive requise.")
    return 0, "\n".join(lignes)


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--branche")]
    branche = ""
    if "--branche" in argv:
        i = argv.index("--branche")
        branche = argv[i + 1] if i + 1 < len(argv) else ""
        args = [a for a in argv if a not in ("--branche", branche)]
    if len(args) != 2:
        print(__doc__)
        return 2
    base, tete = args
    sortie = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{tete}"], cwd=RACINE, capture_output=True, text=True, check=True
    ).stdout
    code, rapport = verifier([l for l in sortie.splitlines() if l.strip()], branche, charger())
    print(rapport)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
