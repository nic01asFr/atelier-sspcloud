from __future__ import annotations

import logging
import os
import sqlite3
import time
from typing import Any, Callable

from mcp_gateway.catalog import Catalog, ServerSpec
from mcp_gateway.config import settings
from mcp_gateway.mcp_fields import upstream_tool_fields
from mcp_gateway.registry import get_registry_server, list_registry_servers, registry_pool_key
from mcp_gateway.credentials import resolve_server_headers, resolve_server_url
from mcp_gateway.server_enable import is_org_enabled, is_registry_enabled
from mcp_gateway.upstream.client import UpstreamClient

logger = logging.getLogger("mcp_gateway.upstream")


class AppelRefuse(RuntimeError):
    """La garde du pool refuse l'appel : rien n'est parti, et le message s'adresse à l'appelant."""


def _registry_stdio_local(entry) -> bool:
    return entry.runtime == "stdio" or entry.transport == "stdio" or bool(entry.config.get("command"))


class UpstreamPool:
    def __init__(
        self,
        catalog: Catalog,
        db: sqlite3.Connection | None = None,
        *,
        stdio_lances: dict[str, dict[str, str]] | None = None,
        horloge: Callable[[], float] = time.monotonic,
    ):
        self.catalog = catalog
        # Quand la liste d'outils de chaque service a été lue pour la dernière fois :
        # la relecture à la demande s'espace avec cette date.
        self._horloge = horloge
        self._lu_a: dict[str, float] = {}
        self.db = db
        self._clients: dict[str, Any] = {}
        # Les serveurs stdio du registre que la passerelle lance elle-même,
        # avec l'environnement propre à cette instance (identifiant → env).
        # Les autres restent `stdio-local` : lancés par le client final seul.
        self.stdio_lances: dict[str, dict[str, str]] = dict(stdio_lances or {})
        # Qui a le droit de joindre quel connecteur du registre : posée par le
        # service qui porte la passerelle, consultée à chaque appel. Elle offre
        # `motif_de_refus(entree)` et `appeler(entree, outil, appel)`.
        self.garde: Any | None = None
        # Avec quelle adresse et quels en-têtes chaque service du registre a été
        # joint : un jeton changé depuis se voit au prochain appel.
        self._joint_avec: dict[str, tuple[Any, ...]] = {}

    async def startup(self) -> dict[str, str]:
        """Connecte tous les serveurs catalogue + sidecars SQLite."""
        status: dict[str, str] = {}
        for sid, spec in self.catalog.servers.items():
            if self.db and not is_org_enabled(self.db, sid):
                await self.disconnect_server(sid)
                status[sid] = "disabled"
                continue
            hdrs = resolve_server_headers(self.db, sid, spec)
            url, _ = resolve_server_url(self.db, sid, spec)
            status[sid] = await self._connect_spec(
                sid, url, spec.transport, spec, extra_headers=hdrs or None
            )
        if self.db:
            for entry in list_registry_servers(self.db):
                if not is_registry_enabled(self.db, entry.server_id):
                    key = registry_pool_key(entry.server_id)
                    await self.disconnect_server(key)
                    status[key] = "disabled"
                    continue
                key = registry_pool_key(entry.server_id)
                if _registry_stdio_local(entry):
                    if entry.server_id in self.stdio_lances:
                        status[key] = await self._connect_stdio(key, entry)
                    else:
                        status[key] = "stdio-local"
                    continue
                if not entry.supported or not entry.url:
                    client = UpstreamClient(key, entry.url or "stdio://local", entry.transport)
                    client.error = entry.error or "Runtime non supporté"
                    self._clients[key] = client
                    status[key] = f"error: {client.error}"
                    continue
                status[key] = await self._joindre(key, entry)
        return status

    @staticmethod
    def _declaration(entry: Any) -> tuple[Any, ...]:
        return entry.url, entry.transport, entry.auth_header, tuple(sorted(entry.headers.items()))

    async def _joindre(self, key: str, entry: Any) -> str:
        self._joint_avec[key] = self._declaration(entry)
        return await self._connect_spec(
            key,
            entry.url,
            entry.transport,
            auth_header=entry.auth_header,
            extra_headers=entry.headers,
        )

    async def _suivre_la_declaration(self, entry: Any) -> None:
        """Rejoint le service si son entrée a changé depuis la connexion (un jeton renouvelé, surtout)."""
        joint = self._joint_avec.get(registry_pool_key(entry.server_id))
        if joint is not None and joint != self._declaration(entry):
            await self.probe_registry_server(entry.server_id)

    async def probe_catalog_server(self, server_id: str) -> str:
        """Re-probe un seul serveur catalogue (sans toucher aux autres upstreams)."""
        spec = self.catalog.servers.get(server_id)
        if not spec:
            raise KeyError(f"Unknown catalog server: {server_id}")
        hdrs = resolve_server_headers(self.db, server_id, spec)
        url, _ = resolve_server_url(self.db, server_id, spec)
        return await self._connect_spec(
            server_id, url, spec.transport, spec, extra_headers=hdrs or None
        )

    async def probe_registry_server(self, server_id: str) -> str:
        """Re-probe un seul serveur registre perso."""
        if not self.db:
            raise KeyError("Registry requires database")
        entry = get_registry_server(self.db, server_id)
        if not entry:
            raise KeyError(f"Unknown registry server: {server_id}")
        key = registry_pool_key(entry.server_id)
        if _registry_stdio_local(entry):
            if entry.server_id in self.stdio_lances:
                return await self._connect_stdio(key, entry)
            return "stdio-local"
        if not entry.supported or not entry.url:
            client = UpstreamClient(key, entry.url or "stdio://local", entry.transport)
            client.error = entry.error or "Runtime non supporté"
            self._clients[key] = client
            return f"error: {client.error}"
        return await self._joindre(key, entry)

    async def relire_les_outils(self, prefixe: str, *, age_min_s: float = 30.0) -> bool:
        """Relit la liste d'outils du service de ce préfixe ; vrai si elle a changé.

        La liste n'est lue qu'à la connexion : un service qui gagne des outils
        ensuite (le pont `unreal` et ses outils `bim_*`) restait inconnu, et la
        passerelle refusait un outil qui existait. La relecture est espacée de
        `age_min_s` par service, pour qu'un nom faux redemandé en boucle ne
        relance pas le service à chaque fois ; une relecture ratée garde la
        dernière liste connue.
        """
        cible = self._cible_du_prefixe(prefixe)
        if cible is None:
            return False
        cle, sonder = cible
        maintenant = self._horloge()
        derniere = self._lu_a.get(cle)
        if derniere is not None and maintenant - derniere < age_min_s:
            return False
        self._lu_a[cle] = maintenant
        ancien = self._clients.get(cle)
        avant = {str(t.get("name")) for t in (getattr(ancien, "tools", None) or [])}
        try:
            etat = await sonder()
        except Exception as exc:  # noqa: BLE001 - un service qui tombe ne doit rien casser
            logger.warning("Relecture des outils de %s impossible : %s", prefixe, exc)
            etat = "error"
        nouveau = self._clients.get(cle)
        if etat.startswith("error") or nouveau is None or not nouveau.tools:
            if ancien is not None:
                self._clients[cle] = ancien
            return False
        return {str(t.get("name")) for t in nouveau.tools} != avant

    def _cible_du_prefixe(self, prefixe: str) -> tuple[str, Callable[[], Any]] | None:
        for sid, spec in self.catalog.servers.items():
            if spec.prefix == prefixe:
                return sid, lambda sid=sid: self.probe_catalog_server(sid)
        if self.db:
            for entry in list_registry_servers(self.db):
                if entry.prefix == prefixe and is_registry_enabled(self.db, entry.server_id):
                    return (
                        registry_pool_key(entry.server_id),
                        lambda sid=entry.server_id: self.probe_registry_server(sid),
                    )
        return None

    async def disconnect_server(self, key: str) -> None:
        client = self._clients.pop(key, None)
        if client:
            await client.close()

    def client_probe(self, key: str) -> dict[str, Any]:
        client = self._clients.get(key)
        if not client:
            return {"online": False, "tools": 0, "error": "non connecté"}
        return {
            "online": bool(client.tools and not client.error),
            "tools": len(client.tools) if client.tools else 0,
            "error": client.error,
        }

    def registry_entries(self) -> list[tuple[str, str]]:
        """(pool_key, prefix) pour chaque serveur registry remote supporté."""
        if not self.db:
            return []
        out: list[tuple[str, str]] = []
        for entry in list_registry_servers(self.db):
            if not is_registry_enabled(self.db, entry.server_id):
                continue
            if entry.supported and entry.url:
                out.append((registry_pool_key(entry.server_id), entry.prefix))
        return out

    async def _connect_stdio(self, key: str, entry: Any) -> str:
        """Sonde un serveur stdio que la passerelle lance (voir `ClientStdio`)."""
        from mcp_gateway.upstream.stdio_client import ClientStdio

        await self.disconnect_server(key)
        cfg = entry.config if isinstance(entry.config, dict) else {}
        args = cfg.get("args")
        env = cfg.get("env")
        client = ClientStdio(
            key,
            str(cfg.get("command") or ""),
            [str(a) for a in args] if isinstance(args, list) else [],
            {
                **({str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}),
                **self.stdio_lances.get(entry.server_id, {}),
            },
        )
        ok = await client.connect()
        self._clients[key] = client
        self._lu_a[key] = self._horloge()
        if ok and client.tools and self.db:
            from mcp_gateway.tool_cache import save_upstream_tools

            save_upstream_tools(self.db, key, entry.prefix, client.tools)
        return "connected" if ok else f"error: {client.error}"

    async def _connect_spec(
        self,
        key: str,
        url: str,
        transport: str,
        spec: ServerSpec | None = None,
        *,
        auth_header: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> str:
        auth = auth_header
        if not (extra_headers and ("Authorization" in extra_headers or "authorization" in extra_headers)):
            auth = auth_header or self._auth_header(key, spec)
        client = UpstreamClient(
            key,
            url,
            transport,
            auth_header=auth,
            extra_headers=extra_headers,
        )
        ok = await client.connect()
        self._clients[key] = client
        self._lu_a[key] = self._horloge()
        if ok and client.tools and self.db:
            from mcp_gateway.tool_cache import save_upstream_tools

            prefix = self._prefix_for_key(key, spec)
            save_upstream_tools(self.db, key, prefix, client.tools)
        return "connected" if ok else f"error: {client.error}"

    def _prefix_for_key(self, key: str, spec: ServerSpec | None) -> str:
        if spec:
            return spec.prefix
        if self.db:
            for entry in list_registry_servers(self.db):
                if registry_pool_key(entry.server_id) == key:
                    return entry.prefix
        return key.split(":")[-1]

    def prefixed_tools(
        self,
        server_ids: list[str],
        prefix_map: dict[str, str],
        *,
        include_unavailable: bool = False,
    ) -> list[dict]:
        out: list[dict] = []
        for sid in server_ids:
            client = self._clients.get(sid)
            if not client or not client.tools:
                spec = self.catalog.servers.get(sid)
                pname = prefix_map.get(sid, sid)
                if client and client.error:
                    if include_unavailable:
                        out.append(
                            {
                                "name": f"{pname}__unavailable",
                                "description": f"[offline] {spec.name if spec else sid}: {client.error}",
                                "inputSchema": {"type": "object", "properties": {}},
                            }
                        )
                continue
            pname = prefix_map.get(sid, sid.split(":")[-1])
            for tool in client.tools:
                row: dict = {
                    "name": f"{pname}__{tool['name']}",
                    "description": tool.get("description") or "",
                    "inputSchema": tool.get("inputSchema") or {"type": "object", "properties": {}},
                }
                row.update(upstream_tool_fields(tool))
                out.append(row)
        return out

    def resolve_tool(self, qualified: str) -> tuple[UpstreamClient | None, str]:
        if "__" not in qualified:
            return None, qualified
        prefix, tool_name = qualified.split("__", 1)
        for sid, spec in self.catalog.servers.items():
            if spec.prefix == prefix:
                return self._clients.get(sid), tool_name
        if self.db:
            for entry in list_registry_servers(self.db):
                key = registry_pool_key(entry.server_id)
                if entry.prefix == prefix:
                    return self._clients.get(key), tool_name
        return None, tool_name

    def _entree_de(self, qualified: str) -> Any | None:
        """L'entrée du registre que ce nom d'outil désigne, dans l'ordre de `resolve_tool`."""
        if "__" not in qualified or not self.db:
            return None
        prefix = qualified.split("__", 1)[0]
        if any(spec.prefix == prefix for spec in self.catalog.servers.values()):
            return None
        return next((e for e in list_registry_servers(self.db) if e.prefix == prefix), None)

    def masque(self, entree: Any) -> bool:
        """Vrai si l'appelant ne peut pas joindre ce connecteur : on ne le lui montre pas non plus."""
        return self.garde is not None and self.garde.motif_de_refus(entree) is not None

    def outils_des_connecteurs(self, admis: Callable[[Any], bool]) -> list[dict]:
        """Les outils des connecteurs activés que `admis` retient et que l'appelant peut joindre."""
        if not self.db:
            return []
        retenus = {
            registry_pool_key(e.server_id): e.prefix
            for e in list_registry_servers(self.db)
            if admis(e) and is_registry_enabled(self.db, e.server_id) and not self.masque(e)
        }
        return self.prefixed_tools(list(retenus), retenus)

    def motif_de_refus(self, qualified: str) -> str | None:
        """Pourquoi l'appelant ne peut pas appeler cet outil ; `None` s'il le peut."""
        entree = self._entree_de(qualified) if self.garde is not None else None
        return self.garde.motif_de_refus(entree) if entree is not None else None

    async def call(self, qualified: str, arguments: dict[str, Any]) -> dict[str, Any]:
        entree = self._entree_de(qualified)
        if entree is None:
            return await self._appeler(qualified, arguments)

        async def appel() -> dict[str, Any]:
            await self._suivre_la_declaration(entree)
            return await self._appeler(qualified, arguments)

        if self.garde is None:
            return await appel()
        return await self.garde.appeler(entree, qualified.split("__", 1)[1], appel)

    async def _appeler(self, qualified: str, arguments: dict[str, Any]) -> dict[str, Any]:
        client, tool_name = self.resolve_tool(qualified)
        if not client:
            raise KeyError(f"No upstream for tool {qualified}")
        if tool_name == "unavailable":
            raise RuntimeError(f"Upstream offline for {qualified}")
        return await client.call_tool(tool_name, arguments)

    async def shutdown(self) -> None:
        for client in self._clients.values():
            await client.close()
        self._clients.clear()

    def status(self) -> dict[str, Any]:
        return {
            key: {
                "url": c.url,
                "transport": c._mode,
                "tools": len(c.tools),
                "error": c.error,
            }
            for key, c in self._clients.items()
        }

    @staticmethod
    def _auth_header(server_id: str, spec: ServerSpec | None) -> str | None:
        token = ""
        if spec and spec.auth_env:
            token = os.environ.get(spec.auth_env, "")
        if not token:
            fallback = {
                "compute": settings.bearer_compute,
                "qgis": settings.bearer_qgis,
            }
            token = fallback.get(server_id, "")
        if not token:
            return None
        return token if token.startswith("Bearer ") else f"Bearer {token}"
