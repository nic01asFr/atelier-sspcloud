// Le pied du composeur : « Connecteurs » et les pastilles à leur valeur par défaut ne montrent
// que leur icône, à toute largeur ; un choix fait (un autre modèle, un autre mode) se lit.
// Une règle de feuille de style : cette suite relit la feuille et la page pour que la règle,
// ses garde-fous et les noms accessibles restent là.

import { readFile } from "node:fs/promises";
import { join } from "node:path";

import { bilan, egal, verifier } from "./verifier.mjs";

const WEB = "mcp_gateway/atelier/web";
const css = (await readFile(join(WEB, "css/app.css"), "utf-8")).replace(/\/\*[\s\S]*?\*\//g, "").replace(/\r\n/g, "\n");
const index = await readFile(join(WEB, "index.html"), "utf-8");

/** Le corps d'un bloc `@...{ ... }` dont l'en-tête correspond, accolades équilibrées. */
function blocs(texte, entete) {
  const sortie = [];
  let i = 0;
  while ((i = texte.indexOf(entete, i)) >= 0) {
    const debut = texte.indexOf("{", i);
    let prof = 0;
    let j = debut;
    for (; j < texte.length; j++) {
      if (texte[j] === "{") prof++;
      if (texte[j] === "}" && --prof === 0) break;
    }
    sortie.push(texte.slice(debut + 1, j));
    i = j;
  }
  return sortie;
}

// Hors de toute requête de média ou de conteneur : la règle vaut à toute largeur.
let horsRequetes = css;
for (const entete of ["@media", "@container"]) for (const bloc of blocs(css, entete)) horsRequetes = horsRequetes.replace(bloc, "");

/** Vrai si une règle hors requête, visant ce sélecteur, contient cette déclaration. */
const regle = (selecteur, declaration) =>
  [...horsRequetes.matchAll(/([^{}]+)\{([^{}]*)\}/g)].some(([, s, d]) => s.split(",").map((x) => x.trim()).includes(selecteur) && declaration.test(d));

verifier(regle("#btn-composer-mcp .composer-mcp-btn-texte", /display:\s*none/), "« Connecteurs » ne montre que son icône");
verifier(regle(".composer-chip-defaut .composer-chip-texte", /display:\s*none/), "une pastille à sa valeur par défaut ne montre que son icône");
verifier(regle(".composer-chip-defaut .composer-chip-chevron", /display:\s*none/), "sans chevron");
verifier(regle("#btn-composer-mcp", /min-width:\s*var\(--cible\)/), "la cible de « Connecteurs » reste de 44 px");
verifier(regle(".composer-chip-defaut", /width:\s*var\(--cible\)/), "celle d'une pastille aussi");
verifier(!regle(".composer-chip-texte", /display:\s*none/), "un choix fait se lit encore");
verifier(!/composer-chip-danger[^{]*\{[^}]*display:\s*none/.test(css), "« sans garde-fou » se lit toujours : la couleur ne suffit pas");
egal(blocs(css, "@container composer-pied").length, 0, "plus de règle selon la largeur du pied");

const connecteurs = index.match(/<button[^>]*id="btn-composer-mcp"[^>]*>/)?.[0] || "";
verifier(/aria-label="[^"]+"/.test(connecteurs) && /title="[^"]+"/.test(connecteurs), "« Connecteurs » garde un nom et une infobulle");

// Le nom accessible ne dépend pas du libellé masqué : le bouton porte aria-label et title.
for (const id of ["btn-composer-modele", "btn-composer-mode"]) {
  const bouton = index.match(new RegExp(`<button[^>]*id="${id}"[^>]*>`))?.[0] || "";
  verifier(/aria-label="[^"]+"/.test(bouton) && /title="[^"]+"/.test(bouton), `${id} porte un aria-label et une infobulle`);
}
const code = await readFile(join(WEB, "js/views/code-chat.js"), "utf-8");
verifier(/setAttribute\("aria-label", `\$\{cle === "modele" \? "Modèle" : "Mode de travail"\} : \$\{texte\}`\)/.test(code), "la valeur courante est dans le nom du bouton, libellé masqué ou non");
verifier(/bouton\.title = titre/.test(code), "et dans l'infobulle");

bilan();
