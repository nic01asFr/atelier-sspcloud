"""Le descripteur d'un service : ce qu'un connecteur dit de lui-même au panneau.

Un service qui a un bureau ou une page à montrer (le bureau d'Unreal, le canvas
de Blender) peut le dire lui-même : un petit JSON à
`/.well-known/atelier-service.json` de son adresse. L'Atelier le lit à l'ajout
du connecteur et en fait une proposition « À valider » ; la personne l'accepte
d'un geste, et c'est cette acceptation qui pose la clé `atelier` (jamais un
modèle, jamais le service).

    {"version": 1,
     "vues": [{"nom": "bureau", "genre": "application", "titre": "Bureau Unreal",
               "port": 8080, "accueil": "/", "jeton": {"schema": "basic"}}]}

**Ce qu'un service ne peut pas écrire.** Ce texte vient d'un serveur que la
personne n'a pas forcément écrit. Il ne nomme donc :

- **aucune adresse** : l'amont est celui de l'adresse du connecteur (même hôte),
  seul le `port` vient du service. Un service ne peut pas désigner un autre
  service du namespace ;
- **aucun secret** : le jeton ne porte que son `schema` (et, au besoin, sa
  `pose`) ; d'où il vient, c'est l'Atelier qui le décide (`jeton_du_connecteur`).
  Une vue servie à l'adresse même du connecteur reprend le jeton qu'il a déjà.
  Sinon, la référence du secret est calculée, `<connecteur>-<vue>`, et la
  personne le crée dans `~/work/.secrets/apps/` ;
- **ni projets ni autre clé** : seulement des vues.

Le résultat est la clé `atelier` que `apps/bureaux.lire_vue` relit comme une
déclaration écrite à la main.
"""

from __future__ import annotations

import ipaddress
import json
import logging
from typing import Any
from urllib.parse import urlsplit

import httpx

from mcp_gateway.atelier.apps.bureaux import DeclarationInvalide, lire_vue

log = logging.getLogger("atelier.apps.descripteur")

CHEMIN_DU_DESCRIPTEUR = "/.well-known/atelier-service.json"
MAX_VUES = 8
TAILLE_MAX = 16 * 1024
DELAI_S = 3.0

_CLES_DU_DESCRIPTEUR = frozenset({"version", "vues"})
_CLES_D_UNE_VUE = frozenset({"nom", "genre", "titre", "port", "accueil", "chemin", "vnc", "jeton"})
_CLES_DU_JETON = frozenset({"schema", "pose"})
POSE_PAR_DEFAUT = "entete:Authorization"
JETON_DU_CONNECTEUR = "entete:Authorization"


class DescripteurInvalide(ValueError):
    """Un descripteur que l'Atelier ne retient pas."""


def reference_du_secret(connecteur: str, vue: str) -> str:
    """Le nom du fichier de secret d'une vue : calculé par l'Atelier, jamais donné par le service."""
    return f"{connecteur}-{vue}"


def jeton_du_connecteur(url: str, port: Any, schema: Any = None) -> bool:
    """La vue reprend-elle le jeton du connecteur, au lieu d'un secret à part ?

    Oui si elle est servie au même endroit que lui : http, même port (l'hôte est
    toujours le sien). Le service y reçoit déjà ce jeton à chaque appel d'outil,
    rien ne part donc ailleurs. Un autre port, ou un connecteur en https (l'amont
    d'une vue est en http, le jeton partirait en clair), garde un secret à part ;
    `basic` aussi, qui attend `utilisateur:motdepasse`.
    """
    if str(schema or "").strip().lower() == "basic":
        return False
    try:
        morceaux = urlsplit(str(url or ""))
        return morceaux.scheme == "http" and (morceaux.port or 80) == port
    except ValueError:
        return False


def _hote_du_connecteur(url: str) -> str:
    try:
        morceaux = urlsplit(str(url or ""))
        schema, hote = morceaux.scheme, morceaux.hostname
    except ValueError:
        schema, hote = "", None
    if schema not in ("http", "https") or not hote:
        raise DescripteurInvalide("le connecteur n'a pas d'adresse http : rien à lire de son hôte")
    return hote


def _amont(hote: str, port: Any) -> str:
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise DescripteurInvalide(f"port : un entier de 1 à 65535, pas {port!r}")
    try:
        ipaddress.IPv6Address(hote)
        hote = f"[{hote}]"
    except ValueError:
        pass
    return f"http://{hote}:{port}"


