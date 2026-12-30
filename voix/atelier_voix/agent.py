"""L'agent, vu par l'accès à sa seule conversation : lui écrire, l'interrompre, suivre ce qu'il fait.

Trois routes de l'Atelier, sous `/v1/acces`, et rien d'autre : ni décision, ni réglage, ni autre conversation. La
conversation n'est pas dans l'adresse, l'accès la fixe.

Le flux en direct numérote ses événements : après une coupure, on reprend au dernier reçu. L'accès n'apparaît ni
dans les journaux ni dans les erreurs.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any, Literal

import httpx

TEXTE_MAX = 4000  # ce que l'Atelier accepte d'un message

# L'accès est fini, ou la conversation rangée ou supprimée : rien n'y changera.
_STATUTS_SANS_RETOUR = (401, 403, 404, 410)
_ATTENTES_S = (0.25, 1.0, 2.0, 5.0)  # entre deux essais de reprendre le flux
LIGNE_S = 10.0  # ce qu'une demande attend que le flux revienne, avant de renoncer
_DELAIS = httpx.Timeout(10.0)
# L'Atelier envoie un battement toutes les 15 s : trois manqués, et la ligne est morte.
_DELAIS_DU_FLUX = httpx.Timeout(10.0, read=45.0)


# Les arguments qui disent le mieux sur quoi porte un outil, dans l'ordre.
_ARGUMENTS = ("query", "url", "command", "file_path", "notebook_path", "path", "pattern")
_OBJET_MAX = 200


class AccesRetire(Exception):
    """La conversation n'est plus accessible, et ne le redeviendra pas."""


class EnvoiRate(Exception):
    """L'Atelier n'a pas confirmé. Le message a pu arriver quand même : on ne le renvoie pas."""


class LigneCoupee(EnvoiRate):
    """Le flux n'est pas revenu à temps : rien n'est parti, c'est sûr."""


@dataclass(frozen=True)
class Evenement:
    """Un événement du flux en direct, ou l'un des nôtres (`kind` « systeme ») :

    `cause` « abonne » quand le flux s'ouvre, « reprise » quand il reprend là où il s'était coupé, « relire » quand
    ce qui manque est perdu (l'Atelier envoie aussi cette dernière).
    """

    kind: str
    text: str = ""
    tool: str = ""
    tool_id: str = ""
    raw_type: str = ""
    cause: str = ""


def lire_la_demande(ev: Evenement) -> tuple[bool, str]:
    """D'une demande posée à l'écran : est-ce une question, et sur quoi elle porte (vide si rien ne le dit bien)."""
    try:
        demande = json.loads(ev.text)
        arguments = demande["arguments"]
        if demande.get("genre") == "question":
            return True, str(arguments["questions"][0]["question"])[:_OBJET_MAX]
        textes = [arguments.get(nom) for nom in _ARGUMENTS]
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        return False, ""
    return False, next((texte[:_OBJET_MAX] for texte in textes if isinstance(texte, str) and texte), "")


class Agent:
    def __init__(
        self,
        adresse: str,
        acces: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        dormir: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=adresse, headers={"Authorization": f"Bearer {acces}"}, timeout=_DELAIS, transport=transport
        )
        self._dormir = dormir
        self._abonne = asyncio.Event()  # le flux est ouvert
        self._dernier: int | None = None  # le numéro du dernier événement reçu

    async def envoyer(self, texte: str, note: str) -> Literal["parti", "en_file"]:
        await self._attendre_le_flux()
        rendu = await self._demander("/v1/acces/message", {"texte": texte, "note": note})
        try:
            etat = rendu.json()["etat"]
        except (ValueError, TypeError, KeyError):
            etat = None
        if etat not in ("parti", "en_file"):
            raise EnvoiRate("réponse inattendue")
        return etat

    async def interrompre(self) -> None:
        await self._attendre_le_flux()
        await self._demander("/v1/acces/interrompre", None)

    async def suivre(self) -> AsyncIterator[Evenement]:
        """Sans fin, à travers les coupures ; lève `AccesRetire`. À fermer (`aclosing`) quand on cesse de suivre."""
        essais = 0
        premiere_fois = True
        while True:
            try:
                depuis = {} if self._dernier is None else {"depuis": self._dernier}
                async with self._client.stream(
                    "GET", "/v1/acces/live", params=depuis, timeout=_DELAIS_DU_FLUX
                ) as flux:
                    _verifier(flux)
                    self._abonne.set()
                    if premiere_fois:
                        premiere_fois = False
                        yield Evenement("systeme", cause="abonne")
                    else:
                        yield Evenement("systeme", cause="reprise" if depuis else "relire")
                    async with aclosing(_trames(flux.aiter_bytes())) as trames:
                        async for donnees in trames:
                            essais = 0
                            if (evenement := self._lire(donnees)) is not None:
                                yield evenement
            except (httpx.HTTPError, EnvoiRate):
                pass  # la ligne est tombée, ou l'Atelier redémarre
            finally:
                self._abonne.clear()
            await self._dormir(_ATTENTES_S[min(essais, len(_ATTENTES_S) - 1)])
            essais += 1

    async def fermer(self) -> None:
        await self._client.aclose()

    async def _attendre_le_flux(self) -> None:
        """Rien ne part sans lui : le début de la réponse se perdrait."""
        if self._abonne.is_set():
            return
        ouverture = asyncio.ensure_future(self._abonne.wait())
        attentes = {ouverture, asyncio.ensure_future(self._dormir(LIGNE_S))}
        try:
            finies, _ = await asyncio.wait(attentes, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for attente in attentes:
                attente.cancel()
            await asyncio.wait(attentes)
        if ouverture not in finies:
            raise LigneCoupee

    async def _demander(self, route: str, corps: dict[str, str] | None) -> httpx.Response:
        try:
            rendu = await self._client.post(route, json=corps)
        except httpx.HTTPError as erreur:
            raise EnvoiRate(type(erreur).__name__) from None
        _verifier(rendu)
        return rendu

    def _lire(self, donnees: bytes) -> Evenement | None:
        """L'événement, ou rien pour un battement ou ce qu'on a déjà reçu."""
        try:
            objet = json.loads(donnees)
        except ValueError:
            return None
        if not isinstance(objet, dict) or not objet.get("kind"):
            return None
        rang = objet.get("seq")
        if isinstance(rang, int) and rang > 0:
            if self._dernier is not None and rang <= self._dernier:
                return None
            self._dernier = rang
        return Evenement(*(_texte(objet, champ) for champ in Evenement.__dataclass_fields__))


def _texte(objet: dict[str, Any], champ: str) -> str:
    valeur = objet.get(champ)
    return valeur if isinstance(valeur, str) else ""


def _verifier(rendu: httpx.Response) -> None:
    if rendu.status_code in _STATUTS_SANS_RETOUR:
        raise AccesRetire(f"HTTP {rendu.status_code}")
    if not rendu.is_success:
        raise EnvoiRate(f"HTTP {rendu.status_code}")


async def _trames(octets: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """Le champ `data` de chaque événement SSE.

    Coupé à la main : `aiter_lines` prend aussi U+2028 et U+0085 pour des fins de ligne, or l'Atelier les écrit
    tels quels dans son JSON.
    """
    tampon = b""
    async for morceau in octets:
        tampon += morceau
        *trames, tampon = tampon.split(b"\n\n")
        for trame in trames:
            for ligne in trame.split(b"\n"):
                if ligne.startswith(b"data: "):
                    yield ligne[len(b"data: ") :]
