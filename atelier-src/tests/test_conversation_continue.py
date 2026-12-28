"""Une conversation ne perd ni un message, ni un arrêt, ni le fil.

Capture du 26 décembre 2026 : réponse finie depuis longtemps, conversation
toujours « en réponse », et le message écrit entre-temps resté « en attente »
pour de bon. Le service rangeait ses fichiers en gardant la conversation prise ;
ce qu'on écrivait pendant ce temps entrait dans une file que plus rien ne lisait.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from mcp_gateway.atelier import harness as module
from mcp_gateway.atelier.api import DiffusionDesTours
from mcp_gateway.atelier.events import AtelierEvent
from mcp_gateway.atelier.harness import ClaudeHarness, FakeHarness, TurnResult
from mcp_gateway.atelier.outils_conversation import OutilsAtelier
from mcp_gateway.atelier.sessions import SessionStore

FAUX = Path(__file__).with_name("faux_claude.py")


def _attendre(condition, delai: float = 10.0) -> bool:
    limite = time.monotonic() + delai
    while time.monotonic() < limite:
        if condition():
            return True
        time.sleep(0.02)
    return False


def _parole(enr: dict) -> str:
    contenu = (enr.get("message") or {}).get("content")
    return contenu if isinstance(contenu, str) else "".join(b.get("text", "") for b in contenu or [])


class Fil:
    """Un store sur le faux CLI, et tout ce que son flux en direct a dit."""

    def __init__(self, reglages, harnais) -> None:
        self.harnais = harnais
        self.store = SessionStore(reglages, harnais)
        self.dits: list[AtelierEvent] = []
        self.etats: list[tuple[str, str, bool]] = []
        self.sid = self.store.create(slug="essai").session_id
        self.store.publier = self._publier

    def _publier(self, sid: str, ev: AtelierEvent) -> None:
        if ev.kind in ("fin", "erreur"):
            self.etats.append((ev.kind, self.store.get(sid).state, self.harnais.tour_en_cours(sid)))
        self.dits.append(ev)

    def causes(self) -> list[str]:
        gardees = ("message_parti", "message_en_file", "message_suivant", "interrompu", "message_retire")
        rendu = []
        for ev in list(self.dits):
            if ev.kind == "systeme" and ev.cause in gardees:
                rendu.append(f"{ev.cause}:{ev.text}" if ev.text else ev.cause)
            elif ev.kind in ("fin", "erreur"):
                rendu.append(f"{ev.kind}:{ev.cause}")
        return rendu

    def textes(self) -> str:
        return "\n".join(ev.text for ev in list(self.dits) if ev.kind == "texte")

    def lignes(self) -> list[dict]:
        ecrit = Path(self.store.get(self.sid).transcript_path).read_text(encoding="utf-8")
        return [json.loads(ligne) for ligne in ecrit.splitlines()]

    def paroles(self) -> list[str]:
        """Ce que le fil garde de la personne, dans l'ordre."""
        rendu = []
        for enr in self.lignes():
            if enr.get("type") == "user" and _parole(enr):
                rendu.append(_parole(enr))
        return rendu

    def libre(self, delai: float = 15.0) -> bool:
        return self.store.attendre_la_fin_du_tour(self.sid, delai)


@pytest.fixture
def fil(reglages, monkeypatch: pytest.MonkeyPatch):
    vrai = subprocess.Popen

    def popen(cmd, **kw):
        if isinstance(cmd, list) and str(cmd[0]) == str(FAUX):
            cmd = [sys.executable, str(FAUX), *cmd[1:]]
        return vrai(cmd, **kw)

    monkeypatch.setattr(module.subprocess, "Popen", popen)
    monkeypatch.setattr(ClaudeHarness, "_resolve_claude_bin", lambda self: FAUX)
    reglages.compaction_seuil_jetons = 0
    harnais = ClaudeHarness(reglages)
    rendu = Fil(reglages, harnais)
    yield rendu
    harnais.interrupt(rendu.sid)
    harnais.attendre_le_menage()


def _en_plein_travail(fil: Fil) -> None:
    assert _attendre(lambda: fil.harnais.tour_en_cours(fil.sid))
    time.sleep(0.4)


