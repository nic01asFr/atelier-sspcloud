// Le pied du composeur : quand la rangée de pastilles se coupe, « Modèle par défaut » et
// « Défaut du projet » ne gardent que leur icône ; « Connecteurs » garde son libellé.
// Une règle de feuille de style (requête de conteneur), pas une mesure en JS : cette suite relit
// la feuille et la page pour que la règle, ses garde-fous et les noms accessibles restent là.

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

// Le pied est un conteneur, nommé, hors téléphone : sur téléphone, la fenêtre de choix est une
// feuille `position: fixed`, et un conteneur en ferait son bloc d'ancrage.
const contenants = blocs(css, "@media (min-width: 721px)").filter((b) => /\.composer-input-footer\s*\{[^}]*container-type:\s*inline-size/.test(b));
egal(contenants.length, 1, "le pied du composeur devient un conteneur au-dessus de 720 px seulement");
verifier(/container-name:\s*composer-pied/.test(contenants[0]), "et il porte un nom");
verifier(!/\.composer-input-footer\s*\{[^}]*container-type/.test(css.replace(contenants[0], "")), "aucun autre bloc ne le rend conteneur (la feuille mobile resterait ancrée au pied)");

const regles = blocs(css, "@container composer-pied");
egal(regles.length, 1, "une requête de conteneur sur le pied");
const regle = regles[0];
verifier(/\.composer-chip-defaut\s+\.composer-chip-texte/.test(regle) && /display:\s*none/.test(regle), "le libellé d'une pastille à sa valeur par défaut se masque");
verifier(/\.composer-chip-defaut\s*\{[^}]*width:\s*var\(--cible\)/.test(regle), "la pastille garde une cible de 44 px");
verifier(!/composer-mcp-btn-texte/.test(regle), "« Connecteurs » garde son libellé");
verifier(!/composer-chip-danger/.test(regle), "« sans garde-fou » se lit toujours : la couleur ne suffit pas");
verifier(/\(max-width:\s*\d+px\)/.test(css.match(/@container composer-pied[^{]*/)[0]), "le seuil est en pixels mesurés, pas une détection de retour à la ligne");

// Sur téléphone, « Connecteurs » garde son libellé tant que la rangée tient (406 px) : il ne se
// masque que sous 480 px, jamais dans la plage 481-720 px.
const hors720 = blocs(css, "@media (max-width: 720px)").join("\n");
verifier(!/composer-mcp-btn-texte/.test(hors720), "entre 481 et 720 px, le libellé « Connecteurs » n'est pas masqué");
const petit = blocs(css, "@media (max-width: 480px)").filter((b) => /\.composer-mcp-btn-texte\s*\{[^}]*display:\s*none/.test(b));
egal(petit.length, 1, "il ne se masque que sur un petit téléphone, où la rangée se couperait");

// Le panneau ouvert rétrécit le fil : les pastilles par défaut se réduisent, « Connecteurs » garde son libellé
// (la rangée complète tient dans 406 px).
verifier(!/\.view-code\.panneau-ouvert[^{]*\.composer-mcp-btn[^{]*\{[^}]*display:\s*none/.test(css), "panneau ouvert : « Connecteurs » garde son libellé");
verifier(!/\.view-code\.panneau-ouvert\s+\.composer-mcp-btn\s*\{[^}]*width:\s*var\(--cible\)/.test(css), "panneau ouvert : le bouton « Connecteurs » n'est pas réduit à une icône");

// Le nom accessible ne dépend pas du libellé masqué : le bouton porte aria-label et title.
for (const id of ["btn-composer-modele", "btn-composer-mode"]) {
  const bouton = index.match(new RegExp(`<button[^>]*id="${id}"[^>]*>`))?.[0] || "";
  verifier(/aria-label="[^"]+"/.test(bouton) && /title="[^"]+"/.test(bouton), `${id} porte un aria-label et une infobulle`);
}
const code = await readFile(join(WEB, "js/views/code-chat.js"), "utf-8");
verifier(/setAttribute\("aria-label", `\$\{cle === "modele" \? "Modèle" : "Mode de travail"\} : \$\{texte\}`\)/.test(code), "la valeur courante est dans le nom du bouton, libellé masqué ou non");
verifier(/bouton\.title = titre/.test(code), "et dans l'infobulle");

bilan();
