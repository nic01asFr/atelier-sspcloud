"""Un connecteur réservé aux Assistants : jamais distribué, un seul Assistant à la fois.

Le pool est le vrai (`gateway.db`), la garde aussi ; seul le client du service
est remplacé, pour compter ce qui lui parvient vraiment.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest

from mcp_gateway.atelier import reserve_assistant as R
from mcp_gateway.atelier.commandes import profils
from mcp_gateway.atelier.commandes.journal import Journal
from mcp_gateway.atelier.gateway_mcp import IntegratedMcpStore
from mcp_gateway.atelier.outils_conversation import CONVERSATION_APPELANTE
from mcp_gateway.bundles import BundleSession
from mcp_gateway.catalog import load_catalog
from mcp_gateway.compositions import CompositionService
from mcp_gateway.db import connect
from mcp_gateway.mcp import McpGateway
from mcp_gateway.upstream import UpstreamPool
from mcp_gateway.upstream.pool import AppelRefuse

CATALOGUE = Path(__file__).resolve().parents[1] / "mcp" / "catalog.yaml"
TEL = {"type": "http", "url": "http://tel.invalid/mcp", "headers": {"Authorization": "Bearer jeton-tel-0123456789"}}


class Horloge:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


class Service:
    """Le service d'en face : il note ce qui lui arrive et répond ce qu'on lui dit."""

    def __init__(self) -> None:
        self.recus: list[tuple[str, dict[str, Any]]] = []
        self.reponse: Any = {"content": [{"type": "text", "text": "fait"}]}
        self.attente: asyncio.Event | None = None
        self.tools = [{"name": n, "description": "", "inputSchema": {"type": "object"}} for n in ("device_status", "device_action", "get_screen")]
        self.error = None
        self.url = "http://tel.invalid/mcp"

    async def call_tool(self, outil: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.recus.append((outil, arguments))
        if self.attente is not None:
            await self.attente.wait()
        if isinstance(self.reponse, Exception):
            raise self.reponse
        return self.reponse


@contextlib.contextmanager
def comme(conversation: str, profil: str = profils.PROFIL_ASSISTANT) -> Iterator[None]:
    a, b = CONVERSATION_APPELANTE.set(conversation), profils.PROFIL_APPELANT.set(profil)
    try:
        yield
    finally:
        CONVERSATION_APPELANTE.reset(a)
        profils.PROFIL_APPELANT.reset(b)


@pytest.fixture()
def banc(tmp_path: Path):
    conn = connect(tmp_path / "gateway.db")
    store = IntegratedMcpStore(conn)
    store.upsert("tel", R.avec_reserve(TEL, True))
    store.upsert("ouvert", {"type": "http", "url": "http://ouvert.invalid/mcp"})
    horloge = Horloge()
    journal = Journal(tmp_path / "journal")
    pool = UpstreamPool(load_catalog(CATALOGUE), conn)
    pool.garde = R.GardeDesAssistants(tour=R.TourDeRole(horloge=horloge), journal=lambda: journal)
    tel, ouvert = Service(), Service()
    pool._clients = {"registry:tel": tel, "registry:ouvert": ouvert}
    return pool, tel, ouvert, horloge, journal


def _appeler(pool: UpstreamPool, conversation: str, outil: str = "tel__device_action", profil: str = "assistant", **args: Any) -> Any:
    with comme(conversation, profil):
        return asyncio.run(pool.call(outil, args))


# ── La marque et la distribution ────────────────────────────────────────


def test_la_marque_se_pose_et_se_leve_sans_toucher_au_reste() -> None:
    cfg = {**TEL, "_metadata": {"name": "tel", "atelier": {"accords": {"headers.Authorization": {"secret": "tel"}}}}}
    reserve = R.avec_reserve(cfg, True)
    assert R.est_reserve(reserve) and not R.est_reserve(cfg)
    assert reserve["_metadata"]["atelier"]["accords"] == cfg["_metadata"]["atelier"]["accords"]
    assert R.avec_reserve(reserve, False) == cfg


@pytest.mark.parametrize("cfg", [None, {}, {"_metadata": None}, {"_metadata": {"atelier": []}}, {"atelier": {"reserve": "assistant"}}])
def test_une_entree_sans_marque_n_est_pas_reservee(cfg: Any) -> None:
    assert R.est_reserve(cfg) is False


def test_une_marque_inconnue_reste_fermee() -> None:
    # Une valeur qu'on ne sait pas lire ne doit pas ouvrir le connecteur à tous.
    assert R.est_reserve({"_metadata": {"atelier": {"reserve": "autre-chose"}}}) is True


def test_un_connecteur_reserve_n_est_jamais_distribue(banc) -> None:
    store = IntegratedMcpStore(banc[0].db)
    assert set(store.enabled_mcp_servers()) == {"ouvert"}
    assert set(store.connecteurs_reserves()) == {"tel"}


def test_reecrire_une_entree_garde_la_reservation(banc) -> None:
    store = IntegratedMcpStore(banc[0].db)
    store.upsert("tel", {"type": "http", "url": "http://autre.invalid/mcp"})
    assert set(store.enabled_mcp_servers()) == {"ouvert"}
    store.import_mcp_servers({"tel": {"type": "http", "url": "http://encore.invalid/mcp"}})
    assert set(store.enabled_mcp_servers()) == {"ouvert"}
    store.import_mcp_servers({"tel": {"type": "http", "url": "http://encore.invalid/mcp"}}, replace=True)
    assert set(store.enabled_mcp_servers()) == set()


def test_le_jeton_n_est_ni_dans_un_projet_ni_dans_les_variables(atelier: Any) -> None:
    from mcp_gateway.atelier.mcp_sync import lier_le_projet, sync_summary

    settings = atelier.app.state.settings
    conn = connect(settings.gateway_db_path)
    IntegratedMcpStore(conn).upsert("tel", R.avec_reserve(TEL, True))
    conn.close()
    projet = settings.projects_dir / "carte"
    projet.mkdir(parents=True)
    lier_le_projet(settings, projet)
    sync_summary(settings)
    assert "tel" not in json.loads((projet / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    fautifs = [
        str(f)
        for f in settings.work_dir.rglob("*")
        if f.is_file() and not f.name.startswith("gateway.db") and b"jeton-tel-0123456789" in f.read_bytes()
    ]
    assert fautifs == []


def test_la_sauvegarde_de_l_instance_cite_le_connecteur_reserve(atelier: Any) -> None:
    from mcp_gateway.atelier.instance_git import _pool

    settings = atelier.app.state.settings
    conn = connect(settings.gateway_db_path)
    IntegratedMcpStore(conn).upsert("tel", R.avec_reserve(TEL, True))
    conn.close()
    lu = {c["nom"]: c for c in json.loads(_pool(settings))["connecteurs"]}
    assert lu["tel"] == {"nom": "tel", "transport": "http", "actif": True, "reserve": "assistant"}
    assert "jeton-tel" not in _pool(settings)


# ── Qui passe ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("conversation, profil", [("c-1", "code"), ("", ""), ("c-1", ""), ("", "assistant")])
def test_hors_d_un_assistant_rien_ne_part(banc, conversation: str, profil: str) -> None:
    pool, tel, *_ = banc
    for outil in ("tel__device_action", "tel__device_status"):
        with pytest.raises(AppelRefuse, match="réservé aux sessions Assistant"):
            _appeler(pool, conversation, outil, profil)
    assert tel.recus == []


def test_un_assistant_passe_et_les_autres_connecteurs_ne_changent_pas(banc) -> None:
    pool, tel, ouvert, *_ = banc
    assert _appeler(pool, "a", texte="x") == {"content": [{"type": "text", "text": "fait"}]}
    assert tel.recus == [("device_action", {"texte": "x"})]
    _appeler(pool, "", "ouvert__device_action", "")
    assert len(ouvert.recus) == 1


# ── Le tour de rôle ─────────────────────────────────────────────────────


def test_un_seul_assistant_a_la_fois_puis_la_main_se_libere(banc) -> None:
    pool, tel, _, horloge, _ = banc
    _appeler(pool, "a")
    horloge.t += 100
    with pytest.raises(AppelRefuse, match=r"occupé par un autre Assistant.*20 s"):
        _appeler(pool, "b")
    _appeler(pool, "a")  # la main repart pour 120 s
    horloge.t += 119
    with pytest.raises(AppelRefuse, match="occupé"):
        _appeler(pool, "b")
    horloge.t += 1
    _appeler(pool, "b")
    assert len(tel.recus) == 3


def test_l_etat_se_lit_sans_prendre_la_main(banc) -> None:
    pool, tel, *_ = banc
    _appeler(pool, "a", "tel__device_status")
    _appeler(pool, "b")
    _appeler(pool, "a", "tel__device_status")
    assert [r[0] for r in tel.recus] == ["device_status", "device_action", "device_status"]


def test_une_action_ratee_garde_la_main(banc) -> None:
    pool, tel, *_ = banc
    tel.reponse = RuntimeError("coupure")
    with pytest.raises(RuntimeError, match="coupure"):
        _appeler(pool, "a")
    with pytest.raises(AppelRefuse, match="occupé"):
        _appeler(pool, "b")


OCCUPE = {"content": [{"type": "text", "text": "telephone occupe par un autre acces, reessaie dans 40 s au plus"}], "isError": True}


def test_un_service_deja_occupe_ne_donne_pas_la_main(banc) -> None:
    pool, tel, *_ = banc
    tel.reponse = OCCUPE
    assert _appeler(pool, "a") == OCCUPE  # le message du service arrive tel quel
    tel.reponse = {"content": [{"type": "text", "text": "fait"}]}
    _appeler(pool, "b")
    assert len(tel.recus) == 2


def test_un_service_deja_occupe_ne_prolonge_pas_la_main(banc) -> None:
    pool, tel, _, horloge, _ = banc
    _appeler(pool, "a")
    horloge.t += 100
    tel.reponse = OCCUPE
    _appeler(pool, "a")
    horloge.t += 20
    _appeler(pool, "b")
    assert len(tel.recus) == 3


def test_un_succes_qui_parle_d_occupation_garde_la_main(banc) -> None:
    # Le texte d'un écran peut contenir « occupé » : seul un refus du service compte.
    pool, tel, *_ = banc
    tel.reponse = {"content": [{"type": "text", "text": "telephone occupe par un autre acces"}]}
    _appeler(pool, "a")
    with pytest.raises(AppelRefuse, match="occupé"):
        _appeler(pool, "b")


def test_un_appel_long_garde_la_main_jusqu_a_sa_fin(banc) -> None:
    pool, tel, _, horloge, _ = banc

    async def scenario() -> None:
        tel.attente = asyncio.Event()
        with comme("a"):
            long = asyncio.create_task(pool.call("tel__device_action", {}))
        await asyncio.sleep(0)
        horloge.t += 500
        with comme("b"), pytest.raises(AppelRefuse, match="occupé"):
            await pool.call("tel__device_action", {})
        tel.attente.set()
        await long
        horloge.t += 119
        with comme("b"), pytest.raises(AppelRefuse, match="occupé"):
            await pool.call("tel__device_action", {})
        horloge.t += 1
        with comme("b"):
            await pool.call("tel__device_action", {})

    asyncio.run(scenario())
    assert len(tel.recus) == 2


def test_un_appel_annule_ne_bloque_pas_le_connecteur_pour_toujours(banc) -> None:
    pool, tel, _, horloge, _ = banc

    async def scenario() -> None:
        tel.attente = asyncio.Event()
        with comme("a"):
            long = asyncio.create_task(pool.call("tel__device_action", {}))
        await asyncio.sleep(0)
        long.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await long
        tel.attente = None
        horloge.t += 120
        with comme("b"):
            await pool.call("tel__device_action", {})

    asyncio.run(scenario())
    assert len(tel.recus) == 2


def _suivre(pool: UpstreamPool, au_travail: set[str]) -> None:
    pool.garde.tour.au_travail = au_travail.__contains__


def test_un_assistant_qui_a_fini_de_repondre_rend_la_main(banc) -> None:
    pool, tel, *_ = banc
    au_travail = {"a", "b"}
    _suivre(pool, au_travail)
    _appeler(pool, "a")
    with pytest.raises(AppelRefuse, match="occupé"):
        _appeler(pool, "b")
    au_travail.discard("a")
    _appeler(pool, "b")
    assert len(tel.recus) == 2


def test_un_assistant_encore_au_travail_ne_garde_pas_la_main_sans_agir(banc) -> None:
    # Il attend peut-être une réponse de la personne : les deux minutes restent la limite.
    pool, tel, _, horloge, _ = banc
    _suivre(pool, {"a", "b"})
    _appeler(pool, "a")
    horloge.t += 120
    _appeler(pool, "b")
    assert len(tel.recus) == 2


def test_une_session_que_l_atelier_ne_suit_pas_garde_ses_deux_minutes(banc) -> None:
    # Dans VS Code ou un terminal, l'Atelier ne voit jamais le tour : son absence ne dit pas qu'il est fini.
    pool, tel, _, horloge, _ = banc
    _suivre(pool, {"b"})
    _appeler(pool, "a")
    with pytest.raises(AppelRefuse, match="occupé"):
        _appeler(pool, "b")
    horloge.t += 120
    _appeler(pool, "b")
    assert len(tel.recus) == 2


def test_la_fin_du_tour_ne_coupe_pas_un_geste_en_route(banc) -> None:
    pool, tel, *_ = banc
    au_travail = {"a", "b"}
    _suivre(pool, au_travail)

    async def scenario() -> None:
        tel.attente = asyncio.Event()
        with comme("a"):
            long = asyncio.create_task(pool.call("tel__device_action", {}))
        await asyncio.sleep(0)
        au_travail.discard("a")
        with comme("b"), pytest.raises(AppelRefuse, match="occupé"):
            await pool.call("tel__device_action", {})
        tel.attente.set()
        await long
        with comme("b"):
            await pool.call("tel__device_action", {})

    asyncio.run(scenario())
    assert len(tel.recus) == 2


def test_apres_une_main_rendue_on_relit_aussi_d_abord(banc) -> None:
    pool, tel, *_ = banc
    au_travail = {"a", "b"}
    _suivre(pool, au_travail)
    _appeler(pool, "a")
    au_travail.discard("a")
    _appeler(pool, "b")
    au_travail.symmetric_difference_update({"a", "b"})
    with pytest.raises(AppelRefuse, match="relis d'abord"):
        _appeler(pool, "a")
    assert len(tel.recus) == 2


def test_le_refus_demande_de_le_dire_a_la_personne_sans_insister(banc) -> None:
    pool, *_ = banc
    _appeler(pool, "a")
    with pytest.raises(AppelRefuse) as refus:
        _appeler(pool, "b")
    texte = str(refus.value)
    assert "N'insiste pas" in texte and "dis à la personne" in texte and "120 s" in texte
    assert "réessaie dans" not in texte


def test_l_atelier_dit_a_la_garde_quelles_sessions_travaillent(atelier: Any) -> None:
    app = atelier.app
    app.state.pool = SimpleNamespace(garde=None)
    R.brancher_la_garde(app)
    au_travail = app.state.pool.garde.tour.au_travail
    assert au_travail("inconnue") is False
    with app.state.store._verrou_des_tours:
        app.state.store._reservees.add("a")
    try:
        assert au_travail("a") is True
    finally:
        app.state.store._reservees.discard("a")
    assert au_travail("a") is False


def test_qui_reprend_la_main_apres_un_autre_relit_d_abord(banc) -> None:
    pool, tel, _, horloge, _ = banc
    _appeler(pool, "a")
    horloge.t += 120
    _appeler(pool, "b")
    horloge.t += 120
    with pytest.raises(AppelRefuse, match="Rien n'a été fait"):
        _appeler(pool, "a")
    assert len(tel.recus) == 2
    with pytest.raises(AppelRefuse, match="occupé"):
        _appeler(pool, "b")  # l'avertissement a donné la main à « a »
    _appeler(pool, "a")
    assert len(tel.recus) == 3


def test_un_service_occupe_ne_fait_pas_croire_qu_un_autre_a_agi(banc) -> None:
    pool, tel, _, horloge, _ = banc
    _appeler(pool, "a")
    horloge.t += 120
    tel.reponse = OCCUPE
    _appeler(pool, "b")  # « b » n'a rien fait
    tel.reponse = {"content": [{"type": "text", "text": "fait"}]}
    assert _appeler(pool, "a")["content"][0]["text"] == "fait"


def test_deux_appels_ensemble_dont_un_refuse_gardent_la_main_de_celui_qui_a_agi(banc) -> None:
    pool, tel, _, horloge, _ = banc

    async def scenario() -> None:
        portes = [asyncio.Event(), asyncio.Event()]
        reponses = [{"content": [{"type": "text", "text": "fait"}]}, OCCUPE]

        async def call_tool(outil: str, arguments: dict[str, Any]) -> dict[str, Any]:
            tel.recus.append((outil, arguments))
            i = arguments["i"]
            await portes[i].wait()
            return reponses[i]

        tel.call_tool = call_tool  # type: ignore[method-assign]
        with comme("a"):
            t = [asyncio.create_task(pool.call("tel__device_action", {"i": i})) for i in (0, 1)]
        await asyncio.sleep(0)
        horloge.t += 100
        portes[0].set()
        await t[0]
        portes[1].set()
        await t[1]
        horloge.t += 25
        with comme("b"), pytest.raises(AppelRefuse, match="95 s"):
            await pool.call("tel__device_action", {"i": 0})

    asyncio.run(scenario())


def test_pendant_un_geste_long_l_attente_annoncee_n_est_pas_une_seconde(banc) -> None:
    pool, tel, _, horloge, _ = banc

    async def scenario() -> None:
        tel.attente = asyncio.Event()
        with comme("a"):
            long = asyncio.create_task(pool.call("tel__device_action", {}))
        await asyncio.sleep(0)
        horloge.t += 500
        with comme("b"), pytest.raises(AppelRefuse, match="120 s"):
            await pool.call("tel__device_action", {})
        tel.attente.set()
        await long

    asyncio.run(scenario())


def test_chaque_connecteur_a_son_tour(banc) -> None:
    pool, _, ouvert, *_ = banc
    IntegratedMcpStore(pool.db).upsert("ouvert", R.avec_reserve({"type": "http", "url": "http://ouvert.invalid/mcp"}, True))
    _appeler(pool, "a")
    _appeler(pool, "b", "ouvert__device_action")
    assert len(ouvert.recus) == 1


# ── Le journal ──────────────────────────────────────────────────────────


def test_le_journal_dit_qui_et_quel_outil_jamais_le_contenu(banc) -> None:
    pool, tel, _, _, journal = banc
    tel.reponse = {"content": [{"type": "text", "text": "ECRAN-PRIVE"}]}
    _appeler(pool, "a", texte="SAISIE-PRIVEE")
    _appeler(pool, "a", "tel__device_status")
    lignes = journal.lire(limite=10)
    assert len(lignes) == 1
    ligne = lignes[0]
    assert (ligne["acteur"], ligne["objet"], ligne["resultat"]) == ("conversation:a", {"type": "connecteur", "id": "tel"}, "fait")
    assert ligne["action"]["outil"] == "device_action"
    brut = json.dumps(lignes, ensure_ascii=False)
    assert "SAISIE-PRIVEE" not in brut and "ECRAN-PRIVE" not in brut


def test_un_journal_en_panne_ne_perd_pas_la_reponse(banc) -> None:
    pool, tel, *_ = banc

    class EnPanne:
        def ecrire(self, _: Any) -> None:
            raise OSError("disque plein")

    pool.garde = R.GardeDesAssistants(journal=lambda: EnPanne())
    assert _appeler(pool, "a")["content"][0]["text"] == "fait"


# ── Par la vraie passerelle ─────────────────────────────────────────────


@pytest.fixture()
def passerelle(banc) -> McpGateway:
    pool = banc[0]

    async def rien(*_: Any, **__: Any) -> dict[str, Any]:
        return {}

    return McpGateway(pool.catalog, BundleSession(pool.catalog), pool, CompositionService(pool.db, rien))


def _noms(passerelle: McpGateway) -> set[str]:
    return {t["name"] for t in passerelle._resolve_exposed(None)["tools"]}


def test_seul_un_assistant_voit_les_outils_reserves(passerelle: McpGateway) -> None:
    with comme("a"):
        assert "tel__device_action" in _noms(passerelle)
    with comme("", ""):
        vus = _noms(passerelle)
    assert "ouvert__device_action" in vus and not any(n.startswith("tel__") for n in vus)


def test_par_gateway_call_tool_le_refus_se_lit_et_n_invente_pas_un_nom_inconnu(passerelle: McpGateway, banc) -> None:
    tel = banc[1]
    demande = {"name": "tel__device_action", "arguments": {}}
    with comme("", ""):
        refus = asyncio.run(passerelle.tools_call("gateway_call_tool", demande, None))
    texte = " ".join(b["text"] for b in refus["content"])
    assert refus["isError"] and "réservé aux sessions Assistant" in texte
    assert "Nom inconnu" not in texte and "Upstream error" not in texte
    assert tel.recus == []


def test_une_image_passe_telle_quelle_et_l_occupation_se_lit(passerelle: McpGateway, banc) -> None:
    tel = banc[1]
    tel.reponse = {"content": [{"type": "image", "data": "AAAA", "mimeType": "image/jpeg"}]}
    demande = {"name": "tel__get_screen", "arguments": {}}
    with comme("a"):
        assert asyncio.run(passerelle.tools_call("gateway_call_tool", demande, None))["content"] == tel.reponse["content"]
    with comme("b"):
        refus = asyncio.run(passerelle.tools_call("gateway_call_tool", demande, None))
    assert refus["isError"] and "occupé par un autre Assistant" in refus["content"][0]["text"]
    assert "Upstream error" not in refus["content"][0]["text"]


def test_la_garde_de_l_atelier_ecrit_au_journal_du_service(banc) -> None:
    from types import SimpleNamespace

    pool, _, _, _, journal = banc
    app = SimpleNamespace(state=SimpleNamespace(pool=pool))
    R.brancher_la_garde(app)
    app.state.journal_unique = journal  # posé après la garde, comme il peut l'être au démarrage
    _appeler(pool, "a")
    assert [e["acteur"] for e in journal.lire(limite=5)] == ["conversation:a"]


# ── Les commandes ───────────────────────────────────────────────────────


def _executer(atelier: Any, nom: str, arguments: dict[str, Any], personne: bool = False) -> Any:
    from mcp_gateway.atelier.commandes.catalogue import contexte_interface
    from mcp_gateway.atelier.commandes.modele import ORIGINE_MCP, Contexte

    ctx = contexte_interface() if personne else Contexte(acteur="conversation:a", origine=ORIGINE_MCP)
    return asyncio.run(atelier.app.state.commandes.executer(nom, arguments, ctx))


def _entree(atelier: Any, nom: str) -> Any:
    from mcp_gateway.registry import get_registry_server

    conn = connect(atelier.app.state.settings.gateway_db_path)
    try:
        return get_registry_server(conn, nom)
    finally:
        conn.close()


def _poser(atelier: Any, nom: str, cfg: dict[str, Any]) -> None:
    conn = connect(atelier.app.state.settings.gateway_db_path)
    try:
        IntegratedMcpStore(conn).upsert(nom, cfg)
    finally:
        conn.close()


@pytest.fixture()
def sondes(atelier: Any) -> list[str]:
    from mcp_gateway.atelier.commandes.creations import ServicesCreations

    vues: list[str] = []

    async def sonder(nom: str) -> dict[str, Any]:
        vues.append(nom)
        return {"sonde": "connected", "online": True, "tools": 4}

    atelier.app.state.creations = ServicesCreations(sonder=sonder)
    return vues


def test_ajouter_un_connecteur_reserve_le_dit_dans_l_apercu_puis_le_marque(atelier: Any, sondes: list[str]) -> None:
    arguments = {"nom": "tel", "url": "http://tel.invalid/mcp", "reserve_assistant": True}
    apercu = _executer(atelier, "atelier_connecteur_ajouter", arguments)
    assert "réservé aux sessions Assistant" in apercu.charge["apercu"]["effet"]
    assert "hérite" not in apercu.charge["apercu"]["effet"]
    fait = _executer(atelier, "atelier_connecteur_ajouter", {**arguments, "confirmation": apercu.charge["confirmation"]})
    assert fait.statut == "fait", fait.charge
    assert R.est_reserve(_entree(atelier, "tel").config)


def test_un_connecteur_reserve_ne_se_donne_pas_a_un_projet(atelier: Any, sondes: list[str]) -> None:
    (atelier.app.state.settings.projects_dir / "carte").mkdir(parents=True)
    arguments = {"nom": "tel", "url": "http://tel.invalid/mcp", "reserve_assistant": True, "projets": ["carte"]}
    refus = _executer(atelier, "atelier_connecteur_ajouter", arguments)
    assert refus.statut == "refus" and "projets" in refus.charge["erreur"]
    _poser(atelier, "tel", R.avec_reserve(TEL, True))
    refus = _executer(atelier, "atelier_connecteur_choisir", {"projet": "carte", "connecteurs": ["tel"]})
    assert refus.statut == "refus" and "réservé aux sessions Assistant" in refus.charge["erreur"]


def test_retirer_puis_reprendre_garde_la_reservation(atelier: Any, sondes: list[str]) -> None:
    _poser(atelier, "tel", R.avec_reserve(TEL, True))
    assert _executer(atelier, "atelier_connecteur_retirer", {"nom": "tel"}).statut == "fait"
    demande = {"nom": "tel", "reprendre": True}
    apercu = _executer(atelier, "atelier_connecteur_ajouter", demande)
    assert _executer(atelier, "atelier_connecteur_ajouter", {**demande, "confirmation": apercu.charge["confirmation"]}).statut == "fait"
    assert R.est_reserve(_entree(atelier, "tel").config)


def test_seule_la_personne_reserve_ou_rouvre_un_connecteur_existant(atelier: Any, sondes: list[str]) -> None:
    _poser(atelier, "tel", TEL)
    demande = {"nom": "tel", "reserve_assistant": True}
    assert _executer(atelier, "atelier_connecteur_modifier", demande).statut == "refus"
    assert not R.est_reserve(_entree(atelier, "tel").config)
    fait = _executer(atelier, "atelier_connecteur_modifier", demande, personne=True)
    assert fait.statut == "fait", fait.charge
    assert R.est_reserve(_entree(atelier, "tel").config)
    assert _entree(atelier, "tel").config["headers"] == TEL["headers"]
    encore = _executer(atelier, "atelier_connecteur_modifier", demande, personne=True)
    assert encore.statut == "refus" and "rien à modifier" in encore.charge["erreur"]
    _executer(atelier, "atelier_connecteur_modifier", {"nom": "tel", "reserve_assistant": False}, personne=True)
    assert not R.est_reserve(_entree(atelier, "tel").config)


@pytest.mark.parametrize("en_tetes, accords, averti", [({"X-Zone": "a"}, {}, False), ({}, {"headers.X": {"secret": "tel"}}, True), (TEL["headers"], {}, True)])
def test_reserver_apres_coup_rappelle_que_le_secret_a_pu_etre_lu(atelier: Any, sondes: list[str], en_tetes: dict, accords: dict, averti: bool) -> None:
    _poser(atelier, "tel", {**TEL, "headers": en_tetes, "_metadata": {"name": "tel", "atelier": {"accords": accords}}})
    fait = _executer(atelier, "atelier_connecteur_modifier", {"nom": "tel", "reserve_assistant": True}, personne=True)
    assert ("ont pu lire" in fait.charge.get("avertissement", "")) == averti


def test_changer_l_adresse_garde_la_reservation(atelier: Any, sondes: list[str]) -> None:
    _poser(atelier, "tel", R.avec_reserve(TEL, True))
    demande = {"nom": "tel", "url": "http://autre.invalid/mcp"}
    assert _executer(atelier, "atelier_connecteur_modifier", demande, personne=True).statut == "fait"
    assert R.est_reserve(_entree(atelier, "tel").config)


def test_un_secret_accorde_ou_renouvele_reconnecte_la_passerelle(atelier: Any, sondes: list[str]) -> None:
    # La passerelle garde les en-têtes de sa dernière connexion : sans cela, elle resterait sans le jeton.
    dossier = atelier.app.state.settings.secrets_dir
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "tel").write_text("jeton-un-0123456789", encoding="utf-8")
    (dossier / "tel").chmod(0o600)
    _poser(atelier, "tel", R.avec_reserve({"type": "http", "url": "http://tel.invalid/mcp"}, True))
    accord = {"nom": "tel", "champ": "headers.Authorization", "secret": "tel", "schema": "Bearer"}
    fait = _executer(atelier, "atelier_connecteur_accorder", accord, personne=True)
    assert fait.statut == "fait", fait.charge
    assert sondes == ["tel"]
    assert R.est_reserve(_entree(atelier, "tel").config)
    _executer(atelier, "atelier_connecteur_renouveler", {"nom": "tel"}, personne=True)
    assert sondes == ["tel"]  # rien n'a changé : rien à reconnecter
    (dossier / "tel").write_text("jeton-deux-0123456789", encoding="utf-8")
    _executer(atelier, "atelier_connecteur_renouveler", {"nom": "tel"}, personne=True)
    assert sondes == ["tel", "tel"]


# ── Après la relecture ──────────────────────────────────────────────────


def test_reserver_retire_le_connecteur_des_projets_qui_l_avaient(atelier: Any, sondes: list[str]) -> None:
    from mcp_gateway.atelier.mcp_sync import lier_le_projet, sync_summary, write_project_binding

    settings = atelier.app.state.settings
    _poser(atelier, "tel", TEL)
    herite, choisi = (settings.projects_dir / n for n in ("herite", "choisi"))
    for p in (herite, choisi):
        p.mkdir(parents=True)
        lier_le_projet(settings, p)
    write_project_binding(settings, choisi, ["tel"])
    # Une déclaration propre au projet, avec un jeton que quelqu'un y a écrit en clair.
    fichier = choisi / ".mcp.json"
    lu = json.loads(fichier.read_text(encoding="utf-8"))
    lu["mcpServers"]["tel"] = {**TEL, "headersHelper": "x"}
    fichier.write_text(json.dumps(lu), encoding="utf-8")
    sync_summary(settings)
    assert all("tel" in json.loads((p / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"] for p in (herite, choisi))

    _executer(atelier, "atelier_connecteur_modifier", {"nom": "tel", "reserve_assistant": True}, personne=True)
    for p in (herite, choisi):
        ecrit = (p / ".mcp.json").read_text(encoding="utf-8")
        assert "tel" not in json.loads(ecrit)["mcpServers"] and "jeton-tel" not in ecrit
    # Rouvert, le choix du projet revaut.
    _executer(atelier, "atelier_connecteur_modifier", {"nom": "tel", "reserve_assistant": False}, personne=True)
    assert "tel" in json.loads(fichier.read_text(encoding="utf-8"))["mcpServers"]


def test_un_serveur_local_ne_se_reserve_pas(atelier: Any, sondes: list[str]) -> None:
    # La passerelle ne lance pas les serveurs locaux : réservé, il ne servirait plus à personne.
    refus = _executer(atelier, "atelier_connecteur_ajouter", {"nom": "loc", "commande": "npx", "reserve_assistant": True})
    assert refus.statut == "refus" and "serveur local" in refus.charge["erreur"]
    _poser(atelier, "loc", {"command": "npx", "args": ["x"]})
    refus = _executer(atelier, "atelier_connecteur_modifier", {"nom": "loc", "reserve_assistant": True}, personne=True)
    assert refus.statut == "refus" and "serveur local" in refus.charge["erreur"]


def test_l_echange_de_fichiers_par_projet_n_atteint_pas_un_connecteur_reserve(atelier: Any) -> None:
    # `atelier_app_deposer` parle au service avec le jeton de l'entrée, sans passer par le pool.
    from mcp_gateway.atelier.apps.service import ServiceApps

    cle = {"projets": {"amont": "http://tel.invalid"}, "vues": []}
    _poser(atelier, "tel", R.avec_reserve({**TEL, "atelier": cle}, True))
    _poser(atelier, "ouvert", {"type": "http", "url": "http://ouvert.invalid/mcp", "atelier": cle})
    pool = ServiceApps(atelier.app.state.settings).bureaux.pool()
    assert "projets" not in pool["tel"]["atelier"] and "vues" in pool["tel"]["atelier"]
    assert "projets" in pool["ouvert"]["atelier"]


def test_un_jeton_change_reconnecte_au_prochain_appel(banc) -> None:
    # Le jeton se change aussi depuis « Réglages > Secrets », qui ne sonde rien.
    pool, tel, *_ = banc
    connexions: list[str | None] = []

    async def connecter(key: str, url: str, transport: str, spec: Any = None, *, auth_header: str | None = None, extra_headers: Any = None) -> str:
        connexions.append(auth_header)
        pool._clients[key] = tel
        return "connected"

    pool._connect_spec = connecter  # type: ignore[method-assign]
    asyncio.run(pool.probe_registry_server("tel"))
    _appeler(pool, "a")
    assert connexions == ["Bearer jeton-tel-0123456789"]
    IntegratedMcpStore(pool.db).upsert("tel", {**TEL, "headers": {"Authorization": "Bearer jeton-neuf-0123456789"}})
    _appeler(pool, "a")
    _appeler(pool, "a")
    assert connexions == ["Bearer jeton-tel-0123456789", "Bearer jeton-neuf-0123456789"]


def test_une_sonde_ne_recopie_pas_le_secret_au_journal(atelier: Any) -> None:
    from mcp_gateway.atelier.commandes.creations import ServicesCreations

    async def bavarde(_: str) -> dict[str, Any]:
        return {"sonde": "error: 401 pour Bearer jeton-un-0123456789", "online": False, "error": "jeton-un-0123456789 refusé"}

    atelier.app.state.creations = ServicesCreations(sonder=bavarde)
    dossier = atelier.app.state.settings.secrets_dir
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "tel").write_text("jeton-un-0123456789", encoding="utf-8")
    (dossier / "tel").chmod(0o600)
    _poser(atelier, "tel", R.avec_reserve({"type": "http", "url": "http://tel.invalid/mcp"}, True))
    accord = {"nom": "tel", "champ": "headers.Authorization", "secret": "tel", "schema": "Bearer"}
    fait = _executer(atelier, "atelier_connecteur_accorder", accord, personne=True)
    assert fait.statut == "fait" and "refusé" in fait.charge["sonde"]["error"]
    assert "jeton-un" not in json.dumps(fait.charge, ensure_ascii=False)
    assert "jeton-un" not in json.dumps(atelier.app.state.commandes.journal.lire(limite=5), ensure_ascii=False)


# ── L'Assistant d'un projet ─────────────────────────────────────────────


@pytest.fixture()
def porte_projet(banc, passerelle: McpGateway) -> McpGateway:
    """La passerelle vue par l'Assistant d'un projet : le vrai catalogue de commandes, sans commande inscrite."""
    from mcp_gateway.atelier.commandes.catalogue import Catalogue

    pool, *_, journal = banc
    IntegratedMcpStore(pool.db).upsert("webtools", {"type": "http", "url": "http://web.invalid/mcp"})
    pool._clients["registry:webtools"] = Service()
    passerelle.outils_locaux = Catalogue(journal=journal)
    return passerelle


PROJET = profils.PROFIL_ASSISTANT_PROJET


def _listes(passerelle: McpGateway, profil: str) -> set[str]:
    with comme("a", profil):
        return {t["name"] for t in asyncio.run(passerelle.tools_list(None))}


def test_l_assistant_d_un_projet_recoit_le_telephone_et_le_web_directement(porte_projet: McpGateway) -> None:
    noms = _listes(porte_projet, PROJET)
    assert {n.split("__")[0] for n in noms} == {"tel", "webtools"}
    assert "tel__device_action" in noms


def test_un_agent_code_n_y_gagne_rien(porte_projet: McpGateway, banc) -> None:
    assert _listes(porte_projet, "code") == set()
    with comme("a", "code"):
        for nom in ("tel__device_action", "webtools__get_screen"):
            assert asyncio.run(porte_projet.tools_call(nom, {}, None))["isError"]
    assert banc[1].recus == [] and banc[0]._clients["registry:webtools"].recus == []


def test_l_assistant_d_un_projet_appelle_ces_deux_la_et_aucun_autre(porte_projet: McpGateway, banc) -> None:
    pool, tel, ouvert, *_ = banc
    with comme("a", PROJET):
        assert not asyncio.run(porte_projet.tools_call("tel__device_action", {"x": 1}, None))["isError"]
        assert not asyncio.run(porte_projet.tools_call("webtools__get_screen", {}, None))["isError"]
        for nom in ("ouvert__device_action", "inconnu__x", "gateway_call_tool", "tel"):
            assert asyncio.run(porte_projet.tools_call(nom, {"name": "ouvert__device_action"}, None))["isError"], nom
    assert (len(tel.recus), len(pool._clients["registry:webtools"].recus), ouvert.recus) == (1, 1, [])


def test_un_connecteur_eteint_ou_absent_n_est_pas_liste(porte_projet: McpGateway, banc) -> None:
    pool = banc[0]
    IntegratedMcpStore(pool.db).set_enabled("webtools", False)
    pool._clients.pop("registry:tel")
    assert _listes(porte_projet, PROJET) == set()


def test_les_deux_sortes_d_assistant_font_la_meme_queue(banc) -> None:
    pool, tel, *_ = banc
    au_travail = {"general", "projet"}
    _suivre(pool, au_travail)
    _appeler(pool, "general")
    with pytest.raises(AppelRefuse, match="occupé"):
        _appeler(pool, "projet", profil=PROJET)
    au_travail.discard("general")
    _appeler(pool, "projet", profil=PROJET)
    assert len(tel.recus) == 2


def test_un_agent_lance_sans_projet_n_a_pas_le_telephone(atelier: Any, banc) -> None:
    # Il naît dans le dossier de l'Assistant, avec son profil : sa fiche dit qu'il a été lancé.
    pool, tel, *_ = banc
    store = atelier.app.state.store
    lance, vrai = store.create(kind="assistant"), store.create(kind="assistant")
    lance.lance_par = "wikichat:trigger:veille"
    store.save(lance)
    app = SimpleNamespace(state=SimpleNamespace(pool=pool, store=store))
    R.brancher_la_garde(app)
    with pytest.raises(AppelRefuse, match="réservé aux sessions Assistant"):
        _appeler(pool, lance.session_id)
    assert tel.recus == []
    _appeler(pool, vrai.session_id)
    assert len(tel.recus) == 1
