"""À l'arrêt, les tours en cours finissent (au plus un délai) avant l'extinction."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from mcp_gateway.atelier.drain import attendre_les_tours, sessions_en_tour


class _Magasin:
    def __init__(self, ids: list[str]) -> None:
        self.ids = ids

    def list_sessions(self, slug=None, *, include_archived=False):  # noqa: ANN001, ANN201
        return [SimpleNamespace(session_id=i) for i in self.ids]


class _Harnais:
    def __init__(self, travaillent: dict[str, int]) -> None:
        self.reste = dict(travaillent)  # id -> nombre d'interrogations avant la fin

    def tour_en_cours(self, sid: str) -> bool:
        n = self.reste.get(sid, 0)
        if n <= 0:
            return False
        self.reste[sid] = n - 1
        return True


def test_rien_a_attendre_rend_tout_de_suite() -> None:
    bilan = asyncio.run(attendre_les_tours(_Harnais({}), _Magasin(["a"]), 5, pas_s=0.01))
    assert bilan["au_depart"] == 0 and bilan["coupes"] == 0


def test_un_tour_qui_finit_dans_le_delai_n_est_pas_coupe() -> None:
    bilan = asyncio.run(attendre_les_tours(_Harnais({"a": 4}), _Magasin(["a", "b"]), 5, pas_s=0.01))
    assert bilan["au_depart"] == 1
    assert bilan["coupes"] == 0


def test_un_tour_trop_long_est_coupe_apres_le_delai() -> None:
    t = [0.0]

    def horloge() -> float:
        t[0] += 1.0
        return t[0]

    bilan = asyncio.run(
        attendre_les_tours(_Harnais({"a": 10**6}), _Magasin(["a"]), 5, pas_s=0, horloge=horloge)
    )
    assert bilan["coupes"] == 1
    assert bilan["sessions_coupees"] == ["a"]


def test_une_fiche_illisible_ne_bloque_pas_l_arret() -> None:
    class Casse:
        def list_sessions(self, *a, **k):  # noqa: ANN002, ANN003, ANN201
            raise ValueError("boum")

    assert sessions_en_tour(_Harnais({"a": 3}), Casse()) == []
