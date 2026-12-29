"""Partager une application hors de l'Atelier : l'agent la tient, la personne accepte.

L'agent propose une version, la met en service, invite, revient en arrière, lit
le journal, coupe. Ce qui engage (première mise en service, ouvrir à quelqu'un
ou à tous, une version qui demande plus) montre un aperçu et attend le « Oui »
de la personne, dans la conversation ou dans l'onglet « Partage » du panneau.
Une mise à jour qui ne demande rien de plus passe seule, si elle l'a permis :
c'est le service de diffusion qui en juge (`docs/vision/diffusion.md`).

Sans `ATELIER_DIFFUSION_URL` ni `ATELIER_DIFFUSION_JETON`, ces commandes ne
s'inscrivent pas : un agent ne voit pas un outil qui ne mène nulle part.
"""

from __future__ import annotations

import asyncio
import tempfile
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx

from mcp_gateway.atelier.accords import dossier_du_rangement
from mcp_gateway.atelier.apps.manifeste import nom_valide
from mcp_gateway.atelier.apps.secrets import SecretIllisible, lire_secret
from mcp_gateway.atelier.apps.service import ApplicationInconnue, ErreurApplication, ServiceApps
from mcp_gateway.atelier.commandes.catalogue import Catalogue
from mcp_gateway.atelier.commandes.modele import ENGAGEANTE, LECTURE, REVERSIBLE, Commande, Contexte, Effet, Refus

PROPOSER = "atelier_diffusion_proposer"
SERVIR = "atelier_diffusion_servir"
PARTAGER = "atelier_diffusion_partager"
RETIRER = "atelier_diffusion_retirer"
MISES_A_JOUR = "atelier_diffusion_mises_a_jour"
ETAT = "atelier_diffusion_etat"
JOURNAL = "atelier_diffusion_journal"
COUPER = "atelier_diffusion_couper"
ROUVRIR = "atelier_diffusion_rouvrir"
COMMANDES = (PROPOSER, SERVIR, PARTAGER, RETIRER, MISES_A_JOUR, ETAT, JOURNAL, COUPER, ROUVRIR)

CHANGEMENTS = 50
# On attend la fin d'une installation courte ; au-delà, l'état la dit (un relais coupe souvent à 60 s).
ATTENTE_S = 45.0
PAS_S = 2.0
A_COPIER_S = 3600
JOURS = (7, 30, 90)
PERSONNE, PROGRAMME, TOUS = "personne", "programme", "tous"
ENSUITE_AGENTS = "Vos agents la mettront à jour sans vous redemander, sauf si une version demande plus que celle-ci."
ENSUITE_PERSONNE = "Chaque version suivante attendra votre accord."


async def _lire(chemin: Path) -> AsyncIterator[bytes]:
    with open(chemin, "rb") as flux:
        while bloc := await asyncio.to_thread(flux.read, 1 << 20):
            yield bloc


def _ce_qu_elle_demande(demande: dict[str, Any]) -> str:
    dits = ["un accès à Internet"] if demande["internet"] else []
    dits += [f"le secret {n} ({ref})" for n, ref in demande["secrets"].items()]
    dits += ["un espace pour garder ses données"] if demande["donnees"] else []
    return ", ".join(dits) if dits else "rien : ni Internet, ni secret"


def _qui_entre(actuel: dict[str, Any]) -> str:
    if not actuel["partage"]["ouvert"]:
        return "personne : le partage est coupé"
    if actuel["partage"]["public"]:
        return "tout le monde"
    return ", ".join(a["nom"] for a in actuel["acces"]) or "personne pour l'instant"


