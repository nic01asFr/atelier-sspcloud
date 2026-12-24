"""`atelier_suivi_atelier` : où en est l'Atelier, vu depuis son propre projet.

La couche « suivi » de `docs/vision/espace-code-atelier.md` § 3, en **lecture
seule** : ce qu'ont fait les agents lancés, ce qui attend la personne, les
branches prêtes à proposer, les défauts du registre. Chaque défaut porte les
gestes qu'on peut faire ensuite, écrits comme des appels de commande que la
personne ou un agent passe lui-même : le suivi ne lance rien (un lancement est
engageant : aperçu, puis « Oui »).

Le registre est un texte écrit à la main. On en lit l'identifiant, la gravité,
le titre et si un « Corrigé » y figure : c'est un repère, pas un état certain
(`corrige_annonce`).
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import LECTURE, Commande, Effet, Refus

NOM = "atelier_suivi_atelier"
REGISTRE = Path("docs") / "vision" / "registre-des-defauts.md"
_DEFAUT = re.compile(r"^- \*\*(?P<id>D-\d+)\s+\((?P<gravite>[CGMm])\)\s+[—-]\s+(?P<titre>[^*]+?)\*\*", re.M)
_LIMITE_DEFAUTS = 12
_LIMITE_SIGNALEMENTS = 12
_GRAVITE = {"C": 0, "G": 1, "M": 2, "m": 3}


def lire_les_defauts(depot: Path) -> list[dict[str, Any]]:
    """Les défauts du registre, du plus grave au moins grave. Vide si le registre est absent."""
    try:
        texte = (depot / REGISTRE).read_text(encoding="utf-8")
    except OSError:
        return []
    trouves = list(_DEFAUT.finditer(texte))
    defauts: list[dict[str, Any]] = []
    for i, m in enumerate(trouves):
        fin = trouves[i + 1].start() if i + 1 < len(trouves) else len(texte)
        bloc = texte[m.end():fin]
        # Le chapitre « Déjà corrigés » suit les défauts : on ne lit pas au-delà.
        bloc = bloc.split("\n## ", 1)[0]
        defauts.append(
            {
                "id": m["id"],
                "gravite": m["gravite"],
                "titre": " ".join(m["titre"].split()).rstrip("."),
                "corrige_annonce": "Corrigé" in bloc or "corrigé le" in bloc,
            }
        )
    defauts.sort(key=lambda d: (_GRAVITE[d["gravite"]], d["id"]))
    return defauts


def _git(depot: Path, *args: str) -> str:
    try:
        fini = subprocess.run(  # noqa: S603 — arguments fixés ici, pas de shell
            ["git", "-C", str(depot), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (fini.stdout or "").strip() if fini.returncode == 0 else ""


def branches_a_proposer(depot: Path) -> list[dict[str, Any]]:
    """Les branches `agent/*` et `claude/*` en avance sur main : du travail pas encore décrit à la personne."""
    base = next((b for b in ("main", "master") if _git(depot, "rev-parse", "--verify", "-q", b)), "")
    if not base:
        return []
    sortie = _git(depot, "for-each-ref", "--format=%(refname:short)", "refs/heads/agent", "refs/heads/claude")
    branches = []
    for nom in sortie.splitlines():
        avance = _git(depot, "rev-list", "--count", f"{base}..{nom}")
        if avance.isdigit() and int(avance) > 0:
            branches.append({"branche": nom, "commits": int(avance)})
    return branches[:20]


def gestes_du_defaut(projet: str, defaut: dict[str, Any]) -> list[dict[str, Any]]:
    """Les appels que la personne peut faire pour ce défaut. Aucun n'est passé ici : un lancement engage."""
    ident = defaut["id"]
    sujet = ident.lower()
    if defaut["corrige_annonce"]:
        return [{
            "geste": "rouvrir",
            "libelle": f"Vérifier si {ident} est vraiment corrigé",
            "commande": "atelier_lancer_agent",
            "arguments": {
                "projet": projet,
                "message": (
                    f"Relis le défaut {ident} du registre des défauts. Vérifie dans le code et par un test s'il est "
                    "vraiment corrigé, sans rien modifier. Dis ce que tu as exécuté et ce que tu n'as pas pu vérifier."
                ),
                "mode": "plan", "duree_min": 15, "supervise": True,
            },
        }]
    return [{
        "geste": "corriger",
        "libelle": f"Lancer un correctif pour {ident}",
        "commande": "atelier_lancer_agent",
        "arguments": {
            "projet": projet,
            "message": (
                f"Corrige le défaut {ident} du registre des défauts, par la mécanique (code, contrôle), pas par une "
                "ligne de plus dans une consigne. Un test qui aurait vu le défaut. Respecte CLAUDE.md et la zone "
                "protégée. Quand c'est commité, propose la branche avec atelier_proposer_changement."
            ),
            "mode": "acceptEdits", "duree_min": 30, "supervise": True, "branche": f"agent/{sujet}",
        },
    }]


