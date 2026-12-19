"""Les variantes d'outil : un outil existant dont on a réglé les paramètres.

Une variante reste une composition à une étape. Ce module sait la fabriquer à
partir de trois modes par paramètre, la décrire, et dire si l'outil dont elle
vient a changé depuis qu'on l'a réglée.

Les trois modes, pour chaque paramètre de l'outil source :

- **exposé** : l'appelant le renseigne. Il peut porter un autre nom, une autre
  description et une valeur par défaut, appliquée à l'exécution ;
- **fixé** : valeur imposée, visible dans la description de la variante ;
- **caché** : valeur imposée, absente du schéma que voit l'appelant et de la
  description affichée.

Tout se déduit de l'étape et du schéma d'entrée de la composition, sauf ce que
l'étape ne dit pas : quels paramètres imposés sont cachés, et la forme qu'avait
le schéma de l'outil quand on l'a réglée. Cela tient dans le bloc `variant` de la
définition :

    {"empreinte": "…", "forme": {...}, "cachees": ["seed"]}

Une variante écrite avant ce bloc n'en a pas : elle se décrit de la même façon
(tout paramètre imposé est alors fixé) et seule la disparition de son outil se
constate, faute d'une forme de référence.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from mcp_gateway.compositions.entrees import _ecarts_de

MODE_EXPOSE = "expose"
MODE_FIXE = "fixe"
MODE_CACHE = "cache"
MODES = (MODE_EXPOSE, MODE_FIXE, MODE_CACHE)

_NOM_EXPOSE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_REFERENCE_ENTIERE = re.compile(r"^\$\{input\.([A-Za-z_][A-Za-z0-9_]*)\}$")
# Un nom ne prouve rien (« monkey » n'est pas un secret) : on signale, on ne refuse pas.
_MOTS_DE_SECRET = ("key", "token", "secret", "password", "passwd")
MASQUE = "••••••"

# Ce qui fait la forme d'un paramètre quand l'appelant le voit ; une description
# ou un titre qui changent ne cassent rien.
_TRAITS_DE_FORME = ("type", "enum", "format", "items")


class VarianteInvalide(ValueError):
    """Une variante qu'on ne peut pas fabriquer ; `problemes` les dit toutes."""

    def __init__(self, problemes: list[str]) -> None:
        self.problemes = list(problemes)
        super().__init__("; ".join(self.problemes))


class VarianteObsolete(ValueError):
    """Appel d'une variante dont l'outil source a disparu ou changé."""

    def __init__(self, obsolete: dict[str, Any]) -> None:
        self.obsolete = obsolete
        super().__init__(obsolete["message"])


def ressemble_a_un_secret(nom: str) -> bool:
    bas = str(nom).lower()
    return any(mot in bas for mot in _MOTS_DE_SECRET)


# ── La forme d'un schéma ──────────────────────────────────────────────────


def forme_du_schema(schema: dict[str, Any] | None) -> dict[str, Any]:
    """Ce qui, dans le schéma d'un outil, concerne un appelant : noms, types, listes fermées, obligations."""
    proprietes = (schema or {}).get("properties") or {}
    parametres: dict[str, Any] = {}
    for nom in sorted(proprietes):
        regle = proprietes[nom] if isinstance(proprietes[nom], dict) else {}
        parametres[nom] = {t: regle[t] for t in _TRAITS_DE_FORME if t in regle}
    requis = sorted(str(c) for c in ((schema or {}).get("required") or []))
    return {"parametres": parametres, "requis": requis}


