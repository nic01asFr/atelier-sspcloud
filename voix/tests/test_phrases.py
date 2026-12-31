"""Phrases : la réponse de l'agent, coupée à mesure qu'elle s'écrit en phrases qu'on peut dire."""

from __future__ import annotations

import pytest

from atelier_voix.phrases import Phrases

SUITE = "La suite est à l'écran. Je continue ?"
CODE = "Le code est à l'écran."
TABLEAU = "Le tableau est à l'écran."
LISTE = "La liste est à l'écran."


def dire(*fragments: str, max_dites: int = 10) -> list[str]:
    """Tout ce qui est dit d'une réponse arrivée en ces fragments."""
    phrases = Phrases(max_dites)
    dites = [dite for fragment in fragments for dite in phrases.ajouter(fragment)]
    return dites + phrases.finir()


# --- La fin d'une phrase ---------------------------------------------------------------------------------------------


def test_une_phrase_n_est_rendue_qu_une_fois_sa_fin_sure() -> None:
    phrases = Phrases()
    assert phrases.ajouter("Il fait 3.") == []
    assert phrases.ajouter("5 degrés.") == []
    assert phrases.ajouter(" ") == []
    assert phrases.ajouter("Sortez") == ["Il fait 3.5 degrés."]
    assert phrases.finir() == ["Sortez"]


def test_un_retour_a_la_ligne_finit_la_phrase() -> None:
    assert Phrases().ajouter("Je regarde le plan\n") == ["Je regarde le plan"]


@pytest.mark.parametrize(
    "texte",
    [
        "La cote est de 3.5 m au faîtage.",
        "M. Martin est attendu à midi.",
        "La note est à la p. 12 du dossier.",
        "Des tuiles, des ardoises, etc. et du zinc.",
        "Le relevé est signé J. Martin.",
        "Voyez cf. Annexe deux.",
        "Hum... peut-être demain.",
    ],
)
def test_les_nombres_et_abreviations_ne_coupent_pas(texte: str) -> None:
    assert dire(texte) == [texte]


def test_les_fins_de_phrase() -> None:
    assert dire("C'est fait ! Vraiment ? Oui… La fin, etc. Ensuite « non. » Voilà.") == [
        "C'est fait !",
        "Vraiment ?",
        "Oui…",
        "La fin, etc.",
        "Ensuite « non. »",
        "Voilà.",
    ]


def test_le_guillemet_qui_suit_un_blanc_reste_avec_sa_phrase() -> None:
    assert dire("Il répond « oui. ", "» Puis il part.") == ["Il répond « oui. »", "Puis il part."]


def test_la_premiere_coupe_a_la_virgule_apres_60_caracteres() -> None:
    debut = "Pour commencer par le plus simple, je vais d'abord relire le plan,"
    assert debut.index(",") < 60 <= len(debut) - 1
    assert Phrases().ajouter(f"{debut} puis") == [debut]


def test_pas_de_coupe_a_la_virgule_ensuite() -> None:
    longue = "Puis je passerai aux fenêtres de la façade qui donne sur la cour, et au toit."
    assert dire(f"Bien. {longue}") == ["Bien.", longue]


def test_un_morceau_coupe_a_la_virgule_ne_compte_pas_pour_une_phrase() -> None:
    debut = "Pour commencer par le plus simple, je vais d'abord relire le plan,"
    assert dire(f"{debut} puis mesurer. Deux. Trois. Quatre.", max_dites=3) == [
        debut,
        "puis mesurer.",
        "Deux.",
        "Trois.",
        SUITE,
    ]


def test_une_phrase_sans_fin() -> None:
    texte = ("mur porte fenêtre toit " * 40)[:900]
    phrases = Phrases()
    *dites, derniere = phrases.ajouter(texte)
    assert len(dites) == 3, "le son commence sans attendre la fin"
    assert derniere == SUITE
    assert all(len(dite) < 200 for dite in dites)
    assert " ".join(dites) == texte[: len(" ".join(dites))], "coupé aux espaces, rien de changé"
    assert phrases.finir() == []


def test_un_mot_sans_fin_est_coupe_aussi() -> None:
    assert [len(dite) for dite in dire("a" * 450)] == [200, 200, 50]


# --- Trois phrases ---------------------------------------------------------------------------------------------------