def mesures_des_lancements(liste: list[Any]) -> dict[str, Any]:
    """Ce que les fins de lancement ont enregistré (`fin`, lot 1) : de quoi juger une amélioration.

    Des faits seulement, rien d'interprété : combien de lancements portent une fin, comment ils ont fini,
    leur durée moyenne et leur coût quand le CLI les a donnés. Les absents restent absents.
    """
    fins = [l.fin for l in liste if getattr(l, "fin", None)]
    par_sous_type = Counter(str(f.get("sous_type") or "inconnu") for f in fins)
    durees = [f["duree_ms"] for f in fins if isinstance(f.get("duree_ms"), (int, float))]
    couts = [f["cout_usd"] for f in fins if isinstance(f.get("cout_usd"), (int, float))]
    refus = Counter()
    for f in fins:
        if isinstance(f.get("refus"), dict):
            for outil, n in f["refus"].items():
                if isinstance(n, int):
                    refus[str(outil)] += n
    mesure: dict[str, Any] = {"lancements_avec_fin": len(fins), "sur": len(liste), "par_fin": dict(par_sous_type)}
    if durees:
        mesure["duree_moyenne_s"] = round(sum(durees) / len(durees) / 1000, 1)
    if couts:
        mesure["cout_usd_total"] = round(sum(couts), 4)
    if refus:
        mesure["refus_par_outil"] = dict(refus.most_common(5))
    return mesure


def signalements_du_suivi(registre: Any) -> dict[str, Any]:
    """Les signalements que personne n'a encore examinés : leur nombre, et les premiers."""
    from mcp_gateway.atelier.commandes.signalements import en_bref
    from mcp_gateway.atelier.signalements import NOUVELLE

    nouvelles = registre.lister(etat=NOUVELLE) if registre is not None else []
    return {"nouvelles": len(nouvelles), "liste": [en_bref(f) for f in nouvelles[:_LIMITE_SIGNALEMENTS]]}


def inscrire_le_suivi(app: Any, catalogue: Catalogue) -> None:
    s = app.state

    def suivi(ctx: Any, args: dict[str, Any]) -> Effet:
        del ctx
        from mcp_gateway.atelier.projects import ProjectStore

        voulu = str(args.get("projet") or "").strip()
        projets = [p for p in ProjectStore(s.settings).list_projects() if p.systeme]
        fiche = next((p for p in projets if p.slug == voulu), None) if voulu else (projets[0] if projets else None)
        if fiche is None:
            raise Refus("aucun projet de l'Atelier (système) : désignez-en un dans la vue Code")
        depot = Path(fiche.path)

        lancements: dict[str, Any] = {"par_etat": {}, "recents": []}
        mesures: dict[str, Any] = {}
        lanceur = getattr(s, "lancements", None)
        if lanceur is not None:
            liste = lanceur.lister(projet=fiche.slug, limite=40)
            lancements["par_etat"] = dict(Counter(l.etat for l in liste))
            mesures = mesures_des_lancements(liste)
            lancements["recents"] = [
                {"id": l.id, "etat": l.etat, "nom": l.nom or l.origine, "branche": l.branche,
                 "fin": (l.fin or {}).get("sous_type", ""), "cree_le": l.cree_le}
                for l in liste[:8]
            ]
        file = getattr(s, "a_valider", None)
        en_attente = [
            {"id": p.id, "source": p.source, "titre": p.titre} for p in (file.lister(projet=fiche.slug) if file else [])
        ][:20]
        defauts = lire_les_defauts(depot)
        ouverts = [d for d in defauts if not d["corrige_annonce"]]
        a_regarder = [*ouverts[:_LIMITE_DEFAUTS], *[d for d in defauts if d["corrige_annonce"]][:3]]
        sortie = {
            "projet": fiche.slug,
            "lancements": lancements,
            "a_valider": en_attente,
            "mesures": mesures,
            "branches_a_proposer": branches_a_proposer(depot),
            "signalements": signalements_du_suivi(getattr(s, "signalements", None)),
            "defauts": {
                "total": len(defauts),
                "sans_correction_annoncee": len(ouverts),
                "lecture": "indicative : le registre est un texte, « corrigé » y est déduit d'un mot",
                "liste": [{**d, "gestes": gestes_du_defaut(fiche.slug, d)} for d in a_regarder],
            },
        }
        filtre = getattr(getattr(getattr(catalogue, "journal", None), "filtre", None), "nettoyer", None)
        if filtre is not None:
            try:
                sortie = filtre(sortie)
            except Exception:  # noqa: BLE001 — sans filtre, la sortie reste telle quelle
                pass
        return Effet(
            charge=sortie,
            objet_id=fiche.slug,
            titre="Suivi de l'Atelier",
            resume=(
                f"{sortie['signalements']['nouvelles']} signalement(s), {len(en_attente)} à valider, {len(sortie['branches_a_proposer'])} branche(s) à proposer, "
                f"{len(ouverts)} défaut(s) sans correction annoncée"
            ),
            voir="/?view=code",
        )

    catalogue.ajouter(
        Commande(
            nom=NOM,
            description=(
                "Où en est l'Atelier, vu depuis son projet : agents lancés, ce qui attend la personne, branches "
                "prêtes à proposer, signalements des agents, défauts du registre avec les gestes possibles. Lecture seule : aucun geste n'est passé."
            ),
            objet="atelier",
            classe=LECTURE,
            regles=[
                "lecture seule : ne lance rien, ne modifie ni le dépôt ni le registre",
                "projet système seulement",
                "les gestes sont des appels à passer soi-même : un lancement demande un aperçu puis un « Oui »",
            ],
            executer=suivi,
            schema={
                "type": "object",
                "properties": {"projet": {"type": "string", "description": "Le projet de l'Atelier (par défaut : le premier)."}},
            },
        )
    )
