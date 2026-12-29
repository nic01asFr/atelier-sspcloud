"""La porte : tout ce qui est partagé passe par elle, et par elle seule.

Elle tourne dans son propre pod, devant des applications isolées qui n'ont pas
d'adresse publique. Une application ne s'occupe jamais des accès : elle ne
reçoit que des requêtes déjà admises, sans clé ni session, avec deux en-têtes
qui disent qui demande (`X-Atelier-Acces`, `X-Atelier-Visiteur`).

Trois façons d'entrer, par partage : une clé (`Authorization: Bearer`, pour un
programme), une invitation (un lien, qui ouvre une session de navigateur), ou
rien du tout si le partage est public. Le registre dit lesquelles valent ; il
arrive par l'adresse d'administration, que le réseau ne laisse joindre qu'au
service de diffusion. Il ne contient que des empreintes.

Ce module ne dépend que de `starlette` et `httpx`, exprès : c'est la seule
partie exposée à tous, elle doit pouvoir se lire d'une traite et tourner sans
le reste de l'Atelier. En cas de doute, elle ferme.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from collections import deque
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

log = logging.getLogger("atelier.diffusion.porte")

COOKIE = "__Host-porte"
CHEMIN = "/~porte"
SESSION_S = 12 * 3600
CORPS_MAX = 20 * 2**20
PAR_MINUTE = 120
JOURNAL_MAX = 5000
METHODES = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
METHODES_SURES = frozenset({"GET", "HEAD", "OPTIONS"})

# Copie des listes de `atelier/apps/proxy.py` ; un test les tient égales.
SAUT = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)
RETIRES_ENTREE = frozenset({"host", "authorization", "forwarded", "x-real-ip"})
PREFIXES_RETIRES_ENTREE = ("x-forwarded-", "x-atelier-")
RETIRES_SORTIE = frozenset({"service-worker-allowed"})

# Un service du même espace, par son nom : ni adresse IP, ni hôte extérieur.
_AMONT = re.compile(r"^http://[a-z]([a-z0-9-]{0,61}[a-z0-9])?:[0-9]{1,5}$")
_HOTE = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")
_IDENT = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_EMPREINTE = re.compile(r"^[0-9a-f]{64}$")


class RegistreInvalide(ValueError):
    pass


@dataclass(frozen=True)
class Partage:
    hote: str
    nom: str
    amont: str
    ouvert: bool
    public: bool
    expire_le: float | None = None
    corps_max: int = CORPS_MAX
    par_minute: int = PAR_MINUTE
    par_jour: int | None = None

    def vivant(self) -> bool:
        return self.ouvert and (self.expire_le is None or time.time() < self.expire_le)


@dataclass(frozen=True)
class Acces:
    id: str
    hote: str
    sorte: str
    empreinte: str
    expire_le: float
    revoque: bool = False
    par_jour: int | None = None

    def vivant(self) -> bool:
        return not self.revoque and time.time() < self.expire_le


def _lire(brut: Any, nom: str, sorte: type, defaut: Any = ...) -> Any:
    valeur = brut.get(nom, defaut)
    if valeur is ...:
        raise RegistreInvalide(f"`{nom}` manque")
    if valeur is None and defaut is None:
        return None
    if sorte is float and isinstance(valeur, int) and not isinstance(valeur, bool):
        valeur = float(valeur)
    if type(valeur) is not sorte or (sorte in (int, float) and not valeur > 0):
        raise RegistreInvalide(f"`{nom}` n'a pas la forme attendue")
    return valeur


def _connus(brut: Any, noms: set[str]) -> dict[str, Any]:
    if not isinstance(brut, dict):
        raise RegistreInvalide("un objet est attendu")
    if surplus := set(brut) - noms:
        raise RegistreInvalide(f"champs inconnus : {', '.join(sorted(surplus))}")
    return brut


@dataclass(frozen=True)
class Registre:
    partages: dict[str, Partage] = field(default_factory=dict)
    acces: dict[str, Acces] = field(default_factory=dict)

    @classmethod
    def lire(cls, brut: Any) -> Registre:
        """Le registre, ou un refus : un champ mal écrit ne doit pas élargir un accès en silence."""
        _connus(brut, {"partages", "acces"})
        partages: dict[str, Partage] = {}
        for hote, p in _lire(brut, "partages", dict).items():
            champs = {"nom", "amont", "ouvert", "public", "expire_le", "corps_max", "par_minute", "par_jour"}
            _connus(p, champs)
            amont = _lire(p, "amont", str)
            if not _HOTE.match(hote):
                raise RegistreInvalide("hôte refusé")
            if not _AMONT.match(amont):
                raise RegistreInvalide("`amont` doit être http://<service>:<port>")
            partages[hote] = Partage(
                hote=hote,
                nom=_lire(p, "nom", str),
                amont=amont,
                ouvert=_lire(p, "ouvert", bool),
                public=_lire(p, "public", bool),
                expire_le=_lire(p, "expire_le", float, None),
                corps_max=_lire(p, "corps_max", int, CORPS_MAX),
                par_minute=_lire(p, "par_minute", int, PAR_MINUTE),
                par_jour=_lire(p, "par_jour", int, None),
            )
        acces: dict[str, Acces] = {}
        for a in _lire(brut, "acces", list):
            _connus(a, {"id", "hote", "sorte", "empreinte", "expire_le", "revoque", "par_jour"})
            un = Acces(
                id=_lire(a, "id", str),
                hote=_lire(a, "hote", str),
                sorte=_lire(a, "sorte", str),
                empreinte=_lire(a, "empreinte", str),
                expire_le=_lire(a, "expire_le", float),
                revoque=_lire(a, "revoque", bool, False),
                par_jour=_lire(a, "par_jour", int, None),
            )
            if not _IDENT.match(un.id) or un.id in acces or un.id == "public":
                raise RegistreInvalide("identifiant d'accès refusé ou répété")
            if un.sorte not in ("cle", "invitation") or not _EMPREINTE.match(un.empreinte):
                raise RegistreInvalide("accès mal formé")
            if un.hote not in partages:
                raise RegistreInvalide("accès sans partage")
            acces[un.id] = un
        return cls(partages, acces)

    def par_valeur(self, hote: str, sorte: str, valeur: str) -> Acces | None:
        """L'accès que cette valeur ouvre ici. Chercher par empreinte ne révèle rien de la valeur."""
        vue = hashlib.sha256(valeur.encode("utf-8", "surrogateescape")).hexdigest()
        for a in self.acces.values():
            if a.hote == hote and a.sorte == sorte and a.empreinte == vue and a.vivant():
                return a
        return None