def test_trois_phrases_puis_la_suite_a_l_ecran() -> None:
    phrases = Phrases()
    assert phrases.ajouter("Un. Deux. Trois. Quatre. Cinq.") == ["Un.", "Deux.", "Trois.", SUITE]
    assert phrases.reste
    assert phrases.ajouter(" Six.\n") == []
    assert phrases.finir() == []


@pytest.mark.parametrize(
    "apres",
    [
        "Quatre. Puis",
        "Quatre\n",
        "Q",
        "**Qu",
        "## Q",
        "```\n",
        "> ```\n",
        "| a |",
        "- quatre",
        "1. quatre",
        "- a\n- b\n- c\n- d\n",
    ],
)
def test_la_suite_se_dit_des_que_le_non_dit_est_sur(apres: str) -> None:
    phrases = Phrases()
    assert phrases.ajouter("Un. Deux. Trois.\n") == ["Un.", "Deux.", "Trois."]
    assert phrases.ajouter(apres) == [SUITE], "l'agent écrit encore"
    assert phrases.finir() == []


def test_la_suite_se_dit_des_le_premier_mot_de_la_quatrieme_phrase() -> None:
    phrases = Phrases()
    assert phrases.ajouter("Un. Deux. Trois. ") == ["Un.", "Deux."]
    assert phrases.ajouter("Q") == ["Trois.", SUITE]
    assert phrases.ajouter("uatre. Cinq.") + phrases.finir() == []


@pytest.mark.parametrize("apres", ["__", "![](https://exemple.fr/i.png", "![](https://exemple.fr/i.png)"])
def test_ce_qui_peut_ne_rien_donner_a_dire_n_annonce_pas_de_suite(apres: str) -> None:
    phrases = Phrases()
    assert phrases.ajouter(f"Un. Deux. Trois.\n{apres}") == ["Un.", "Deux.", "Trois."]


@pytest.mark.parametrize("apres", ["```", "[Quatre"])
def test_un_non_dit_qui_n_apparait_qu_a_la_fin_est_annonce_par_finir(apres: str) -> None:
    phrases = Phrases()
    assert phrases.ajouter(f"Un. Deux. Trois.\n{apres}") == ["Un.", "Deux.", "Trois."]
    assert phrases.finir() == [SUITE]


@pytest.mark.parametrize("apres", ["- ", "- **", "* * *"])
def test_une_puce_vide_n_annonce_pas_de_suite(apres: str) -> None:
    assert dire(f"Un. Deux. Trois.\n{apres}", max_dites=3) == ["Un.", "Deux.", "Trois."]


@pytest.mark.parametrize("fin", ["", " ", "\n\n", "\n---\n", "\n**\n"])
def test_la_suite_n_est_annoncee_que_s_il_reste_quelque_chose(fin: str) -> None:
    phrases = Phrases()
    assert phrases.ajouter(f"Un. Deux. Trois.{fin}") + phrases.finir() == ["Un.", "Deux.", "Trois."]
    assert not phrases.reste


@pytest.mark.parametrize(
    "apres", ["Et ceci", "\n```\nx = 1\n```", "\n| a |\n|---|", "\n- un\n- deux", "\n- a\n- b\n- c\n- d"]
)
def test_apres_trois_phrases_plus_rien_que_la_suite(apres: str) -> None:
    assert dire(f"Un. Deux. Trois. {apres}", max_dites=3) == ["Un.", "Deux.", "Trois.", SUITE]


# --- Ce qui ne se lit pas --------------------------------------------------------------------------------------------


def test_ce_qui_ne_se_lit_pas_le_code_une_seule_fois() -> None:
    texte = "Voici le script.\n```python\nprint('a. b')\n\n# rien\n```\nEt un autre :\n~~~\nx = 1\n~~~\nC'est tout."
    assert dire(texte) == ["Voici le script.", CODE, "Et un autre :", "C'est tout."]


@pytest.mark.parametrize(
    "texte",
    [
        "Voici.\n```\nsecret = 1. Fin.\n",
        "Voici.\n````\nx = 1\n```\nTout le reste. Oui.",
        "Voici.\n> ```\n> x = 1\n\nTout le reste.",
    ],
)
def test_un_code_jamais_referme_n_est_pas_lu_et_laisse_du_non_dit(texte: str) -> None:
    phrases = Phrases()
    assert phrases.ajouter(texte) + phrases.finir() == ["Voici.", CODE, SUITE]
    assert phrases.reste


