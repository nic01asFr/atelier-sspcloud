"""Demander une chose précise à un modèle choisi, avec des images du projet.

`atelier_modele_demander` : un seul tour, sans outils ni conversation. Un agent mené par un modèle confie ainsi à
un autre ce que celui-ci fait mieux. Mesuré le 23/12 sur une façade de 18 fenêtres : `inkling2-mini` les situe
toutes à 4 cm près, là où `qwen4-35b-moe` en situe 14 à 18 cm.

La tâche `reperer` demande des boîtes relatives (0 à 1000) et les rend vérifiées ; un modèle à qui l'on demande des
mètres ou des pixels les invente. La clé du modèle reste ici : ni l'appelant ni le journal ne la voient.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import LECTURE, Commande, Contexte, Effet, Refus
from mcp_gateway.atelier.llm import LlmIndisponible, Reponse

DEMANDER = "atelier_modele_demander"
REPERER = "reperer"
LIBRE = "libre"
MODELE_POUR_REPERER = "inkling2-mini"

QUESTION_MAX_CAR = 20_000
IMAGES_MAX = 4
IMAGE_MAX_OCTETS = 8 * 1024 * 1024
SORTIE_MAX_JETONS = 8_000
DELAI_S = 180.0
APPELS_PAR_JOUR = 500

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,99}$")
_SIGNATURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))

CONSIGNE_LIBRE = "Réponds à la demande, sans préambule."
CONSIGNE_REPERER = (
    "Tu repères des objets sur une image. Réponds uniquement par un tableau JSON, sans commentaire : "
    '[{"bbox_2d": [x1, y1, x2, y2], "label": "..."}]. Coordonnées relatives de 0 à 1000 : 0 à gauche et en haut, '
    "1000 à droite et en bas. Une boîte par objet visible, au plus près de l'objet. `label` reprend le mot demandé. "
    "Ne devine pas ce qui est caché : pas de boîte. Rien à repérer : []."
)


def _type_d_image(octets: bytes) -> str:
    if octets[:4] == b"RIFF" and octets[8:12] == b"WEBP":
        return "image/webp"
    return next((mime for signature, mime in _SIGNATURES if octets.startswith(signature)), "")


def lire_l_image(projet: Path, chemin: str) -> dict[str, Any]:
    """Le bloc d'une image du projet ; `Refus` hors du projet, dans un dossier caché, ou si ce n'en est pas une."""
    racine = projet.resolve()
    cible = (racine / chemin).resolve()
    if not cible.is_relative_to(racine) or any(p.startswith(".") for p in cible.relative_to(racine).parts):
        raise Refus(f"{chemin[:120]} : hors du projet, ou dans un dossier caché")
    if not cible.is_file():
        raise Refus(f"{chemin[:120]} : fichier introuvable")
    if cible.stat().st_size > IMAGE_MAX_OCTETS:
        raise Refus(f"{chemin[:120]} : {IMAGE_MAX_OCTETS // 1024 // 1024} Mo au plus par image")
    octets = cible.read_bytes()
    mime = _type_d_image(octets)
    if not mime:
        raise Refus(f"{chemin[:120]} : ni JPEG, ni PNG, ni WebP")
    donnees = base64.b64encode(octets).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": donnees}}


def lire_les_boites(texte: str) -> tuple[list[dict[str, Any]], int]:
    """Les boîtes valables de la réponse, et le nombre d'entrées écartées. Un texte sans tableau rend ([], 0)."""
    debut, fin = texte.find("["), texte.rfind("]")
    try:
        entrees = json.loads(texte[debut : fin + 1]) if 0 <= debut < fin else []
    except json.JSONDecodeError:
        entrees = []
    if not isinstance(entrees, list):
        return [], 0
    boites = []
    for entree in entrees:
        b = entree.get("bbox_2d") if isinstance(entree, dict) else None
        if (
            isinstance(b, list)
            and len(b) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1000 for v in b)
            and b[0] < b[2]
            and b[1] < b[3]
        ):
            boites.append({"bbox_2d": b, "label": str(entree.get("label") or "")[:80]})
    return boites, len(entrees) - len(boites)


class _CompteDuJour:
    """Les appels du jour, en mémoire du processus : un garde-fou contre une boucle, pas une facture."""

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._jour, self._faits = "", 0

    def prendre(self) -> bool:
        try:
            plafond = int(os.environ.get("ATELIER_MODELE_APPELS_PAR_JOUR") or APPELS_PAR_JOUR)
        except ValueError:
            plafond = APPELS_PAR_JOUR
        jour = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._verrou:
            if jour != self._jour:
                self._jour, self._faits = jour, 0
            if self._faits >= plafond:
                return False
            self._faits += 1
            return True


def _modeles(app: Any) -> list[str]:
    """Les modèles servis, sans ceux du compte Claude de la personne : un agent ne consomme pas son abonnement."""
    fourni = getattr(app.state, "modeles_a_la_demande", None)
    if fourni is not None:
        return list(fourni())
    from mcp_gateway.atelier import abonnement
    from mcp_gateway.atelier.models_catalog import list_available_models

    settings = app.state.settings
    du_compte = {mid for mid, _ in abonnement.modeles(settings)}
    vus = [str(m["id"]) for m in list_available_models(settings, en_direct=True).get("models") or []]
    return [m for m in vus if m not in du_compte]