class Compteurs:
    """Le débit de la minute en mémoire ; le compte du jour et le journal sur disque."""

    def __init__(self, chemin: Path) -> None:
        self._minutes: dict[tuple[str, str], deque[float]] = {}
        self._base = sqlite3.connect(chemin, check_same_thread=False, isolation_level=None)
        self._base.executescript(
            """PRAGMA journal_mode=WAL;
               CREATE TABLE IF NOT EXISTS jours (
                 jour TEXT, hote TEXT, acces TEXT, n INTEGER, PRIMARY KEY (jour, hote, acces));
               CREATE TABLE IF NOT EXISTS journal (
                 n INTEGER PRIMARY KEY, quand TEXT, hote TEXT, acces TEXT,
                 methode TEXT, chemin TEXT, code INTEGER, ms INTEGER);"""
        )

    @staticmethod
    def _jour() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def minute(self, hote: str, qui: str, plafond: int) -> bool:
        maintenant = time.monotonic()
        if len(self._minutes) > 10_000:
            self._minutes = {k: v for k, v in self._minutes.items() if v and v[-1] > maintenant - 60}
        passages = self._minutes.setdefault((hote, qui), deque())
        while passages and passages[0] <= maintenant - 60:
            passages.popleft()
        if len(passages) >= plafond:
            return False
        passages.append(maintenant)
        return True

    def jour(self, hote: str, acces: str, plafond: int | None, plafond_partage: int | None) -> bool:
        compte = self.aujourd_hui().get(hote, {})
        if plafond is not None and compte.get(acces, 0) >= plafond:
            return False
        if plafond_partage is not None and sum(compte.values()) >= plafond_partage:
            return False
        self._base.execute(
            "INSERT INTO jours VALUES (?, ?, ?, 1) ON CONFLICT DO UPDATE SET n = n + 1", (self._jour(), hote, acces)
        )
        return True

    def aujourd_hui(self) -> dict[str, dict[str, int]]:
        sortie: dict[str, dict[str, int]] = {}
        for hote, acces, n in self._base.execute("SELECT hote, acces, n FROM jours WHERE jour = ?", (self._jour(),)):
            sortie.setdefault(hote, {})[acces] = n
        return sortie

    def noter(self, hote: str, acces: str, methode: str, chemin: str, code: int, debut: float) -> None:
        """Sans adresse IP ni paramètres : le chemin suffit à comprendre un usage."""
        quand = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ligne = (quand, hote, acces, methode, chemin[:300], code, int((time.monotonic() - debut) * 1000))
        n = self._base.execute(
            "INSERT INTO journal (quand, hote, acces, methode, chemin, code, ms) VALUES (?, ?, ?, ?, ?, ?, ?)", ligne
        ).lastrowid
        self._base.execute("DELETE FROM journal WHERE n <= ?", ((n or 0) - JOURNAL_MAX,))

    def journal(self, combien: int = 200) -> list[dict[str, Any]]:
        noms = ("quand", "hote", "acces", "methode", "chemin", "code", "ms")
        lignes = self._base.execute(f"SELECT {', '.join(noms)} FROM journal ORDER BY n DESC LIMIT ?", (combien,))
        return [dict(zip(noms, ligne)) for ligne in lignes][::-1]


