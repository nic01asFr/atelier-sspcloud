"""L'équipe d'une conversation : qui travaille pour elle, et ce qui attend un accord.

Deux sortes d'agents travaillent pour une conversation :

- ses **sous-agents** (outil `Agent` de Claude Code). Le CLI tient le fil de
  chacun dans `<conversation>/subagents/agent-<id>.jsonl`, et sa fiche à côté
  (`.meta.json`) : l'Atelier n'en lisait rien ;
- les agents qu'elle a **lancés** dans un projet (`atelier_lancer_agent`) : une
  conversation à part, dont le lancement garde la fiche.

Ce module lit ce qui existe déjà ; il n'écrit rien et ne décide rien. Qui
répond à une demande suit la règle en place (`perimetre_du_lanceur`) : l'agent
pilote pour ce qui reste dans le projet, la personne pour le reste.
"""

from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.filtre_transcripts import filtre_pour
from mcp_gateway.atelier.journal import LectureDuFil, texte_dune_entree
from mcp_gateway.atelier.lancements import ATTEND, EN_COURS
from mcp_gateway.atelier.perimetre_du_lanceur import hors_perimetre
from mcp_gateway.atelier.relais_au_lanceur import lanceur_de
from mcp_gateway.atelier.vscode_handoff import dossier_transcripts_claude

MEMBRES_MAX = 200
FILS_GARDES_MAX = 400
LONGUEUR_MAX = 20_000
LONGUEUR_DE_L_ENTREE = 300
# Un fil qui a bougé depuis moins que cela est encore écrit, même si l'Atelier
# ne tient pas le tour (conversation menée dans VS Code).
SIGNE_RECENT_S = 120
FINS_DU_MODELE = ("end_turn", "stop_sequence")


def _lire_le_fil(chemin: Path) -> dict[str, Any]:
    """Ce qu'il faut savoir d'un fil de sous-agent, en une lecture."""
    lu: dict[str, Any] = {
        "mission": "", "modele": "", "debut": "", "dernier_signe": "", "etapes": 0,
        "derniere_etape": None, "reponse": "", "erreur": "", "outils": set(), "conclu": False,
    }
    with chemin.open(encoding="utf-8", errors="replace") as flux:
        for ligne in flux:
            try:
                e = json.loads(ligne)
            except json.JSONDecodeError:
                continue
            if not isinstance(e, dict) or e.get("type") not in ("user", "assistant"):
                continue
            message = e.get("message")
            if not isinstance(message, dict):
                continue
            heure = str(e.get("timestamp") or "")
            lu["debut"] = lu["debut"] or heure
            lu["dernier_signe"] = heure or lu["dernier_signe"]
            if e["type"] == "user":
                lu["conclu"] = False
                if not lu["mission"] and not e.get("isMeta"):
                    lu["mission"] = texte_dune_entree(e).strip()[:LONGUEUR_MAX]
                continue
            texte = texte_dune_entree(e).strip()[:LONGUEUR_MAX]
            if e.get("isApiErrorMessage"):
                lu.update(erreur=texte or "erreur du modèle", reponse="", conclu=True)
                continue
            lu.update(erreur="", conclu=message.get("stop_reason") in FINS_DU_MODELE)
            if message.get("model"):
                lu["modele"] = str(message["model"])
            if texte:
                lu["reponse"] = texte
            contenu = message.get("content")
            for bloc in contenu if isinstance(contenu, list) else []:
                if isinstance(bloc, dict) and bloc.get("type") == "tool_use":
                    lu["outils"].add(str(bloc.get("id") or ""))
                    lu["etapes"] += 1
                    lu["derniere_etape"] = _etape(bloc)
                    # Ce qui précède un outil l'annonçait : ce n'est pas la réponse.
                    lu["reponse"] = ""
    return lu


