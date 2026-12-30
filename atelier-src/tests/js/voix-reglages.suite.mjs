// « Voix » dans Réglages : l'état du service en toutes lettres, et quoi faire quand il y a quelque chose à faire.

import { berceau, texte } from "./dom-minimal.mjs";
import { bilan, nePorte, porte } from "./verifier.mjs";

const { createReglagesActions, rendreReglages } = await import("../../mcp_gateway/atelier/web/js/views/reglages.js");

/** L'écran après lecture ; seul l'état de la voix répond, les autres sections disent leur propre échec. */
async function monter(etatDeLaVoix) {
  const api = new Proxy({ etatDeLaVoix, lireFournisseurs: async () => ({ fournisseurs: [] }) }, {
    get: (cible, nom) => cible[nom] || (async () => { throw new Error("hors de l'essai"); }),
  });
  const state = {};
  const parent = berceau();
  const actions = createReglagesActions({ state, api, render: () => rendreReglages(parent, state, actions) });
  const lecture = actions.charger();
  rendreReglages(parent, state, actions);
  const avant = section(parent);
  await lecture;
  await new Promise((suite) => setTimeout(suite, 0));
  return { avant, apres: section(parent) };
}
function section(parent) {
  const s = parent.querySelectorAll("section").find((s) => s.getAttribute("aria-labelledby") === "reglages-voix-titre");
  return s ? texte(s) : "";
}

const CAS = [
  [{ installee: false, joignable: false, occupee: false }, "non installée", "docs/installer.md"],
  [{ installee: true, joignable: true, occupee: false }, "disponible", "dicter"],
  [{ installee: true, joignable: true, occupee: true }, "occupée", "le remplace"],
  [{ installee: true, joignable: false, occupee: false }, "indisponible", "journal de l’Atelier"],
];
for (const [etat, mot, phrase] of CAS) {
  const { avant, apres } = await monter(async () => etat);
  porte(avant, "Lecture de l’état", "avant lecture, l'écran le dit");
  porte(apres, mot, `l'état se lit : ${mot}`);
  porte(apres, phrase, `et sa suite : ${phrase}`);
}

{
  const { apres } = await monter(async () => { throw new Error("HTTP 502 http://interne"); });
  porte(apres, "n’a pas pu être lu", "un échec se dit");
  nePorte(apres, "interne", "sans détail technique");
}

bilan("voix-reglages");