def inscrire_la_diffusion(
    app: Any, catalogue: Catalogue, *, transport: httpx.AsyncBaseTransport | None = None, pas_s: float = PAS_S
) -> None:
    reglages = app.state.settings
    url, jeton = reglages.diffusion_url.strip(), reglages.diffusion_jeton.strip()
    if not url or not jeton:
        return
    # Les liens et clés créés, le temps que la personne les copie : en mémoire, jamais rendus à un modèle.
    a_copier: dict[tuple[str, str], list[dict[str, Any]]] = {}

    async def demander(methode: str, chemin: str, *, absent: Any = Refus, **k: Any) -> Any:
        """La réponse du service ; un refus lisible s'il ne la donne pas. `absent` : quoi rendre pour un 404."""
        try:
            async with httpx.AsyncClient(base_url=url, transport=transport, timeout=120, trust_env=False) as client:
                r = await client.request(methode, chemin, headers={"Authorization": f"Bearer {jeton}"}, **k)
            charge = r.json()
        except httpx.HTTPError as exc:
            raise Refus(f"le service de diffusion ne répond pas ({type(exc).__name__})") from None
        except ValueError:
            raise Refus(f"réponse illisible du service de diffusion (HTTP {r.status_code})") from None
        if r.status_code == 404 and absent is not Refus:
            return absent
        if r.status_code == 401:
            raise Refus("le service de diffusion refuse le jeton de l'Atelier (ATELIER_DIFFUSION_JETON)")
        if r.status_code >= 400:
            raise Refus(f"le service de diffusion refuse : {charge.get('erreur') or r.status_code}")
        return charge

    def cible(args: dict[str, Any]) -> tuple[ServiceApps, str, str]:
        apps = getattr(app.state, "apps", None)
        if apps is None:
            raise Refus("les applications ne sont pas disponibles ici")
        slug, nom = (str(args.get(c) or "").strip() for c in ("projet", "nom"))
        try:
            apps.racine_projet(slug)
        except ApplicationInconnue as exc:
            raise Refus(str(exc)) from None
        if not nom_valide(nom):
            raise Refus(f"nom de création invalide : {nom}")
        return apps, slug, nom

    def numero_de(args: dict[str, Any]) -> int:
        brut = args.get("version")
        if isinstance(brut, bool) or not str(brut or "").isdigit():
            raise Refus("version : le numéro d'une version figée (atelier_versions les liste)")
        return int(str(brut))

    async def lire_l_etat(args: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
        _, slug, nom = cible(args)
        return slug, nom, await demander("GET", f"/etat/{slug}/{nom}")

    async def en_service(args: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
        slug, nom, actuel = await lire_l_etat(args)
        if not actuel["en_service"]:
            raise Refus(f"{nom} n'est pas encore en service : {SERVIR} d'abord")
        return slug, nom, actuel

    async def geste(slug: str, creation: str, lequel: str, /, **champs: str) -> dict[str, Any]:
        return await demander("POST", f"/etat/{slug}/{creation}/gestes/{lequel}", json=champs)

    async def installee(slug: str, nom: str, numero: int) -> dict[str, Any]:
        """L'état après l'installation, ou pendant si elle dure."""
        fin = time.monotonic() + ATTENTE_S
        while True:
            actuel = await demander("GET", f"/etat/{slug}/{nom}")
            if actuel["versions"][str(numero)]["etat"] != "installation" or time.monotonic() > fin:
                return actuel
            await asyncio.sleep(pas_s)

    def resultat(slug: str, nom: str, numero: int, actuel: dict[str, Any]) -> Effet:
        v = actuel["versions"][str(numero)]
        if v["etat"] == "installation":
            titre, resume = f"Version {numero} en cours d'installation", f"{ETAT} dira quand elle répond"
        elif actuel["en_service"] == numero:
            titre, resume = f"{actuel['titre']} : version {numero} en service", f"Peut l'ouvrir : {_qui_entre(actuel)}"
        else:
            titre, resume = f"La version {numero} n'a pas pris", f"Ce qui était en service continue. {v['raison']}".strip()
        return Effet(
            charge={"projet": slug, "nom": nom, "version": numero, "etat": v["etat"], "raison": v["raison"],
                    "en_service": actuel["en_service"], "adresse": actuel["adresse"]},
            objet_id=f"{slug}/{nom}", titre=titre, resume=resume, voir=actuel["adresse"] or "",
            preuve={"commit": v["commit"][:12]}, apres={"en_service": actuel["en_service"]},
        )

    # ── Les versions ──────────────────────────────────────────────────

    async def proposer(ctx: Contexte, args: dict[str, Any]) -> Effet:
        apps, slug, nom = cible(args)
        numero = numero_de(args)
        try:
            version = apps.versions.prete(slug, nom, numero)
            actuel = await demander("GET", f"/etat/{slug}/{nom}", absent={})
            changements = await asyncio.to_thread(
                apps.versions.commits, slug, nom, actuel.get("en_service"), numero, CHANGEMENTS
            )
            with tempfile.TemporaryDirectory(prefix="diffusion-") as dossier:
                archive = Path(dossier) / "version.tar"
                empreinte = await asyncio.to_thread(apps.versions.archiver, slug, nom, numero, archive)
                await demander("PUT", f"/archives/{empreinte}", content=_lire(archive))
        except (ErreurApplication, OSError) as exc:
            raise Refus(str(exc)) from None
        rendu = await demander("POST", "/propositions", json={
            "projet": slug, "nom": nom, "numero": numero, "commit": version["commit"], "empreinte": empreinte,
            "resume": version["resume"], "tests": version["tests"].split(" (commandes.")[0][:200], "par": ctx.acteur[:120],
            "changements": changements.get("ajoutes", []),
        })
        if rendu["etat"] == "installation":
            return resultat(slug, nom, numero, await installee(slug, nom, numero))
        if rendu["attente"]:
            suite = f"Pas maintenant : {rendu['attente']}. Rappelez {PROPOSER} ensuite."
        elif rendu["etat"] == "en_service":
            suite = "Cette version est déjà en service."
        else:
            raison = " et ".join(rendu["de_plus"]) or "chaque version, c'est son choix"
            suite = (
                f"Il faut l'accord de la personne ({raison}) : appelez {SERVIR} avec la même version, elle verra une "
                "carte « Oui » dans la conversation. Elle peut aussi l'accepter dans l'onglet « Partage » du panneau."
            )
        return Effet(
            charge={"projet": slug, "nom": nom, "version": numero, "etat": rendu["etat"], "de_plus": rendu["de_plus"], "suite": suite},
            objet_id=f"{slug}/{nom}",
            titre=f"Version {numero} prête à partager",
            resume=f"{nom} : attend votre accord" if rendu["etat"] != "en_service" else f"{nom} : déjà en service",
            preuve={"commit": version["commit"][:12]},
            apres={"proposee": numero},
        )

    def version_a_servir(actuel: dict[str, Any], numero: int) -> dict[str, Any]:
        v = actuel["versions"].get(str(numero))
        if v is None:
            raise Refus(f"version {numero} inconnue du service de diffusion : {PROPOSER} d'abord")
        if v["etat"] not in ("proposee", "gardee", "echec"):
            raise Refus(f"la version {numero} ne se met pas en service : {v['etat']}")
        return v

    def secrets_de(v: dict[str, Any]) -> dict[str, str]:
        dossier = dossier_du_rangement(reglages, "apps")
        try:
            return {f"secret:{n}": lire_secret(dossier, ref) for n, ref in v["demande"]["secrets"].items()}
        except SecretIllisible as exc:
            raise Refus(f"{exc}. La personne le pose dans Réglages, « Secrets », rangé pour les applications.") from None

    def qui_met_a_jour(args: dict[str, Any], actuel: dict[str, Any]) -> str:
        par = str(args.get("mises_a_jour") or "").strip()
        if par not in ("", "agents", PERSONNE):
            raise Refus("mises_a_jour : agents ou personne")
        # Son choix déjà fait ne se change pas en passant.
        return par or (actuel["mises_a_jour"] if actuel["en_service"] else "agents")

    async def servir_apercu(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        _, _, actuel = await lire_l_etat(args)
        numero = numero_de(args)
        v = version_a_servir(actuel, numero)
        secrets_de(v)
        retour = bool(actuel["en_service"]) and numero < actuel["en_service"]
        return {
            "application": actuel["titre"],
            "version": f"{numero}, à la place de la {actuel['en_service']}" if actuel["en_service"] else str(numero),
            "contenu": v["resume"],
            "demande": _ce_qu_elle_demande(v["demande"]),
            "nouveau": " et ".join(v["de_plus"]) if actuel["en_service"] else "",
            "tests": v["tests"],
            "changements": "" if retour else " ; ".join(v["changements"][:5]),
            "peut_l_ouvrir": _qui_entre(actuel),
            "ensuite": ENSUITE_AGENTS if qui_met_a_jour(args, actuel) == "agents" else ENSUITE_PERSONNE,
        }

    async def servir(ctx: Contexte, args: dict[str, Any]) -> Effet:
        slug, nom, actuel = await lire_l_etat(args)
        numero = numero_de(args)
        v = version_a_servir(actuel, numero)
        memoire = args.get("memoire_mo")
        await geste(
            slug, nom, "installer", numero=str(numero), mises_a_jour=qui_met_a_jour(args, actuel),
            memoire_mo=str(memoire or v["memoire_mo"]), **secrets_de(v),
        )
        return resultat(slug, nom, numero, await installee(slug, nom, numero))

    async def mises_a_jour(ctx: Contexte, args: dict[str, Any]) -> Effet:
        slug, nom, actuel = await lire_l_etat(args)
        par = str(args.get("par") or "").strip()
        if par not in ("agents", PERSONNE):
            raise Refus("par : agents ou personne")
        await geste(slug, nom, "mises-a-jour", mises_a_jour=par)
        return Effet(
            charge={"projet": slug, "nom": nom, "mises_a_jour": par}, objet_id=f"{slug}/{nom}",
            titre="Mises à jour", resume=ENSUITE_AGENTS if par == "agents" else ENSUITE_PERSONNE,
            avant={"mises_a_jour": actuel["mises_a_jour"]}, apres={"mises_a_jour": par},
        )

    async def mises_a_jour_apercu(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        _, _, actuel = await lire_l_etat(args)
        return {"application": actuel["titre"], "ensuite": ENSUITE_AGENTS}

    # ── Qui peut l'ouvrir ─────────────────────────────────────────────

    def acces_voulu(args: dict[str, Any]) -> tuple[str, str, int, int]:
        avec, pour = (str(args.get(c) or "").strip() for c in ("avec", "pour"))
        jours, par_jour = args.get("jours") or 30, args.get("par_jour") or 1000
        if avec not in (PERSONNE, PROGRAMME, TOUS):
            raise Refus("avec : personne, programme ou tous")
        if avec != TOUS and not 0 < len(pour) <= 60:
            raise Refus("pour : le nom de la personne ou du programme (60 caractères au plus)")
        if jours not in JOURS:
            raise Refus(f"jours : {', '.join(map(str, JOURS))}")
        if type(par_jour) is not int or not 0 < par_jour <= 100_000:
            raise Refus("par_jour : un nombre entre 1 et 100 000")
        return avec, pour, jours, par_jour

    async def partager_apercu(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        _, _, actuel = await en_service(args)
        avec, pour, jours, par_jour = acces_voulu(args)
        if avec == TOUS:
            return {
                "application": actuel["titre"], "avec": "tout le monde : il suffira d'avoir l'adresse",
                "limite": f"{par_jour} demandes par jour au plus", "adresse": actuel["adresse"],
            }
        genre = "par un lien d'invitation" if avec == PERSONNE else "par une clé de programme"
        return {"application": actuel["titre"], "avec": f"{pour}, {genre}", "limite": f"valable {jours} jours"}

    async def partager(ctx: Contexte, args: dict[str, Any]) -> Effet:
        slug, nom, actuel = await en_service(args)
        avec, pour, jours, par_jour = acces_voulu(args)
        charge: dict[str, Any] = {"projet": slug, "nom": nom, "avec": avec, "adresse": actuel["adresse"]}
        if avec == TOUS:
            await geste(slug, nom, "public", public="oui", par_jour=str(par_jour))
            return Effet(
                charge=charge, objet_id=f"{slug}/{nom}", titre=f"{actuel['titre']} est ouverte à tous",
                resume=f"{par_jour} demandes par jour au plus", voir=actuel["adresse"], apres={"public": True, "par_jour": par_jour},
            )
        rendu = await geste(slug, nom, "acces", nom=pour, sorte="invitation" if avec == PERSONNE else "cle", jours=str(jours))
        acces, valeur = rendu["acces"][-1], rendu["valeur"]
        libelle = f"Copier le lien pour {pour}" if avec == PERSONNE else f"Copier la clé de {pour}"
        garder = a_copier.setdefault((slug, nom), [])
        garder.append({"id": acces["id"], "libelle": libelle, "valeur": valeur, "jusqu_a": time.time() + A_COPIER_S})
        charge["acces"] = acces["id"]
        if avec == PERSONNE:
            charge.update(lien=valeur, suite=f"Donnez ce lien à la personne, pour {pour}. Il ouvre l'application {jours} jours.")
        elif not ctx.est_la_personne:
            charge["suite"] = "La clé n'est montrée qu'à la personne : elle la copie dans l'onglet « Partage » du panneau, pendant une heure."
        return Effet(
            charge=charge, objet_id=f"{slug}/{nom}", titre=f"Accès créé pour {pour}",
            resume=f"{actuel['titre']}, {jours} jours", a_copier={"libelle": libelle, "valeur": valeur},
            apres={"acces": acces["id"], "pour": pour, "avec": avec},
        )

    async def retirer(ctx: Contexte, args: dict[str, Any]) -> Effet:
        slug, nom, actuel = await lire_l_etat(args)
        lequel = str(args.get("acces") or "").strip()
        if lequel == TOUS:
            await geste(slug, nom, "public", public="non", par_jour=str(actuel["partage"]["par_jour"] or 1000))
            titre = "L'application n'est plus ouverte à tous"
        else:
            trouve = next((a for a in actuel["acces"] if a["id"] == lequel), None)
            if trouve is None:
                raise Refus(f"acces : un identifiant donné par {ETAT}, ou « tous »")
            await geste(slug, nom, "revoquer", acces=lequel)
            a_copier[(slug, nom)] = [c for c in a_copier.get((slug, nom), []) if c["id"] != lequel]
            titre = f"Accès retiré : {trouve['nom']}"
        return Effet(charge={"projet": slug, "nom": nom, "retire": lequel}, objet_id=f"{slug}/{nom}", titre=titre,
                     resume=actuel["titre"], apres={"retire": lequel})

    async def couper_apercu(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        _, _, actuel = await lire_l_etat(args)
        return {"application": actuel["titre"], "peut_l_ouvrir": _qui_entre(actuel), "ensuite": "Plus personne n'entre, même avec une clé."}

    async def couper(ctx: Contexte, args: dict[str, Any]) -> Effet:
        slug, nom, actuel = await lire_l_etat(args)
        rendu = await demander("POST", f"/etat/{slug}/{nom}/fermer")
        charge = {"projet": slug, "nom": nom, "ouvert": False}
        if not rendu["porte_prevenue"]:
            charge["attention"] = "La porte n'a pas répondu : la coupure est enregistrée et réessayée chaque minute."
        return Effet(
            charge=charge, objet_id=f"{slug}/{nom}", titre="Partage coupé", resume=f"{nom} : plus personne n'entre",
            avant={"ouvert": actuel["partage"]["ouvert"]}, apres={"ouvert": False},
        )

    async def rouvrir_apercu(ctx: Contexte, args: dict[str, Any]) -> dict[str, Any]:
        _, _, actuel = await lire_l_etat(args)
        ouvert = {**actuel, "partage": {**actuel["partage"], "ouvert": True}}
        return {"application": actuel["titre"], "peut_l_ouvrir": _qui_entre(ouvert), "ensuite": "Les accès d'avant la coupure reprennent."}

    async def rouvrir(ctx: Contexte, args: dict[str, Any]) -> Effet:
        slug, nom, actuel = await lire_l_etat(args)
        rendu = await geste(slug, nom, "rouvrir")
        return Effet(
            charge={"projet": slug, "nom": nom, "ouvert": True}, objet_id=f"{slug}/{nom}", titre="Partage rouvert",
            resume=f"Peut l'ouvrir : {_qui_entre(rendu)}", avant={"ouvert": actuel["partage"]["ouvert"]}, apres={"ouvert": True},
        )

    # ── Lire ──────────────────────────────────────────────────────────

    def pour_lire(ctx: Contexte, slug: str, actuel: dict[str, Any]) -> dict[str, Any]:
        cle = (slug, actuel["nom"])
        a_copier[cle] = [c for c in a_copier.get(cle, []) if c["jusqu_a"] > time.time()]
        return {**actuel, **({"a_copier": a_copier[cle]} if ctx.est_la_personne else {})}

    async def etat(ctx: Contexte, args: dict[str, Any]) -> Effet:
        if str(args.get("nom") or "").strip():
            slug, _, actuel = await lire_l_etat(args)
            return Effet(charge=pour_lire(ctx, slug, actuel))
        _, slug, _ = cible({**args, "nom": "x"})
        toutes = (await demander("GET", "/etat", params={"projet": slug}))["applications"]
        return Effet(charge={"projet": slug, "applications": [pour_lire(ctx, slug, a) for a in toutes]})

    async def journal(ctx: Contexte, args: dict[str, Any]) -> Effet:
        _, slug, nom = cible(args)
        return Effet(charge={"projet": slug, "nom": nom, **await demander("GET", f"/etat/{slug}/{nom}/journal")})

    # ── Inscription ───────────────────────────────────────────────────

    projet = {"type": "string", "description": "Slug du projet."}
    nom_ = {"type": "string", "description": "Nom de la création serveur (dossier artifacts/<nom>/)."}
    version_ = {"type": "integer", "description": "Numéro d'une version prête."}
    qui = {"type": "string", "enum": ["agents", PERSONNE]}

    def schema(*requis: str, **de_plus: Any) -> dict[str, Any]:
        return {"type": "object", "properties": {"projet": projet, "nom": nom_, **de_plus}, "required": ["projet", "nom", *requis]}

    def ajouter(nom: str, classe: str, executer: Any, description: str, schema_: dict[str, Any], **k: Any) -> None:
        catalogue.ajouter(Commande(
            nom=nom, description=description, objet="creation", classe=classe, executer=executer, schema=schema_,
            accord_vu=classe == ENGAGEANTE and nom != COUPER, **k,
        ))

    ajouter(
        PROPOSER, REVERSIBLE, proposer,
        "Donne une version figée au service de diffusion, pour la partager hors de l'Atelier dans son propre pod. Si la "
        "personne laisse les agents mettre à jour l'application et que la version ne demande rien de plus, elle passe en "
        f"service aussitôt (revenir à une version gardée aussi) ; sinon la réponse dit d'appeler {SERVIR}.",
        schema("version", version=version_),
        regles=["n'envoie que le commit figé, jamais les fichiers en cours ni un secret"],
    )
    ajouter(
        SERVIR, ENGAGEANTE, servir,
        "Met en service une version proposée, ou une version gardée. À appeler quand l'accord de la personne est "
        "nécessaire. Ses secrets sont lus par l'Atelier. En cas d'échec, ce qui était en service continue.",
        schema(
            "version", version=version_,
            mises_a_jour={**qui, "description": "Qui met à jour ensuite. Défaut : agents à la première mise en service, inchangé après."},
            memoire_mo={"type": "integer", "enum": [1024, 2048, 4096, 8192], "description": "Défaut : celle d'avant, ou 1024."},
        ),
        apercu=servir_apercu, regles=["les données sont sauvegardées avant"],
    )
    ajouter(
        PARTAGER, ENGAGEANTE, partager,
        "Ouvre l'application en service à une personne (un lien d'invitation à lui donner), à un programme (une clé) ou à "
        "tous (l'adresse suffit, avec un plafond par jour).",
        schema(
            "avec",
            avec={"type": "string", "enum": [PERSONNE, PROGRAMME, TOUS]},
            pour={"type": "string", "description": "Le nom de la personne ou du programme."},
            jours={"type": "integer", "enum": list(JOURS), "description": "Durée de l'accès ; défaut 30."},
            par_jour={"type": "integer", "description": "Avec « tous » : demandes par jour au plus ; défaut 1000."},
        ),
        apercu=partager_apercu,
    )
    ajouter(
        RETIRER, REVERSIBLE, retirer,
        "Retire un accès à l'application : effet immédiat. « tous » ferme l'accès public.",
        schema("acces", acces={"type": "string", "description": f"Identifiant donné par {ETAT}, ou « tous »."}),
    )
    ajouter(
        MISES_A_JOUR, ENGAGEANTE, mises_a_jour,
        "Qui met à jour l'application : les agents, sans redemander tant qu'une version ne demande rien de plus, ou la "
        "personne, à chaque version.",
        schema("par", par=qui), apercu=mises_a_jour_apercu,
        allegement=lambda args: REVERSIBLE if args.get("par") == PERSONNE else ENGAGEANTE,
    )
    ajouter(
        ETAT, LECTURE, etat,
        "Les applications partagées du projet, ou une seule avec `nom` : version en service, adresse, qui peut l'ouvrir, qui "
        "la met à jour, et pour chaque version son état (proposee, installation, en_service, gardee, refusee, echec) et la "
        "raison d'un échec.",
        {"type": "object", "properties": {"projet": projet, "nom": nom_}, "required": ["projet"]},
    )
    ajouter(JOURNAL, LECTURE, journal, "Les dernières lignes du journal de l'application en service.", schema())
    ajouter(
        COUPER, ENGAGEANTE, couper, "Coupe tout accès à une application partagée : personne n'entre plus, même avec une clé.",
        schema(), apercu=couper_apercu, regles=["l'application et ses données restent"],
    )
    ajouter(ROUVRIR, ENGAGEANTE, rouvrir, "Rouvre un partage coupé : les accès d'avant reprennent.", schema(), apercu=rouvrir_apercu)


__all__ = [
    "COMMANDES", "COUPER", "ETAT", "JOURNAL", "MISES_A_JOUR", "PARTAGER", "PROPOSER", "RETIRER", "ROUVRIR", "SERVIR",
    "inscrire_la_diffusion",
]