def test_un_code_ouvert_sur_rien_ne_laisse_pas_de_non_dit() -> None:
    assert dire("Voici.\n```\n\n") == ["Voici.", CODE]


def a_tous_les_decoupages(texte: str) -> list[str]:
    """Ce qui est dit, vérifié le même d'un seul tenant, lettre à lettre et coupé en deux partout."""
    attendu = dire(texte)
    assert dire(*texte) == attendu
    for coupe in range(len(texte)):
        assert dire(texte[:coupe], texte[coupe:]) == attendu, f"coupé à {coupe}"
    return attendu


@pytest.mark.parametrize(
    ("texte", "dits"),
    [
        (
            "1. ```bash\n   rm -rf build\n   ```\n2. Relancez ensuite. C'est tout.",
            [CODE, "Relancez ensuite.", "C'est tout."],
        ),
        ("Voici :\n> ```\n> mot_de_passe = 42\n> ```\nC'est tout.", ["Voici :", CODE, "C'est tout."]),
        (">```\n>x = 1. Non.\n>```\nC'est tout.", [CODE, "C'est tout."]),
        ("- > ```\n  > x = 1. Non.\n  > ```\nC'est tout.", [CODE, "C'est tout."]),
        ("## ```\nx = 1. Non.\n```\nC'est tout.", [CODE, "C'est tout."]),
        ("> | mur | 3 |\nC'est tout.", [TABLEAU, "C'est tout."]),
        ("- | mur | 3 |\nC'est tout.", [TABLEAU, "C'est tout."]),
        ("````\nx = 1. Non.\n````\nC'est tout.", [CODE, "C'est tout."]),
        ("````md\n```\ny = 2. Non.\n```\nz = 3. Non.\n````\nC'est tout.", [CODE, "C'est tout."]),
        ("~~~~\n~~~\n````\nx = 1. Non.\n~~~~~  \nC'est tout.", [CODE, "C'est tout."]),
        # Ce qui ne referme pas : du texte après la marque, ou une marque que l'ouverture ne portait pas.
        ("```\n``` non\nx = 1. Non.\n```\nC'est tout.", [CODE, "C'est tout."]),
        ("```\n# ```\n> ```\n- ```\nx = 1. Non.\n```\nC'est tout.", [CODE, "C'est tout."]),
    ],
)
def test_du_code_ou_un_tableau_derriere_une_marque_ne_se_lit_pas(texte: str, dits: list[str]) -> None:
    assert a_tous_les_decoupages(texte) == dits


def test_des_titres_numerotes_ne_font_pas_une_liste() -> None:
    dites = a_tous_les_decoupages("## 1. Pose\n## 2. Toit\n## 3. Murs\n## 4. Cour\n")
    assert dites == ["1. Pose", "2. Toit", "3. Murs", "4. Cour"]


@pytest.mark.parametrize(
    ("ecrit", "dits"),
    [
        ("## 1. Pose. Ensuite\n", ["1. Pose.", "Ensuite"]),
        ("### 1.2. Pose\n", ["1.2. Pose"]),
        ("## **1.** Pose\n", ["1. Pose"]),
        ("**1. Pose**\n", ["1. Pose"]),
        ("Il en reste 3. Puis deux.", ["Il en reste 3.", "Puis deux."]),
    ],
)
def test_un_nombre_seul_en_tete_ne_finit_rien(ecrit: str, dits: list[str]) -> None:
    assert a_tous_les_decoupages(ecrit) == dits


def test_du_code_en_ligne_en_tete_de_ligne_se_dit_sans_attendre() -> None:
    phrases = Phrases()
    assert phrases.ajouter("```mon_outil``` est prêt. Ensuite") == ["mon_outil est prêt."]


def test_ce_qui_ne_se_lit_pas_le_tableau() -> None:
    texte = "Les cotes :\n| mur | hauteur |\n|---|---|\n| nord | 3 m. |\nVoilà.\n\n| a |\n"
    assert dire(texte) == ["Les cotes :", TABLEAU, "Voilà."]


def test_ce_qui_ne_se_lit_pas_une_liste_de_plus_de_trois_points() -> None:
    texte = (
        "Il reste :\n- le toit.\n- les murs.\n\n- la porte.\n  en bois.\n"
        "- les volets.\n  peints.\n5. la cour.\nVoilà."
    )
    assert dire(texte) == ["Il reste :", LISTE, "Voilà."]