def test_un_message_ecrit_pendant_un_outil_rejoint_le_meme_tour(fil: Fil) -> None:
    fil.store.envoyer(fil.sid, "outil 1.5")
    _en_plein_travail(fil)
    assert fil.store.envoyer(fil.sid, "précision"), "il attend, il a un identifiant"
    assert fil.libre()
    assert "echo:outil 1.5 + précision" in fil.textes(), "lu par l'agent avant qu'il ne réponde"
    assert fil.causes() == [
        "message_parti:outil 1.5",
        "message_en_file:précision",
        "message_suivant:précision",
        "fin:success",
    ]
    assert fil.paroles() == ["outil 1.5", "précision"]
    assert [ev.raw_type for ev in fil.dits if ev.cause == "message_suivant"] == ["pendant_le_tour"]
    lignes = fil.lignes()
    assert [e.get("pendantLeTour", False) for e in lignes if e.get("uuid") and e["type"] == "user" and _parole(e)] == [
        False,
        True,
    ]
    heures = [datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")) for e in lignes]
    assert (heures[-1] - heures[0]).total_seconds() >= 1, "la réponse porte son heure, pas celle de la question"


def test_un_message_ecrit_pendant_la_reponse_part_juste_apres(fil: Fil) -> None:
    fil.store.envoyer(fil.sid, "dors 1")
    _en_plein_travail(fil)
    fil.store.envoyer(fil.sid, "ensuite")
    assert fil.libre()
    assert "echo:ensuite" in fil.textes()
    assert [c for c in fil.causes() if c.startswith("fin")] == ["fin:success"], "une seule fin, à la fin"
    assert [ev.raw_type for ev in fil.dits if ev.cause == "message_suivant"] == [""], "la réponse était finie"
    assert not any(e.get("pendantLeTour") for e in fil.lignes())


def test_un_message_retire_a_temps_ne_part_pas(fil: Fil) -> None:
    fil.store.envoyer(fil.sid, "dors 1")
    _en_plein_travail(fil)
    ident = fil.store.envoyer(fil.sid, "oublie")
    assert fil.harnais.annuler_un_message(fil.sid, ident)
    assert fil.libre()
    assert "oublie" not in fil.textes()
    assert fil.paroles() == ["dors 1"]


def test_l_arret_est_immediat_et_le_message_en_attente_suit(fil: Fil) -> None:
    fil.store.envoyer(fil.sid, "dors 30")
    _en_plein_travail(fil)
    fil.store.envoyer(fil.sid, "autre chose")
    debut = time.monotonic()
    fil.store.interrompre(fil.sid, doux=True)
    assert fil.libre()
    assert time.monotonic() - debut < 8
    assert "echo:autre chose" in fil.textes()
    assert fil.causes()[-3:] == ["interrompu", "message_suivant:autre chose", "fin:success"]
    assert fil.store.get(fil.sid).state == "idle"


def test_un_arret_sans_suite_rend_la_main_sans_erreur(fil: Fil) -> None:
    fil.store.envoyer(fil.sid, "dors 30")
    _en_plein_travail(fil)
    fil.store.interrompre(fil.sid, doux=True)
    assert fil.libre()
    assert fil.causes()[-1] == "fin:interrompu"
    assert not [e for e in fil.dits if e.kind == "erreur"]
    assert fil.store.get(fil.sid).state == "interrupted"
    fil.store.envoyer(fil.sid, "reprenons")
    assert fil.libre()
    assert "echo:reprenons" in fil.textes()


def test_un_arret_pendant_le_demarrage_est_entendu(fil: Fil, monkeypatch: pytest.MonkeyPatch) -> None:
    import mcp_gateway.atelier.mcp_sync as mcp_sync

    entre, libere, reel = threading.Event(), threading.Event(), mcp_sync.materialize_session_mcp

    def lent(*args, **kwargs):
        entre.set()
        assert libere.wait(5)
        return reel(*args, **kwargs)

    monkeypatch.setattr(mcp_sync, "materialize_session_mcp", lent)
    fil.store.envoyer(fil.sid, "dors 30")
    assert entre.wait(5)
    fil.store.interrompre(fil.sid, doux=True)
    libere.set()
    assert fil.libre(8)
    assert fil.causes()[-1] == "fin:interrompu"
    assert fil.paroles() == ["dors 30"], "ce que la personne a écrit reste au fil"


def test_la_fin_est_dite_quand_elle_est_vraie(fil: Fil) -> None:
    fil.store.envoyer(fil.sid, "bonjour")
    assert fil.libre()
    assert fil.etats == [("fin", "idle", False)]


def test_le_menage_ne_retient_pas_la_conversation(fil: Fil, monkeypatch: pytest.MonkeyPatch) -> None:
    """61 secondes mesurées sur le pod entre la dernière phrase et la main rendue."""
    monkeypatch.setattr(module, "sync_claude_home", lambda s: time.sleep(3))
    fil.store.envoyer(fil.sid, "bonjour")
    assert _attendre(lambda: any(c.startswith("fin") for c in fil.causes()))
    debut = time.monotonic()
    assert fil.libre(2)
    assert time.monotonic() - debut < 1
    fil.store.envoyer(fil.sid, "aussitôt")
    assert _attendre(lambda: "echo:aussitôt" in fil.textes())


@pytest.mark.parametrize("moment", [0.0, 0.01, 0.05])
def test_un_message_ecrit_a_l_instant_de_la_fin_ne_se_perd_pas(fil: Fil, moment: float) -> None:
    ecrits = []

    def a_la_fin(sid: str, ev: AtelierEvent) -> None:
        fil._publier(sid, ev)
        if ev.kind == "texte" and len(ecrits) < 8:
            texte = f"suite {len(ecrits)}"
            ecrits.append(texte)
            threading.Timer(moment, fil.store.envoyer, (fil.sid, texte)).start()

    fil.store.publier = a_la_fin
    fil.store.envoyer(fil.sid, "départ")
    assert _attendre(lambda: all(f"echo:suite {n}" in fil.textes() for n in range(8)), 20), fil.causes()
    assert fil.libre()
    assert fil.harnais.messages.en_attente(fil.sid) == []


def test_un_message_garde_la_reponse_de_l_autorisation_pour_elle(fil: Fil) -> None:
    """Écrire pendant qu'une autorisation attend ne la tranche pas."""
    fil.store.envoyer(fil.sid, "demande Bash ls")
    assert _attendre(lambda: fil.harnais.decisions.en_attente(fil.sid))
    fil.store.envoyer(fil.sid, "au fait")
    [demande] = fil.harnais.decisions.en_attente(fil.sid)
    fil.harnais.decisions.repondre(demande.request_id, {"behavior": "allow"})
    assert fil.libre()
    assert "echo:fait:ls" in fil.textes() and "echo:au fait" in fil.textes()


# -- le flux en direct ------------------------------------------------------


def _vider(file) -> list[AtelierEvent]:
    rendu = []
    while not file.empty():
        rendu.append(file.get_nowait())
    return rendu


def test_le_flux_reprend_ou_on_l_a_laisse() -> None:
    diffusion = DiffusionDesTours()
    for n in range(5):
        diffusion.publier("s", AtelierEvent(kind="texte", session_id="s", text=str(n)))
        if n == 2:
            curseur, _ = diffusion.etat("s")
    assert [e.text for e in _vider(diffusion.souscrire("s", curseur))] == ["3", "4"]
    assert _vider(diffusion.souscrire("s")) == [], "sans curseur, seulement ce qui vient"


def test_un_curseur_d_avant_un_redemarrage_fait_relire_le_fil() -> None:
    ancien = DiffusionDesTours()
    ancien.publier("s", AtelierEvent(kind="texte", session_id="s", text="a"))
    curseur, _ = ancien.etat("s")
    time.sleep(0.01)
    neuf = DiffusionDesTours()
    assert [e.cause for e in _vider(neuf.souscrire("s", curseur))] == ["relire"]


def test_un_curseur_trop_ancien_fait_relire_le_fil(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DiffusionDesTours, "GARDES", 3)
    diffusion = DiffusionDesTours()
    curseur, _ = diffusion.etat("s")
    for n in range(6):
        diffusion.publier("s", AtelierEvent(kind="texte", session_id="s", text=str(n)))
    assert [e.cause for e in _vider(diffusion.souscrire("s", curseur))] == ["relire"]
    assert [e.text for e in _vider(diffusion.souscrire("s", diffusion.etat("s")[0] - 1))] == ["5"]


def test_les_fragments_perimes_ne_remplissent_pas_le_journal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DiffusionDesTours, "GARDES", 10)
    diffusion = DiffusionDesTours()
    curseur, _ = diffusion.etat("s")
    for tour in range(3):
        for n in range(6):
            diffusion.publier("s", AtelierEvent(kind="texte", session_id="s", text=".", raw_type="text_delta"))
        diffusion.publier("s", AtelierEvent(kind="texte", session_id="s", text=f"bloc {tour}", raw_type="assistant"))
    assert [e.text for e in _vider(diffusion.souscrire("s", curseur))] == ["bloc 0", "bloc 1", "bloc 2"]


