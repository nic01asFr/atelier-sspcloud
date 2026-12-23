"""numpy sans grandes pages : réglé pour l'Atelier et tout ce qu'il lance."""

from __future__ import annotations

import os

import pytest

from mcp_gateway.atelier.app import regler_numpy

CLE = "NUMPY_MADVISE_HUGEPAGE"


@pytest.mark.parametrize(("pose", "attendu"), [(None, "0"), ("1", "1")])
def test_les_grandes_pages_sont_coupees_sauf_choix_contraire(
    monkeypatch: pytest.MonkeyPatch, pose: str | None, attendu: str
) -> None:
    monkeypatch.setenv(CLE, "x")  # rend la valeur d'origine à la fin du test
    if pose is None:
        monkeypatch.delenv(CLE)
    else:
        monkeypatch.setenv(CLE, pose)
    regler_numpy()
    assert os.environ[CLE] == attendu
