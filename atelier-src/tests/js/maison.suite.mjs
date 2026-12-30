// Le socle du design system maison dans l'interface : le thème, les polices,
// les jetons, les planchers de texte et de cible.
//
// L'interface ne définit plus ses couleurs : elle les lit dans les variables
// `--kit-*` du paquet « maison » (contrat kit-theme/0.1). Cette suite relit les
// feuilles et les scripts pour que cela reste vrai : la copie du paquet est
// celle du dépôt, les jetons de l'Atelier renvoient aux variables du kit, le
// texte ne descend pas sous 14 px, aucune hauteur déclarée ne passe sous 44 px
// hors des listes denses nommées ici.

import { existsSync } from "node:fs";
import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import vm from "node:vm";

import { bilan, egal, verifier } from "./verifier.mjs";

const WEB = "mcp_gateway/atelier/web";
const SITE = "../site/assets/maison";
const FEUILLES = ["app.css", "compositeur.css", "executions.css", "variantes.css", "voix.css"];

const lire = (chemin) => readFile(join(WEB, chemin), "utf-8");
const sansCommentaires = (css) => css.replace(/\/\*[\s\S]*?\*\//g, "");

// ---- La page pose le paquet maison avant les jetons de l'Atelier ----------

const index = await lire("index.html");
verifier(/<html[^>]*\sdata-pack="maison"/.test(index), "<html> porte data-pack=\"maison\"");
const posMaison = index.indexOf("/css/maison/maison.css");
const posJetons = index.indexOf("/css/jetons.css");
verifier(posMaison > 0 && posJetons > posMaison, "maison.css est chargé avant jetons.css");

// ---- La copie du paquet est celle du dépôt --------------------------------

if (existsSync(SITE)) {
  const noms = (await readdir(SITE)).sort();
  const copies = existsSync(join(WEB, "css/maison")) ? (await readdir(join(WEB, "css/maison"))).sort() : [];
  egal(copies, noms, "css/maison/ porte les mêmes fichiers que site/assets/maison/");
  for (const nom of noms) {
    if (!copies.includes(nom)) continue;
    const a = await readFile(join(SITE, nom));
    const b = await readFile(join(WEB, "css/maison", nom));
    verifier(a.equals(b), `css/maison/${nom} est identique à la référence`);
  }
}

// ---- Les jetons de l'Atelier renvoient aux variables du kit ---------------

const jetons = sansCommentaires(await lire("css/jetons.css"));
const bloc = (debut) => {
  const i = jetons.indexOf(debut);
  return jetons.slice(i, jetons.indexOf("\n}", i));
};
const racine = bloc(":root {");
const renvois = {
  "--surface-1": "var(--kit-fond)",
  "--surface-2": "var(--kit-surface)",
  "--surface-3": "var(--kit-surface-2)",
  "--texte-1": "var(--kit-texte)",
  "--texte-2": "var(--kit-texte-2)",
  "--texte-3": "var(--kit-texte-2)",
  "--line": "var(--kit-bord)",
  "--bordure-champ": "var(--kit-bord-champ)",
  "--accent": "var(--kit-accent)",
  "--sur-accent": "var(--kit-accent-texte)",
  "--focus": "var(--kit-focus)",
  "--ok": "var(--kit-ok)",
  "--erreur": "var(--kit-alerte)",
  "--attention": "var(--kit-attention)",
  "--info": "var(--kit-info)",
};
for (const [jeton, valeur] of Object.entries(renvois)) {
  const m = racine.match(new RegExp(`${jeton}:\\s*([^;]+);`));
  egal(m && m[1].trim(), valeur, `${jeton} renvoie à ${valeur}`);
}
const clair = bloc(':root[data-theme="clair"] {');
const redefinis = Object.keys(renvois).filter((j) => new RegExp(`${j}\\s*:`).test(clair));
egal(redefinis, [], "le thème clair ne redéfinit aucun jeton qui vient du kit");

// ---- Polices, formes ------------------------------------------------------

const app = sansCommentaires(await lire("css/app.css"));
verifier(/--font:\s*var\(--ff-texte\)/.test(app), "--font lit la police de texte du kit");
verifier(/--display:\s*var\(--ff-titre\)/.test(app), "--display lit la police de titre du kit");
verifier(/--rayon-2:\s*var\(--rayon-moyen\)/.test(app), "les rayons lisent ceux du kit");

// ---- Plancher de texte : 14 px --------------------------------------------

const jetonsDeTaille = {};
for (const m of app.matchAll(/--(t-(?:xs|s|m|base|l|xl)):\s*([0-9.]+)(rem|px)/g)) {
  jetonsDeTaille[m[1]] = m[3] === "rem" ? parseFloat(m[2]) * 16 : parseFloat(m[2]);
}
for (const [nom, px] of Object.entries(jetonsDeTaille)) {
  verifier(px >= 14, `--${nom} vaut ${px} px : au moins 14 px`);
}
const sousLePlancher = [];
for (const fichier of FEUILLES) {
  const css = sansCommentaires(await lire(`css/${fichier}`));
  for (const m of css.matchAll(/font-size:\s*([^;}]+)[;}]/g)) {
    const v = m[1].trim();
    let px = null;
    let u;
    if ((u = v.match(/^([0-9.]+)px$/))) px = parseFloat(u[1]);
    else if ((u = v.match(/^([0-9.]+)rem$/))) px = parseFloat(u[1]) * 16;
    else if ((u = v.match(/^([0-9.]+)em$/))) px = parseFloat(u[1]) < 1 ? 0 : 16;
    else if ((u = v.match(/^var\(--(t-[a-z]+)\)$/))) px = jetonsDeTaille[u[1]] ?? 0;
    if (px !== null && px < 14) sousLePlancher.push(`${fichier}: font-size: ${v}`);
  }
}
egal(sousLePlancher, [], "aucun texte déclaré sous 14 px");

