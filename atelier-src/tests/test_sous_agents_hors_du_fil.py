"""Ce que dit un sous-agent n'est pas dit par l'agent qui l'a appelé.

Claude Code mêle à son flux les lignes de ses sous-agents, marquées de l'appel
qui les a fait naître (`parent_tool_use_id`). L'Atelier ignorait cette marque :
leurs paroles s'affichaient dans le fil comme celles de l'agent principal, et
leur consigne comme un message de la personne (97 lignes sur 346 d'une
conversation relevée le 24/12).
"""

from __future__ import annotations

import json
from pathlib import Path

from mcp_gateway.atelier.events import parse_stream_json_line
from mcp_gateway.atelier.harness import retenir_le_texte
from mcp_gateway.atelier.journal import LectureDuFil, a_absorber, est_synthetique, fondre, paroles_humaines


def _ligne(genre: str, contenu: object, uuid: str, **reste: object) -> str:
    return json.dumps(
        {"type": genre, "message": {"role": genre, "content": contenu}, "uuid": uuid, **reste}, ensure_ascii=False
    )


def _du_sous_agent(genre: str, contenu: object, uuid: str = "s1") -> str:
    return _ligne(
        genre,
        contenu,
        uuid,
        parent_tool_use_id="appel-1",
        agent_id="a028",
        subagent_type="relecteur",
        task_description="Relire l'étage 3",
    )


def _ecrire(chemin: Path, *lignes: str) -> Path:
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return chemin


def test_en_direct_une_ligne_de_sous_agent_n_est_qu_un_signal() -> None:
    contenu = [
        {"type": "text", "text": "J'ai lu l'image"},
        {"type": "tool_use", "id": "t9", "name": "Read", "input": {"file_path": "/x"}},
    ]
    evs = parse_stream_json_line("c1", _du_sous_agent("assistant", contenu))
    assert [(e.kind, e.cause, e.tool_id, e.uuid) for e in evs] == [("systeme", "sous_agent", "appel-1", "s1")]
    assert evs[0].text == "relecteur : Relire l'étage 3"


def test_un_resultat_d_outil_de_sous_agent_ne_clot_aucun_outil_du_fil() -> None:
    contenu = [{"type": "tool_result", "tool_use_id": "t9", "content": "secret du sous-agent"}]
    evs = parse_stream_json_line("c1", _du_sous_agent("user", contenu))
    assert [e.kind for e in evs] == ["systeme"]
    assert "secret" not in evs[0].text


def test_les_fragments_d_un_sous_agent_ne_font_pas_un_signal_chacun() -> None:
    ligne = json.dumps(
        {
            "type": "stream_event",
            "parent_tool_use_id": "appel-1",
            "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "J'ai"}},
        }
    )
    assert parse_stream_json_line("c1", ligne) == []


def test_la_reponse_du_tour_ne_contient_pas_les_paroles_des_sous_agents() -> None:
    retenus: list[str] = []
    for ligne in (
        _du_sous_agent("assistant", [{"type": "text", "text": "avis du relecteur"}]),
        _ligne("assistant", [{"type": "text", "text": "Bilan écrit."}], "m1", parent_tool_use_id=None),
    ):
        for ev in parse_stream_json_line("c1", ligne):
            retenir_le_texte(retenus, ev)
    assert retenus == ["Bilan écrit."]


def test_le_fil_relu_ne_montre_pas_les_sous_agents(tmp_path: Path) -> None:
    journal = _ecrire(
        tmp_path / "j.jsonl",
        _ligne("user", "Relis la façade", "m1", parent_tool_use_id=None),
        _du_sous_agent("user", [{"type": "text", "text": "consigne du sous-agent"}], "s1"),
        _du_sous_agent("assistant", [{"type": "text", "text": "avis du relecteur"}], "s2"),
        _ligne("assistant", [{"type": "text", "text": "Bilan écrit."}], "m2", parent_tool_use_id=None),
    )
    fil = LectureDuFil().texte([journal])
    assert "consigne du sous-agent" not in fil and "avis du relecteur" not in fil
    assert "Relis la façade" in fil and "Bilan écrit." in fil
    assert paroles_humaines(fondre([journal])) == 1


def test_l_absorption_laisse_les_lignes_laterales_au_cli(tmp_path: Path) -> None:
    cli = _ecrire(
        tmp_path / "cli.jsonl",
        _ligne("user", "consigne", "s1", isSidechain=True),
        _ligne("user", "Bonjour", "m1", isSidechain=False),
    )
    assert [e["uuid"] for e in a_absorber(cli, 0)[0]] == ["m1"]


def test_la_consigne_d_un_sous_agent_n_est_pas_une_parole_de_la_personne() -> None:
    assert est_synthetique(json.loads(_du_sous_agent("user", [{"type": "text", "text": "Relis"}])))


def test_le_fil_d_un_sous_agent_se_lit_quand_on_le_demande(tmp_path: Path) -> None:
    fil = _ecrire(
        tmp_path / "agent-a028.jsonl",
        _ligne("user", "consigne", "s1", isSidechain=True),
        _ligne("assistant", [{"type": "text", "text": "avis"}], "s2", isSidechain=True),
    )
    assert LectureDuFil().texte([fil]) == ""
    lu = LectureDuFil(sous_agents=True).texte([fil])
    assert "consigne" in lu and "avis" in lu