def _appeler(app: Any, consigne: str, contenu: list[dict[str, Any]], modele: str) -> Reponse:
    joue = getattr(app.state, "modele_a_la_demande", None)
    if joue is not None:
        return joue(consigne, contenu, modele=modele)
    from mcp_gateway.atelier.llm import appeler
    from mcp_gateway.atelier.relais_llm import base_url_des_tours

    settings = app.state.settings
    return appeler(settings, consigne, contenu, modele=modele, max_tokens=SORTIE_MAX_JETONS, timeout=DELAI_S,
                   base=base_url_des_tours(settings))


def _texte(args: dict[str, Any], cle: str) -> str:
    valeur = args.get(cle)
    if valeur is not None and not isinstance(valeur, str):
        raise Refus(f"{cle} : un texte")
    return (valeur or "").strip()


def _images(app: Any, args: dict[str, Any]) -> list[dict[str, Any]]:
    chemins = args.get("images") or []
    if not isinstance(chemins, list) or not all(isinstance(c, str) and c.strip() for c in chemins):
        raise Refus("images : une liste de chemins relatifs au projet")
    if len(chemins) > IMAGES_MAX:
        raise Refus(f"images : {IMAGES_MAX} au plus par appel")
    if not chemins:
        return []
    slug = _texte(args, "projet")
    dossier = Path(app.state.settings.projects_dir) / slug
    if not _SLUG.match(slug) or not dossier.is_dir():
        raise Refus("projet : le slug du projet qui contient les images")
    return [lire_l_image(dossier, c) for c in chemins]


def inscrire_l_appel_de_modele(app: Any, catalogue: Catalogue) -> None:
    compte = _CompteDuJour()

    async def demander(ctx: Contexte, args: dict[str, Any]) -> Effet:
        from mcp_gateway.atelier.filtre_transcripts import filtre_pour

        question, tache = _texte(args, "question"), _texte(args, "tache") or LIBRE
        if not question or len(question) > QUESTION_MAX_CAR:
            raise Refus(f"question : requise, {QUESTION_MAX_CAR} caractères au plus")
        if tache not in (LIBRE, REPERER):
            raise Refus(f"tache : {LIBRE} ou {REPERER}")
        images = await asyncio.to_thread(_images, app, args)
        if tache == REPERER and not images:
            raise Refus("tache reperer : une image au moins")
        modele = _texte(args, "modele") or (MODELE_POUR_REPERER if tache == REPERER else "")
        connus = await asyncio.to_thread(_modeles, app)
        if modele and modele not in connus:
            raise Refus(f"modele inconnu : {modele[:80]}. Modèles servis : {', '.join(connus)}")
        if not compte.prendre():
            raise Refus("plafond d'appels de modèle atteint pour aujourd'hui")
        filtre = filtre_pour(app.state.settings)
        contenu = [*images, {"type": "text", "text": filtre.texte(question)}]
        consigne = CONSIGNE_REPERER if tache == REPERER else CONSIGNE_LIBRE
        try:
            reponse = await asyncio.to_thread(_appeler, app, consigne, contenu, modele)
        except LlmIndisponible as exc:
            raise Refus(f"le modèle n'a pas répondu : {filtre.texte(str(exc))[:200]}") from None
        texte = filtre.texte(reponse.texte)
        charge: dict[str, Any] = {
            "modele": reponse.modele,
            "arret": reponse.arret,
            "usage": {"entree": reponse.jetons_entree, "sortie": reponse.jetons_sortie, "estime": reponse.estime},
        }
        if tache == REPERER:
            boites, ecartees = lire_les_boites(texte)
            charge |= {"boites": boites, "ecartees": ecartees}
            if not boites:
                charge |= {"texte": texte, "avertissement": "aucune boîte valable dans la réponse"}
        else:
            charge["texte"] = texte
        return Effet(charge=charge, titre="Modèle interrogé", resume=f"{reponse.modele}, {len(images)} image(s)")

    catalogue.ajouter(
        Commande(
            nom=DEMANDER,
            description=(
                "Pose une question précise à un modèle choisi, en un seul tour, avec au besoin des images d'un projet. "
                "tache « reperer » : situe des objets sur une image (fenêtres, portes, balcons…) et rend leurs boîtes "
                "de 0 à 1000, x puis y, depuis le coin en haut à gauche ; bien plus juste que d'estimer des positions "
                "soi-même. Le modèle ne voit que la question et les images : ni la conversation, ni les outils."
            ),
            objet="modele",
            classe=LECTURE,
            regles=[
                "les images viennent du projet nommé, jamais d'un dossier caché ni d'ailleurs",
                "la question et la réponse passent par le filtre des secrets",
                f"{APPELS_PAR_JOUR} appels par jour au plus ; la clé du modèle n'est jamais rendue",
            ],
            executer=demander,
            schema={
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "La demande. Pour reperer : ce qu'il faut situer."},
                    "tache": {"type": "string", "enum": [LIBRE, REPERER], "description": "libre par défaut."},
                    "projet": {"type": "string", "description": "Le projet qui contient les images."},
                    "images": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": IMAGES_MAX,
                        "description": "Chemins relatifs au projet (JPEG, PNG, WebP).",
                    },
                    "modele": {
                        "type": "string",
                        "description": f"Par défaut : {MODELE_POUR_REPERER} pour reperer, sinon celui de l'Atelier.",
                    },
                },
                "required": ["question"],
            },
        )
    )


__all__ = ["DEMANDER", "inscrire_l_appel_de_modele", "lire_les_boites"]
