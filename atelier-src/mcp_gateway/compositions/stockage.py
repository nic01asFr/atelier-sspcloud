"""Le contenu volumineux des résultats d'étape vit dans des fichiers, pas dans l'état d'un run.

L'état d'un run est réécrit en entier après chaque étape. Une carte de 200 Ko
qu'il portait était recopiée à chaque étape et renvoyée à chaque lecture. Ici,
toute chaîne au-delà de `SEUIL` caractères devient une référence
`{"$fichier": "runs/<run>/<nom>", "taille": n}` à l'écriture ; la reprise la
relit quand une étape suivante en a besoin.

Sans dossier de données (base en mémoire), rien ne change : tout reste dans l'état.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger("mcp_gateway.compositions.stockage")

SEUIL = 32_768
MARQUE = "$fichier"


class FichierAbsent(RuntimeError):
    """Un résultat renvoyé à un fichier qui n'existe plus (purge, copie partielle du dossier de données)."""


class StockageDesResultats:
    def __init__(self, dossier: Path | None) -> None:
        self._dossier = dossier

    @property
    def actif(self) -> bool:
        return self._dossier is not None

    def alleger(self, run_id: str, valeur: Any, etape: str = "") -> Any:
        """Copie de `valeur` dont les grosses chaînes sont devenues des références."""
        if self._dossier is None:
            return valeur
        if isinstance(valeur, str):
            return self._ecrire(run_id, etape, valeur) if len(valeur) > SEUIL else valeur
        if isinstance(valeur, dict):
            if MARQUE in valeur:
                return valeur
            return {k: self.alleger(run_id, v, etape) for k, v in valeur.items()}
        if isinstance(valeur, list):
            return [self.alleger(run_id, v, etape) for v in valeur]
        return valeur

    def alleger_l_etat(self, run_id: str, etat: dict[str, Any]) -> dict[str, Any]:
        """Seuls les résultats d'étape sont allégés : les entrées et le reste restent lisibles."""
        if self._dossier is None:
            return etat
        resultats = etat.get("step_results") or {}
        return {
            **etat,
            "step_results": {
                etape: self.alleger(run_id, contenu, str(etape)) for etape, contenu in resultats.items()
            },
        }

    def rehydrater(self, valeur: Any) -> Any:
        """Remet le contenu des fichiers à la place des références."""
        if isinstance(valeur, dict):
            if MARQUE in valeur:
                return self._lire(str(valeur[MARQUE]))
            return {k: self.rehydrater(v) for k, v in valeur.items()}
        if isinstance(valeur, list):
            return [self.rehydrater(v) for v in valeur]
        return valeur

    def supprimer(self, run_id: str) -> int:
        """Retire les fichiers d'un run ; rend leur nombre."""
        if self._dossier is None:
            return 0
        dossier = self._dossier / "runs" / run_id
        if not dossier.is_dir():
            return 0
        n = 0
        for fichier in dossier.iterdir():
            try:
                fichier.unlink()
                n += 1
            except OSError:
                log.exception("fichier %s non supprimé", fichier)
        try:
            dossier.rmdir()
        except OSError:
            pass
        return n

    # ── interne ────────────────────────────────────────────────────────────

    def _ecrire(self, run_id: str, etape: str, contenu: str) -> Any:
        assert self._dossier is not None
        empreinte = hashlib.sha1(contenu.encode("utf-8")).hexdigest()[:12]
        nom = f"{_sur(etape) or 'etape'}-{empreinte}.txt"
        relatif = f"runs/{run_id}/{nom}"
        fichier = self._dossier / relatif
        try:
            if not fichier.exists():
                fichier.parent.mkdir(parents=True, exist_ok=True)
                fichier.write_text(contenu, encoding="utf-8")
        except OSError:
            log.exception("résultat de l'étape %s gardé dans l'état : fichier non écrit", etape)
            return contenu
        return {MARQUE: relatif, "taille": len(contenu)}

    def _lire(self, relatif: str) -> str:
        if self._dossier is None:
            raise FichierAbsent(f"{relatif} : aucun dossier de données")
        racine = (self._dossier / "runs").resolve()
        fichier = (self._dossier / relatif).resolve()
        if racine not in fichier.parents:
            raise FichierAbsent(f"{relatif} : hors du dossier des runs")
        try:
            return fichier.read_text(encoding="utf-8")
        except OSError as exc:
            raise FichierAbsent(
                f"Le résultat d'une étape est gardé dans {relatif}, qui n'est plus lisible : {exc}"
            ) from exc


def _sur(nom: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in nom)[:60]