class CorpsTropGros(Exception):
    pass


def _ecrire(chemin: Path, contenu: bytes) -> None:
    provisoire = chemin.with_suffix(".neuf")
    descripteur = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descripteur, "wb") as f:
        f.write(contenu)
    os.replace(provisoire, chemin)


def _bearer(requete: Request) -> str | None:
    sorte, _, valeur = (requete.headers.get("authorization") or "").partition(" ")
    return valeur.strip() if sorte.lower() == "bearer" and valeur.strip() else None


def _meme_origine(requete: Request) -> bool:
    """Les hôtes voisins de SSPCloud sont « du même site » : `SameSite` ne suffit pas."""
    if (requete.headers.get("sec-fetch-site") or "").lower() in ("same-site", "cross-site"):
        return False
    origine = requete.headers.get("origin")
    return origine is None or origine.rstrip("/").lower() == f"https://{_hote(requete)}"


def _hote(requete: Request) -> str:
    return (requete.headers.get("host") or "").split(":", 1)[0].lower()


def _cookie(requete: Request) -> str:
    """Lu à la main : un cookie bancal de l'application ne doit pas faire perdre la session."""
    for morceau in (requete.headers.get("cookie") or "").split(";"):
        nom, _, valeur = morceau.strip().partition("=")
        if nom == COOKIE:
            return valeur
    return ""


def _page(titre: str, corps: str, code: int = 200, script: str = "") -> Response:
    """Une page de la porte : couleurs du système, aucun fichier extérieur, aucun script en trop."""
    nonce = secrets.token_urlsafe(16)
    style = (
        ":root{color-scheme:light dark}body{font:1.125rem/1.5 system-ui,sans-serif;margin:0;min-height:100vh;"
        "display:grid;place-items:center}main{max-width:32rem;padding:1.5rem}h1{font-size:1.5rem}"
        "button{font:inherit;min-height:44px;padding:0 1.5rem}"
    )
    balise = f'<script nonce="{nonce}">{script}</script>' if script else ""
    html = (
        f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>{titre}</title>'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<style nonce="{nonce}">{style}</style></head><body><main><h1>{titre}</h1>{corps}</main>{balise}</body></html>'
    )
    csp = (
        f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    )
    entetes = {
        "content-security-policy": csp,
        "referrer-policy": "same-origin",
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
        "x-robots-tag": "noindex",
    }
    return HTMLResponse(html, code, entetes)


