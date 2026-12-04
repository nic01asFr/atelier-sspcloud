"""Les gestes sur l'historique de l'instance : le lire, et revenir à un état précédent.

`atelier_instance_historique` (lecture) dit ce qui a changé, quand, par quoi.
`atelier_instance_restaurer` (engageante : aperçu, puis « Oui ») remet l'affichage et l'état des projets
(rangé, système) tels qu'ils étaient à un commit. Les connecteurs et les fournisseurs se lisent dans
l'historique mais ne sont pas écrasés d'un coup : on les rejoue par leurs commandes, pour qu'un secret
ou un accord ne soit jamais remis par un fichier.

Revenir en arrière est elle-même un changement : elle commite l'état d'avant, puis le nouvel état. Son
inverse est de revenir au commit d'avant.
"""

from __future__ import annotations

import json
import re
from typing import Any

from mcp_gateway.atelier import instance_git
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, LECTURE, Commande, Effet, Refus

HISTORIQUE = "atelier_instance_historique"
RESTAURER = "atelier_instance_restaurer"
_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def inscrire_l_instance(app: Any, catalogue: Catalogue) -> None:
    s = app.state

    def historique(ctx: Any, args: dict[str, Any]) -> Effet:
        del ctx
        limite = args.get("limite", 30)
        if not isinstance(limite, int) or isinstance(limite, bool) or not 1 <= limite <= 200:
            raise Refus("limite : un entier entre 1 et 200")
        liste = instance_git.historique(s.settings, limite)
        return Effet(
            charge={"actif": instance_git.actif(), "commits": liste, "nombre": len(liste),
                    "restaurable": list(instance_git.RESTAURABLES)},
            titre="Historique de l'instance",
            resume=f"{len(liste)} état(s) enregistré(s)" if liste else "aucun état enregistré",
        )

    catalogue.ajouter(
        Commande(
            nom=HISTORIQUE,
            description=(
                "L'historique de la configuration de l'Atelier de la personne (affichage, projets, connecteurs du pool, "
                "fournisseurs de modèles) : quand, par quelle commande, quels fichiers. Jamais un secret ni une conversation."
            ),
            objet="instance",
            classe=LECTURE,
            regles=["lecture seule", "ce dépôt ne contient ni clé, ni jeton, ni contenu de conversation"],
            executer=historique,
            schema={"type": "object", "properties": {"limite": {"type": "integer", "description": "1 à 200, 30 par défaut."}}},
        )
    )

    def _commit(args: dict[str, Any]) -> str:
        valeur = args.get("commit")
        if not isinstance(valeur, str) or not _COMMIT.match(valeur.strip()):
            raise Refus("commit : l'empreinte d'un état de l'historique (7 à 40 caractères hexadécimaux)")
        valeur = valeur.strip()
        if instance_git.contenu_a(s.settings, valeur, instance_git.PROJETS) is None and \
                instance_git.contenu_a(s.settings, valeur, instance_git.UI) is None:
            raise Refus("cet état n'existe pas dans l'historique de l'instance")
        return valeur

    def apercu(ctx: Any, args: dict[str, Any]) -> dict[str, Any]:
        del ctx
        commit = _commit(args)
        return {
            "commit": commit,
            "remet": list(instance_git.RESTAURABLES),
            "ne_remet_pas": "connecteurs et fournisseurs : à rejouer par leurs commandes (un secret ne revient jamais par un fichier)",
            "difference": instance_git.difference(s.settings, commit) or "aucune différence sur l'affichage ni sur les projets",
            "sauvegarde": "l'état actuel est enregistré avant, pour pouvoir y revenir",
        }

    def restaurer(ctx: Any, args: dict[str, Any]) -> Effet:
        from mcp_gateway.atelier.projects import ProjectStore
        from mcp_gateway.atelier.ui_settings import ui_settings_path

        commit = _commit(args)
        avant = instance_git.noter(s.settings, "Avant restauration", acteur=ctx.acteur)
        if not avant:
            avant = (instance_git.historique(s.settings, 1) or [{}])[0].get("commit", "")
        remis: list[str] = []

        ui = instance_git.contenu_a(s.settings, commit, instance_git.UI)
        if ui is not None:
            try:
                json.loads(ui)
            except ValueError:
                raise Refus("l'affichage enregistré est illisible : rien n'est remis") from None
            chemin = ui_settings_path(s.settings)
            chemin.parent.mkdir(parents=True, exist_ok=True)
            tmp = chemin.with_suffix(".tmp")
            tmp.write_text(ui, encoding="utf-8")
            tmp.replace(chemin)
            remis.append("affichage")

        projets = instance_git.contenu_a(s.settings, commit, instance_git.PROJETS)
        if projets is not None:
            try:
                liste = json.loads(projets).get("projets", [])
            except ValueError:
                raise Refus("l'état des projets enregistré est illisible : rien n'est remis") from None
            magasin = ProjectStore(s.settings)
            touches = 0
            for p in liste:
                try:
                    magasin.patch(str(p["slug"]), archived=bool(p.get("range")), systeme=bool(p.get("systeme")))
                    touches += 1
                except (KeyError, ValueError):
                    continue  # le projet n'existe plus : on ne le recrée pas
            remis.append(f"{touches} projet(s) (rangé, système)")

        apres = instance_git.noter(s.settings, f"Restauration de {commit[:8]}", acteur=ctx.acteur)
        return Effet(
            charge={"remis": remis, "etat_avant": avant, "etat_apres": apres, "restaure": commit},
            objet_id=commit[:12],
            titre="Instance restaurée",
            resume=", ".join(remis) or "rien à remettre",
            avant={"commit": avant},
            apres={"commit": commit},
            inverse_arguments={"commit": avant} if avant else None,
        )

    catalogue.ajouter(
        Commande(
            nom=RESTAURER,
            description=(
                "Remet l'affichage et l'état des projets (rangé, système) comme à un état de l'historique de l'instance. "
                "Montre d'abord la différence ; l'état actuel est enregistré avant. Ne touche ni aux connecteurs, ni aux "
                "fournisseurs, ni aux secrets."
            ),
            objet="instance",
            classe=ENGAGEANTE,
            inverse=RESTAURER,
            regles=[
                "aperçu, puis le « Oui » de la personne",
                "l'état actuel est enregistré avant de revenir en arrière : revenir est annulable",
                "n'écrase ni connecteur, ni fournisseur, ni secret",
            ],
            executer=restaurer,
            apercu=apercu,
            schema={
                "type": "object",
                "properties": {"commit": {"type": "string", "description": "L'empreinte d'un état de atelier_instance_historique."}},
                "required": ["commit"],
            },
        )
    )


def noter_apres_commande(app: Any, catalogue: Catalogue) -> None:
    """Chaque commande réussie qui change quelque chose laisse un état dans l'historique de l'instance."""

    def rappel(nom: str, charge: dict[str, Any]) -> None:
        if nom in (HISTORIQUE, RESTAURER):
            return
        commande = catalogue.commande(nom)
        if commande is None or commande.classe == LECTURE:
            return
        instance_git.noter(app.state.settings, nom, acteur=str((charge.get("carte") or {}).get("acteur") or ""))

    catalogue.apres_commande.append(rappel)
