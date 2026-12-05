"""Le dépôt de l'Atelier travaille dans l'Atelier sans se salir.

Le 05/12, une mise à jour (`git merge --ff-only`) du clone du projet a échoué : l'Atelier
avait écrit son contexte dans un `CLAUDE.md` non suivi, que la fusion devait justement créer.
Tant que `CLAUDE.md` du dépôt n'importe pas `.atelier/contexte.md`, l'Atelier y ajoute sa
section : fichier suivi sali à chaque tour, ou fichier concurrent avant une mise à jour.
"""

from pathlib import Path

from mcp_gateway.atelier.project_context import IMPORT_DU_CONTEXTE, importe_le_contexte

RACINE = Path(__file__).resolve().parents[2]


def test_le_claude_md_du_depot_importe_le_contexte() -> None:
    assert importe_le_contexte(RACINE), "CLAUDE.md doit commencer par " + IMPORT_DU_CONTEXTE


def test_le_contexte_ecrit_par_l_atelier_est_ignore_par_git() -> None:
    lignes = {ligne.strip() for ligne in (RACINE / ".gitignore").read_text(encoding="utf-8").splitlines()}
    assert ".atelier/" in lignes