def test_une_liste_de_trois_points_est_dite_sans_ses_puces() -> None:
    texte = "Il reste :\n1. le toit\n2) les murs\n\n* la porte\n  en bois\nVoilà."
    assert dire(texte) == ["Il reste :", "le toit", "les murs", "la porte en bois", "Voilà."]


def test_une_liste_courte_en_fin_de_reponse_est_dite() -> None:
    assert dire("- le toit\n+ les murs") == ["le toit", "les murs"]


@pytest.mark.parametrize(
    ("ecrit", "dit"),
    [
        ("Voyez [la fiche du toit](https://exemple.fr/a_(1).html) ce soir.", "Voyez la fiche du toit ce soir."),
        ("Voyez [le plan. Tout y est](plan.pdf).", "Voyez le plan."),
        ("La page est sur https://exemple.fr/a.b?c=1.", "La page est sur le lien à l'écran."),
        ("La page (www.exemple.fr/x) répond.", "La page (le lien à l'écran) répond."),
        ("Ouvrez <https://exemple.fr>.", "Ouvrez le lien à l'écran."),
        ("Voici ![la façade](https://exemple.fr/i.png).", "Voici la façade."),
    ],
)
def test_ce_qui_ne_se_lit_pas_une_adresse(ecrit: str, dit: str) -> None:
    assert dire(ecrit)[0] == dit


@pytest.mark.parametrize(
    ("ecrit", "dits"),
    [
        ("## Le **toit**\n", ["Le toit"]),
        ("> Une *citation* très _nette_.", ["Une citation très nette."]),
        ("Lancez `mon_outil` puis __attendez__.", ["Lancez mon_outil puis attendez."]),
        ("**Important.** La suite ~~ancienne~~ neuve.", ["Important.", "La suite ancienne neuve."]),
        ("On a 2 * 3 = 6 baies.", ["On a 2 * 3 = 6 baies."]),
        ("#1 des priorités.", ["#1 des priorités."]),
        ("-5 degrés ce matin.", ["-5 degrés ce matin."]),
        ("1789 fut une année.", ["1789 fut une année."]),
    ],
)
def test_le_markdown_est_nettoye_et_le_texte_reste(ecrit: str, dits: list[str]) -> None:
    assert dire(ecrit) == dits


@pytest.mark.parametrize(
    "texte",
    [
        "Voir www.exemple.fr[sic oui] ici. Oui",
        "Voir https://exemple.fr/[n. 2] ici. Oui.",
        "Voir <https://exemple.fr/[x> " + "mot " * 60,
    ],
)
def test_un_crochet_colle_a_une_adresse_se_lit_pareil_en_fragments(texte: str) -> None:
    assert dire(*texte) == dire(texte)


def test_la_coupe_a_200_ne_partage_pas_l_annonce_d_une_adresse() -> None:
    avant = ("mot " * 48).strip()
    assert dire(f"{avant} https://exemple.fr/a fin") == [avant, "le lien à l'écran fin"]


def test_les_blancs_en_tete_de_ligne_ne_changent_pas_la_coupe() -> None:
    texte = "-  " + "x" * 250
    assert dire(*texte) == dire(texte) == ["x" * 200, "x" * 50]


# --- Un point sans fin -----------------------------------------------------------------------------------------------

LONG = ("mur porte fenêtre toit " * 12).strip()  # plus de 200 caractères, sans aucun signe


@pytest.mark.parametrize(
    ("debut", "avant"),
    [
        ("- ", []),
        ("1. ", []),
        ("> - ", []),
        ("- un\n- deux\n- ", ["un", "deux"]),
        ("- un\n  ", []),
    ],
)
def test_un_point_trop_long_se_dit_sans_attendre_sa_fin(debut: str, avant: list[str]) -> None:
    dites = Phrases(10).ajouter(debut + LONG)
    assert dites[: len(avant)] == avant
    premiere = dites[len(avant)]
    assert len(premiere) < 200
    assert premiere.endswith(("mur", "porte", "fenêtre", "toit"))


