"""`atelier_proposer_changement` : un agent de l'Atelier propose un changement à la personne.

Le geste « proposer » du cycle de `docs/vision/projet-atelier.md` § 5 et de
`docs/vision/espace-code-atelier.md` § 5. L'agent a travaillé sur une branche du
dépôt de l'Atelier ; cette commande la **décrit** et la dépose dans « À valider »,
avec ce que la personne doit voir pour relire : les commits, les fichiers, la
zone que chacun touche, ce que l'agent dit avoir vérifié.

Ce qu'elle ne fait pas : pousser, fusionner, ouvrir une PR (gestes de la
personne), ni lancer les tests (la CI le fait, et un agent ne se note pas
lui-même). Sa classe est donc réversible : elle n'écrit qu'une proposition, que
l'inverse retire.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import REVERSIBLE, Commande, Effet, Refus

NOM = "atelier_proposer_changement"
PREFIXES_PERMIS = ("agent/", "claude/")
BASES = ("main", "master")
_BRANCHE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,119}$")
_LIGNE_DE_ZONE = re.compile(r"^\s*\[(?P<zone>[^\]]+)\]\s+(?P<chemin>.+?)\s*$")
MAX_FICHIERS = 200


def _git(depot: Path, *args: str, delai: float = 30.0) -> tuple[int, str]:
    try:
        fini = subprocess.run(  # noqa: S603 — arguments fixés ici, pas de shell
            ["git", "-C", str(depot), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=delai,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return fini.returncode, (fini.stdout or fini.stderr or "").strip()


def _texte(args: dict[str, Any], nom: str, *, requis: bool = False, maximum: int = 300) -> str:
    valeur = args.get(nom)
    if valeur is None or valeur == "":
        if requis:
            raise Refus(f"{nom} requis")
        return ""
    if not isinstance(valeur, str):
        raise Refus(f"{nom} : un texte")
    valeur = valeur.strip()
    if len(valeur) > maximum:
        raise Refus(f"{nom} : {maximum} caractères au plus")
    return valeur


def zones_des_fichiers(depot: Path, base: str, branche: str) -> tuple[dict[str, str], int]:
    """Pour chaque fichier modifié : sa zone, lue par le vérificateur du dépôt. Rend aussi son code de sortie.

    Le vérificateur est celui du dépôt (`scripts/verifier-zones.py`) et lit le
    `zones.json` de la copie de travail du projet, pas celui de la branche : une
    branche ne peut pas élargir son propre périmètre.
    """
    script = depot / "scripts" / "verifier-zones.py"
    if not script.is_file():
        return {}, 0
    try:
        fini = subprocess.run(  # noqa: S603 — arguments fixés ici
            # La tête en `refs/heads/…` : le vérificateur retire de ses arguments tout ce qui
            # est égal au nom de la branche, et prendrait la tête pour ce nom.
            ["python3", str(script), base, f"refs/heads/{branche}", "--branche", branche],
            cwd=str(depot),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}, 0
    zones: dict[str, str] = {}
    for ligne in fini.stdout.splitlines():
        m = _LIGNE_DE_ZONE.match(ligne)
        if m:
            zones[m["chemin"]] = "protégée" if "PROT" in m["zone"].upper() else m["zone"].strip().lower()
    return zones, fini.returncode


def inscrire_proposer_changement(app: Any, catalogue: Catalogue) -> None:
    s = app.state

    def proposer(ctx: Any, args: dict[str, Any]) -> Effet:
        from mcp_gateway.atelier.projects import ProjectStore

        slug = _texte(args, "projet", requis=True, maximum=120)
        branche = _texte(args, "branche", requis=True, maximum=120)
        description = _texte(args, "description", requis=True, maximum=2000)
        verifie = _texte(args, "verifie", maximum=600)
        non_verifie = _texte(args, "non_verifie", maximum=600)
        if not _BRANCHE.match(branche) or ".." in branche:
            raise Refus("branche : un nom de branche valide")
        if not branche.startswith(PREFIXES_PERMIS):
            raise Refus(f"branche : doit commencer par {' ou '.join(PREFIXES_PERMIS)} (jamais main)")
        fiche = next((p for p in ProjectStore(s.settings).list_projects() if p.slug == slug), None)
        if fiche is None or not fiche.systeme:
            raise Refus(f"{slug} n'est pas un projet de l'Atelier (système) : rien n'est proposé")
        depot = Path(fiche.path)
        file = getattr(s, "a_valider", None)
        if file is None:
            raise Refus("la file « À valider » n'est pas montée")

        base = next((b for b in BASES if _git(depot, "rev-parse", "--verify", "-q", b)[0] == 0), "")
        if not base:
            raise Refus("le dépôt n'a ni main ni master : rien à comparer")
        code, tete = _git(depot, "rev-parse", "--verify", "-q", f"refs/heads/{branche}")
        if code != 0:
            raise Refus(f"la branche {branche} n'existe pas dans {slug} (commitez-la d'abord)")
        _, journal = _git(depot, "log", "--format=%h %s", f"{base}..{branche}", "--max-count=40")
        commits = [ligne for ligne in journal.splitlines() if ligne.strip()]
        if not commits:
            raise Refus(f"{branche} n'a aucun commit de plus que {base} : rien à proposer")
        _, etat = _git(depot, "diff", "--name-status", f"{base}...{branche}")
        fichiers = [ligne.split("\t", 1)[-1] for ligne in etat.splitlines() if ligne.strip()][:MAX_FICHIERS]
        zones, sortie = zones_des_fichiers(depot, base, branche)
        if branche.startswith("agent/") and sortie != 0:
            protegees = sorted(c for c, z in zones.items() if z == "protégée")
            raise Refus(
                "une branche agent/* ne touche pas la zone protégée (la CI la refuserait) : "
                + ", ".join(protegees[:8])
                + ". Décris ce changement dans ta réponse et laisse la personne le faire."
            )
        protegees = sorted(c for c, z in zones.items() if z == "protégée")
        par_zone: dict[str, int] = {}
        for z in zones.values():
            par_zone[z] = par_zone.get(z, 0) + 1

        titre = f"Changement proposé : {branche} ({len(commits)} commit{'s' if len(commits) > 1 else ''})"
        if protegees:
            titre += " — touche la zone protégée"
        detail = {
            "branche": branche,
            "base": base,
            "tete": tete[:12],
            "commits": commits,
            "fichiers": fichiers,
            "zones": par_zone,
            "zone_protegee": protegees,
            "verifie_par_l_agent": verifie or "rien de déclaré",
            "non_verifie_par_l_agent": non_verifie or "rien de déclaré",
            "tests": "non exécutés par cette commande : la suite et la CI « Zones » font foi",
            "fusion": f"git merge --no-ff {branche} dans {base}, geste de la personne ; rien n'est envoyé",
        }
        filtre = getattr(getattr(getattr(catalogue, "journal", None), "filtre", None), "nettoyer", None)
        if filtre is not None:
            try:
                detail = filtre(detail)
                description = filtre(description)
            except Exception:  # noqa: BLE001 — sans filtre, le détail reste tel quel
                pass
        p = file.deposer(
            "agent",
            titre,
            description,
            acteur=ctx.acteur,
            projet=slug,
            detail=detail,
            action=None,
            empreinte=f"proposer|{slug}|{branche}|{tete[:12]}",
        )
        return Effet(
            charge={"proposition": p.id, "branche": branche, "commits": len(commits), "zones": par_zone,
                    "zone_protegee": protegees},
            objet_id=p.id,
            titre="Changement proposé",
            resume=f"{branche} : {len(fichiers)} fichier(s), attend la relecture de la personne dans « À valider »",
            voir="/?view=a-valider",
            apres={"proposition": p.id},
            inverse_arguments={"id": p.id, "motif": "retiré par son auteur"},
        )

    catalogue.ajouter(
        Commande(
            nom=NOM,
            description=(
                "Propose à la personne un changement fait sur une branche du dépôt de l'Atelier "
                "(projet système) : dépose dans « À valider » les commits, les fichiers, leur zone et ce "
                "que tu as vérifié ou non. Ne pousse pas, ne fusionne pas, ne lance pas les tests."
            ),
            objet="proposition",
            classe=REVERSIBLE,
            inverse="atelier_a_valider_refuser",
            regles=[
                "projet système seulement ; branche agent/* ou claude/*, jamais main",
                "une branche agent/* qui touche la zone protégée est refusée",
                "ne pousse, ne fusionne et ne teste rien : dépose une proposition (source agent)",
                "texte filtré des secrets ; la même branche et la même tête ne sont pas dédoublées",
            ],
            executer=proposer,
            schema={
                "type": "object",
                "properties": {
                    "projet": {"type": "string", "description": "Slug du projet de l'Atelier."},
                    "branche": {"type": "string", "description": "agent/<sujet> ou claude/<sujet>, déjà commitée."},
                    "description": {"type": "string", "description": "Ce qui change, pour qui, ce que la personne voit."},
                    "verifie": {"type": "string", "description": "Ce que tu as exécuté (tests lancés, résultat)."},
                    "non_verifie": {"type": "string", "description": "Ce que tu n'as pas vérifié."},
                },
                "required": ["projet", "branche", "description"],
            },
        )
    )
