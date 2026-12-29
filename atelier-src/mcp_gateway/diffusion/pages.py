"""Les pages du service de diffusion : du HTML rendu ici, sans aucun script.

Tout texte venu de l'Atelier (titre, résumé, commande, commits) a pu être écrit
par un agent : il est échappé, et présenté comme ce que l'Atelier déclare.
"""

from __future__ import annotations

import secrets
import time
from html import escape as e
from typing import Any

from starlette.responses import HTMLResponse, Response

STYLE = """
body{margin:0;background:var(--kit-fond);color:var(--kit-texte);font:var(--fs-2)/var(--interligne) var(--ff-texte)}
main{max-width:46rem;margin:0 auto;padding:var(--espace-5) var(--espace-4) var(--espace-6)}
summary,.seul{display:flex;align-items:center;min-height:var(--cible-bureau);cursor:pointer}
summary::before{content:"▸";margin-right:var(--espace-2)}details[open]>summary::before{content:"▾"}
.fiche>h2:first-child{margin-top:0}.fiche form+form{margin-top:var(--espace-3)}
h1,h2{font-family:var(--ff-titre);line-height:1.2}h1{font-size:var(--fs-5)}h2{font-size:var(--fs-4);margin-top:var(--espace-6)}
a{color:var(--kit-accent)}.leger{color:var(--kit-texte-2)}
.fiche{border:var(--trait-fin) solid var(--kit-bord);border-radius:var(--rayon-grand);padding:var(--espace-4);margin:var(--espace-4) 0}
.avis{background:var(--kit-attention-fond);color:var(--kit-attention);border-left:4px solid var(--kit-attention-filet);
padding:var(--espace-3) var(--espace-4)}
.erreur{background:var(--kit-alerte-fond);color:var(--kit-alerte);padding:var(--espace-3) var(--espace-4)}
dl{display:grid;grid-template-columns:minmax(8rem,auto) 1fr;gap:var(--espace-2) var(--espace-4)}dt{color:var(--kit-texte-2)}dd{margin:0}
code,pre{font-size:var(--fs-1);overflow-wrap:anywhere;white-space:pre-wrap}pre{margin:var(--espace-2) 0}
label{display:block;margin:var(--espace-3) 0;font-weight:var(--w-label)}
input,select{display:block;box-sizing:border-box;width:100%;max-width:28rem;min-height:var(--cible-bureau);font:inherit;
color:inherit;background:var(--kit-surface);border:var(--trait-moyen) solid var(--kit-bord-champ);
border-radius:var(--rayon-moyen);padding:0 var(--espace-3)}
label.case{display:flex;gap:var(--espace-3);align-items:center;min-height:var(--cible-bureau)}
label.case input{width:24px;min-height:24px;height:24px;flex:none}
button{font:inherit;min-height:var(--cible-bureau);padding:0 var(--espace-5);border-radius:var(--rayon-moyen);cursor:pointer;
background:var(--kit-surface);border:var(--trait-moyen) solid var(--kit-bord-champ)}
button.principal{background:var(--kit-action);color:var(--kit-action-texte);border-color:var(--kit-action)}
button.principal:hover{background:var(--kit-action-survol)}form.ligne{display:inline-block;margin:0 var(--espace-3) var(--espace-2) 0}
"""

ETATS = {
    "proposee": "attend votre accord",
    "installation": "en cours d'installation",
    "en_service": "en service",
    "gardee": "ancienne version, gardée",
    "retiree": "retirée",
    "refusee": "refusée",
    "echec": "installation échouée",
}