# -- la conversation, sans CLI ---------------------------------------------


class HarnaisQuiArrete(FakeHarness):
    def run_turn(self, session_id: str, message: str, **kwargs) -> TurnResult:  # type: ignore[override]
        return TurnResult(session_id=session_id, exit_code=0, events=[], text="fait")


def test_une_conversation_archivee_garde_ses_messages_sans_les_jouer(reglages) -> None:
    fil = Fil(reglages, HarnaisQuiArrete())
    fil.store.envoyer(fil.sid, "un")
    assert fil.libre()
    rec = fil.store.get(fil.sid)
    rec.state = "archived"
    fil.store.save(rec)
    fil.harnais.messages.deposer(fil.sid, "perdu")
    fil.store._reservees.add(fil.sid)
    fil.store._passer_la_main(fil.sid)
    assert not fil.store.occupee(fil.sid)
    assert [c for c in fil.causes() if c.startswith("message_parti")] == ["message_parti:un"]


# -- l'adresse que l'écran appelle ------------------------------------------


def _cle(atelier) -> dict[str, str]:
    cle = atelier.app.state.settings.owner_key_path.read_text(encoding="utf-8").strip()
    return {"Authorization": f"Bearer {cle}"}


def test_un_envoi_rend_la_main_et_se_lit_dans_le_fil(atelier) -> None:
    entete = _cle(atelier)
    sid = atelier.post("/v1/sessions", headers=entete, json={"slug": "essai"}).json()["session_id"]
    corps = {"message": "bonjour", "envoi": "e1"}
    assert atelier.post(f"/v1/sessions/{sid}/envois", headers=entete, json=corps).json()["etat"] == "parti"
    assert atelier.post(f"/v1/sessions/{sid}/envois", headers=entete, json=corps).json()["etat"] == "deja"
    store = atelier.app.state.store
    assert store.attendre_la_fin_du_tour(sid, 10)
    lu = atelier.get(f"/v1/sessions/{sid}/transcript", headers=entete).json()
    assert (lu["en_cours"], lu["ouvert"], lu["file"]) == (False, None, [])
    suite = _vider(atelier.app.state.diffusion.souscrire(sid, 0))
    assert suite[0].cause == "message_parti" and suite[0].envoi == "e1"
    assert [e.kind for e in suite].count("fin") == 1 and suite[-1].kind == "fin"
    assert _vider(atelier.app.state.diffusion.souscrire(sid, lu["curseur"])) == []