# Le jeton voyage après le `#` : ni le serveur, ni un journal, ni l'aperçu d'une
# messagerie ne le voient tant que la personne n'a pas appuyé.
_ENTREE = (
    '<p id="mot">On vous a invité à ouvrir cette application.</p>'
    f'<form method="post" action="{CHEMIN}/entrer"><input type="hidden" name="jeton">'
    '<button type="submit">Entrer</button></form>'
    "<noscript><p>Cette page a besoin de JavaScript pour lire votre lien.</p></noscript>"
)
_ENTREE_JS = (
    "const j=location.hash.slice(1),f=document.forms[0];history.replaceState(null,'',location.pathname);"
    "if(j)f.elements.jeton.value=j;else{f.hidden=true;"
    "document.getElementById('mot').textContent='Ouvrez le lien complet que vous avez reçu.'}"
)


class Porte:
    def __init__(
        self, dossier: Path, *, jeton_admin: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if len(jeton_admin) < 32:
            raise ValueError("la clé d'administration fait 32 caractères au moins")
        self._dossier = dossier
        dossier.mkdir(parents=True, exist_ok=True)
        self._jeton_admin = jeton_admin.encode()
        self._registre = self._relire()
        self._signature = self._cle_de_signature()
        self._compteurs = Compteurs(dossier / "usage.sqlite")
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(300.0, connect=5.0),
            limits=httpx.Limits(max_connections=200),
            follow_redirects=False,
            trust_env=False,
        )
        self.publique = Starlette(
            routes=[
                Route(f"{CHEMIN}/entrer", self._entrer, methods=["GET", "POST"]),
                Route(f"{CHEMIN}/sortir", self._sortir, methods=["POST"]),
                Route("/{reste:path}", self._relayer, methods=METHODES),
            ],
            lifespan=self._vie,
        )
        self.administration = Starlette(
            routes=[
                Route("/sante", self._sante),
                Route("/registre", self._poser, methods=["PUT"]),
                Route("/usage", self._usage),
            ]
        )

    @asynccontextmanager
    async def _vie(self, _: Any) -> AsyncIterator[None]:
        yield
        await self._client.aclose()

    # ── État ───────────────────────────────────────────────────────────

    def _relire(self) -> Registre:
        chemin = self._dossier / "registre.json"
        if not chemin.exists():
            return Registre()
        try:
            return Registre.lire(json.loads(chemin.read_text(encoding="utf-8")))
        except (ValueError, OSError) as erreur:
            log.error("registre illisible, tout reste fermé : %s", type(erreur).__name__)
            return Registre()

    def _cle_de_signature(self) -> bytes:
        chemin = self._dossier / "signature.cle"
        if chemin.exists() and len(cle := chemin.read_bytes()) >= 32:
            return cle
        cle = secrets.token_bytes(32)
        _ecrire(chemin, cle)
        return cle

    # ── Qui demande ────────────────────────────────────────────────────

    def _signer(self, hote: str, ident: str, fin: str) -> str:
        return hmac.new(self._signature, f"{hote}\n{ident}\n{fin}".encode(), hashlib.sha256).hexdigest()

    def _session(self, hote: str, valeur: str) -> Acces | None:
        morceaux = valeur.split(".")
        if len(morceaux) != 3 or not morceaux[1].isdecimal() or len(morceaux[1]) > 12:
            return None
        ident, fin, signature = morceaux
        if not hmac.compare_digest(self._signer(hote, ident, fin).encode(), signature.encode("utf-8", "replace")):
            return None
        acces = self._registre.acces.get(ident)
        if acces is None or acces.hote != hote or acces.sorte != "invitation" or not acces.vivant():
            return None
        return acces if time.time() < int(fin) else None

    def _admettre(self, requete: Request, partage: Partage) -> tuple[str, str] | None:
        """(façon d'entrer, identifiant), ou None. Une clé présentée et fausse est refusée, même en public."""
        cle = _bearer(requete)
        if cle is not None:
            acces = self._registre.par_valeur(partage.hote, "cle", cle)
            return ("cle", acces.id) if acces else None
        if acces := self._session(partage.hote, _cookie(requete)):
            return "invitation", acces.id
        return ("public", "public") if partage.public else None

    def _partage(self, requete: Request) -> Partage | None:
        partage = self._registre.partages.get(_hote(requete))
        return partage if partage and partage.vivant() else None

    @staticmethod
    def _visiteur(requete: Request, ident: str) -> str:
        """À qui compter la minute. En public, la dernière adresse : celle que l'entrée du cluster a vue."""
        if ident != "public":
            return ident
        client = requete.client.host if requete.client else ""
        return "ip:" + (requete.headers.get("x-forwarded-for") or client).rsplit(",", 1)[-1].strip()

    # ── L'adresse publique ─────────────────────────────────────────────

    @staticmethod
    def _refus(requete: Request, code: int, titre: str, detail: str, **entetes: str) -> Response:
        if "text/html" in (requete.headers.get("accept") or ""):
            reponse = _page(titre, f"<p>{detail}</p>", code)
            reponse.headers.update(entetes)
            return reponse
        return JSONResponse({"erreur": detail}, code, {"cache-control": "no-store", **entetes})

    def _inconnu(self, requete: Request) -> Response:
        return self._refus(requete, 404, "Rien à cette adresse", "Ce partage n'existe pas ou n'est plus ouvert.")

    async def _entrer(self, requete: Request) -> Response:
        partage = self._partage(requete)
        if partage is None:
            return self._inconnu(requete)
        if requete.method == "GET":
            return _page("Bienvenue", _ENTREE, script=_ENTREE_JS)
        if not _meme_origine(requete):
            return self._refus(requete, 403, "Refusé", "Requête venue d'un autre site.")
        if not self._compteurs.minute(partage.hote, "entree:" + self._visiteur(requete, "public"), 20):
            return self._refus(requete, 429, "Trop d'essais", "Réessayez dans une minute.", **{"retry-after": "60"})
        async with requete.form(max_files=0, max_fields=2) as formulaire:
            jeton = str(formulaire.get("jeton") or "")
        acces = self._registre.par_valeur(partage.hote, "invitation", jeton)
        if acces is None:
            return _page("Ce lien ne marche plus", "<p>Demandez-en un nouveau à la personne qui vous a invité.</p>", 401)
        fin = str(int(min(time.time() + SESSION_S, acces.expire_le)))
        reponse = RedirectResponse("/", 303, {"cache-control": "no-store"})
        reponse.set_cookie(
            COOKIE,
            f"{acces.id}.{fin}.{self._signer(partage.hote, acces.id, fin)}",
            max_age=max(0, int(fin) - int(time.time())),
            secure=True,
            httponly=True,
            samesite="Lax",
        )
        return reponse

    async def _sortir(self, requete: Request) -> Response:
        if not _meme_origine(requete):
            return self._refus(requete, 403, "Refusé", "Requête venue d'un autre site.")
        reponse = _page("À bientôt", "<p>Votre session est fermée sur ce navigateur.</p>")
        reponse.delete_cookie(COOKIE, secure=True, httponly=True, samesite="Lax")
        return reponse

    async def _relayer(self, requete: Request) -> Response:
        debut = time.monotonic()
        partage = self._partage(requete)
        if partage is None:
            return self._inconnu(requete)
        qui = self._admettre(requete, partage)
        ident = qui[1] if qui else "-"
        reponse = await self._servir(requete, partage, qui)
        self._compteurs.noter(partage.hote, ident, requete.method, requete.url.path, reponse.status_code, debut)
        return reponse

    async def _servir(self, requete: Request, partage: Partage, qui: tuple[str, str] | None) -> Response:
        if qui is None:
            detail = "Cet espace est privé : il faut un lien d'invitation ou une clé en cours de validité."
            return self._refus(requete, 401, "Espace privé", detail, **{"www-authenticate": 'Bearer realm="partage"'})
        facon, ident = qui
        # Une clé ne part jamais d'elle-même d'un navigateur ; une session, si.
        if facon != "cle" and requete.method not in METHODES_SURES and not _meme_origine(requete):
            return self._refus(requete, 403, "Refusé", "Requête venue d'un autre site.")
        annonce = requete.headers.get("content-length") or "0"
        if not annonce.isdecimal() or int(annonce) > partage.corps_max:
            return self._refus(requete, 413, "Trop gros", f"{partage.corps_max} octets au plus.")
        if not self._compteurs.minute(partage.hote, self._visiteur(requete, ident), partage.par_minute):
            return self._refus(requete, 429, "Trop de demandes", "Réessayez dans une minute.", **{"retry-after": "60"})
        plafond = self._registre.acces[ident].par_jour if facon != "public" else None
        if not self._compteurs.jour(partage.hote, ident, plafond, partage.par_jour):
            return self._refus(requete, 429, "Plafond du jour atteint", "Le compte repart à minuit (UTC).")
        return await self._vers_application(requete, partage, facon, ident)

    async def _vers_application(self, requete: Request, partage: Partage, facon: str, ident: str) -> Response:
        cible = requete.scope.get("raw_path") or requete.url.path.encode()
        if requete.scope.get("query_string"):
            cible += b"?" + requete.scope["query_string"]

        async def corps() -> AsyncIterator[bytes]:
            total = 0
            async for morceau in requete.stream():
                total += len(morceau)
                if total > partage.corps_max:
                    raise CorpsTropGros
                if morceau:
                    yield morceau

        avec_corps = "content-length" in requete.headers or "transfer-encoding" in requete.headers
        demande = self._client.build_request(
            requete.method,
            httpx.URL(partage.amont).copy_with(raw_path=cible),
            headers=entetes_vers_application(requete.headers.items(), partage.hote, facon, ident),
            content=corps() if avec_corps else None,
        )
        try:
            recue = await self._client.send(demande, stream=True)
        except CorpsTropGros:
            return self._refus(requete, 413, "Trop gros", f"{partage.corps_max} octets au plus.")
        except httpx.HTTPError as erreur:
            log.warning("%s ne répond pas : %s", partage.hote, type(erreur).__name__)
            return self._refus(requete, 502, "Application arrêtée", "L'application ne répond pas pour le moment.")
        reponse = StreamingResponse(recue.aiter_raw(), recue.status_code, background=BackgroundTask(recue.aclose))
        reponse.raw_headers = entetes_vers_visiteur(recue.headers.multi_items(), partage)
        return reponse

    # ── L'adresse d'administration ─────────────────────────────────────

    def _admis_a_administrer(self, requete: Request) -> bool:
        return hmac.compare_digest((_bearer(requete) or "").encode("utf-8", "replace"), self._jeton_admin)

    async def _sante(self, _: Request) -> Response:
        return JSONResponse({"ok": True})

    async def _poser(self, requete: Request) -> Response:
        if not self._admis_a_administrer(requete):
            return JSONResponse({"erreur": "clé d'administration requise"}, 401)
        try:
            brut = await requete.json()
            neuf = Registre.lire(brut)
        except ValueError as erreur:
            return JSONResponse({"erreur": str(erreur)}, 422)
        _ecrire(self._dossier / "registre.json", json.dumps(brut, ensure_ascii=False).encode())
        self._registre = neuf
        return JSONResponse({"partages": len(neuf.partages), "acces": len(neuf.acces)})

    async def _usage(self, requete: Request) -> Response:
        if not self._admis_a_administrer(requete):
            return JSONResponse({"erreur": "clé d'administration requise"}, 401)
        return JSONResponse({"aujourd_hui": self._compteurs.aujourd_hui(), "journal": self._compteurs.journal()})


