"""Un « oui » écrit : ce qui vaut accord, ce qui n'en est pas un.

Une phrase qu'on n'est pas sûr de comprendre ne vaut jamais accord : la
question revient, rien ne part.
"""

from __future__ import annotations

import pytest

from mcp_gateway.atelier.accord_ecrit import TOUS, accord_clair, refus_clair


@pytest.mark.parametrize(
    "texte",
    [
        "oui", "Oui !", "OUI.", "oui oui", "oui, vas-y", "Vas-y", "vasy", "ok", "Ok, vas-y", "d'accord", "d’accord",
        "oui merci", "oui, lance-le", "Lance-le", "je valide", "oui je confirme", "oui c'est bon",
        "ok pour moi", "yes", "go", "Oui, s'il te plaît", "oui tu peux", "fais-le",
        "oui tu peux lancer", "oui ça me convient", "ça me va", "ça marche", "Bien sûr", "oui, allons-y", "ok parfait vas-y",
        "oui ajoute-le", "oui installe", "oui déploie", "oui, je l'autorise", "oui c'est parti", "tu peux lancer",
        "tu peux y aller", "oui tu peux y aller", "oui je veux bien", "je suis d'accord", "oui c'est ça", "oui fais ça",
        "oui absolument", "oui tout à fait", "oui on y va", "oui maintenant", "ah oui", "oui merci beaucoup",
        "j'accepte", "\N{THUMBS UP SIGN}", "oui \N{THUMBS UP SIGN}", "ok \N{THUMBS UP SIGN}\N{EMOJI MODIFIER FITZPATRICK TYPE-4}", "oui \N{WHITE HEAVY CHECK MARK}", "c'est ok", "oui tout de suite",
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
        "ça ne me convient pas", "ça me va pas", "bien sûr que non", "ça marche merci",
        "oui " * 11,
        # Le participe passé demande souvent « est-ce fait ? », même sans point d'interrogation.
        "c'est lancé", "l'agent est lancé", "c'est validé", "c'est confirmé", "validé", "oui c'est lancé", "c'est parti",
        # Un signe qui n'est pas un oui.
        "oui \N{THUMBS DOWN SIGN}", "ok \N{THUMBS DOWN SIGN}", "\N{CROSS MARK} ok", "oui \N{RAISED HAND}", "oui \N{THINKING FACE}", "\N{THUMBS DOWN SIGN}", "\N{THUMBS UP SIGN} merci", "oui :/", "ok :(",
        # « tout » n'y désigne pas les aperçus.
        "tout est ok", "ok tout est bon",
        # Un geste nommé qui n'est pas forcément celui de l'aperçu.
        "lance l'agent", "oui pour l'agent", "ajoute-le", "installe",
        "absolument pas", "oui？", "oui؟", "tu peux", "tu peux lancer autre chose",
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
        ("oui tous les deux", 2), ("oui toutes les deux", 2), ("oui tout le reste", 0), ("oui les deux agents", 0),
    ],
)
def test_un_oui_pour_plusieurs(texte: str, attendu: int) -> None:
    assert accord_clair(texte) == attendu


@pytest.mark.parametrize(
    "texte, attendu",
    [("lance l'agent", 1), ("oui pour l'agent", 1), ("oui les deux agents", 2), ("lance tous les agents", TOUS),
     ("l'agent est lancé", 0), ("lance un autre agent", 0)],
)
def test_l_agent_se_nomme_quand_l_apercu_est_un_lancement(texte: str, attendu: int) -> None:
    assert accord_clair(texte, lancement=True) == attendu


@pytest.mark.parametrize(
    "texte", ["non", "Non merci", "non, pas celui-là", "annule", "annule tout", "stop", "laisse tomber", "surtout pas", "ne lance pas", "\N{THUMBS DOWN SIGN}"]
)
def test_un_refus_clair(texte: str) -> None:
    assert refus_clair(texte) is True and accord_clair(texte) == 0


@pytest.mark.parametrize("texte", ["", "attends", "combien de temps ?", "oui", "plutôt 2", "non ?", "oui mais pas maintenant"])
def test_le_reste_n_est_pas_un_refus(texte: str) -> None:
    assert refus_clair(texte) is False
