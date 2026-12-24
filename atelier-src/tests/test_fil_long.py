"""Une longue conversation ne doit pas arrêter l'Atelier.

Le 24/12, l'Atelier du pod est tombé : la page redemandait un fil de 60 Mo, et
chaque demande relisait tout le fichier puis le passait d'un bloc au filtre des
secrets. Mesuré sur ce fil : 27 Mo de résultats d'outils, dont un `Read` de
11 Mo, et leur double exact (`tool_use_result`), que rien ne lit.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_gateway.atelier import journal
from mcp_gateway.atelier.journal import LectureDuFil, TEXTE_MAX_RESULTAT


def _resultat(contenu: object, uuid: str = "r1", **reste: object) -> str:
    return json.dumps(
        {
            "type": "user",
            "uuid": uuid,
            "timestamp": "10:00",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": contenu}]},
            **reste,
        },
        ensure_ascii=False,
    )


def _dit(texte: str, uuid: str) -> str:
    return json.dumps(
        {
            "type": "user",
            "uuid": uuid,
            "timestamp": "10:01",
            "message": {"role": "user", "content": [{"type": "text", "text": texte}]},
        },
        ensure_ascii=False,
    )


def _ecrire(chemin: Path, *lignes: str) -> Path:
    chemin.write_text("".join(ligne + "\n" for ligne in lignes), encoding="utf-8", newline="\n")
    return chemin


def _entrees(texte: str) -> list[dict]:
    return [json.loads(ligne) for ligne in texte.split("\n") if ligne]


def _textes(texte: str) -> list[str]:
    return [b["text"] for e in _entrees(texte) for b in e["message"]["content"] if b["type"] == "text"]


def test_le_double_du_resultat_ne_part_pas_avec_le_fil(tmp_path: Path) -> None:
    reg = _ecrire(
        tmp_path / "a.jsonl",
        _resultat("court", tool_use_result={"file": "x" * 5000}, toolUseResult="y" * 5000, wire_tool_inputs="z" * 5000),
    )
    rendu = LectureDuFil().texte([reg])
    assert len(rendu) < 1000
    assert _entrees(rendu)[0]["message"]["content"][0]["content"] == "court"


@pytest.mark.parametrize("en_blocs", [False, True])
def test_un_resultat_enorme_est_coupe_et_le_dit(tmp_path: Path, en_blocs: bool) -> None:
    long = "a" * (TEXTE_MAX_RESULTAT + 50_000)
    reg = _ecrire(tmp_path / "a.jsonl", _resultat([{"type": "text", "text": long}] if en_blocs else long))
    contenu = _entrees(LectureDuFil().texte([reg]))[0]["message"]["content"][0]["content"]
    texte = contenu[0]["text"] if en_blocs else contenu
    assert texte.startswith("a" * 1000)
    assert len(texte) < TEXTE_MAX_RESULTAT + 200
    assert "non affichés" in texte


def test_les_octets_d_une_image_ne_partent_pas_mais_l_image_reste_dite(tmp_path: Path) -> None:
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "A" * 90_000}}
    reg = _ecrire(tmp_path / "a.jsonl", _resultat([{"type": "text", "text": "vue"}, image]))
    blocs = _entrees(LectureDuFil().texte([reg]))[0]["message"]["content"][0]["content"]
    assert blocs[0]["text"] == "vue"
    assert blocs[1]["type"] == "image" and blocs[1]["source"]["media_type"] == "image/png"
    assert blocs[1]["source"]["data"] == ""


def test_ce_que_dit_la_personne_n_est_jamais_coupe(tmp_path: Path) -> None:
    long = "b" * (TEXTE_MAX_RESULTAT * 2)
    reg = _ecrire(tmp_path / "a.jsonl", _dit(long, "u1"))
    assert _textes(LectureDuFil().texte([reg])) == [long]


def test_un_secret_a_cheval_sur_la_coupe_ne_sort_pas_a_moitie(tmp_path: Path) -> None:
    secret = "valeur-tres-secrete-" + "s" * 60
    for debut in (TEXTE_MAX_RESULTAT - 10, TEXTE_MAX_RESULTAT - 70, TEXTE_MAX_RESULTAT + 4096 - 10):
        reg = _ecrire(tmp_path / f"{debut}.jsonl", _resultat("a" * debut + secret + "c" * 9000))
        rendu = LectureDuFil(filtrer=lambda t: t.replace(secret, "<secret>")).texte([reg])
        assert "valeur-tres" not in rendu


def test_seule_la_suite_est_relue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reg = _ecrire(tmp_path / "a.jsonl", *[_dit(f"mot {i}", f"u{i}") for i in range(50)])
    lecture = LectureDuFil()
    lecture.texte([reg])

    lues: list[str] = []
    vraie = journal._entree_montree
    monkeypatch.setattr(journal, "_entree_montree", lambda ligne, **k: (lues.append(ligne), vraie(ligne, **k))[1])
    assert len(_textes(lecture.texte([reg]))) == 50
    assert lues == []

    with reg.open("a", encoding="utf-8", newline="\n") as f:
        f.write(_dit("la suite", "u50") + "\n")
    assert _textes(lecture.texte([reg]))[-1] == "la suite"
    assert len(lues) == 1


def test_une_ligne_en_cours_d_ecriture_attend_d_etre_finie(tmp_path: Path) -> None:
    reg = _ecrire(tmp_path / "a.jsonl", _dit("un", "u1"))
    lecture = LectureDuFil()
    lecture.texte([reg])
    ligne = _dit("deux é", "u2").encode("utf-8")
    with reg.open("ab") as f:
        f.write(ligne[:-8])
    assert _textes(lecture.texte([reg])) == ["un"]
    with reg.open("ab") as f:
        f.write(ligne[-8:] + b"\n")
    assert _textes(lecture.texte([reg])) == ["un", "deux é"]


def test_une_derniere_ligne_sans_retour_se_lit_quand_meme(tmp_path: Path) -> None:
    reg = tmp_path / "a.jsonl"
    reg.write_text(_dit("un", "u1") + "\n" + _dit("deux", "u2"), encoding="utf-8", newline="\n")
    lecture = LectureDuFil()
    assert _textes(lecture.texte([reg])) == ["un", "deux"]
    assert _textes(lecture.texte([reg])) == ["un", "deux"]


def test_un_journal_reecrit_est_relu_depuis_le_debut(tmp_path: Path) -> None:
    """« Reprendre ici » coupe le journal, qui peut ensuite redevenir plus long qu'avant."""
    reg = _ecrire(tmp_path / "a.jsonl", _dit("un", "u1"), _dit("abandonné", "u2"))
    lecture = LectureDuFil()
    lecture.texte([reg])
    _ecrire(reg, _dit("un", "u1"), _dit("une autre suite", "u3"), _dit("et encore", "u4"))
    assert _textes(lecture.texte([reg])) == ["un", "une autre suite", "et encore"]
    _ecrire(reg, _dit("un", "u1"))
    assert _textes(lecture.texte([reg])) == ["un"]
    reg.unlink()
    assert lecture.texte([reg]) == ""


def test_la_memoire_gardee_est_bornee(tmp_path: Path) -> None:
    lecture = LectureDuFil(fichiers_max=3)
    for i in range(6):
        lecture.texte([_ecrire(tmp_path / f"{i}.jsonl", _dit(str(i), f"u{i}"))])
    assert len(lecture._gardes) == 3
    assert _textes(lecture.texte([tmp_path / "0.jsonl"])) == ["0"]