def empreinte_de(forme: dict[str, Any]) -> str:
    brut = json.dumps(forme, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()[:16]


def differences(avant: dict[str, Any], apres: dict[str, Any]) -> list[str]:
    """Ce qui a changé entre deux formes, en phrases."""
    anciens, nouveaux = avant.get("parametres") or {}, apres.get("parametres") or {}
    out: list[str] = []
    for nom in sorted(set(anciens) - set(nouveaux)):
        out.append(f"« {nom} » a disparu")
    for nom in sorted(set(nouveaux) - set(anciens)):
        obligatoire = " (obligatoire)" if nom in (apres.get("requis") or []) else ""
        out.append(f"« {nom} » est nouveau{obligatoire}")
    for nom in sorted(set(anciens) & set(nouveaux)):
        if anciens[nom] != nouveaux[nom]:
            ancien_type, nouveau_type = anciens[nom].get("type"), nouveaux[nom].get("type")
            if ancien_type != nouveau_type:
                out.append(f"« {nom} » n'est plus de type {ancien_type} mais {nouveau_type}")
            else:
                out.append(f"« {nom} » n'accepte plus les mêmes valeurs")
    for nom in sorted((set(anciens) & set(nouveaux))):
        if (nom in (avant.get("requis") or [])) != (nom in (apres.get("requis") or [])):
            devient = "obligatoire" if nom in (apres.get("requis") or []) else "facultatif"
            out.append(f"« {nom} » est devenu {devient}")
    return out


# ── Fabriquer ─────────────────────────────────────────────────────────────


class Compilation:
    """Ce qu'il faut écrire dans la composition pour qu'elle règle l'outil comme demandé."""

    def __init__(
        self,
        parametres: dict[str, Any],
        input_schema: dict[str, Any],
        bloc: dict[str, Any],
        avertissements: list[str],
    ) -> None:
        self.parametres = parametres
        self.input_schema = input_schema
        self.bloc = bloc
        self.avertissements = avertissements


def _valeur_a_une_reference(valeur: Any) -> bool:
    return isinstance(valeur, str) and "${" in valeur


def compiler(
    outil: str,
    schema: dict[str, Any] | None,
    modes: dict[str, Any],
    *,
    reste: str = "tout",
) -> Compilation:
    """Règle un outil selon `modes` : `{paramètre: {mode, name, description, default, value}}`.

    `reste` dit ce qu'on fait des paramètres que `modes` ne cite pas :
    `tout` les expose sous leur nom ; `requis` n'expose que les obligatoires
    (l'ancienne forme, qui ne figeait que des valeurs) ; `aucun` n'en expose
    aucun, et un paramètre obligatoire laissé de côté est un écart (reconfirmer).
    """
    proprietes = (schema or {}).get("properties") or {}
    connu = bool(proprietes)
    requis_source = [str(c) for c in ((schema or {}).get("required") or [])]
    problemes: list[str] = []
    avertissements: list[str] = []

    if connu:
        for nom in modes:
            if nom not in proprietes:
                problemes.append(f"« {nom} » n'est pas un paramètre de {outil}")

    ordre = list(proprietes) if connu else []
    for nom in modes:
        if nom not in ordre:
            ordre.append(nom)

    parametres: dict[str, Any] = {}
    schema_sortie: dict[str, Any] = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
    cachees: list[str] = []
    noms_exposes: dict[str, str] = {}

    def regle_de(nom: str) -> dict[str, Any]:
        brute = proprietes.get(nom)
        return brute if isinstance(brute, dict) else {}

    def verifier(nom: str, libelle: str, valeur: Any) -> None:
        if _valeur_a_une_reference(valeur) or not regle_de(nom):
            return
        ecarts, _ = _ecarts_de(nom, regle_de(nom), valeur, strict=False)
        for ecart in ecarts:
            problemes.append(f"{libelle} : {ecart}")

    for nom in ordre:
        if nom in modes:
            spec = modes[nom] if isinstance(modes[nom], dict) else {}
            mode = str(spec.get("mode") or MODE_EXPOSE)
            if mode not in MODES:
                problemes.append(f"« {nom} » : le mode « {mode} » n'existe pas (exposé, fixé ou caché)")
                continue
        elif reste == "tout":
            spec, mode = {}, MODE_EXPOSE
        elif reste == "requis" and nom in requis_source:
            spec, mode = {}, MODE_EXPOSE
        else:
            if reste == "aucun" and nom in requis_source:
                problemes.append(f"« {nom} » est devenu obligatoire : exposez-le ou imposez-lui une valeur")
            continue

        if mode == MODE_EXPOSE:
            public = str(spec.get("name") or nom).strip()
            if not _NOM_EXPOSE.match(public):
                problemes.append(f"« {nom} » : le nom « {public} » n'est pas un nom utilisable (lettres, chiffres, tiret bas)")
                continue
            if public in noms_exposes:
                problemes.append(f"« {nom} » et « {noms_exposes[public]} » ne peuvent pas porter le même nom « {public} »")
                continue
            noms_exposes[public] = nom
            regle = dict(regle_de(nom))
            regle.pop("default", None)
            description = spec.get("description")
            if description is not None and str(description).strip():
                regle["description"] = str(description).strip()
            if spec.get("default") is not None:
                verifier(nom, f"« {nom} », valeur par défaut", spec["default"])
                regle["default"] = spec["default"]
            schema_sortie["properties"][public] = regle
            if nom in requis_source and "default" not in regle:
                schema_sortie["required"].append(public)
            parametres[nom] = "${input." + public + "}"
            continue

        # Fixé ou caché : une valeur imposée.
        etiquette = "fixé" if mode == MODE_FIXE else "caché"
        if "value" not in spec:
            problemes.append(f"« {nom} » : une valeur est nécessaire pour un paramètre {etiquette}")
            continue
        verifier(nom, f"« {nom} »", spec["value"])
        parametres[nom] = spec["value"]
        if mode == MODE_CACHE:
            cachees.append(nom)
        if ressemble_a_un_secret(nom):
            avertissements.append(
                f"« {nom} » ressemble à un secret : sa valeur est gardée telle quelle dans la composition "
                f"et affichée masquée. Le nom ne prouve rien, la valeur n'est pas refusée."
            )

    if problemes:
        raise VarianteInvalide(problemes)

    forme = forme_du_schema(schema) if connu else None
    bloc: dict[str, Any] = {"cachees": cachees}
    if forme is not None:
        bloc["empreinte"] = empreinte_de(forme)
        bloc["forme"] = forme
    return Compilation(parametres, schema_sortie, bloc, avertissements)


# ── Décrire ───────────────────────────────────────────────────────────────


def _etape_de_la_variante(definition: dict[str, Any]) -> dict[str, Any] | None:
    etapes = definition.get("steps") or []
    return etapes[0] if len(etapes) == 1 and isinstance(etapes[0], dict) else None


def decrire(definition: dict[str, Any], outil: str | None) -> dict[str, Any] | None:
    """La variante telle qu'on la montre : un paramètre par ligne, avec son mode. `None` si ce n'en est pas une."""
    if not outil:
        return None
    etape = _etape_de_la_variante(definition)
    if etape is None:
        return None
    bloc = definition.get("variant") or {}
    cachees = set(bloc.get("cachees") or [])
    proprietes = (definition.get("input_schema") or {}).get("properties") or {}
    requis = set((definition.get("input_schema") or {}).get("required") or [])
    lignes: list[dict[str, Any]] = []
    for source, valeur in (etape.get("parameters") or {}).items():
        correspondance = _REFERENCE_ENTIERE.match(valeur) if isinstance(valeur, str) else None
        if correspondance and correspondance.group(1) in proprietes:
            public = correspondance.group(1)
            regle = proprietes[public] if isinstance(proprietes[public], dict) else {}
            ligne: dict[str, Any] = {
                "source": source,
                "mode": MODE_EXPOSE,
                "nom": public,
                "type": regle.get("type"),
                "description": regle.get("description", ""),
                "obligatoire": public in requis,
                "secret": False,
            }
            if "default" in regle:
                ligne["defaut"] = regle["default"]
            lignes.append(ligne)
            continue
        secret = ressemble_a_un_secret(source)
        if source in cachees:
            lignes.append({"source": source, "mode": MODE_CACHE, "secret": secret})
        else:
            lignes.append(
                {"source": source, "mode": MODE_FIXE, "valeur": MASQUE if secret else valeur, "secret": secret}
            )
    return {"source": outil, "parametres": lignes, "verifiee": bool(bloc.get("empreinte"))}


def modes_depuis(definition: dict[str, Any], outil: str | None) -> dict[str, Any]:
    """Les modes d'une variante existante, tels qu'on les redonnerait à `compiler` (reconfirmer)."""
    etape = _etape_de_la_variante(definition)
    if etape is None:
        return {}
    cachees = set((definition.get("variant") or {}).get("cachees") or [])
    proprietes = (definition.get("input_schema") or {}).get("properties") or {}
    modes: dict[str, Any] = {}
    for source, valeur in (etape.get("parameters") or {}).items():
        correspondance = _REFERENCE_ENTIERE.match(valeur) if isinstance(valeur, str) else None
        if correspondance and correspondance.group(1) in proprietes:
            public = correspondance.group(1)
            regle = proprietes[public] if isinstance(proprietes[public], dict) else {}
            spec: dict[str, Any] = {"mode": MODE_EXPOSE, "name": public}
            if regle.get("description"):
                spec["description"] = regle["description"]
            if "default" in regle:
                spec["default"] = regle["default"]
            modes[source] = spec
        else:
            modes[source] = {"mode": MODE_CACHE if source in cachees else MODE_FIXE, "value": valeur}
    return modes


# ── Les arguments d'un appel ──────────────────────────────────────────────


def refuser_les_arguments_imposes(definition: dict[str, Any], outil: str | None, entrees: dict[str, Any]) -> list[str]:
    """Les écarts d'un appel qui touche à ce que la variante impose. Vide si tout va bien."""
    if not outil or not entrees:
        return []
    description = decrire(definition, outil)
    if description is None:
        return []
    publics = {p["nom"] for p in description["parametres"] if p["mode"] == MODE_EXPOSE}
    par_source = {p["source"]: p for p in description["parametres"] if p["mode"] != MODE_EXPOSE}
    ecarts: list[str] = []
    for nom in entrees:
        if nom in publics:
            continue
        ligne = par_source.get(nom)
        if ligne is None:
            continue  # inconnu : le schéma (additionalProperties) le refuse
        if ligne["mode"] == MODE_FIXE:
            valeur = "" if ligne.get("secret") else f" (valeur : {ligne['valeur']})"
            ecarts.append(f"« {nom} » est fixé par cette variante{valeur} et ne peut pas être changé")
        else:
            ecarts.append(f"« {nom} » est imposé par cette variante et ne peut pas être changé")
    return ecarts


# ── Dérive ────────────────────────────────────────────────────────────────


def etat_de_derive(
    outil: str | None,
    bloc: dict[str, Any] | None,
    schema_actuel: dict[str, Any] | None,
    *,
    serveur_connu: bool,
) -> dict[str, Any] | None:
    """`None` si la variante est à jour (ou si rien ne permet d'en juger), sinon ce qui cloche.

    `schema_actuel` est `None` quand l'outil n'est plus dans le cache ;
    `serveur_connu` dit si ce cache connaît encore d'autres outils de son service
    (sinon il n'a jamais été sondé : l'absence ne prouve rien).
    """
    if not outil:
        return None
    if schema_actuel is None:
        if not serveur_connu:
            return None
        return {
            "raison": "disparu",
            "message": (
                f"Variante obsolète : l'outil « {outil} » n'existe plus, elle ne peut plus être appelée. "
                "Retirez-la ou refaites-la à partir d'un autre outil."
            ),
            "differences": [],
        }
    forme_connue = (bloc or {}).get("forme")
    if not forme_connue:
        return None
    actuelle = forme_du_schema(schema_actuel)
    if empreinte_de(actuelle) == empreinte_de(forme_connue):
        return None
    ecarts = differences(forme_connue, actuelle)
    detail = " ; ".join(ecarts) if ecarts else "sa forme n'est plus la même"
    return {
        "raison": "modifie",
        "message": (
            f"Variante obsolète : l'outil « {outil} » a changé depuis qu'elle a été réglée : {detail}. "
            "Vérifiez-la, puis reconfirmez-la."
        ),
        "differences": ecarts,
    }


def sans_les_absents(parametres: dict[str, Any], entrees: dict[str, Any]) -> dict[str, Any]:
    """Les paramètres de l'appel, sans ceux qui citent une entrée facultative que l'appelant n'a pas donnée.

    Un paramètre exposé, facultatif et sans défaut, qu'on ne renseigne pas, doit
    disparaître de l'appel : l'outil source applique alors le sien.
    """
    sortie: dict[str, Any] = {}
    for nom, valeur in parametres.items():
        ref = _REFERENCE_ENTIERE.match(valeur) if isinstance(valeur, str) else None
        if ref and ref.group(1) not in entrees:
            continue
        sortie[nom] = valeur
    return sortie


def reporter_le_bloc(ancien: dict[str, Any] | None, definition: dict[str, Any]) -> dict[str, Any] | None:
    """Le bloc `variant` à garder quand une définition est réécrite sans lui (l'éditeur ne le connaît pas)."""
    if not ancien:
        return None
    etape = _etape_de_la_variante(definition)
    if etape is None:
        return None
    litteraux = {
        nom
        for nom, valeur in (etape.get("parameters") or {}).items()
        if not (isinstance(valeur, str) and _REFERENCE_ENTIERE.match(valeur))
    }
    bloc = dict(ancien)
    bloc["cachees"] = [n for n in (ancien.get("cachees") or []) if n in litteraux]
    return bloc
