"""`atelier_assistants` : à quel Assistant de projet s'adresser.

Un Assistant à qui l'on dit « passe-moi celui sur les panoramas » doit trouver
le projet sans deviner. Le répertoire est calculé depuis la carte
(`atelier/carte.py`), qui réunit déjà l'Atelier et wikichat : il n'y a pas de
seconde liste à tenir. Tout projet non rangé y figure, même si son Assistant
n'a jamais été ouvert : il naît quand on l'ouvre.

La comparaison tolère accents, fautes et mots mal transcrits (`difflib`), sur
les noms d'abord, puis sur le résumé et les thèmes. Si deux projets se valent,
`a_preciser` le dit : l'Assistant demande lequel, il ne choisit pas.

Lecture seule, pour les Assistants (général et de projet) ; un agent code ne
l'a pas (`profils.py`).
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Iterable

from mcp_gateway.atelier import assistant_projet
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import LECTURE, Commande, Contexte, Effet, Refus
from mcp_gateway.atelier.identite_wikichat import adresse_de_l_assistant

NOM = "atelier_assistants"
SANS_RESUME = "sans résumé"
REPONSES_MAX = 5
RESUME_MAX = 300
RECHERCHE_MAX = 200
# En dessous, rien ne ressemble ; à moins de l'écart, deux projets se valent.
SEUIL = 0.6
ECART = 0.1
# Un nom approché vaut moins qu'un nom exact, et le résumé moins qu'un nom. Un
# bout de nom qui ressemble (« station » pour « restoration ») vaut un peu moins
# qu'un nom entier.
POIDS_APPROCHE = 0.9
PART_DU_NOM_ENTIER = 0.15
POIDS_TEXTE = 0.8
MOT_PROCHE = 0.85
# « l'Assistant de », « passe-moi celui sur » : ce qui entoure le nom dit.
MOTS_DE_LIAISON = frozenset(
    "assistant projet passe moi celui celle ceux qui que sur avec pour dans le la les l un une des du de d au aux a et en"
    " mon ma mes".split()
)


def _mots(texte: Any) -> list[str]:
    plat = unicodedata.normalize("NFD", str(texte or "").lower())
    return re.findall(r"[a-z0-9]+", "".join(c for c in plat if not unicodedata.combining(c)))


def _proche(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _score_du_nom(cherche: str, nom: str) -> float:
    """1 si le nom, ou une suite de ses mots, est ce qu'on cherche ; moins s'il ne fait que lui ressembler."""
    mots = _mots(nom)
    suites = {"".join(mots[i:j]) for i in range(len(mots)) for j in range(i + 1, len(mots) + 1)}
    if cherche in suites:
        return 1.0
    entier = "".join(mots)
    if len(cherche) >= 4 and cherche in entier:
        return POIDS_APPROCHE
    return POIDS_APPROCHE * max(
        (_proche(cherche, s) * (1 - PART_DU_NOM_ENTIER * (1 - len(s) / len(entier))) for s in suites), default=0.0
    )


def _score_du_texte(cherches: list[str], textes: Iterable[Any]) -> float:
    mots = {m for t in textes for m in _mots(t)}
    trouves = sum(1 for c in cherches if c in mots or any(_proche(c, m) >= MOT_PROCHE for m in mots))
    return POIDS_TEXTE * trouves / len(cherches) if cherches else 0.0


def _resume(noeud: dict[str, Any]) -> tuple[str, str]:
    """Le résumé et sa source : la personne, puis wikichat, puis la tête d'`ETAT.md`."""
    tete = (noeud.get("etat") or {}).get("tete") or []
    candidats = (
        ("atelier", [noeud["atelier"].get("description")]),
        ("wikichat", [noeud.get("but"), noeud.get("description")]),
        ("etat", [ligne for ligne in tete if not str(ligne).lstrip().startswith("#")]),
    )
    for source, morceaux in candidats:
        texte = " ".join(" ".join(str(m).split()) for m in dict.fromkeys(morceaux) if m).strip()
        if texte:
            return (texte if len(texte) <= RESUME_MAX else texte[: RESUME_MAX - 1].rstrip() + "…"), source
    return SANS_RESUME, ""


def _titre(noeud: dict[str, Any]) -> str:
    return str(noeud["atelier"].get("titre") or noeud.get("titre") or noeud["id"])


def _fiche(noeud: dict[str, Any], ouverts: Iterable[str]) -> dict[str, Any]:
    atelier, slug, titre = noeud["atelier"], str(noeud["id"]), _titre(noeud)
    resume, source = _resume(noeud)
    return {
        "projet": slug,
        "titre": titre,
        "nom": assistant_projet.nom_affiche(titre),
        "resume": resume,
        "source_du_resume": source,
        "themes": [str(t) for t in noeud.get("axes") or []][:6],
        "derniere_activite": atelier.get("derniere_activite"),
        "attend": int(atelier.get("a_valider") or 0) + int((noeud.get("etat") or {}).get("a_decider") or 0),
        "assistant": "ouvert" if slug in ouverts else "a_ouvrir",
        "adresse": adresse_de_l_assistant(slug),
    }


