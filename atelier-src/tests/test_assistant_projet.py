"""L'Assistant d'un projet : où il naît, comment on le retrouve, une seule conversation active."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from mcp_gateway.atelier import assistant_projet as AP
from mcp_gateway.atelier.config import AtelierSettings
from mcp_gateway.atelier.decisions import Demande
from mcp_gateway.atelier.harness import FakeHarness
from mcp_gateway.atelier.lancements import Lancement
from mcp_gateway.atelier.projects import ProjectStore
from mcp_gateway.atelier.relais_au_lanceur import RelaisAuLanceur
from mcp_gateway.atelier.sessions import SessionStore


@pytest.fixture()
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AtelierSettings:
    # Naître approuve le dossier dans `~/.claude.json` : jamais celui de la machine.
    maison = tmp_path / "maison"
    maison.mkdir()
    monkeypatch.setattr(Path, "home", lambda: maison)
    s = AtelierSettings(work_dir=tmp_path / "work")
    s.ensure_dirs()
    projets = ProjectStore(s)
    projets.create("demo", kind="code", title="Reconstitution")
    projets.create("autre", kind="code", title="Autre")
    return s


@pytest.fixture()
def store(settings: AtelierSettings) -> SessionStore:
    return SessionStore(settings, FakeHarness())


def test_il_nait_dans_son_dossier_a_cote_de_celui_du_general(settings: AtelierSettings, store: SessionStore) -> None:
    rec = AP.ouvrir(store, "demo")
    assert Path(rec.cwd) == settings.work_dir / "assistants" / "demo" / "sessions" / rec.session_id
    assert Path(rec.cwd).is_dir()
    assert (rec.kind, rec.slug, rec.nom_wikichat) == ("assistant_projet", "demo", "demo-assistant")
    assert store._nom_wikichat(rec) == "demo-assistant"
    assert AP.est_du_projet(settings, store.get(rec.session_id))


def test_il_s_appelle_assistant_et_le_titre_du_projet(settings: AtelierSettings, store: SessionStore) -> None:
    rec = AP.ouvrir(store, "demo")
    assert rec.title == "Assistant Reconstitution"
    store._titrer_au_premier_message(rec, "où en est la façade ?")
    assert store.get(rec.session_id).title == "Assistant Reconstitution"
    ProjectStore(settings).patch("demo", title="Reconstitution 3D")
    assert AP.ouvrir(store, "demo").title == "Assistant Reconstitution 3D"


def test_un_nom_choisi_par_la_personne_est_garde(store: SessionStore) -> None:
    rec = AP.ouvrir(store, "demo")
    store.patch(rec.session_id, title="Mon bras droit")
    assert AP.ouvrir(store, "demo").title == "Mon bras droit"


def test_ouvrir_deux_fois_rend_la_meme(store: SessionStore) -> None:
    assert AP.ouvrir(store, "demo").session_id == AP.ouvrir(store, "demo").session_id
    assert AP.ouvrir(store, "autre").session_id != AP.ouvrir(store, "demo").session_id


def test_dix_ouvertures_en_meme_temps_n_en_font_qu_une(store: SessionStore) -> None:
    with ThreadPoolExecutor(10) as fils:
        ids = set(fils.map(lambda _: AP.ouvrir(store, "demo").session_id, range(10)))
    assert len(ids) == 1
    assert len(store.list_sessions("demo", include_archived=True)) == 1


def test_en_ouvrir_une_neuve_range_la_precedente_et_reprend_l_adresse(store: SessionStore) -> None:
    ancienne = AP.ouvrir(store, "demo")
    neuve = AP.ouvrir(store, "demo", neuve=True)
    avant = store.get(ancienne.session_id)
    assert (avant.state, avant.nom_wikichat) == ("archived", "")
    assert neuve.nom_wikichat == "demo-assistant"
    assert AP.active(store, "demo").session_id == neuve.session_id


def test_une_conversation_qui_repond_n_est_pas_rangee(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    rec = AP.ouvrir(store, "demo")
    monkeypatch.setattr(store, "occupee", lambda _id: True)
    with pytest.raises(AP.Occupe, match="répond encore"):
        AP.ouvrir(store, "demo", neuve=True)
    assert store.get(rec.session_id).nom_wikichat == "demo-assistant"


def test_ressortir_une_ancienne_ne_reprend_pas_l_adresse(settings: AtelierSettings, store: SessionStore) -> None:
    ancienne = AP.ouvrir(store, "demo")
    neuve = AP.ouvrir(store, "demo", neuve=True)
    store.patch(ancienne.session_id, archived=False)
    ressortie = store.get(ancienne.session_id)
    assert AP.est_du_projet(settings, ressortie)
    assert store._nom_wikichat(ressortie) != "demo-assistant"
    assert AP.active(store, "demo").session_id == neuve.session_id


def test_rangee_a_la_main_l_adresse_passe_a_la_suivante(store: SessionStore) -> None:
    rangee = AP.ouvrir(store, "demo")
    store.patch(rangee.session_id, archived=True)
    assert AP.active(store, "demo") is None
    neuve = AP.ouvrir(store, "demo")
    assert neuve.session_id != rangee.session_id
    assert store.get(rangee.session_id).nom_wikichat == ""


@pytest.mark.parametrize("slug", ["absent", "wikichat-memory", "", "../demo"])
def test_pas_d_assistant_hors_d_un_projet(store: SessionStore, slug: str) -> None:
    with pytest.raises(ValueError):
        AP.ouvrir(store, slug)


def test_pas_d_assistant_pour_un_projet_range(settings: AtelierSettings, store: SessionStore) -> None:
    ProjectStore(settings).patch("demo", archived=True)
    with pytest.raises(ValueError, match="rangé"):
        AP.ouvrir(store, "demo")


def _fiche(store: SessionStore, **champs: Any) -> Any:
    rec = AP.ouvrir(store, "demo")
    for cle, valeur in champs.items():
        setattr(rec, cle, valeur)
    return rec


@pytest.mark.parametrize(
    "champs",
    [{"kind": "code"}, {"slug": "autre"}, {"slug": ""}, {"cwd": ""}, {"lance_par": "wikichat:trigger:x"}],
    ids=["type", "autre-projet", "sans-projet", "sans-dossier", "lancee"],
)
def test_dans_le_doute_ce_n_est_pas_lui(settings: AtelierSettings, store: SessionStore, champs: dict[str, str]) -> None:
    assert not AP.est_du_projet(settings, _fiche(store, **champs))


def test_un_dossier_d_ailleurs_n_est_pas_le_sien(settings: AtelierSettings, store: SessionStore) -> None:
    for dossier in ("projects/demo", "wikichat-memory/assistant/sessions/x", "assistants/autre/sessions/x", "assistants/demo"):
        assert not AP.est_du_projet(settings, _fiche(store, cwd=str(settings.work_dir / dossier))), dossier


def test_dupliquee_elle_garde_les_droits_pas_l_adresse(settings: AtelierSettings, store: SessionStore) -> None:
    rec = AP.ouvrir(store, "demo")
    copie = store.create(slug="demo", kind="assistant_projet", title="copie")
    assert AP.est_du_projet(settings, copie) and not copie.nom_wikichat
    assert AP.active(store, "demo").session_id == rec.session_id


def test_ses_connecteurs_ne_se_choisissent_pas(store: SessionStore) -> None:
    rec = AP.ouvrir(store, "demo")
    avant = (Path(rec.cwd) / ".mcp.json").read_text(encoding="utf-8") if (Path(rec.cwd) / ".mcp.json").is_file() else ""
    with pytest.raises(ValueError, match="Assistant de projet"):
        store.patch_mcp_overlay(rec.session_id, {"blender": True})
    apres = (Path(rec.cwd) / ".mcp.json").read_text(encoding="utf-8") if (Path(rec.cwd) / ".mcp.json").is_file() else ""
    assert avant == apres


# ── Quand on en ouvre une neuve pendant que ses agents travaillent ───────


def _relais(store: SessionStore, lanceur: str, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any, list[str]]:
    """Le relais au lanceur, branché sur le vrai magasin ; rend aussi à qui chaque message est parti."""
    enfant = store.create(slug="demo", kind="code")
    lancement = Lancement(
        id="lc-1", origine=f"conversation:{lanceur}", acteur="", projet="demo", nom="verif",
        conversation=enfant.session_id, supervise=True, lanceur=lanceur,
    )
    lancements = SimpleNamespace(
        tous=lambda: [lancement], lire=lambda _i: lancement, _ecrire=lambda _l: None, dossier_a_lire=lambda _l: None
    )
    partis: list[str] = []
    monkeypatch.setattr(store, "send", lambda sid, _texte, **_k: partis.append(sid))
    relais = RelaisAuLanceur(
        store=store, lanceur=lancements, projets=Path(store.settings.projects_dir),
        attendre=lambda _s: None, en_fil=lambda travail: travail(),
    )
    return relais, lancement, partis


def test_les_nouvelles_de_ses_agents_suivent_l_assistant(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    ancienne = AP.ouvrir(store, "demo").session_id
    relais, lancement, partis = _relais(store, ancienne, monkeypatch)
    neuve = AP.ouvrir(store, "demo", neuve=True).session_id
    lancement.etat = "fini"
    relais.fin(lancement)
    ecrire = {"file_path": str(Path(store.settings.projects_dir) / "demo" / "a.txt"), "content": "x"}
    relais.demande("attendue", Demande(request_id="r1", session_id=lancement.conversation, outil="Write", arguments=ecrire))
    relais.demander(lancement.conversation, "Quelle couleur ?")
    assert partis == [neuve] * 3


def test_celles_du_general_restent_a_sa_conversation(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    AP.ouvrir(store, "demo")
    general = store.create(kind="assistant").session_id
    relais, lancement, partis = _relais(store, general, monkeypatch)
    store.patch(general, archived=True)
    lancement.etat = "fini"
    relais.fin(lancement)
    assert partis == [general]


def test_un_message_arrive_pendant_l_ouverture_ne_fait_pas_deux_porteuses(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    ancienne = AP.ouvrir(store, "demo").session_id
    creer = store.create

    def creer_puis_un_message(**k: Any) -> Any:
        rec = creer(**k)
        store._reservees.add(ancienne)  # un tour vient de se réserver
        return rec

    monkeypatch.setattr(store, "create", creer_puis_un_message)
    with pytest.raises(AP.Occupe):
        AP.ouvrir(store, "demo", neuve=True)
    assert [r.session_id for r in store.list_sessions("demo", include_archived=True)] == [ancienne]
    assert AP.active(store, "demo").session_id == ancienne
