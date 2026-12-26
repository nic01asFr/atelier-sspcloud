"""L'équipe d'une conversation : ses sous-agents, les agents qu'elle a lancés, ce qui attend un accord."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mcp_gateway.atelier import equipe
from mcp_gateway.atelier.decisions import Demande
from mcp_gateway.atelier.lancements import Lancement

VIEUX = time.time() - 3600


def _ligne(genre: str, contenu: object, heure: str, **message: Any) -> str:
    return json.dumps(
        {
            "type": genre,
            "isSidechain": True,
            "timestamp": f"2026-12-24T03:27:{heure}Z",
            "uuid": f"u-{heure}-{genre}",
            "message": {"role": genre, "content": contenu, **message},
        },
        ensure_ascii=False,
    )


CONSIGNE = _ligne("user", "Relis l'étage 3 sur la photo.", "10")
GESTE = _ligne(
    "assistant",
    [{"type": "tool_use", "id": "t-lire", "name": "Read", "input": {"file_path": "/f/etage3.jpg", "limit": 5}}],
    "20",
    model="qwen3-8-27b",
    stop_reason="tool_use",
)
REPONSE = _ligne("assistant", [{"type": "text", "text": "Cinq fenêtres."}], "51", model="qwen3-8-27b", stop_reason="end_turn")


class Banc:
    """Une conversation réelle de l'Atelier d'essai, et de quoi lui donner une équipe."""

    def __init__(self, client: TestClient, cle: str, cli: Path) -> None:
        self.app: Any = client.app
        self.client = client
        self.entetes = {"Authorization": f"Bearer {cle}"}
        self.store = self.app.state.store
        self.rec = self.store.create(slug="_assistant", kind="assistant")
        self.dossier = cli / self.store.identifiant_claude(self.rec) / "subagents"

    def sous_agent(self, ident: str, *lignes: str, ancien: bool = True, **meta: Any) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        fil = self.dossier / f"agent-{ident}.jsonl"
        fil.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        (self.dossier / f"agent-{ident}.meta.json").write_text(
            json.dumps({"agentType": "relecteur", "description": "Relire l'étage 3", "toolUseId": "appel-1", **meta}),
            encoding="utf-8",
        )
        if ancien:
            os.utime(fil, (VIEUX, VIEUX))

    def lance(self, ident: str = "lc-20261224-00000001", **champs: Any) -> Lancement:
        autre = self.store.create(slug="_assistant", kind="assistant")
        lancement = Lancement(
            **{
                "id": ident,
                "origine": f"conversation:{self.rec.session_id}",
                "acteur": "modele",
                "projet": "demo",
                "conversation": autre.session_id,
                "nom": "batisseur",
                "etat": "en_cours",
                "cree_le": "2026-12-24T05:00:00+00:00",
                "message": "Corrige la façade.",
                "supervise": True,
                **champs,
            }
        )
        self.app.state.lancements._ecrire(lancement)
        return lancement

    def demande(self, session: str, rid: str = "r1", **champs: Any) -> None:
        self.store.harness.decisions.poser(
            Demande(**{"request_id": rid, "session_id": session, "outil": "Bash", "arguments": {"command": "ls"}, **champs})
        )

    def equipe(self) -> dict[str, Any]:
        r = self.client.get(f"/v1/sessions/{self.rec.session_id}/equipe", headers=self.entetes)
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture()
def banc(
    atelier: TestClient, cle_du_proprietaire: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Banc:
    # Le vrai dossier répète celui de la conversation : trop long pour Windows sous le dossier d'essai.
    monkeypatch.setattr(equipe, "dossier_transcripts_claude", lambda _cwd: tmp_path / "cli")
    return Banc(atelier, cle_du_proprietaire, tmp_path / "cli")


def test_une_conversation_seule_n_a_pas_d_equipe(banc: Banc) -> None:
    assert banc.equipe() == {"membres": [], "demandes": [], "tour_en_cours": False}


def test_un_sous_agent_dit_sa_mission_son_modele_et_sa_reponse(banc: Banc) -> None:
    banc.sous_agent("a028", CONSIGNE, GESTE, REPONSE, finished=True)
    (membre,) = banc.equipe()["membres"]
    assert membre == {
        "id": "a028",
        "genre": "sous_agent",
        "nom": "Relire l'étage 3",
        "role": "relecteur",
        "mission": "Relis l'étage 3 sur la photo.",
        "modele": "qwen3-8-27b",
        "etat": "fini",
        "debut": "2026-12-24T03:27:10Z",
        "fin": "2026-12-24T03:27:51Z",
        "dernier_signe": "2026-12-24T03:27:51Z",
        "etapes": 1,
        "derniere_etape": {"name": "Read", "input": {"file_path": "/f/etage3.jpg"}},
        "reponse": "Cinq fenêtres.",
        "erreur": "",
    }


@pytest.mark.parametrize(
    ("lignes", "ancien", "meta", "etat"),
    [
        ((CONSIGNE, GESTE), False, {}, "en_cours"),
        ((CONSIGNE, GESTE), True, {}, "interrompu"),
        ((CONSIGNE, GESTE), True, {"finished": True}, "sans_reponse"),
        # Une version du CLI qui n'écrit pas `finished` : la fin du modèle fait foi.
        ((CONSIGNE, GESTE, REPONSE), True, {}, "fini"),
    ],
)
def test_l_etat_se_lit_dans_ce_que_le_cli_ecrit(
    banc: Banc, lignes: tuple[str, ...], ancien: bool, meta: dict[str, Any], etat: str
) -> None:
    banc.sous_agent("a1", *lignes, ancien=ancien, **meta)
    assert banc.equipe()["membres"][0]["etat"] == etat


def test_une_erreur_du_modele_est_un_echec_et_dit_pourquoi(banc: Banc) -> None:
    erreur = json.loads(_ligne("assistant", [{"type": "text", "text": "API Error: 400"}], "30", stop_reason="stop_sequence"))
    banc.sous_agent("a1", CONSIGNE, json.dumps({**erreur, "isApiErrorMessage": True}))
    (membre,) = banc.equipe()["membres"]
    assert (membre["etat"], membre["erreur"], membre["reponse"]) == ("echec", "API Error: 400", "")


def test_une_ligne_a_moitie_ecrite_ne_casse_pas_la_lecture(banc: Banc) -> None:
    banc.sous_agent("a1", CONSIGNE, GESTE, '{"type":"assis', ancien=False)
    assert banc.equipe()["membres"][0]["etapes"] == 1


def test_la_demande_d_un_sous_agent_porte_son_nom(banc: Banc) -> None:
    banc.sous_agent("a028", CONSIGNE, GESTE)
    banc.demande(banc.rec.session_id, tool_use_id="t-lire")
    rendu = banc.equipe()
    (demande,) = rendu["demandes"]
    assert (demande["request_id"], demande["de"], demande["de_nom"]) == ("r1", "a028", "Relire l'étage 3")
    assert demande["repond"] == "personne"
    assert rendu["membres"][0]["etat"] == "attend"


def test_la_demande_de_l_agent_lui_meme_reste_a_lui(banc: Banc) -> None:
    banc.sous_agent("a028", CONSIGNE, GESTE, REPONSE, finished=True)
    banc.demande(banc.rec.session_id, tool_use_id="autre")
    (demande,) = banc.equipe()["demandes"]
    assert (demande["de"], demande["de_nom"]) == ("", "")


def test_un_agent_lance_d_ici_est_de_l_equipe(banc: Banc) -> None:
    lancement = banc.lance()
    banc.lance("lc-20261224-00000002", origine="personne", nom="etranger")
    (membre,) = banc.equipe()["membres"]
    assert (membre["id"], membre["genre"], membre["nom"], membre["etat"]) == ("lc-20261224-00000001", "lance", "batisseur", "en_cours")
    assert (membre["conversation"], membre["projet"]) == (lancement.conversation, "demo")
    assert membre["mission"] == "Corrige la façade."


def test_le_pilote_repond_dans_le_projet_la_personne_au_dehors(banc: Banc) -> None:
    lancement = banc.lance()
    racine = Path(banc.app.state.settings.projects_dir) / "demo"
    banc.demande(lancement.conversation, "r1", outil="Write", arguments={"file_path": str(racine / "a.txt")})
    banc.demande(lancement.conversation, "r2", outil="WebFetch", arguments={"url": "https://exemple.org"})
    rendu = banc.equipe()
    par_id = {d["request_id"]: d for d in rendu["demandes"]}
    assert (par_id["r1"]["repond"], par_id["r1"]["de"]) == ("pilote", "lc-20261224-00000001")
    assert par_id["r2"]["repond"] == "personne" and par_id["r2"]["pourquoi"]
    assert rendu["membres"][0]["etat"] == "attend"


def test_un_agent_non_supervise_attend_toujours_la_personne(banc: Banc) -> None:
    lancement = banc.lance(supervise=False)
    racine = Path(banc.app.state.settings.projects_dir) / "demo"
    banc.demande(lancement.conversation, "r1", outil="Write", arguments={"file_path": str(racine / "a.txt")})
    assert banc.equipe()["demandes"][0]["repond"] == "personne"


def test_la_demande_d_une_autre_conversation_ne_s_invite_pas(banc: Banc) -> None:
    banc.demande("ailleurs")
    assert banc.equipe()["demandes"] == []


def test_le_fil_s_ouvre_a_part(banc: Banc) -> None:
    banc.sous_agent("a028", CONSIGNE, GESTE, REPONSE, finished=True)
    base = f"/v1/sessions/{banc.rec.session_id}/equipe"
    r = banc.client.get(f"{base}/a028/fil", headers=banc.entetes)
    assert r.status_code == 200
    assert "Cinq fenêtres." in r.json()["fil"]
    assert banc.client.get(f"{base}/inconnu/fil", headers=banc.entetes).status_code == 404
    assert banc.client.get(f"{base}/..%2F..%2Fsecret/fil", headers=banc.entetes).status_code == 404


def test_l_equipe_n_est_ouverte_qu_au_proprietaire(banc: Banc) -> None:
    base = f"/v1/sessions/{banc.rec.session_id}/equipe"
    sans_cle = TestClient(banc.app, base_url="https://testserver")
    assert sans_cle.get(base).status_code == 401
    assert sans_cle.get(f"{base}/a028/fil").status_code == 401
    assert banc.client.get("/v1/sessions/inconnue/equipe", headers=banc.entetes).status_code == 404


def test_un_fil_qui_n_a_pas_bouge_n_est_pas_relu(banc: Banc, monkeypatch: pytest.MonkeyPatch) -> None:
    banc.sous_agent("a028", CONSIGNE, GESTE, REPONSE, finished=True)
    premiere = banc.equipe()
    monkeypatch.setattr(equipe, "_lire_le_fil", lambda _chemin: pytest.fail("relu sans raison"))
    assert banc.equipe() == premiere


# ── Une demande qui disparaît n'attend plus personne ─────────────────────────


def _endormi(banc: Banc, **champs: Any) -> Lancement:
    """Un agent lancé qui dort sur une demande, comme après dix minutes sans réponse."""
    lancement = banc.lance(etat="en_attente", attend="r1", **champs)
    demande = Demande(request_id="r1", session_id=lancement.conversation, outil="Bash", arguments={"command": "curl x"})
    banc.store.harness.decisions.deposer_en_veille(demande)
    rec = banc.store.get(lancement.conversation)
    rec.en_attente_de = "r1"
    banc.store.save(rec)
    return lancement


def test_un_agent_endormi_montre_sa_demande(banc: Banc) -> None:
    lancement = _endormi(banc)
    rendu = banc.equipe()
    assert [(d["request_id"], d["de"], d["repond"]) for d in rendu["demandes"]] == [("r1", lancement.id, "personne")]
    assert rendu["membres"][0]["etat"] == "attend"


def test_arreter_la_conversation_d_un_agent_endormi_arrete_son_lancement(banc: Banc) -> None:
    """Le 24/12 : la demande partait, le lancement restait « en attente » sans rien à accorder."""
    lancement = _endormi(banc)
    banc.store.interrompre(lancement.conversation)
    lu = banc.app.state.lancements.lire(lancement.id)
    assert (lu.etat, lu.attend, lu.erreur) == ("arrete", "", "arrêté avec sa conversation")
    assert lu.fini_le
    rendu = banc.equipe()
    assert (rendu["demandes"], rendu["membres"][0]["etat"]) == ([], "arrete")


def test_supprimer_la_conversation_d_un_agent_endormi_arrete_son_lancement(banc: Banc) -> None:
    lancement = _endormi(banc)
    banc.store.delete(lancement.conversation)
    assert banc.app.state.lancements.lire(lancement.id).etat == "arrete"


def test_classer_la_demande_d_un_agent_endormi_arrete_son_lancement(banc: Banc) -> None:
    lancement = _endormi(banc)
    r = banc.client.post("/v1/decisions/r1", json={"decision": "deny", "reprendre": False}, headers=banc.entetes)
    assert r.status_code == 200, r.text
    lu = banc.app.state.lancements.lire(lancement.id)
    assert (lu.etat, lu.erreur) == ("arrete", "sa demande a été classée sans réponse")
    assert banc.store.get(lancement.conversation).en_attente_de == ""


def test_classer_une_autre_demande_ne_touche_pas_l_agent_endormi(banc: Banc) -> None:
    lancement = _endormi(banc)
    vieille = Demande(request_id="r0", session_id=lancement.conversation, outil="Bash", arguments={"command": "ls"})
    banc.store.harness.decisions.deposer_en_veille(vieille)
    r = banc.client.post("/v1/decisions/r0", json={"decision": "deny", "reprendre": False}, headers=banc.entetes)
    assert r.status_code == 200, r.text
    assert banc.app.state.lancements.lire(lancement.id).etat == "en_attente"
    assert banc.store.get(lancement.conversation).en_attente_de == "r1"


def test_interrompre_un_agent_qui_travaille_ne_passe_pas_par_la(banc: Banc) -> None:
    lancement = banc.lance()
    banc.store.interrompre(lancement.conversation)
    assert banc.app.state.lancements.lire(lancement.id).etat == "en_cours"


def test_le_lanceur_voit_aussi_une_demande_endormie(banc: Banc) -> None:
    lancement = _endormi(banc)
    (vue,) = banc.app.state.lancements.demandes_en_attente(lancement)
    assert (vue["demande"], vue["au_lanceur"]) == ("r1", False)


def test_l_assistant_accorde_la_lecture_de_son_propre_dossier(banc: Banc) -> None:
    lancement = banc.lance()
    page = Path(banc.rec.cwd) / "page.html"
    page.write_text("x", encoding="utf-8")
    ailleurs = Path(banc.store.get(lancement.conversation).cwd) / "page.html"
    ailleurs.write_text("x", encoding="utf-8")
    banc.demande(lancement.conversation, "r1", arguments={"command": f"cp {page.as_posix()} index.html"})
    banc.demande(lancement.conversation, "r2", arguments={"command": f"cp {ailleurs.as_posix()} index.html"})
    assert {d["request_id"]: d["repond"] for d in banc.equipe()["demandes"]} == {"r1": "pilote", "r2": "personne"}
    vues = banc.app.state.lancements.demandes_en_attente(lancement)
    assert {v["demande"]: v["au_lanceur"] for v in vues} == {"r1": True, "r2": False}


def test_le_dossier_a_lire_est_celui_de_l_assistant_qui_a_lance_et_lui_seul(banc: Banc) -> None:
    lanceur = banc.app.state.lancements
    lancement = banc.lance()
    assert banc.store.dossier_du_lanceur(lancement.conversation) == Path(banc.rec.cwd)
    assert banc.store.dossier_du_lanceur(banc.rec.session_id) is None
    (Path(banc.app.state.settings.projects_dir) / "demo").mkdir(parents=True, exist_ok=True)
    code = banc.store.create(slug="demo", kind="code")
    autre = banc.lance("lc-20261224-00000002", origine=f"conversation:{code.session_id}")
    assert lanceur.dossier_a_lire(autre) is None
