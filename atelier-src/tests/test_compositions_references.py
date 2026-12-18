"""La grammaire des références `${…}` d'une composition.

Un seul analyseur sert à résoudre une valeur à l'exécution et à contrôler une
définition à l'enregistrement. Ces épreuves fixent ce qu'il comprend, et surtout
ce qu'il refuse : une référence qui ne mène nulle part est une erreur qui nomme
la référence, jamais une valeur vide qui laisse l'étape suivante travailler à
vide.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from mcp_gateway.compositions.refs import (
    ReferenceIntrouvable,
    ReferenceInvalide,
    analyser,
    references_de,
    resolve_value,
)


def resoudre(valeur, entrees=None, etapes=None, scope=None):
    return resolve_value(valeur, entrees or {}, etapes or {}, scope)


# ── Entrées et résultats d'étape ───────────────────────────────────────────


def test_une_entree_simple() -> None:
    assert resoudre("${input.commune}", {"commune": "Lille"}) == "Lille"


def test_une_entree_imbriquee() -> None:
    assert resoudre("${input.zone.nom}", {"zone": {"nom": "Nord"}}) == "Nord"


def test_le_resultat_d_une_etape() -> None:
    etapes = {"chercher": {"structured": {"id": 42}, "text": "ok"}}
    assert resoudre("${chercher.structured.id}", etapes=etapes) == 42


def test_le_prefixe_step_reste_accepte() -> None:
    etapes = {"chercher": {"text": "ok"}}
    assert resoudre("${step_chercher.text}", etapes=etapes) == "ok"


def test_un_identifiant_d_etape_qui_commence_par_step() -> None:
    etapes = {"step_1": {"text": "un"}}
    assert resoudre("${step_1.text}", etapes=etapes) == "un"


def test_une_image_produite_par_une_etape() -> None:
    etapes = {"carte": {"image": "iVBOR…", "image_type": "image/png"}}
    assert resoudre("${carte.image}", etapes=etapes) == "iVBOR…"
    assert resoudre("${carte.image_type}", etapes=etapes) == "image/png"


# ── Type conservé, texte converti ──────────────────────────────────────────


@pytest.mark.parametrize("valeur", [3, 2.5, True, False, ["a", "b"], {"k": 1}])
def test_une_reference_qui_occupe_toute_la_valeur_garde_son_type(valeur) -> None:
    assert resoudre("${input.x}", {"x": valeur}) == valeur


def test_dans_un_texte_la_reference_devient_du_texte() -> None:
    entrees = {"n": 3, "liste": [1, 2], "rien": None, "t": "a"}
    assert resoudre("n=${input.n} l=${input.liste} r=[${input.rien}] t=${input.t}", entrees) == (
        "n=3 l=[1, 2] r=[] t=a"
    )


def test_un_null_present_est_une_valeur_pas_une_absence() -> None:
    assert resoudre("${input.x}", {"x": None}) is None


# ── Listes : index et jokers ───────────────────────────────────────────────


def test_un_index_avec_point() -> None:
    assert resoudre("${input.l.1}", {"l": ["a", "b"]}) == "b"


def test_un_index_entre_crochets() -> None:
    assert resoudre("${input.l[0]}", {"l": ["a", "b"]}) == "a"


def test_des_index_enchaines() -> None:
    assert resoudre("${input.m[0][1]}", {"m": [["a", "b"], ["c", "d"]]}) == "b"


def test_un_index_hors_de_la_liste_est_une_erreur() -> None:
    with pytest.raises(ReferenceIntrouvable, match=r"\$\{input\.l\[5\]\}"):
        resoudre("${input.l[5]}", {"l": ["a"]})


def test_un_second_index_hors_liste_ne_renvoie_pas_le_premier() -> None:
    with pytest.raises(ReferenceIntrouvable):
        resoudre("${input.m[0][9]}", {"m": [["a", "b"]]})


def test_un_joker_releve_chaque_element() -> None:
    entrees = {"gens": [{"nom": "A"}, {"nom": "B"}]}
    assert resoudre("${input.gens[*].nom}", entrees) == ["A", "B"]


def test_un_joker_seul_rend_la_liste() -> None:
    assert resoudre("${input.l[*]}", {"l": [1, 2]}) == [1, 2]


def test_deux_jokers_aplatissent_d_un_niveau() -> None:
    entrees = {"g": [{"t": [{"v": 1}, {"v": 2}]}, {"t": [{"v": 3}]}]}
    assert resoudre("${input.g[*].t[*].v}", entrees) == [1, 2, 3]


def test_un_joker_sur_autre_chose_qu_une_liste_est_une_erreur() -> None:
    with pytest.raises(ReferenceIntrouvable, match="liste"):
        resoudre("${input.x[*]}", {"x": {"a": 1}})


def test_un_element_sans_la_cle_demandee_nomme_sa_position() -> None:
    entrees = {"gens": [{"nom": "A"}, {"age": 3}]}
    with pytest.raises(ReferenceIntrouvable, match=r"\[1\]"):
        resoudre("${input.gens[*].nom}", entrees)


# ── Absence : l'erreur nomme la référence ──────────────────────────────────


def test_une_entree_absente_est_une_erreur_qui_nomme_la_reference() -> None:
    with pytest.raises(ReferenceIntrouvable, match=r"\$\{input\.commune\}"):
        resoudre("${input.commune}", {})


def test_une_etape_sans_resultat_est_une_erreur_qui_nomme_l_etape() -> None:
    with pytest.raises(ReferenceIntrouvable, match="chercher"):
        resoudre("${chercher.text}", etapes={})


def test_une_absence_dans_un_texte_est_aussi_une_erreur() -> None:
    with pytest.raises(ReferenceIntrouvable):
        resoudre("bonjour ${input.nom}", {})


# ── Valeur de repli ────────────────────────────────────────────────────────


def test_le_repli_remplace_une_reference_absente() -> None:
    assert resoudre("${input.n ?? 5}", {}) == 5


def test_le_repli_remplace_un_null() -> None:
    assert resoudre("${input.n ?? 5}", {"n": None}) == 5


def test_le_repli_ne_sert_pas_quand_la_valeur_existe() -> None:
    assert resoudre("${input.n ?? 5}", {"n": 8}) == 8


@pytest.mark.parametrize(
    ("texte", "attendu"),
    [("5", 5), ('"nord"', "nord"), ("true", True), ("null", None), ("[]", []), ("brut", "brut")],
)
def test_le_repli_est_un_litteral_json_ou_un_texte_brut(texte: str, attendu) -> None:
    assert resoudre("${input.x ?? " + texte + "}", {}) == attendu


# ── Échappement, espaces, structures ───────────────────────────────────────


def test_un_dollar_double_donne_une_reference_litterale() -> None:
    assert resoudre("prix: $${input.x}", {"x": 1}) == "prix: ${input.x}"


def test_les_espaces_autour_de_la_reference_sont_toleres() -> None:
    assert resoudre("${ input.x }", {"x": 1}) == 1


def test_les_references_sont_resolues_dans_les_structures() -> None:
    valeur = {"a": ["${input.x}", {"b": "${input.y}"}], "c": 7, "d": None}
    assert resoudre(valeur, {"x": 1, "y": "z"}) == {"a": [1, {"b": "z"}], "c": 7, "d": None}


# ── Variables : _now, _item, _index, _parent, _root ────────────────────────


def test_now_rend_l_heure_en_iso_utc() -> None:
    brut = resoudre("${_now}")
    assert datetime.fromisoformat(brut).tzinfo is not None


def test_now_peut_etre_fige_pour_les_tests() -> None:
    assert resoudre("${_now}", scope={"_now": "2026-12-18T10:00:00+00:00"}) == (
        "2026-12-18T10:00:00+00:00"
    )


def test_item_et_index_viennent_du_scope() -> None:
    scope = {"_item": {"url": "u"}, "_index": 2}
    assert resoudre("${_item.url}", scope=scope) == "u"
    assert resoudre("${_index}", scope=scope) == 2


def test_parent_et_root_viennent_du_scope() -> None:
    scope = {"_parent": ["x"], "_root": {"k": 1}}
    assert resoudre("${_parent[0]}", scope=scope) == "x"
    assert resoudre("${_root.k}", scope=scope) == 1


def test_item_hors_d_une_boucle_est_une_erreur_claire() -> None:
    with pytest.raises(ReferenceIntrouvable, match="_item"):
        resoudre("${_item}")


# ── Syntaxe refusée ────────────────────────────────────────────────────────


@pytest.mark.parametrize("brut", ["", "input..x", "input.x[", "input.x[a]", ".x", "1abc", "input.x[*"])
def test_une_syntaxe_invalide_est_refusee(brut: str) -> None:
    with pytest.raises(ReferenceInvalide):
        analyser(brut)


def test_une_syntaxe_invalide_est_refusee_aussi_a_l_execution() -> None:
    with pytest.raises(ReferenceInvalide):
        resoudre("${input..x}")


# ── Les valeurs qui ne sont pas du texte passent telles quelles ────────────


@pytest.mark.parametrize("valeur", [0, 1.5, True, None])
def test_une_valeur_sans_reference_est_inchangee(valeur) -> None:
    assert resoudre(valeur) == valeur


# ── Analyse : la même grammaire sert à contrôler une définition ────────────


def test_references_de_releve_celles_des_structures_imbriquees() -> None:
    valeur = {"a": "${input.x}", "b": ["${chercher.structured.id}", {"c": "t ${input.y ?? 1}"}]}
    trouvees = references_de(valeur)
    assert sorted((r.racine, r.nom) for r in trouvees) == [
        ("etape", "chercher"),
        ("input", "input"),
        ("input", "input"),
    ]


def test_references_de_ignore_les_references_echappees() -> None:
    assert references_de("$${input.x}") == []


def test_analyser_decrit_une_reference() -> None:
    ref = analyser("chercher.liste[*].id ?? 0")
    assert (ref.racine, ref.nom) == ("etape", "chercher")
    assert ref.a_repli and ref.repli == 0
    assert ref.chemin[0] == "liste"
    assert ref.chemin[-1] == "id"