@pytest.mark.parametrize(
    "texte",
    [
        f"- {LONG}\n  et la fin.\nVoilà.",
        f"- un\n- {LONG}.\n- trois\n- quatre\nVoilà.",
        f"- un\n  {LONG}\n- deux\n\n  encore.\nVoilà.",
    ],
)
def test_un_point_trop_long_se_coupe_pareil_a_tous_les_decoupages(texte: str) -> None:
    assert a_tous_les_decoupages(texte)


def test_apres_un_point_trop_long_rien_ne_se_perd() -> None:
    dites = dire(f"- {LONG}\n  et la fin.\n- deux\nVoilà.")
    assert " ".join(dites) == f"{LONG} et la fin. deux Voilà."


def test_apres_un_point_trop_long_la_liste_reste_comptee() -> None:
    dites = dire(f"- {LONG}\n- deux\n- trois\n- quatre\nVoilà.")
    assert dites[-2:] == [LISTE, "Voilà."]
    assert "deux" not in dites


# --- Une longue énumération dans une phrase --------------------------------------------------------------------------

DORMANTS = (
    "D'après la carte de 23 h 19, vingt et un projets sont dormants : « carnet-de-bord », « herbier », « herbier-photo », "
    "« lecteur-de-notices », « plans-de-jardin », « catalogue-des-outils-en-bois », « petit-atlas », "
    "« releve-meteo », « boite-a-sons ». Je peux vous donner le détail d'un projet."
)


def test_une_longue_enumeration_s_arrete_a_trois() -> None:
    """Relevé à la voix : vingt et un noms lus, jusqu'à ce que la personne coupe."""
    assert " ".join(dire(DORMANTS)) == (
        "D'après la carte de 23 h 19, vingt et un projets sont dormants : « carnet-de-bord », « herbier », "
        "« herbier-photo », et d'autres. La liste est à l'écran. Je peux vous donner le détail d'un projet."
    )


def test_une_enumeration_sans_deux_points_s_arrete_aussi() -> None:
    assert dire("Je vois atlas, grist, le toit, la cour, le puits, la cave et le mur. Lequel ?") == [
        "Je vois atlas, grist, le toit, et d'autres.",
        LISTE,
        "Lequel ?",
    ]


@pytest.mark.parametrize(
    "texte",
    [
        "J'ai corrigé le toit, relancé les tests, poussé la branche, prévenu Paul, fermé la cour, et la mise en ligne a échoué.",
        "Demain, à 10 heures, à Lyon, salle B, avec Paul, vous avez rendez-vous.",
        "Ouvrez le panneau, cliquez sur Réglages, choisissez Voix, activez le micro, enregistrez, puis rechargez la page.",
        "Oui, bien sûr, monsieur, sans problème, dès demain, je relance le toit.",
        "Les mesures du mois : 12, 15, 18, 20, 22, 25.",
        "Il y a cinq pièces : la cour, le puits, la cave, le mur et le toit.",
        "Deux sont actifs : « Verger » (12 conversations, une décision, un plan, une note, deux essais) et « Cour ».",
        "Le toit, posé hier, tient ; la cour, elle, attend ; le mur, enfin, est fini.",
        "Le toit est posé, la cour est balayée, le puits est couvert, et il reste, je crois, deux jours, si tout va bien.",
        "Le relevé compte 3,5 m, 4,2 m, 5,1 m et 6 m.",
    ],
)
def test_une_enumeration_courte_se_dit_en_entier(texte: str) -> None:
    assert " ".join(dire(texte)) == texte


def test_une_enumeration_dont_plus_de_trois_noms_sont_deja_dits_s_arrete_la() -> None:
    texte = "Voici les projets que je trouve dans la carte de ce soir : un, deux, trois, quatre, cinq, six, sept. Voilà."
    dites = dire(*texte)
    assert dites == dire(texte)
    assert dites[-2:] == [LISTE, "Voilà."]
    assert "sept" not in " ".join(dites)


@pytest.mark.parametrize("texte", [DORMANTS, "Je vois " + "« un nom assez long pour compter », " * 9 + "et la fin. Voilà."])
def test_une_enumeration_se_coupe_pareil_a_tous_les_decoupages(texte: str) -> None:
    attendu = dire(texte)
    assert dire(*texte) == attendu
    for coupe in range(len(texte)):
        assert dire(texte[:coupe], texte[coupe:]) == attendu, f"coupé à {coupe}"


