"""Un diagnostic en lecture seule : où en est ce service, sans rien exécuter ni rien révéler.

Pour contrôler une mise à jour ou une relève sans shell dans le pod (`docs/exploitation/relever.md`). On y lit :
la version, l'empreinte de l'interface servie, le mode d'écoute (`--releve`, sonde), les Ateliers qui tournent sur ce
port, le temps écoulé, le délai d'arrêt et le nombre de tours en cours.

Jamais : une valeur de variable d'environnement, un argument de ligne de commande autre que les options de
démarrage connues, un chemin de secret, un contenu de conversation.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

MODULE = "mcp_gateway.atelier.app"
_DEPART = time.time()


def _lire_cmdline(pid: int) -> list[str]:
    try:
        brut = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return [a for a in brut.decode("utf-8", "replace").split("\0") if a]


def _option(argv: list[str], nom: str) -> str | None:
    """La valeur numérique d'une option (`--port 8787`), ou None. Une valeur non numérique n'est pas rendue."""
    if nom not in argv:
        return None
    suite = argv[argv.index(nom) + 1 : argv.index(nom) + 2]
    return suite[0] if suite and suite[0].isdigit() else None


def mode_d_ecoute(argv: list[str]) -> dict[str, Any]:
    return {
        "releve": "--releve" in argv,
        "port": _option(argv, "--port"),
        "sonde_port": _option(argv, "--sonde-port"),
    }


def ateliers_sur_le_port(port: str | None, soi: int | None = None) -> list[dict[str, Any]]:
    """Les Ateliers (processus) lancés pour ce port : numéro et mode, rien d'autre."""
    if not port:
        return []
    trouves = []
    try:
        entrees = [d for d in Path("/proc").iterdir() if d.name.isdigit()]
    except OSError:
        return []
    for d in entrees:
        argv = _lire_cmdline(int(d.name))
        if MODULE in argv and _option(argv, "--port") == port:
            trouves.append({"pid": int(d.name), "courant": int(d.name) == soi, **mode_d_ecoute(argv)})
    return sorted(trouves, key=lambda t: t["pid"])


def diagnostic(settings: Any, harness: Any, store: Any, empreinte_interface: str, version: str) -> dict[str, Any]:
    from mcp_gateway.atelier.drain import sessions_en_tour

    soi = os.getpid()
    mode = mode_d_ecoute(_lire_cmdline(soi))
    try:
        en_tour = len(sessions_en_tour(harness, store))
    except Exception:  # noqa: BLE001 — un diagnostic ne doit pas tomber pour une fiche illisible
        en_tour = -1
    return {
        "version": version,
        "interface": empreinte_interface,
        "pid": soi,
        "demarre_il_y_a_s": int(time.time() - _DEPART),
        "ecoute": mode,
        "ateliers_sur_le_port": ateliers_sur_le_port(mode["port"], soi),
        "arret_attente_s": int(getattr(settings, "arret_attente_s", 0)),
        "tours_en_cours": en_tour,
        "releve_en_cours": os.environ.get("ATELIER_RELEVE_EN_COURS") == "1",
    }