def _de_saut(bruts: Sequence[tuple[str, str]]) -> frozenset[str]:
    listes = {t.strip().lower() for k, v in bruts if k.lower() == "connection" for t in v.split(",") if t.strip()}
    return SAUT | listes


def entetes_vers_application(
    bruts: Sequence[tuple[str, str]], hote: str, facon: str, ident: str
) -> list[tuple[str, str]]:
    bruts = list(bruts)
    retires = _de_saut(bruts) | RETIRES_ENTREE
    sortie: list[tuple[str, str]] = []
    for cle, valeur in bruts:
        nom = cle.lower()
        if nom in retires or nom.startswith(PREFIXES_RETIRES_ENTREE):
            continue
        if nom == "cookie":
            gardes = [m.strip() for m in valeur.split(";") if m.strip()]
            valeur = "; ".join(m for m in gardes if m.split("=", 1)[0].strip() != COOKIE)
            if not valeur:
                continue
        sortie.append((cle, valeur))
    return sortie + [
        ("X-Forwarded-Host", hote),
        ("X-Forwarded-Proto", "https"),
        ("X-Atelier-Acces", facon),
        ("X-Atelier-Visiteur", ident),
    ]


def _cookie_permis(valeur: str) -> str | None:
    morceaux = [m.strip() for m in valeur.split(";")]
    nom = morceaux[0].split("=", 1)[0].strip()
    if "=" not in morceaux[0] or nom.lower() == COOKIE.lower():
        return None
    return "; ".join(m for m in morceaux if m and m.split("=", 1)[0].strip().lower() != "domain")


