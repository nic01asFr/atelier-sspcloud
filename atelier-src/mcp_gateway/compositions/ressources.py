"""Mobiliser un pod : prendre, attendre, rendre.

Une étape d'outil déclare ce dont elle dépend :

    {"step_id": "video", "type": "tool", "tool": "h3video__animate",
     "reveil": {"service": "h3video", "attente_max_s": 600},
     "gpu": {"projet": "h3video", "liberer": "fin_du_run"}}

- `reveil` : le service à réveiller s'il dort. Un service qui n'est pas déployé
  ne l'est jamais ici : déployer engage le quota, c'est la décision de la
  personne ; le run attend et reprend seul quand le service répond.
- `gpu` : le slot GPU unique. Libre, on bascule vers le pod du projet. Tenu par
  un autre projet, le run entre dans la file d'attente et attend, suspendu : il
  n'échoue pas. Il prend le slot dès qu'il se libère et qu'il est en tête.

Ce que le run a pris, il le rend dans tous les cas de fin (réussite, échec,
annulation, expiration) ; ce qu'il a seulement trouvé, il n'y touche pas. Deux
runs d'un même projet qui partagent un slot ne se le coupent pas : à la fin du
premier, la charge de le rendre passe au second.

Ce module ne sait pas parler à l'Onyxia : il reçoit un `FournisseurDePods`.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Awaitable, Callable, Protocol

log = logging.getLogger(__name__)

LIBERER = ("fin_du_run", "apres_etape", "jamais")
APRES = ("laisser", "arreter")
ATTENTE_GPU_MAX_S = 24 * 3600
ATTENTE_SERVICE_MAX_S = 600
ALERTE_APRES_S = 600
BAIL_S = 900


@dataclass(frozen=True)
class EtatDuGpu:
    """Qui tient le slot GPU unique.

    `externe` : un pod que l'Atelier ne gère pas, qui ne se libère pas d'ici.
    `service` : un service interactif déclaré au courtier (le bureau d'Unreal) ;
    la personne peut le suspendre d'ici, jamais un modèle, et le courtier exige
    alors une confirmation.
    """

    detenteur: str | None = None
    externe: bool = False
    service: bool = False

    @property
    def libre(self) -> bool:
        return self.detenteur is None


class FournisseurDePods(Protocol):
    async def etat_service(self, service: str) -> str:
        """`pret`, `demarrage`, `arrete` ou `absent` (non déployé)."""

    async def reveiller_service(self, service: str) -> None: ...

    async def arreter_service(self, service: str) -> None: ...

    async def etat_gpu(self) -> EtatDuGpu: ...

    async def basculer_gpu(self, projet: str) -> None:
        """Fait passer le slot au pod du projet, sans préempter personne."""

    async def rendre_gpu(self, projet: str, confirme: bool = False) -> None:
        """Libère le slot. `confirme` : la personne a accepté de suspendre un service déclaré."""


class MobilisationImpossible(Exception):
    """Le pod ne peut pas être mobilisé : l'étape échoue, avec cette raison."""


def problemes_de_mobilisation(brut: dict[str, Any]) -> list[str]:
    """Ce qui rend les blocs `gpu` et `reveil` d'une étape inutilisables."""
    problemes: list[str] = []
    for nom in ("gpu", "reveil"):
        if nom not in brut:
            continue
        if brut.get("type", "tool") != "tool":
            problemes.append(f"« {nom} » ne s'applique qu'à une étape d'outil")
            continue
        bloc = brut[nom]
        if not isinstance(bloc, dict):
            problemes.append(f"« {nom} » doit être un objet")
            continue
        cle = "projet" if nom == "gpu" else "service"
        if not isinstance(bloc.get(cle), str) or not bloc[cle].strip():
            problemes.append(f"« {nom}.{cle} » est requis")
        if nom == "gpu" and bloc.get("liberer", "fin_du_run") not in LIBERER:
            problemes.append(f"« gpu.liberer » : l'une de {', '.join(LIBERER)}")
        if nom == "reveil" and bloc.get("apres", "laisser") not in APRES:
            problemes.append(f"« reveil.apres » : l'une de {', '.join(APRES)}")
        for duree in ("attente_max_s", "alerte_apres_s"):
            if duree in bloc:
                valeur = bloc[duree]
                if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or valeur <= 0:
                    problemes.append(f"« {nom}.{duree} » doit être un nombre de secondes positif")
    return problemes


def mobilise(brut: dict[str, Any]) -> bool:
    return isinstance(brut.get("gpu"), dict) or isinstance(brut.get("reveil"), dict)


class Registre:
    """La table `composition_run_resources` : la file d'attente du GPU et ce qu'il faut rendre."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db

    @staticmethod
    def _en_dict(ligne: sqlite3.Row) -> dict[str, Any]:
        brut = dict(ligne)
        brut["prise_par_le_run"] = bool(brut["prise_par_le_run"])
        return brut

    def lignes(self, run_id: str | None = None) -> list[dict[str, Any]]:
        if run_id:
            lignes = self.db.execute(
                "SELECT * FROM composition_run_resources WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
        else:
            lignes = self.db.execute("SELECT * FROM composition_run_resources ORDER BY id").fetchall()
        return [self._en_dict(ligne) for ligne in lignes]

    def ligne(self, run_id: str, genre: str, reference: str) -> dict[str, Any] | None:
        ligne = self.db.execute(
            "SELECT * FROM composition_run_resources WHERE run_id = ? AND genre = ? AND reference = ?",
            (run_id, genre, reference),
        ).fetchone()
        return self._en_dict(ligne) if ligne else None

    def file_du_gpu(self) -> list[dict[str, Any]]:
        """Les runs qui attendent le slot, par ordre d'arrivée."""
        lignes = self.db.execute(
            """SELECT * FROM composition_run_resources
               WHERE genre = 'gpu' AND etat = 'en_attente'
               ORDER BY en_file_depuis, id"""
        ).fetchall()
        return [self._en_dict(ligne) for ligne in lignes]

    def mettre_en_file(
        self,
        run_id: str,
        step_id: str,
        genre: str,
        reference: str,
        now: datetime,
        *,
        liberer: str,
        apres: str | None,
        prise_par_le_run: bool = False,
    ) -> dict[str, Any]:
        """Inscrit l'attente ; une attente déjà inscrite garde son rang d'arrivée."""
        existante = self.ligne(run_id, genre, reference)
        if existante is None:
            self.db.execute(
                """INSERT INTO composition_run_resources
                   (run_id, step_id, genre, reference, etat, prise_par_le_run, liberer, apres,
                    en_file_depuis, vue_vivante_le)
                   VALUES (?, ?, ?, ?, 'en_attente', ?, ?, ?, ?, ?)""",
                (run_id, step_id, genre, reference, int(prise_par_le_run), liberer, apres, now.isoformat(), now.isoformat()),
            )
        elif existante["etat"] == "rendue":
            self.db.execute(
                """UPDATE composition_run_resources
                   SET etat = 'en_attente', step_id = ?, prise_par_le_run = ?, liberer = ?, apres = ?,
                       en_file_depuis = ?, prise_le = NULL, rendue_le = NULL, vue_vivante_le = ?,
                       essais_de_rendu = 0
                   WHERE id = ?""",
                (step_id, int(prise_par_le_run), liberer, apres, now.isoformat(), now.isoformat(), existante["id"]),
            )
        elif existante["etat"] == "en_attente" and prise_par_le_run and not existante["prise_par_le_run"]:
            self.db.execute(
                "UPDATE composition_run_resources SET prise_par_le_run = 1 WHERE id = ?", (existante["id"],)
            )
        self.db.commit()
        return self.ligne(run_id, genre, reference) or {}

    def prendre(
        self,
        run_id: str,
        step_id: str,
        genre: str,
        reference: str,
        now: datetime,
        *,
        par_le_run: bool,
        liberer: str,
        apres: str | None,
    ) -> None:
        existante = self.ligne(run_id, genre, reference)
        if existante is None:
            self.db.execute(
                """INSERT INTO composition_run_resources
                   (run_id, step_id, genre, reference, etat, prise_par_le_run, liberer, apres, prise_le, vue_vivante_le)
                   VALUES (?, ?, ?, ?, 'tenue', ?, ?, ?, ?, ?)""",
                (run_id, step_id, genre, reference, int(par_le_run), liberer, apres, now.isoformat(), now.isoformat()),
            )
        else:
            self.db.execute(
                """UPDATE composition_run_resources
                   SET etat = 'tenue', step_id = ?, prise_par_le_run = ?, liberer = ?, apres = ?,
                       prise_le = ?, rendue_le = NULL, vue_vivante_le = ?, essais_de_rendu = 0
                   WHERE id = ?""",
                (step_id, int(par_le_run), liberer, apres, now.isoformat(), now.isoformat(), existante["id"]),
            )
        self.db.commit()

    def marquer_rendue(self, identifiant: int, now: datetime) -> None:
        self.db.execute(
            "UPDATE composition_run_resources SET etat = 'rendue', rendue_le = ? WHERE id = ?",
            (now.isoformat(), identifiant),
        )
        self.db.commit()

    def noter_un_echec_de_rendu(self, identifiant: int) -> int:
        self.db.execute(
            "UPDATE composition_run_resources SET essais_de_rendu = essais_de_rendu + 1 WHERE id = ?",
            (identifiant,),
        )
        self.db.commit()
        ligne = self.db.execute(
            "SELECT essais_de_rendu FROM composition_run_resources WHERE id = ?", (identifiant,)
        ).fetchone()
        return int(ligne[0]) if ligne else 0

    def transmettre(self, identifiant: int) -> None:
        self.db.execute(
            "UPDATE composition_run_resources SET prise_par_le_run = 1 WHERE id = ?", (identifiant,)
        )
        self.db.commit()

    def autres_tenants(self, genre: str, reference: str, hors_run: str) -> list[dict[str, Any]]:
        lignes = self.db.execute(
            """SELECT * FROM composition_run_resources
               WHERE genre = ? AND reference = ? AND etat = 'tenue' AND run_id != ?
               ORDER BY prise_le, id""",
            (genre, reference, hors_run),
        ).fetchall()
        return [self._en_dict(ligne) for ligne in lignes]

    def a_rendre(self, run_id: str, etape: str | None = None) -> list[dict[str, Any]]:
        """Ce que le run tient ou attend ; avec `etape`, seulement ce qu'elle a déclaré à libérer après elle."""
        if etape is None:
            lignes = self.db.execute(
                "SELECT * FROM composition_run_resources WHERE run_id = ? AND etat IN ('tenue', 'en_attente')",
                (run_id,),
            ).fetchall()
        else:
            lignes = self.db.execute(
                """SELECT * FROM composition_run_resources
                   WHERE run_id = ? AND step_id = ? AND liberer = 'apres_etape' AND etat = 'tenue'""",
                (run_id, etape),
            ).fetchall()
        return [self._en_dict(ligne) for ligne in lignes]

    def renouveler(self, now: datetime) -> None:
        """Les runs qui vivent encore (en cours ou en attente) prouvent que leurs lignes ne sont pas orphelines."""
        self.db.execute(
            """UPDATE composition_run_resources SET vue_vivante_le = ?
               WHERE etat IN ('tenue', 'en_attente')
                 AND run_id IN (SELECT id FROM composition_runs WHERE status IN ('running', 'suspended'))""",
            (now.isoformat(),),
        )
        self.db.commit()

    def runs_a_balayer(self) -> list[tuple[str, str, str | None]]:
        """(run, statut, dernier signe de vie) de chaque run qui tient ou attend encore quelque chose."""
        lignes = self.db.execute(
            """SELECT DISTINCT r.run_id AS run_id, COALESCE(c.status, 'absent') AS statut,
                      MAX(r.vue_vivante_le) AS vu
               FROM composition_run_resources r
               LEFT JOIN composition_runs c ON c.id = r.run_id
               WHERE r.etat IN ('tenue', 'en_attente')
               GROUP BY r.run_id"""
        ).fetchall()
        return [(ligne["run_id"], ligne["statut"], ligne["vu"]) for ligne in lignes]


Noter = Callable[[str, str, str | None, dict[str, Any]], None]


class Mobilisation:
    """Prendre, attendre et rendre les pods d'un run."""

    def __init__(
        self,
        db: sqlite3.Connection,
        fournisseur: FournisseurDePods,
        noter: Noter | None = None,
    ) -> None:
        self.registre = Registre(db)
        self.fournisseur = fournisseur
        self._noter = noter or (lambda *_: None)
        # Une seule décision à la fois sur le slot : deux runs qui le voient libre
        # ensemble ne le prennent pas tous deux.
        self._verrou_gpu = asyncio.Lock()

    # ── prendre ──────────────────────────────────────────────────────────

    async def preparer(self, run_id: str, step_id: str, brut: dict[str, Any], now: datetime) -> dict[str, Any] | None:
        """Rend None quand l'étape peut appeler son outil, sinon la suspension qui décrit l'attente.

        Idempotent : le planificateur la rappelle tant que le run attend.
        `MobilisationImpossible` fait échouer l'étape.
        """
        gpu = brut.get("gpu") if isinstance(brut.get("gpu"), dict) else None
        reveil = brut.get("reveil") if isinstance(brut.get("reveil"), dict) else None
        if gpu:
            attente = await self._prendre_le_gpu(run_id, step_id, gpu, now)
            if attente:
                return attente
        if reveil:
            attente = await self._prendre_le_service(run_id, step_id, reveil, now)
            if attente:
                return attente
        return None

    async def _prendre_le_gpu(
        self, run_id: str, step_id: str, cfg: dict[str, Any], now: datetime
    ) -> dict[str, Any] | None:
        projet = str(cfg["projet"])
        liberer = str(cfg.get("liberer") or "fin_du_run")
        async with self._verrou_gpu:
            ligne = self.registre.ligne(run_id, "gpu", projet)
            if ligne and ligne["etat"] == "tenue":
                return None
            etat = await self.fournisseur.etat_gpu()
            if etat.detenteur == projet:
                self.registre.prendre(run_id, step_id, "gpu", projet, now, par_le_run=False, liberer=liberer, apres=None)
                self._noter(run_id, "ressource_prise", step_id, {"genre": "gpu", "reference": projet, "par_le_run": False})
                return None
            file = self.registre.file_du_gpu()
            # Seuls ceux arrivés avant ce run passent devant lui.
            rang = next((i for i, f in enumerate(file) if f["run_id"] == run_id), len(file))
            devant = file[:rang]
            if etat.libre and not devant:
                try:
                    await self.fournisseur.basculer_gpu(projet)
                except Exception as exc:  # noqa: BLE001 — la raison de l'Onyxia est celle qu'on doit montrer
                    raise MobilisationImpossible(
                        f"Le GPU n'a pas pu passer au projet « {projet} » : {exc}"
                    ) from exc
                self.registre.prendre(run_id, step_id, "gpu", projet, now, par_le_run=True, liberer=liberer, apres=None)
                self._noter(run_id, "ressource_prise", step_id, {"genre": "gpu", "reference": projet, "par_le_run": True})
                return None
            inscrit = self.registre.mettre_en_file(
                run_id, step_id, "gpu", projet, now, liberer=liberer, apres=None
            )
            if ligne is None or ligne["etat"] != "en_attente":
                self._noter(
                    run_id,
                    "ressource_en_file",
                    step_id,
                    {"genre": "gpu", "reference": projet, "detenteur": etat.detenteur, "externe": etat.externe,
                     "service": etat.service},
                )
            position = [f["id"] for f in self.registre.file_du_gpu()].index(inscrit["id"]) + 1
            return {
                "reason": "ressource",
                "step_id": step_id,
                "genre": "gpu",
                "reference": projet,
                "detenteur": etat.detenteur,
                "externe": etat.externe,
                "service": etat.service,
                "position": position,
                "en_file_depuis": inscrit["en_file_depuis"],
                "attente_max_s": float(cfg.get("attente_max_s") or ATTENTE_GPU_MAX_S),
                "alerte_apres_s": float(cfg["alerte_apres_s"]) if cfg.get("alerte_apres_s") else None,
            }

    async def _prendre_le_service(
        self, run_id: str, step_id: str, cfg: dict[str, Any], now: datetime
    ) -> dict[str, Any] | None:
        service = str(cfg["service"])
        apres = str(cfg.get("apres") or "laisser")
        ligne = self.registre.ligne(run_id, "service", service)
        if ligne and ligne["etat"] == "tenue":
            return None
        etat = await self.fournisseur.etat_service(service)
        reveille_par_nous = bool(ligne and ligne["etat"] == "en_attente" and ligne["prise_par_le_run"])
        if etat == "pret":
            self.registre.prendre(
                run_id, step_id, "service", service, now, par_le_run=reveille_par_nous, liberer="fin_du_run", apres=apres
            )
            self._noter(
                run_id, "ressource_prise", step_id, {"genre": "service", "reference": service, "par_le_run": reveille_par_nous}
            )
            return None
        detail = "demarrage"
        demande_personne = False
        if etat == "arrete":
            try:
                await self.fournisseur.reveiller_service(service)
            except Exception as exc:  # noqa: BLE001
                raise MobilisationImpossible(f"Le service « {service} » n'a pas pu être réveillé : {exc}") from exc
            reveille_par_nous = True
            self._noter(run_id, "ressource_reveil", step_id, {"genre": "service", "reference": service})
        elif etat == "absent":
            detail = "non_deploye"
            demande_personne = True
        inscrit = self.registre.mettre_en_file(
            run_id,
            step_id,
            "service",
            service,
            now,
            liberer="fin_du_run",
            apres=apres,
            prise_par_le_run=reveille_par_nous,
        )
        if ligne is None or ligne["etat"] != "en_attente":
            self._noter(
                run_id,
                "ressource_en_file",
                step_id,
                {"genre": "service", "reference": service, "etat": detail, "demande_personne": demande_personne},
            )
        return {
            "reason": "ressource",
            "step_id": step_id,
            "genre": "service",
            "reference": service,
            "etat": detail,
            "demande_personne": demande_personne,
            "en_file_depuis": inscrit["en_file_depuis"],
            "attente_max_s": float(cfg.get("attente_max_s") or ATTENTE_SERVICE_MAX_S),
            "alerte_apres_s": float(cfg["alerte_apres_s"]) if cfg.get("alerte_apres_s") else None,
        }

    # ── rendre ───────────────────────────────────────────────────────────

    async def rendre(self, run_id: str, now: datetime, *, etape: str | None = None) -> list[dict[str, Any]]:
        """Rend ce que le run a pris et le retire de la file ; rend ce qui a été effectivement rendu."""
        rendues: list[dict[str, Any]] = []
        for ligne in self.registre.a_rendre(run_id, etape):
            if await self._rendre_une(ligne, now):
                rendues.append(ligne)
        return rendues

    async def _rendre_une(self, ligne: dict[str, Any], now: datetime) -> bool:
        if ligne["etat"] == "tenue" and ligne["prise_par_le_run"] and ligne["liberer"] != "jamais":
            suivants = self.registre.autres_tenants(ligne["genre"], ligne["reference"], ligne["run_id"])
            if suivants:
                # Un autre run du même projet se sert encore du slot : la charge de le rendre lui passe.
                self.registre.transmettre(suivants[0]["id"])
                self._noter(
                    ligne["run_id"], "ressource_transmise", ligne["step_id"],
                    {"genre": ligne["genre"], "reference": ligne["reference"], "a": suivants[0]["run_id"]},
                )
            else:
                try:
                    if ligne["genre"] == "gpu":
                        await self.fournisseur.rendre_gpu(ligne["reference"])
                    elif ligne["apres"] == "arreter":
                        await self.fournisseur.arreter_service(ligne["reference"])
                except Exception as exc:  # noqa: BLE001 — on réessaie au prochain passage
                    essais = self.registre.noter_un_echec_de_rendu(ligne["id"])
                    if essais == 1 or essais % 60 == 0:
                        log.warning("rendu de %s %s impossible (essai %d) : %s", ligne["genre"], ligne["reference"], essais, exc)
                    return False
        self.registre.marquer_rendue(ligne["id"], now)
        self._noter(
            ligne["run_id"],
            "ressource_rendue",
            ligne["step_id"],
            {"genre": ligne["genre"], "reference": ligne["reference"], "prise_par_le_run": ligne["prise_par_le_run"]},
        )
        return True

    # ── balayer ──────────────────────────────────────────────────────────

    async def balayer(self, now: datetime, *, bail_s: float = BAIL_S) -> list[str]:
        """Rend ce que des runs finis ou morts retiennent encore ; rend les runs concernés.

        Un run vivant (en cours ou en attente) renouvelle sa présence : il garde
        son slot aussi longtemps qu'il attend, quelle qu'en soit la cause. Un run
        interrompu, ou disparu, le rend après `bail_s` sans signe de vie.
        """
        self.registre.renouveler(now)
        concernes: list[str] = []
        for run_id, statut, vu in self.registre.runs_a_balayer():
            if statut in ("completed", "failed", "abandoned", "absent"):
                a_balayer = True
            elif statut in ("running", "suspended"):
                a_balayer = False
            else:  # interrupted, ou tout état qu'on ne connaît pas
                a_balayer = _ecart_s(vu, now) >= bail_s
            if a_balayer:
                if await self.rendre(run_id, now):
                    concernes.append(run_id)
        return concernes


def _ecart_s(depuis: str | None, now: datetime) -> float:
    if not depuis:
        return float("inf")
    try:
        return (now - datetime.fromisoformat(depuis)).total_seconds()
    except (ValueError, TypeError):
        return float("inf")