def chercher(carte: dict[str, Any], recherche: str = "", *, ouverts: Iterable[str] = ()) -> dict[str, Any]:
    """Les projets qui répondent à `recherche`, le meilleur d'abord ; tous, en bref, sans elle."""
    ouverts = set(ouverts)
    projets = [
        n
        for n in carte["noeuds"]
        if n.get("type") == "projet"
        and n.get("atelier")
        and not n["atelier"].get("range")
        and n["atelier"].get("type") != "assistant"
    ]
    projets.sort(key=lambda n: str(n["atelier"].get("derniere_activite") or ""), reverse=True)
    reponse: dict[str, Any] = {"fiches": [], "total": len(projets), "a_preciser": False}
    if ((carte.get("sources") or {}).get("wikichat") or {}).get("etat") != "ok":
        reponse["avertissement"] = "wikichat ne répond pas : des résumés et des thèmes manquent"
    recherche = " ".join(recherche.split())
    if not recherche:
        reponse["fiches"] = [
            {"projet": str(n["id"]), "titre": _titre(n), "assistant": "ouvert" if n["id"] in ouverts else "a_ouvrir"}
            for n in projets
        ]
        return reponse

    tous = _mots(recherche)
    utiles = [m for m in tous if m not in MOTS_DE_LIAISON]
    cherche, entier = "".join(utiles), "".join(tous)

    def score(noeud: dict[str, Any]) -> float:
        noms = {_titre(noeud), str(noeud["id"]), str(noeud.get("titre") or ""), str(noeud.get("nom") or "")}
        # Un projet peut s'appeler « Le projet » : le nom entier se compare tel quel.
        if entier and any(entier == "".join(_mots(nom)) for nom in noms):
            return 1.0
        if not utiles:
            return 0.0
        textes = [*noms, _resume(noeud)[0], noeud.get("description"), noeud.get("but"), *(noeud.get("axes") or [])]
        return max(*(_score_du_nom(cherche, nom) for nom in noms), _score_du_texte(utiles, textes))

    notes = sorted(((score(n), n) for n in projets), key=lambda s: s[0], reverse=True)
    retenus = [(s, n) for s, n in notes if s >= SEUIL][:REPONSES_MAX]
    reponse["fiches"] = [_fiche(n, ouverts) for _, n in retenus]
    if not retenus:
        reponse["suite"] = "aucun projet ne ressemble : dis-le, ou rappelle sans `recherche` pour les lister tous"
    elif len(retenus) > 1 and retenus[0][0] - retenus[1][0] < ECART:
        reponse["a_preciser"] = True
        reponse["suite"] = (
            "plusieurs projets se valent : demande lequel à la personne, ne choisis pas. Sa réponse désigne une "
            "des fiches ci-dessus (un titre redit tel quel, c'est celui-là) : ne relance pas la recherche"
        )
    else:
        reponse["suite"] = (
            "un bouton « Ouvrir » vers le premier est affiché à la personne au-dessus de ta réponse : dis en une phrase "
            "son nom et ce bouton, c'est elle qui l'ouvre ; ne lui donne pas l'adresse, et ne relance pas la recherche"
        )
    return reponse


def inscrire_le_repertoire(app: Any, catalogue: Catalogue) -> None:
    """La commande ; la ligne que `commandes.enregistrer` appelle, après la carte."""

    async def executer(_ctx: Contexte, args: dict[str, Any]) -> Effet:
        recherche = args.get("recherche") or ""
        if not isinstance(recherche, str):
            raise Refus("recherche : un texte")
        if len(recherche) > RECHERCHE_MAX:
            raise Refus(f"recherche : {RECHERCHE_MAX} caractères au plus")
        carte = await app.state.carte.obtenir()
        return Effet(
            charge=chercher(carte, recherche, ouverts=assistant_projet.ouverts(app.state.store)), objet_id="assistants"
        )

    catalogue.ajouter(
        Commande(
            nom=NOM,
            description=(
                "Trouver à quel Assistant de projet s'adresser : par le nom du projet, même mal écrit ou mal "
                "transcrit, ou par ce qu'il fait (« celui sur les panoramas »). Cinq fiches au plus : nom à dire, "
                "résumé, thèmes, dernière activité, ce qui attend la personne, adresse wikichat exacte (pour écrire à "
                "cet Assistant, pas pour la personne). Si "
                "`a_preciser` est vrai, demande lequel. Sans `recherche` : tous les projets, en bref."
            ),
            objet="carte",
            classe=LECTURE,
            regles=[
                "lecture seule : n'ouvre aucun Assistant",
                "calculé depuis la carte : l'Atelier, puis wikichat, puis la tête d'ETAT.md",
                "jamais un projet rangé",
                "servi même quand wikichat ne répond pas, et le dit",
            ],
            executer=executer,
            schema={
                "type": "object",
                "properties": {
                    "recherche": {"type": "string", "description": "Ce que la personne a dit, tel quel."},
                },
            },
        )
    )


__all__ = ["NOM", "SANS_RESUME", "chercher", "inscrire_le_repertoire"]
