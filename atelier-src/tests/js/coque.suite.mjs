// La coque : la navigation de l'en-tête, le menu « Moi », le panneau de gauche
// repliable.
//
// Ce que cette suite tient :
//   - toutes les vues restent joignables, par un pilier, par « À valider » ou par « Moi » ;
//   - la navigation ne compte que les cinq piliers (la barre du bas du
//     téléphone doit les montrer tous, libellés entiers, sur 360 px) ;
//   - le menu déroulant se pilote au clavier comme le prévoit le guide ;
//   - le panneau de gauche se replie, se retient, et n'est offert que là où
//     une colonne existe.

import { EvenementSimule, installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { readFileSync } from "node:fs";
import { createMenuDeroulant, indiceSuivant } from "../../mcp_gateway/atelier/web/js/ui/menu-deroulant.js";
import { CLE_VOLET, createVolet, lireRepli, vueAVolet } from "../../mcp_gateway/atelier/web/js/controllers/volet.js";
import { VIEWS } from "../../mcp_gateway/atelier/web/js/state.js";

const WEB = new URL("../../mcp_gateway/atelier/web/", import.meta.url);
const lire = (chemin) => readFileSync(new URL(chemin, WEB), "utf8").replace(/\r\n/g, "\n");

// ── L'en-tête, tel que index.html le pose ───────────────────────────────
const index = lire("index.html");
const entete = index.slice(index.indexOf('<header class="app-shell-head">'), index.indexOf("</header>"));
const nav = index.slice(index.indexOf('<nav id="app-nav"'), index.indexOf("</nav>"));
const vues = (morceau) => [...morceau.matchAll(/data-view="([^"]+)"/g)].map((m) => m[1]);

egal(vues(nav), ["code", "assistant", "agent", "connecteurs", "memoire"], "la navigation ne compte que les cinq piliers");
verifier(vues(entete).includes("a-valider"), "« À traiter » est dans la barre, hors des cinq piliers");
verifier(
  index.indexOf('id="app-nav"') > index.indexOf('class="brand-sm"') &&
    index.indexOf('id="app-nav"') < index.indexOf('class="entete-actions"') &&
    index.indexOf('id="app-nav"') < index.indexOf("</header>"),
  "les piliers sont dans la barre du haut, entre la marque et les actions",
);
verifier(!index.slice(index.indexOf('class="hub-corps"')).includes('id="app-nav"'), "plus de rail à gauche : les vues prennent toute la largeur");
verifier(
  [...nav.matchAll(/<button[^>]*data-view="[^"]+"[^>]*>(.*?)<\/button>/gs)].every((m) => m[1].includes('class="nav-lib"') && m[1].includes("<svg")),
  "chaque pilier a une icône et un libellé visible",
);
const menuMoi = entete.slice(entete.indexOf('id="moi"'));
egal(vues(menuMoi), ["journal", "reglages"], "« Moi » porte Journal et Réglages");
verifier(menuMoi.includes('id="btn-logout"'), "la sortie est dans « Moi »");

const joignables = new Set(vues(entete));
for (const v of vues(nav)) joignables.add(v);
for (const v of VIEWS) verifier(joignables.has(v), `la vue « ${v} » reste joignable depuis l'en-tête`);

verifier(/id="btn-moi"[^>]*aria-haspopup="menu"/.test(entete), "le bouton « Moi » annonce un menu");
verifier(/id="moi"[^>]*role="menu"/.test(entete), "le menu « Moi » a le rôle menu");
const gestes = [...menuMoi.matchAll(/<button[^>]*class="menu-item"[^>]*>/g)].map((m) => m[0]);
verifier(gestes.length === 3 && gestes.every((g) => g.includes('role="menuitem"')), "chaque geste du menu a le rôle menuitem");
verifier(/id="btn-volet"[^>]*aria-expanded="true"[^>]*aria-label="Replier/.test(entete), "le bouton du volet dit ce qu'il fera");
verifier(/id="btn-volet"[^>]*\shidden/.test(entete), "le bouton du volet est caché tant qu'aucune vue n'a de colonne");

// ── Le feuillet de style : les règles que le reste suppose ──────────────
const css = lire("css/app.css");
verifier(/\.hub\.volet-replie \.shell-sidebar/.test(css), "le volet replié masque les colonnes de gauche");
verifier(/\.app-nav \{[^}]*flex-direction: row;/.test(css), "les piliers se suivent en rangée dans la barre");
verifier(/\.app-nav \.nav-tab \{[^}]*min-height: var\(--cible\);/.test(css), "chaque pilier de la barre fait au moins 44 px de haut");
verifier(/\.app-nav \{[^}]*position: fixed;[^}]*bottom: 0;/.test(css), "sur téléphone, les piliers passent en barre fixe en bas");
verifier(/\.app-nav \.nav-tab \{[^}]*flex: 1 1 0;[^}]*min-width: var\(--cible\);/.test(css), "sur téléphone, chaque pilier partage la barre sans passer sous 44 px");
verifier(/\.hub-corps \{[^}]*padding-bottom: calc\(56px/.test(css), "sur téléphone, le contenu laisse la place de la barre");

// ── Les touches de déplacement ──────────────────────────────────────────
egal(indiceSuivant("ArrowDown", -1, 3), 0, "↓ sans focus va au premier geste");
egal(indiceSuivant("ArrowDown", 1, 3), 2, "↓ descend d'un geste");
egal(indiceSuivant("ArrowDown", 2, 3), 0, "↓ au dernier geste reboucle");
egal(indiceSuivant("ArrowUp", 0, 3), 2, "↑ au premier geste reboucle");
egal(indiceSuivant("ArrowUp", 2, 3), 1, "↑ remonte d'un geste");
egal(indiceSuivant("Home", 2, 3), 0, "Début va au premier");
egal(indiceSuivant("End", 0, 3), 2, "Fin va au dernier");
egal(indiceSuivant("a", 0, 3), -1, "une autre touche ne déplace rien");
egal(indiceSuivant("ArrowDown", -1, 0), -1, "un menu vide ne déplace rien");

// ── Le menu déroulant, sur le DOM minimal ───────────────────────────────
function banc() {
  const doc = installerDom();
  const zone = doc.createElement("div");
  zone.id = "zone";
  const bouton = doc.createElement("button");
  bouton.id = "bouton";
  bouton.setAttribute("aria-expanded", "false");
  const menu = doc.createElement("div");
  menu.id = "menu";
  menu.hidden = true;
  const items = ["un", "deux", "trois"].map((nom) => {
    const b = doc.createElement("button");
    b.className = "menu-item";
    b.id = `item-${nom}`;
    menu.appendChild(b);
    return b;
  });
  zone.appendChild(bouton);
  zone.appendChild(menu);
  const dehors = doc.createElement("p");
  dehors.id = "dehors";
  doc.body.appendChild(zone);
  doc.body.appendChild(dehors);
  const m = createMenuDeroulant({ idBouton: "bouton", idMenu: "menu", idZone: "zone", doc });
  m.bind();
  const touche = (noeud, key) => {
    const ev = new EvenementSimule("keydown", { bubbles: true, key });
    noeud.dispatchEvent(ev);
    return ev;
  };
  return { doc, bouton, menu, items, dehors, m, touche };
}

{
  const b = banc();
  b.bouton.click();
  verifier(!b.menu.hidden, "un clic sur le bouton ouvre le menu");
  egal(b.bouton.getAttribute("aria-expanded"), "true", "le bouton annonce l'ouverture");
  verifier(b.doc.actif === b.items[0], "ouvert, le focus va au premier geste");
  b.touche(b.menu, "ArrowDown");
  verifier(b.doc.actif === b.items[1], "↓ passe au geste suivant");
  b.touche(b.menu, "End");
  verifier(b.doc.actif === b.items[2], "Fin va au dernier geste");
  const ev = b.touche(b.menu, "Escape");
  verifier(b.menu.hidden && ev.defaultPrevented, "Échap referme le menu");
  verifier(b.doc.actif === b.bouton, "Échap rend le focus au bouton");
  egal(b.bouton.getAttribute("aria-expanded"), "false", "le bouton annonce la fermeture");
}
{
  const b = banc();
  b.touche(b.bouton, "ArrowDown");
  verifier(!b.menu.hidden, "↓ sur le bouton ouvre le menu");
  b.dehors.click();
  verifier(b.menu.hidden, "un clic ailleurs referme le menu");
}
{
  const b = banc();
  b.bouton.click();
  b.items[1].click();
  verifier(b.menu.hidden, "un clic sur un geste referme le menu");
  b.bouton.click();
  b.touche(b.menu, "Tab");
  verifier(b.menu.hidden, "Tab referme le menu");
  b.bouton.click();
  b.bouton.click();
  verifier(b.menu.hidden, "un second clic sur le bouton referme le menu");
}

// ── Le panneau de gauche ────────────────────────────────────────────────
function stockage(initial = {}) {
  const valeurs = new Map(Object.entries(initial));
  return {
    getItem: (k) => (valeurs.has(k) ? valeurs.get(k) : null),
    setItem: (k, v) => valeurs.set(k, String(v)),
    removeItem: (k) => valeurs.delete(k),
    valeurs,
  };
}

for (const v of ["code", "assistant", "agent", "connecteurs"]) verifier(vueAVolet(v), `« ${v} » a une colonne de gauche`);
for (const v of ["journal", "reglages", "memoire", "a-valider"]) verifier(!vueAVolet(v), `« ${v} » n'a pas de colonne de gauche`);
verifier(!lireRepli(stockage()), "par défaut, le panneau est déplié");
verifier(lireRepli(stockage({ [CLE_VOLET]: "1" })), "un panneau replié se relit replié");
verifier(!lireRepli({ getItem: () => { throw new Error("refusé"); } }), "un stockage refusé laisse le panneau déplié");

function bancVolet(initial = {}, vue = "code") {
  const doc = installerDom();
  const hub = doc.createElement("div");
  hub.id = "hub";
  const bouton = doc.createElement("button");
  bouton.id = "btn-volet";
  hub.appendChild(bouton);
  doc.body.appendChild(hub);
  const st = stockage(initial);
  const etat = { vue };
  const volet = createVolet({ vue: () => etat.vue, doc, stockage: st });
  volet.bind();
  return { hub, bouton, st, etat, volet };
}

{
  const b = bancVolet();
  verifier(!b.hub.classList.contains("volet-replie"), "déplié au départ");
  verifier(!b.bouton.hidden, "le bouton est montré sur Code");
  b.bouton.click();
  verifier(b.hub.classList.contains("volet-replie"), "un clic replie le panneau");
  egal(b.bouton.getAttribute("aria-expanded"), "false", "le bouton annonce le repli");
  egal(b.bouton.getAttribute("aria-label"), "Déplier le panneau de gauche", "le bouton dit ce qu'il fera ensuite");
  egal(b.st.getItem(CLE_VOLET), "1", "le repli est retenu");
  b.etat.vue = "journal";
  b.volet.appliquer();
  verifier(b.bouton.hidden, "le bouton est caché là où il n'y a pas de colonne");
  verifier(!b.hub.classList.contains("volet-replie"), "sans colonne, la page n'est pas marquée repliée");
  b.etat.vue = "agent";
  b.volet.appliquer();
  verifier(b.hub.classList.contains("volet-replie"), "le repli suit d'une vue à l'autre");
  b.bouton.click();
  verifier(!b.hub.classList.contains("volet-replie") && b.st.getItem(CLE_VOLET) === null, "un second clic déplie et oublie le choix");
}
{
  const b = bancVolet({ [CLE_VOLET]: "1" });
  verifier(b.hub.classList.contains("volet-replie"), "un repli retenu s'applique dès l'ouverture");
  egal(b.bouton.getAttribute("aria-expanded"), "false", "et le bouton le dit");
}

bilan("coque");
