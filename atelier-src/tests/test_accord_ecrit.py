"""Un « oui » écrit : ce qui vaut accord, ce qui n'en est pas un.

Une phrase qu'on n'est pas sûr de comprendre ne vaut jamais accord : la
question revient, rien ne part.
"""

from __future__ import annotations

import pytest

from mcp_gateway.atelier.accord_ecrit import TOUS, accord_clair


@pytest.mark.parametrize(
    "texte",
    [
        "oui", "Oui !", "OUI.", "oui oui", "oui, vas-y", "Vas-y", "vasy", "ok", "Ok, vas-y", "d'accord", "d’accord",
        "oui merci", "oui, lance-le", "Lance-le", "Lance l'agent", "je valide", "oui je confirme", "oui c'est bon",
        "ok pour moi", "yes", "go", "Oui, s'il te plaît", "oui tu peux", "fais-le",
        "oui tu peux lancer", "oui ça me convient", "ça me va", "ça marche", "Bien sûr", "oui, allons-y", "ok parfait vas-y",
    ],
)
def test_un_oui_clair(texte: str) -> None:
    assert accord_clair(texte) == 1


@pytest.mark.parametrize(
    "texte",
    [
        "", "attends", "non", "stop", "annule", "oui mais pas maintenant", "Oui\nmais attends", "oui et non", "oui ?",
        "tu en penses quoi ?", "ok et combien de temps", "ok merci", "d'accord merci", "merci", "c'est bon",
        "c'est bon merci", "parfait", "oui, mais sans la toiture", "oui pour Lyon", "oui 2",
        "oui, en mode plan", "oui demain", "oui j'ai vu", "ok je regarde", "ne lance pas", "non lance pas",
        "lance plutôt l'autre", "pas d'accord", "je ne valide pas", "surtout pas", "si tu veux", "peut-être",
        "ça ne me convient pas", "ça me va pas", "bien sûr que non", "tu peux lancer autre chose", "ça marche merci",
        "oui " * 9,
    ],
)
def test_le_reste_n_est_pas_un_accord(texte: str) -> None:
    assert accord_clair(texte) == 0


@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("oui les deux", 2), ("ok pour les deux", 2), ("lance les trois", 3), ("oui aux 2", 2), ("oui tous", TOUS),
        ("lance tout", TOUS), ("oui à toutes", TOUS), ("oui les deux mais pas ce soir", 0), ("les deux", 0),
        ("tous", 0), ("oui les deux ou les trois", 0), ("oui les deux les trois", 0), ("lance les deux premiers", 0),
    ],
)
def test_un_oui_pour_plusieurs(texte: str, attendu: int) -> None:
    assert accord_clair(texte) == attendu