def page(titre: str, corps: str, code: int = 200, *, rafraichir: bool = False) -> Response:
    nonce = secrets.token_urlsafe(16)
    entetes = {
        "content-security-policy": (
            f"default-src 'none'; style-src 'self' 'nonce-{nonce}'; font-src 'self'; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        ),
        "referrer-policy": "same-origin",
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
        "x-robots-tag": "noindex",
    }
    html = (
        '<!doctype html><html lang="fr" data-pack="maison"><head><meta charset="utf-8">'
        f"<title>{e(titre)} · Diffusion</title>"
        '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark">'
        + ('<meta http-equiv="refresh" content="3">' if rafraichir else "")
        + f'<link rel="stylesheet" href="/theme/maison.css"><style nonce="{nonce}">{STYLE}</style></head>'
        f"<body><main><h1>{e(titre)}</h1>{corps}</main></body></html>"
    )
    return HTMLResponse(html, code, entetes)


def _formulaire(action: str, sceau: str, contenu: str, *, ligne: bool = False) -> str:
    classe = ' class="ligne"' if ligne else ""
    return (
        f'<form method="post" action="{e(action)}"{classe}><input type="hidden" name="sceau" value="{e(sceau)}">'
        f"{contenu}</form>"
    )


def _bouton(action: str, sceau: str, texte: str, **champs: Any) -> str:
    caches = "".join(f'<input type="hidden" name="{e(k)}" value="{e(str(v))}">' for k, v in champs.items())
    return _formulaire(action, sceau, f'{caches}<button type="submit">{e(texte)}</button>', ligne=True)


def _date(instant: float) -> str:
    return time.strftime("%d/%m/%Y", time.gmtime(instant))


def entrer(erreur: str = "", code: int = 200) -> Response:
    alerte = f'<p class="erreur" role="alert">{e(erreur)}</p>' if erreur else ""
    return page(
        "Diffusion",
        "<p>C'est ici que vous mettez une application en service et que vous choisissez qui l'ouvre.</p>"
        f'{alerte}<form method="post" action="/entrer"><label>Votre clé de diffusion'
        '<input type="password" name="cle" autocomplete="current-password" required autofocus></label>'
        '<button class="principal" type="submit">Entrer</button></form>'
        '<p class="leger">Vous n\'avez pas besoin de cette page au quotidien : tout se fait dans l\'Atelier, onglet « Partage » du '
        "panneau. Elle sert de secours. La clé est dans Onyxia, « Mes services », sur la carte de la diffusion.</p>",
        code,
    )


def accueil(services: dict[str, dict[str, Any]], sceau: str) -> Response:
    if not services:
        return page("Diffusion", "<p>Rien n'est encore proposé. Demandez à un agent de proposer une version.</p>")
    lignes = []
    for ident, s in sorted(services.items(), key=lambda x: (x[1]["projet"], x[1]["nom"])):
        attend = [n for n, v in s["versions"].items() if v["etat"] == "proposee"]
        etat = f"version {s['en_service']} en service" if s["en_service"] else "pas en service"
        if attend:
            etat += f", version {max(map(int, attend))} attend votre accord"
        lignes.append(
            f'<div class="fiche"><a class="seul" href="/s/{e(ident)}">{e(s["titre"])}</a>'
            f'<div class="leger">projet {e(s["projet"])} : {e(etat)}</div></div>'
        )
    return page("Diffusion", "".join(lignes) + _bouton("/sortir", sceau, "Se déconnecter"))


def _acces_demandes(v: dict[str, Any], avant: dict[str, Any] | None) -> str:
    m, a = v["manifeste"], (avant or {}).get("manifeste") or {}

    def neuf(champ: str) -> str:
        return " <strong>(nouveau)</strong>" if avant is not None and m.get(champ) and m.get(champ) != a.get(champ) else ""

    connus = a.get("secrets") or {}
    secrets_demandes = ", ".join(
        e(nom) + (" <strong>(nouveau)</strong>" if avant is not None and nom not in connus else "") for nom in m.get("secrets") or {}
    )
    return (
        f"<dt>Internet</dt><dd>{'oui' if m.get('internet') else 'non'}{neuf('internet')}</dd>"
        f"<dt>Secrets</dt><dd>{secrets_demandes or 'aucun'}</dd>"
        f"<dt>Garde des données</dt><dd>{'oui' if m.get('donnees') else 'non'}{neuf('donnees')}</dd>"
    )


def _proposition(ident: str, numero: str, v: dict[str, Any], s: dict[str, Any], sceau: str) -> str:
    avant = s["versions"].get(str(s["en_service"])) if s["en_service"] else None
    m = v["manifeste"]
    connus = set((avant or {}).get("manifeste", {}).get("secrets") or {})
    champs = "".join(
        f'<label>Secret {e(nom)}{" (laissez vide pour garder l’actuel)" if nom in connus else ""}'
        f'<input type="password" name="secret:{e(nom)}" autocomplete="off"{"" if nom in connus else " required"}></label>'
        for nom in m.get("secrets") or {}
    )
    memoires = "".join(
        f'<option value="{mo}"{" selected" if mo == v["memoire_mo"] else ""}>{mo // 1024} Go</option>'
        for mo in (1024, 2048, 4096, 8192)
    )
    coupure = (
        '<p class="avis">L\'application sera coupée quelques minutes : ses données sont sauvegardées, puis la nouvelle version démarre.</p>'
        if avant and avant["manifeste"].get("donnees") and m.get("donnees")
        else ""
    )
    changements = "".join(f"<li>{e(c)}</li>" for c in v["changements"])
    rate = v["etat"] == "echec"
    return (
        f'<section class="fiche"><h2>Version {e(numero)}, {"installation échouée" if rate else "à valider"}</h2>'
        + (f'<div class="erreur" role="alert"><pre>{e(v["raison"])}</pre></div>' if rate else "")
        + f'<p>{e(v["resume"] or "Aucun résumé donné.")}</p>'
        f"<h3>Ce qu'elle demande</h3><dl>{_acces_demandes(v, avant)}</dl>"
        f"<h3>Ce que l'Atelier déclare</h3><dl><dt>Tests</dt><dd>{e(v['tests'] or 'non précisé')}</dd>"
        f"<dt>Proposée par</dt><dd>{e(v['par'] or 'non précisé')}</dd><dt>Commit</dt><dd><code>{e(v['commit'][:12])}</code></dd></dl>"
        + (f"<details><summary>Changements</summary><ul>{changements}</ul></details>" if changements else "")
        + "<details><summary>Ce qui sera exécuté</summary>"
        f"<p>Préparation, avec Internet et sans secret :</p><pre>{e(v['preparer'] or 'rien')}</pre>"
        f"<p>Application :</p><pre>{e(' '.join(m['commande']))}</pre></details>{coupure}"
        + _formulaire(
            f"/s/{ident}/installer", sceau,
            f'<input type="hidden" name="numero" value="{e(numero)}">{champs}'
            f'<label>Mémoire<select name="memoire_mo">{memoires}</select></label>'
            f'<button class="principal" type="submit">{"Réessayer" if rate else "Mettre en service"}</button>',
        )
        + ("" if rate else _bouton(f"/s/{ident}/refuser", sceau, "Refuser", numero=numero))
        + "</section>"
    )


def _partage(ident: str, s: dict[str, Any], sceau: str) -> str:
    p, lignes = s["partage"], []
    for a in s["acces"]:
        genre = "clé pour un programme" if a["sorte"] == "cle" else "lien d'invitation"
        if a["revoque"] or a["expire_le"] < time.time():
            lignes.append(f'<li class="leger">{e(a["nom"])}, {genre} : fermé</li>')
        else:
            lignes.append(
                f"<li>{e(a['nom'])}, {genre}, jusqu'au {_date(a['expire_le'])} "
                + _bouton(f"/s/{ident}/revoquer", sceau, "Révoquer", acces=a["id"]) + "</li>"
            )
    ouvert, par_les_agents = p["ouvert"], s.get("mises_a_jour") == "agents"
    return (
        "<h2>Qui peut l'ouvrir</h2>"
        + (f"<ul>{''.join(lignes)}</ul>" if lignes else "<p>Personne pour l'instant, sauf si vous l'ouvrez à tous.</p>")
        + _formulaire(
            f"/s/{ident}/acces", sceau,
            "<label>Pour qui, ou pour quoi<input name=\"nom\" maxlength=\"60\" required></label>"
            '<label>Accès<select name="sorte"><option value="invitation">Une personne : un lien</option>'
            '<option value="cle">Un programme : une clé</option></select></label>'
            '<label>Valable<select name="jours"><option value="7">7 jours</option><option value="30" selected>30 jours</option>'
            '<option value="90">90 jours</option></select></label><button type="submit">Créer l\'accès</button>',
        )
        + "<h2>Ouvrir à tous</h2>"
        + _formulaire(
            f"/s/{ident}/public", sceau,
            f'<label class="case"><input type="checkbox" name="public" value="oui"{" checked" if p["public"] else ""}>'
            "Toute personne qui a l'adresse peut l'ouvrir</label>"
            f'<label>Demandes par jour, au plus<input type="number" name="par_jour" min="1" max="100000" value="{p["par_jour"] or 1000}" required></label>'
            '<button type="submit">Enregistrer</button>',
        )
        + "<h2>Mises à jour</h2><p>"
        + (
            "Vos agents la mettent à jour sans vous redemander, sauf si une version demande plus."
            if par_les_agents
            else "Chaque version attend votre accord."
        )
        + "</p>"
        + _bouton(
            f"/s/{ident}/mises-a-jour", sceau, "Me demander à chaque fois" if par_les_agents else "Laisser faire les agents",
            mises_a_jour="personne" if par_les_agents else "agents",
        )
        + "<h2>Tout couper</h2>"
        + ("" if ouvert else '<p class="avis">Coupé : personne n\'entre, même avec une clé.</p>')
        + _bouton(f"/s/{ident}/{'fermer' if ouvert else 'rouvrir'}", sceau, "Tout couper" if ouvert else "Rouvrir")
    )


def service(ident: str, s: dict[str, Any], sceau: str, *, adresse: str, secret_cree: str = "") -> Response:
    versions = sorted(s["versions"].items(), key=lambda x: -int(x[0]))
    corps = f'<a class="seul" href="/">Toutes les applications</a><p class="leger">projet {e(s["projet"])}, création {e(s["nom"])}</p>'
    if secret_cree:
        corps += (
            '<div class="fiche"><h2>Accès créé</h2><p>Copiez-le maintenant : il ne sera plus affiché.</p>'
            f"<pre>{e(secret_cree)}</pre></div>"
        )
    en_cours = [v for _, v in versions if v["etat"] == "installation"]
    if en_cours:
        corps += f'<p class="avis" role="status">Installation en cours : {e(en_cours[0]["etape"])}…</p>'
    if s["en_service"]:
        corps += f'<p>Version {s["en_service"]} en service :</p><a class="seul" href="{e(adresse)}">{e(adresse)}</a>'
    else:
        corps += "<p>Pas encore en service.</p>"
    if not en_cours:
        # Une version qui a échoué se réessaie, tant qu'aucune plus récente n'est en service.
        corps += "".join(
            _proposition(ident, n, v, s, sceau)
            for n, v in versions
            if v["etat"] == "proposee" or (v["etat"] == "echec" and int(n) > (s["en_service"] or 0))
        )
    if s["en_service"]:
        corps += _partage(ident, s, sceau)
    corps += "<h2>Versions</h2><ul>"
    for n, v in versions:
        corps += f"<li>Version {e(n)} : {ETATS[v['etat']]}"
        if v["etat"] == "gardee" and not en_cours:
            corps += " " + _bouton(f"/s/{ident}/installer", sceau, "Y revenir", numero=n, memoire_mo=v["memoire_mo"])
        if v["raison"] and v["etat"] != "echec":
            corps += f'<div class="erreur"><pre>{e(v["raison"])}</pre></div>'
        corps += "</li>"
    return page(s["titre"], corps + "</ul>", rafraichir=bool(en_cours))