def _jeton(connecteur: str, nom: str, brut: Any, *, url: str, port: Any) -> dict[str, str]:
    if not isinstance(brut, dict):
        raise DescripteurInvalide("jeton : un objet {schema} attendu")
    inconnues = sorted(set(brut) - _CLES_DU_JETON)
    if inconnues:
        raise DescripteurInvalide(
            f"jeton : {', '.join(inconnues)} ne se déclare pas ici (l'Atelier nomme le secret lui-même)"
        )
    schema = brut.get("schema")
    depuis = (
        JETON_DU_CONNECTEUR
        if jeton_du_connecteur(url, port, schema)
        else f"secret:{reference_du_secret(connecteur, nom)}"
    )
    jeton = {"depuis": depuis, "pose": str(brut.get("pose") or POSE_PAR_DEFAUT)}
    if schema is not None:
        jeton["schema"] = str(schema)
    return jeton


def cle_atelier_du_descripteur(connecteur: str, url: str, brut: Any) -> dict[str, Any]:
    """La clé `atelier` que ce descripteur propose pour ce connecteur ; `DescripteurInvalide` sinon."""
    if not isinstance(brut, dict):
        raise DescripteurInvalide("le descripteur est un objet")
    inconnues = sorted(set(brut) - _CLES_DU_DESCRIPTEUR)
    if inconnues:
        raise DescripteurInvalide(f"{', '.join(inconnues)} : un service ne déclare que des vues")
    vues = brut.get("vues")
    if not isinstance(vues, list) or not 1 <= len(vues) <= MAX_VUES:
        raise DescripteurInvalide(f"vues : une liste de 1 à {MAX_VUES} vues")
    hote = _hote_du_connecteur(url)
    sortie: list[dict[str, Any]] = []
    vus: set[str] = set()
    for vue in vues:
        if not isinstance(vue, dict):
            raise DescripteurInvalide("une vue est un objet")
        interdites = sorted(set(vue) - _CLES_D_UNE_VUE)
        if interdites:
            raise DescripteurInvalide(f"{', '.join(interdites)} : un service ne déclare pas cela ({', '.join(sorted(_CLES_D_UNE_VUE))} seulement)")
        nom = str(vue.get("nom") or "")
        if nom in vus:
            raise DescripteurInvalide(f"vue {nom!r} déclarée deux fois")
        vus.add(nom)
        declaree = {k: v for k, v in vue.items() if k not in ("port", "jeton")}
        declaree["amont"] = _amont(hote, vue.get("port"))
        if "jeton" in vue:
            declaree["jeton"] = _jeton(connecteur, nom, vue["jeton"], url=url, port=vue.get("port"))
        try:
            lire_vue(connecteur, declaree)
        except DeclarationInvalide as exc:
            raise DescripteurInvalide(f"vue {nom!r} : {exc}") from None
        sortie.append(declaree)
    return {"vues": sortie}


async def lire_le_descripteur(
    url: str, *, client: httpx.AsyncClient | None = None, delai_s: float = DELAI_S, maximum: int = TAILLE_MAX
) -> dict[str, Any] | None:
    """Le descripteur publié à la racine de l'hôte de ce connecteur, ou `None`.

    Tolérant : un service qui ne se décrit pas (404), qui est éteint, qui répond
    autre chose que du JSON ou qui redirige ailleurs n'est pas une erreur, c'est
    un service sans descripteur. La lecture est bornée (délai, taille), sans
    redirection et sans aucun en-tête d'authentification : rien de ce que la
    personne a accordé au connecteur ne part vers ce fichier.
    """
    try:
        morceaux = urlsplit(str(url or ""))
        if morceaux.scheme not in ("http", "https") or not morceaux.hostname:
            return None
        cible = f"{morceaux.scheme}://{morceaux.netloc}{CHEMIN_DU_DESCRIPTEUR}"
    except ValueError:
        return None
    propre = client is None
    http = client or httpx.AsyncClient(timeout=delai_s, follow_redirects=False)
    try:
        async with http.stream("GET", cible) as reponse:
            if reponse.status_code != 200:
                return None
            lu = bytearray()
            async for morceau in reponse.aiter_bytes():
                lu.extend(morceau)
                if len(lu) > maximum:
                    return None
        brut = json.loads(bytes(lu).decode("utf-8"))
    except (httpx.HTTPError, ValueError, UnicodeDecodeError, OSError) as exc:
        log.debug("Descripteur de %s non lu : %s", morceaux.hostname, exc)
        return None
    finally:
        if propre:
            await http.aclose()
    return brut if isinstance(brut, dict) else None


__all__ = [
    "CHEMIN_DU_DESCRIPTEUR",
    "DescripteurInvalide",
    "JETON_DU_CONNECTEUR",
    "cle_atelier_du_descripteur",
    "lire_le_descripteur",
    "reference_du_secret",
]
