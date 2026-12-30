"""Point d'entrée Atelier — uvicorn mcp_gateway.atelier.app:app.

Deux serveurs dans un seul processus : l'Atelier sur `ATELIER_PORT` (8787),
et, quand un second hôte est déclaré (`ATELIER_APPS_PUBLIC_URL`), l'hôte des
applications des projets sur `ATELIER_APPS_PORT` (8788). Un seul processus,
parce qu'ils partagent le superviseur des applications et les sessions ;
deux serveurs, parce qu'ils sont deux origines.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import signal
import socket
from typing import Any, Iterator

import uvicorn

from mcp_gateway.atelier.api import build_app
from mcp_gateway.atelier.config import get_settings


def create_app():
    use_fake = os.environ.get("ATELIER_FAKE_HARNESS", "").lower() in {"1", "true", "yes"}
    return build_app(use_fake=use_fake)


def _configuration(application: Any, **reglages: Any) -> uvicorn.Config:
    """Les réglages communs à tous les serveurs de l'Atelier.

    Sans compression des WebSockets : elle se fait dans la boucle qui sert toutes les requêtes, et les gros envois de
    VS Code l'arrêtaient plusieurs secondes. Le contrôle de vie du pod n'avait plus de réponse (24/12).
    """
    return uvicorn.Config(application, reload=False, ws_per_message_deflate=False, **reglages)


class ServeurPrincipal(uvicorn.Server):
    """Celui de l'Atelier : il raccroche l'appel en cours en s'arrêtant.

    uvicorn attend la fin des flux ouverts avant de rendre la main au `lifespan`, et la voix suit la conversation
    pendant tout l'appel : son flux ne finit que si l'on ferme son accès, donc tout de suite.
    """

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        raccrocher = asyncio.to_thread(self.config.app.state.appels.couper)
        await asyncio.gather(super().shutdown(sockets), raccrocher)


class _ServeurSecondaire(uvicorn.Server):
    """Le serveur de l'hôte des applications : il ne capte pas les signaux.

    Deux serveurs qui posent chacun leur gestionnaire de SIGTERM : seul le
    dernier posé l'entend, et l'autre ne s'arrête jamais. C'est le serveur de
    l'Atelier qui les reçoit ; celui-ci s'arrête quand l'autre a fini.
    """

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:  # type: ignore[override]
        yield


def _prise_partagee(host: str, port: int) -> socket.socket:
    """Une prise d'écoute que deux Ateliers peuvent tenir en même temps (`SO_REUSEPORT`).

    Le noyau répartit alors les nouvelles connexions entre ceux qui écoutent ; celui qui s'arrête cesse d'en
    recevoir, et ses connexions ouvertes (un tour en cours) vont à leur terme.
    """
    famille = socket.AF_INET6 if ":" in host else socket.AF_INET
    prise = socket.socket(famille, socket.SOCK_STREAM)
    prise.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    prise.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    prise.bind((host, port))
    prise.set_inheritable(True)
    return prise


async def _servir_en_releve(
    atelier: Any, host: str, port: int, apps_port: int | None, sonde_port: int | None
) -> None:
    """Servir de façon à pouvoir être relevé par une version plus récente, sans couper les tours.

    Sans `sonde_port` (le premier Atelier) : on écoute tout de suite, sur des prises partagées.
    Avec `sonde_port` (le suivant) : on démarre à l'écart, sur ce port, où l'on peut vérifier que le service répond ;
    à `SIGUSR1`, on se met à écouter sur les vrais ports. L'ancien, lui, reçoit ensuite `SIGTERM` et finit ses tours.
    """
    boucle = asyncio.get_running_loop()
    publics: list[uvicorn.Server] = []
    taches: list[asyncio.Task[None]] = []

    def ouvrir_les_ports() -> None:
        pour = [(atelier, port, "lifespan_off")]
        if apps_port is not None:
            pour.append((atelier.state.app_apps, apps_port, "lifespan_off"))
        for application, p, _ in pour:
            config = _configuration(application, host=host, port=p, lifespan="off")
            serveur = _ServeurSecondaire(config)
            publics.append(serveur)
            taches.append(asyncio.create_task(serveur.serve(sockets=[_prise_partagee(host, p)])))

    if sonde_port is None:
        principal = ServeurPrincipal(_configuration(atelier, host=host, port=port))
        # Le premier Atelier : son serveur principal EST le public ; ses prises sont partagées.
        taches.append(asyncio.create_task(principal.serve(sockets=[_prise_partagee(host, port)])))
        if apps_port is not None:
            secondaire = _ServeurSecondaire(
                _configuration(atelier.state.app_apps, host=host, port=apps_port, lifespan="off")
            )
            publics.append(secondaire)
            taches.append(asyncio.create_task(secondaire.serve(sockets=[_prise_partagee(host, apps_port)])))
    else:
        principal = ServeurPrincipal(_configuration(atelier, host=host, port=sonde_port))
        taches.append(asyncio.create_task(principal.serve()))
        boucle.add_signal_handler(signal.SIGUSR1, ouvrir_les_ports)

    async def suivre_l_arret() -> None:
        # Dès que ce serveur reçoit son arrêt, les ports publics cessent d'accepter, sans attendre la fin du reste.
        while not principal.should_exit:
            await asyncio.sleep(0.1)
        for serveur in publics:
            serveur.should_exit = True

    veille = asyncio.create_task(suivre_l_arret())
    try:
        await taches[0]
    finally:
        principal.should_exit = True
        await asyncio.gather(*taches, return_exceptions=True)
        veille.cancel()


async def _servir(atelier: Any, host: str, port: int, apps_port: int | None) -> None:
    principal = ServeurPrincipal(_configuration(atelier, host=host, port=port))
    if apps_port is None:
        await principal.serve()
        return
    secondaire = _ServeurSecondaire(
        _configuration(atelier.state.app_apps, host=host, port=apps_port, lifespan="off")
    )
    tache = asyncio.create_task(secondaire.serve())
    try:
        await principal.serve()
    finally:
        secondaire.should_exit = True
        await tache


def regler_numpy() -> None:
    """numpy demande de grandes pages mémoire ; sur un serveur à la mémoire fragmentée, le noyau les cherche
    longtemps : 72 Mo alloués en 13,8 s au lieu de 0,05 s (mesuré le 23/12). L'environnement passe aux agents
    et aux applications des projets ; une valeur déjà posée est gardée."""
    os.environ.setdefault("NUMPY_MADVISE_HUGEPAGE", "0")


def main() -> None:
    regler_numpy()
    parser = argparse.ArgumentParser(description="Atelier session service")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--fake", action="store_true", help="Harness factice")
    parser.add_argument(
        "--releve",
        action="store_true",
        help="Écouter sur des prises partagées, pour qu'une version plus récente puisse prendre la suite sans couper les tours",
    )
    parser.add_argument(
        "--sonde-port",
        type=int,
        default=None,
        help="Avec --releve : démarrer à l'écart sur ce port ; écouter sur les vrais ports à SIGUSR1",
    )
    args = parser.parse_args()
    if args.sonde_port is not None and not args.releve:
        raise SystemExit("--sonde-port demande --releve")
    settings = get_settings()
    if args.fake:
        os.environ["ATELIER_FAKE_HARNESS"] = "1"
    host = args.host or settings.host
    port = args.port or settings.port
    # Refuse non-loopback without auth configured — owner key always created
    if host not in {"127.0.0.1", "localhost", "::1"} and not settings.owner_key_path.is_file():
        raise SystemExit("Refus: host non local sans clé owner")
    # Sans second hôte, pas de second serveur : on ne sert jamais le contenu
    # des applications sous un chemin de l'origine de l'Atelier.
    apps_port = settings.apps_port if (settings.apps_public_url or "").strip() else None
    if args.releve:
        if args.sonde_port is not None:
            # Une version qui en relève une autre ne nettoie pas les « orphelins » : ce sont les applications de l'ancienne.
            os.environ["ATELIER_RELEVE_EN_COURS"] = "1"
        asyncio.run(_servir_en_releve(create_app(), host, port, apps_port, args.sonde_port))
        return
    asyncio.run(_servir(create_app(), host, port, apps_port))


if __name__ == "__main__":
    main()