def test_un_envoi_pendant_un_tour_dit_qu_il_attend(atelier) -> None:
    entete = _cle(atelier)
    sid = atelier.post("/v1/sessions", headers=entete, json={"slug": "essai"}).json()["session_id"]
    store = atelier.app.state.store
    store._reservees.add(sid)
    rendu = atelier.post(f"/v1/sessions/{sid}/envois", headers=entete, json={"message": "un"}).json()
    assert rendu["etat"] == "en_file"
    lu = atelier.get(f"/v1/sessions/{sid}/transcript", headers=entete).json()
    assert [m["id"] for m in lu["file"]] == [rendu["message_id"]]
    assert atelier.delete(f"/v1/sessions/{sid}/file/{rendu['message_id']}", headers=entete).status_code == 200
    assert atelier.delete(f"/v1/sessions/{sid}/file/{rendu['message_id']}", headers=entete).status_code == 404


def test_un_envoi_vide_ou_sans_cle_est_refuse(atelier) -> None:
    entete = _cle(atelier)
    sid = atelier.post("/v1/sessions", headers=entete, json={"slug": "essai"}).json()["session_id"]
    assert atelier.post(f"/v1/sessions/{sid}/envois", headers=entete, json={"message": " "}).status_code == 400
    assert atelier.post(f"/v1/sessions/{sid}/envois", json={"message": "un"}).status_code == 401