// ---- Plancher de cible : 44 px (32 px pour les lignes denses nommées) ------

const DENSES = new Set([
  ".project-head",
  ".tour-resume",
  ".etape-tete",
  ".project-new", // dans une ligne de l'arbre, à refaire avec l'arbre
  ".chevron.icon-btn",
]);
const IGNORES = new Set([
  "::-webkit-scrollbar",
  ".sr-only",
  ".panneau-outils .panneau-btn-texte",
  ".variante-table thead",
  ".plan-case", // un indicateur d'état, pas une cible
  ".marque i", // un carré de la marque, décoratif (aria-hidden), pas une cible
  ".login-service .marque i", // la même marque, en plus grand, sur l'écran de connexion
  ".login-message svg", // l'icône d'un message, décorative (aria-hidden)
  ".session-bar .shell-back span:not(.icone)", // le libellé du retour, masqué à l'œil sur téléphone, gardé pour le lecteur d'écran
]);
const sousLaCible = [];
for (const fichier of FEUILLES) {
  const css = sansCommentaires(await lire(`css/${fichier}`));
  for (const regle of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selecteur = regle[1].trim().replace(/\s+/g, " ");
    for (const d of regle[2].matchAll(/(?:^|[;\s])((?:min-)?height):\s*([0-9.]+)px/g)) {
      const px = parseFloat(d[2]);
      if (IGNORES.has(selecteur)) continue;
      const plancher = DENSES.has(selecteur) ? 32 : 44;
      if (px < plancher) sousLaCible.push(`${fichier}: ${selecteur} { ${d[1]}: ${px}px }`);
    }
  }
}
egal(sousLaCible, [], "aucune hauteur déclarée sous 44 px (32 px pour les lignes denses)");

// Un plancher général couvre ce qui n'a pas de hauteur déclarée : boutons,
// listes, champs et sommaires.
const plancher = app.match(/(?:^|\n)([^{}\n]*\bbutton\b[^{}]*)\{[^}]*min-height:\s*var\(--cible\)/);
verifier(Boolean(plancher), "un plancher général de cible (min-height: var(--cible)) couvre les boutons");
verifier(/\.icon-btn\s*\{[^}]*min-width:\s*var\(--cible\)/.test(app), "un bouton-icône fait 44 px de large");
verifier(/\.composer-mcp-btn[^{}]*\{[^}]*min-width:\s*var\(--cible\)/.test(app), "les boutons du composeur font 44 px de large");

verifier(/:focus-visible\s*\{[^}]*outline:\s*var\(--trait-focus\)\s+solid\s+var\(--focus\)/.test(app), "l'anneau de focus est celui du kit (3 px)");

// ---- Le mode est posé sur <html> pour le paquet maison --------------------

function faussePage(stockage) {
  const attrs = {};
  const racine = {
    setAttribute: (k, v) => { attrs[k] = v; },
    removeAttribute: (k) => { delete attrs[k]; },
    getAttribute: (k) => (k in attrs ? attrs[k] : null),
  };
  return { attrs, doc: { documentElement: racine }, stockage };
}
const memoire = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, v), removeItem: (k) => m.delete(k) };
};

const { appliquerTheme } = await import("../../mcp_gateway/atelier/web/js/controllers/theme.js");
for (const choix of ["clair", "sombre"]) {
  const p = faussePage(memoire());
  appliquerTheme(choix, p.doc, p.stockage);
  egal(p.attrs["data-mode"], choix, `appliquerTheme(${choix}) pose data-mode`);
  egal(p.attrs["data-theme"], choix, `appliquerTheme(${choix}) garde data-theme`);
}
{
  const p = faussePage(memoire());
  appliquerTheme("sombre", p.doc, p.stockage);
  appliquerTheme("systeme", p.doc, p.stockage);
  verifier(!("data-mode" in p.attrs) && !("data-theme" in p.attrs), "« suivre le système » retire data-mode et data-theme");
}

const initial = await lire("js/theme-initial.js");
for (const choix of ["clair", "sombre"]) {
  const p = faussePage(memoire());
  p.stockage.setItem("atelier.theme", choix);
  vm.runInNewContext(initial, { window: { localStorage: p.stockage }, document: p.doc });
  egal(p.attrs["data-mode"], choix, `theme-initial pose data-mode (${choix}) avant le premier rendu`);
}

bilan("maison");
