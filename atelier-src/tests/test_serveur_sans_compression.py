"""Les WebSockets de l'Atelier partent sans compression.

La compression se fait dans la boucle qui sert toutes les requêtes. Le 24/12,
les gros envois de VS Code l'ont arrêtée jusqu'à neuf secondes, le contrôle de
vie du pod n'a plus eu de réponse, et l'Atelier a été relancé.
"""

from __future__ import annotations

import ast
from pathlib import Path

from mcp_gateway.atelier import app


def test_la_configuration_commune_coupe_la_compression() -> None:
    config = app._configuration(lambda: None, host="127.0.0.1", port=1, lifespan="off")
    assert config.ws_per_message_deflate is False
    assert config.port == 1 and config.lifespan == "off" and config.reload is False


def test_aucun_serveur_n_est_monte_sans_elle() -> None:
    arbre = ast.parse(Path(app.__file__).read_text(encoding="utf-8"))
    appels = [n for n in ast.walk(arbre) if isinstance(n, ast.Call) and ast.unparse(n.func) == "uvicorn.Config"]
    assert len(appels) == 1, "un serveur se configure par `_configuration`, pas par `uvicorn.Config`"