def test_le_curseur_reprend_un_paragraphe_a_son_premier_mot() -> None:
    diffusion = DiffusionDesTours()
    diffusion.publier("s", AtelierEvent(kind="systeme", session_id="s", cause="message_parti", tool_id="m1"))
    for mot in ("La ", "façade"):
        diffusion.publier("s", AtelierEvent(kind="texte", session_id="s", text=mot, raw_type="content_block_delta"))
    curseur, ouvert = diffusion.etat("s")
    assert ouvert is not None and ouvert.tool_id == "m1"
    assert "".join(e.text for e in _vider(diffusion.souscrire("s", curseur))) == "La façade"


# --- Par le connecteur --------------------------------------------------------


def _connecteur(fil: Fil):
    outils = OutilsAtelier(store=fil.store, projects=None, harness=fil.harnais)

    def appeler(nom: str, **arguments) -> dict:
        reponse = asyncio.run(outils.appeler(nom, {"conversation": fil.sid, **arguments}))
        assert reponse is not None and not reponse.get("isError"), reponse
        return json.loads(reponse["content"][0]["text"])

    return appeler


def _suivre_jusqu_a_la_fin(appeler, curseur: int) -> tuple[dict, list[dict]]:
    blocs: list[dict] = []
    for _ in range(60):
        vu = appeler("atelier_suivre", curseur=curseur, attendre_s=1)
        curseur = vu["curseur"]
        blocs += vu["blocs"]
        if vu.get("fini"):
            return vu, blocs
    raise AssertionError(f"jamais fini : {blocs}")


def test_le_connecteur_dit_que_le_message_rejoint_le_tour_et_garde_sa_vue(fil: Fil) -> None:
    """Relevé le 26 décembre : « Tour lancé » pour un message en file, et la vue du tour perdue."""
    appeler = _connecteur(fil)
    assert appeler("atelier_envoyer", message="outil 1.5")["etat"] == "parti"
    _en_plein_travail(fil)
    rendu = appeler("atelier_envoyer", message="précision")
    assert rendu["etat"] == "en_file"
    assert rendu["message_id"]
    assert not appeler("atelier_suivre").get("fini"), "le tour travaille encore"
    vu, blocs = _suivre_jusqu_a_la_fin(appeler, rendu["curseur"])
    assert "mis_en_file" not in vu
    assert [b["texte"] for b in blocs if b.get("cause") == "message_suivant"] == ["précision"]
    assert "echo:outil 1.5 + précision" in vu["texte"]


def test_un_tour_lance_ailleurs_ne_laisse_pas_croire_que_l_ancien_vient_de_finir(fil: Fil) -> None:
    appeler = _connecteur(fil)
    appeler("atelier_envoyer", message="premier")
    _suivre_jusqu_a_la_fin(appeler, 0)
    assert fil.libre()
    fil.store.envoyer(fil.sid, "outil 1.5")
    _en_plein_travail(fil)
    rendu = appeler("atelier_envoyer", message="précision")
    assert (rendu["etat"], rendu["curseur"]) == ("en_file", 0)
    vu = appeler("atelier_suivre")
    assert "fini" not in vu and vu["etat"] == "running", vu
    assert fil.libre()
    assert "echo:outil 1.5 + précision" in fil.textes()


def test_le_connecteur_ne_repete_pas_le_tour_a_la_fin(fil: Fil) -> None:
    outils = OutilsAtelier(store=fil.store, projects=None, harness=fil.harnais)
    asyncio.run(outils.appeler("atelier_envoyer", {"conversation": fil.sid, "message": "outil 0.2"}))
    suivi = outils._suivis[fil.sid]
    assert _attendre(lambda: suivi.fini)
    assert [b["outil"] for b in suivi.blocs if b["genre"] == "outil_debut"] == ["Bash"], suivi.blocs
    assert len([b for b in suivi.blocs if b["genre"] == "fin"]) == 1, suivi.blocs