def entetes_vers_visiteur(bruts: Sequence[tuple[str, str]], partage: Partage) -> list[tuple[bytes, bytes]]:
    retires = _de_saut(bruts) | RETIRES_SORTIE
    sortie: list[tuple[str, str]] = []
    for cle, valeur in bruts:
        nom = cle.lower()
        if nom in retires:
            continue
        if nom == "set-cookie":
            permis = _cookie_permis(valeur)
            if permis is None:
                continue
            valeur = permis
        elif nom == "location" and urlsplit(valeur).netloc == urlsplit(partage.amont).netloc:
            vue = urlsplit(valeur)
            valeur = (vue.path or "/") + (f"?{vue.query}" if vue.query else "")
        sortie.append((nom, valeur))
    vus = {n for n, _ in sortie}
    defauts = {
        "x-content-type-options": "nosniff",
        "referrer-policy": "same-origin",
        "x-frame-options": "SAMEORIGIN",
        "x-accel-buffering": "no",
    }
    if not partage.public:
        # Une réponse privée ne doit ni s'indexer ni rester dans un cache partagé.
        defauts |= {"x-robots-tag": "noindex", "cache-control": "private, no-cache"}
    sortie += [(n, v) for n, v in defauts.items() if n not in vus]
    return [(n.encode("latin-1"), v.encode("latin-1", "replace")) for n, v in sortie]


def main() -> None:  # pragma: no cover - lancement
    """Deux adresses dans un seul processus : 8080 pour tous, 8081 pour la diffusion."""
    import asyncio

    import uvicorn

    logging.basicConfig(level=logging.INFO)
    # httpx note chaque adresse qu'il appelle, paramètres compris.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    os.umask(0o077)
    porte = Porte(Path(os.environ.get("PORTE_DOSSIER", "/donnees")), jeton_admin=os.environ["PORTE_ADMIN"])
    # Le journal d'accès d'uvicorn écrirait les paramètres des adresses : la porte tient le sien.
    commun: dict[str, Any] = {"host": "0.0.0.0", "access_log": False, "server_header": False, "proxy_headers": False}

    async def deux() -> None:
        serveurs = [
            uvicorn.Server(uvicorn.Config(porte.publique, port=8080, limit_concurrency=200, **commun)),
            uvicorn.Server(uvicorn.Config(porte.administration, port=8081, **commun)),
        ]
        await asyncio.gather(*(s.serve() for s in serveurs))

    asyncio.run(deux())


if __name__ == "__main__":  # pragma: no cover
    main()