def _etape(bloc: dict[str, Any]) -> dict[str, Any]:
    """De quoi nommer l'étape à l'écran : ses textes courts, pas tout ce qu'elle porte."""
    entree = bloc.get("input")
    textes = {
        str(k): v[:LONGUEUR_DE_L_ENTREE]
        for k, v in (entree.items() if isinstance(entree, dict) else ())
        if isinstance(v, str)
    }
    return {"name": str(bloc.get("name") or ""), "input": textes}


def _fiche(fil: Path) -> dict[str, Any]:
    try:
        lue = json.loads(fil.with_suffix("").with_suffix(".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return lue if isinstance(lue, dict) else {}


def _etat_du_sous_agent(lu: dict[str, Any], fiche: dict[str, Any], actif: bool) -> str:
    fini = bool(fiche["finished"]) if "finished" in fiche else lu["conclu"]
    if fini or lu["conclu"]:
        if lu["erreur"]:
            return "echec"
        return "fini" if lu["reponse"] else "sans_reponse"
    return "en_cours" if actif else "interrompu"


class Equipe:
    """La lecture de l'équipe, partagée par toutes les requêtes."""

    def __init__(self, *, settings: Any, store: Any, lanceur: Any) -> None:
        self.settings = settings
        self.store = store
        self.lanceur = lanceur
        self._fils = LectureDuFil(filtrer=filtre_pour(settings).texte, sous_agents=True)
        # chemin → ((taille, date), ce qu'on y a lu) : un fil fini ne se relit pas.
        self._lus: OrderedDict[Path, tuple[tuple[int, int], dict[str, Any]]] = OrderedDict()
        self._verrou = threading.Lock()

    def de(self, session_id: str) -> dict[str, Any]:
        """Les membres (les plus récents d'abord), et les demandes qui attendent."""
        rec = self._conversation(session_id)
        actif = self.store.harness.tour_en_cours(rec.session_id)
        sous_agents = [self._sous_agent(fil, actif) for fil in self._fichiers(rec)]
        lances = [
            l for l in self.lanceur.tous() if lanceur_de(l) in (rec.session_id, self.store.identifiant_claude(rec))
        ][:MEMBRES_MAX]
        demandes = self._demandes(rec, sous_agents, lances)
        attendent = {d["de"] for d in demandes}
        membres = [m for m, _outils in sous_agents] + [self._lance(l) for l in lances]
        for m in membres:
            if m["id"] in attendent:
                m.update(etat="attend", fin="")
        membres.sort(key=lambda m: m["debut"], reverse=True)
        return {
            "membres": filtre_pour(self.settings).nettoyer(membres),
            "demandes": demandes,
            "tour_en_cours": actif,
        }

    def fil(self, session_id: str, agent: str) -> str:
        """Le fil d'un sous-agent, au format de lignes que l'affichage lit déjà."""
        for fil in self._fichiers(self._conversation(session_id)):
            if _identifiant(fil) == agent:
                filtre = filtre_pour(self.settings)
                return "\n".join(filtre.texte(ligne) for ligne in self._fils.texte([fil]).split("\n"))
        raise KeyError(agent)

    def _conversation(self, session_id: str) -> Any:
        rec = self.store.get(session_id)
        if rec is None:
            raise KeyError(session_id)
        return rec

    def _fichiers(self, rec: Any) -> list[Path]:
        if not rec.cwd:
            return []
        dossier = dossier_transcripts_claude(Path(rec.cwd)) / self.store.identifiant_claude(rec) / "subagents"
        dates = {}
        for fil in dossier.rglob("agent-*.jsonl"):
            try:
                dates[fil] = fil.stat().st_mtime_ns
            except OSError:
                continue
        return sorted(dates, key=lambda f: dates[f], reverse=True)[:MEMBRES_MAX]

    def _lu(self, fil: Path) -> tuple[dict[str, Any], float]:
        """Ce que dit un fil, et depuis combien de secondes il n'a pas bougé."""
        etat = fil.stat()
        marque = (etat.st_size, etat.st_mtime_ns)
        with self._verrou:
            garde = self._lus.get(fil)
        if garde is None or garde[0] != marque:
            garde = (marque, _lire_le_fil(fil))
        with self._verrou:
            self._lus[fil] = garde
            self._lus.move_to_end(fil)
            while len(self._lus) > FILS_GARDES_MAX:
                self._lus.popitem(last=False)
        return garde[1], time.time() - etat.st_mtime

    def _sous_agent(self, fil: Path, tour_en_cours: bool) -> tuple[dict[str, Any], set[str]]:
        fiche = _fiche(fil)
        lu, immobile = self._lu(fil)
        etat = _etat_du_sous_agent(lu, fiche, tour_en_cours or immobile < SIGNE_RECENT_S)
        role = str(fiche.get("agentType") or "sous-agent")
        modele = str(fiche.get("model") or "")
        membre = {
            "id": _identifiant(fil),
            "genre": "sous_agent",
            "nom": str(fiche.get("description") or role),
            "role": role,
            "mission": lu["mission"],
            "modele": lu["modele"] or ("" if modele == "inherit" else modele),
            "etat": etat,
            "debut": lu["debut"],
            "fin": "" if etat == "en_cours" else lu["dernier_signe"],
            "dernier_signe": lu["dernier_signe"],
            "etapes": lu["etapes"],
            "derniere_etape": lu["derniere_etape"],
            "reponse": lu["reponse"],
            "erreur": lu["erreur"],
        }
        return membre, lu["outils"]

    def _lance(self, lancement: Any) -> dict[str, Any]:
        rec = self.store.get(lancement.conversation) if lancement.conversation else None
        return {
            "id": lancement.id,
            "genre": "lance",
            "nom": lancement.nom or lancement.id,
            "role": "agent lancé",
            "mission": lancement.message[:LONGUEUR_MAX],
            "modele": lancement.modele or (rec.model if rec else "") or "",
            "etat": "attend" if lancement.etat == ATTEND else lancement.etat,
            "debut": lancement.cree_le,
            "fin": lancement.fini_le,
            "dernier_signe": _date_du_fichier(rec.transcript_path) if rec else "",
            "etapes": 0,
            "derniere_etape": None,
            "reponse": lancement.texte[:LONGUEUR_MAX],
            "erreur": lancement.erreur,
            "conversation": lancement.conversation,
            "projet": lancement.projet,
        }

    def _demandes(
        self, rec: Any, sous_agents: list[tuple[dict[str, Any], set[str]]], lances: list[Any]
    ) -> list[dict[str, Any]]:
        """Ce qu'on attend pour elle, avec qui l'a demandé et qui peut répondre."""
        registre = self.store.harness.decisions
        actifs = {l.conversation: l for l in lances if l.etat in (EN_COURS, ATTEND) and l.conversation}
        # Une demande endormie se répond encore ; celle d'un tour disparu, non.
        attendues = {d.request_id: d for d in registre.orphelines() if d.veille}
        attendues.update({d.request_id: d for d in registre.en_attente()})
        sortie = []
        for d in sorted(attendues.values(), key=lambda d: d.posee_le):
            if d.session_id in actifs:
                l = actifs[d.session_id]
                raison = hors_perimetre(d, self.lanceur.racine_du_projet(l), self.lanceur.dossier_a_lire(l)) if l.supervise else ""
                de, nom, repond = l.id, l.nom or l.id, "pilote" if raison is None else "personne"
            elif d.session_id == rec.session_id:
                auteur = next((m for m, outils in sous_agents if d.tool_use_id and d.tool_use_id in outils), None)
                de, nom = (auteur["id"], auteur["nom"]) if auteur else ("", "")
                raison, repond = "", "personne"
            else:
                continue
            sortie.append({**d.to_dict(), "de": de, "de_nom": nom, "repond": repond, "pourquoi": raison or ""})
        return sortie


def _identifiant(fil: Path) -> str:
    return fil.stem.removeprefix("agent-")


def _date_du_fichier(chemin: str) -> str:
    try:
        return datetime.fromtimestamp(Path(chemin).stat().st_mtime, timezone.utc).isoformat()
    except OSError:
        return ""