@pytest.mark.parametrize(
    ("texte", "suite"),
    [
        ("a1, a2, a3, a4, a5, a6 et a7, mais seul a2 est urgent : il fuit.", ["mais seul a2 est urgent : il fuit."]),
        ("a1, a2, a3, a4, a5, et a6 a échoué.", ["et a6 a échoué."]),
        ("a1, a2, a3, a4, a5, a6 ; actifs : le toit et le mur.", ["actifs : le toit et le mur."]),
        ("a1, a2, a3, a4, a5, a6 et le bloc B. Lequel voulez-vous ?", ["Lequel voulez-vous ?"]),
        ("a1, a2, a3, a4, a5, A et B. Lequel voulez-vous ?", ["Lequel voulez-vous ?"]),
        ("a1, a2, a3, a4, a5, a6 et a7. atlas est en panne.", ["atlas est en panne."]),
        ("a1, a2, a3, « a, b. c », **a5**, `a6` (12 h, une note), a7. Voilà.", ["Voilà."]),
        ("a1, a2, a3, a4, a5, a6 : les voici.", ["a6 : les voici."]),
    ],
)
def test_apres_une_longue_enumeration_seuls_des_noms_sont_tus(texte: str, suite: list[str]) -> None:
    texte = "Je vois " + texte
    attendu = ["Je vois a1, a2, a3, et d'autres.", LISTE, *suite]
    assert dire(texte) == dire(*texte) == attendu
    for coupe in range(len(texte)):
        assert dire(texte[:coupe], texte[coupe:]) == attendu, f"coupé à {coupe}"


def test_une_enumeration_ne_deborde_pas_sur_la_ligne_suivante() -> None:
    dites = dire("Je vois a1, a2, a3, a4, a5, a6, a7\nEt voilà.")
    assert dites == ["Je vois a1, a2, a3, et d'autres.", LISTE, "Et voilà."]


# --- Les fragments ---------------------------------------------------------------------------------------------------

MELANGE = (
    "## Bilan\nLe toit est posé. Voyez [la fiche. Ici](https://exemple.fr/f.html) ou https://exemple.fr/x.y.\n"
    "```\na. b\n```\n| a | b |\n- un 3.5\n- deux\n\nM. Martin dit « oui. » Et "
    + "puis encore des mots sans aucun signe " * 8
)


def test_le_decoupage_ne_depend_pas_des_fragments() -> None:
    attendu = dire(MELANGE, max_dites=20)
    assert CODE in attendu and TABLEAU in attendu and len(attendu) > 8
    assert dire(*MELANGE, max_dites=20) == attendu
    for coupe in range(len(MELANGE)):
        assert dire(MELANGE[:coupe], MELANGE[coupe:], max_dites=20) == attendu, f"coupé à {coupe}"


@pytest.mark.parametrize(
    ("ecrit", "dit"),
    [
        ("Fait \u2705 \U0001f389.\n", ["Fait."]),
        ("Voilà \U0001f44d\U0001f3fd, c'est posé \u26a0\ufe0f.\n", ["Voilà, c'est posé."]),
        ("\u2605 L'équipe \U0001f469\u200d\U0001f527 est là 1\ufe0f\u20e3 fois.\n", ["L'équipe est là 1 fois."]),
        ("\U0001f389\U0001f389\n", []),
        ("<details>\n<summary>Voir le détail</summary>\n</details>\n", ["Voir le détail"]),
        ("Le <b>toit</b> est<br/>posé.\n", ["Le toit est posé."]),
        ('<a href="https://exemple.org">Le plan</a> est joint.\n', ["Le plan est joint."]),
    ],
)
def test_ni_symboles_ni_balises(ecrit: str, dit: list[str]) -> None:
    reponse = Phrases()
    assert reponse.ajouter(ecrit) + reponse.finir() == dit


@pytest.mark.parametrize(
    "ecrit",
    [
        "Si a < b et b > c, alors a < c.",
        "Il fait 20 °C, soit 12 % à 3 €, évidemment à côté.",
        "Remplacez <nom> par le vôtre.",
        "La balise `<br>` est seule → voir .env ailleurs.",
    ],
)
def test_ce_qui_se_lit_reste(ecrit: str) -> None:
    reponse = Phrases()
    assert reponse.ajouter(ecrit + "\n") + reponse.finir() == [ecrit.replace("`", "")]
