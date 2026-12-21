/**
 * Les onglets d'une page (une rangée de boutons qui changent la partie visible), au clavier comme à la souris.
 *
 * Un seul onglet est dans l'ordre de tabulation (celui qui est ouvert) ; ← → Début Fin passent de l'un
 * à l'autre, en boucle, et l'ouvrent : le focus suit. Chaque onglet peut porter un compte (« En cours · 2 »),
 * dit aussi aux lecteurs d'écran. Les cibles font la hauteur d'une cible (44 px).
 *
 * Fonctions de rendu : la page se redessine au changement, le focus est rendu à l'onglet par `choisir`.
 */

import { ongletVoisin } from "../views/panneau.js";

/**
 * @param {object} p
 * @param {string} p.etiquette — ce que dit la rangée aux lecteurs d'écran (« Agents »)
 * @param {{ id: string, libelle: string, compte?: number }[]} p.onglets
 * @param {string} p.actif — l'identifiant de l'onglet ouvert
 * @param {(id: string) => void} p.choisir — appelé à chaque changement ; la page se redessine
 * @param {string} [p.prefixe] — préfixe des identifiants du DOM (`onglet-<prefixe>-<id>`)
 * @param {Document} [p.doc]
 * @returns {HTMLElement}
 */
export function construireOngletsDePage({ etiquette, onglets, actif, choisir, prefixe = "page", doc = document }) {
  const barre = doc.createElement("div");
  barre.className = "onglets-page";
  barre.setAttribute("role", "tablist");
  barre.setAttribute("aria-label", etiquette);
  const idOnglet = (id) => `onglet-${prefixe}-${id}`;
  for (const o of onglets) {
    const b = doc.createElement("button");
    b.type = "button";
    b.id = idOnglet(o.id);
    b.className = `onglet-page${o.id === actif ? " actif" : ""}`;
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(o.id === actif));
    b.setAttribute("aria-controls", `panneau-${prefixe}`);
    b.tabIndex = o.id === actif ? 0 : -1;
    b.appendChild(doc.createTextNode(o.libelle));
    if (Number.isFinite(o.compte) && o.compte > 0) {
      const n = doc.createElement("span");
      n.className = "onglet-page-compte";
      n.textContent = String(o.compte);
      b.appendChild(n);
      b.setAttribute("aria-label", `${o.libelle}, ${o.compte}`);
    }
    b.addEventListener("click", () => choisir(o.id));
    b.addEventListener("keydown", (ev) => {
      const voisin = ongletVoisin(onglets, o.id, ev.key);
      if (!voisin) return;
      ev.preventDefault();
      choisir(voisin.id);
      // La page se redessine : le focus revient à l'onglet ouvert, une fois le nouveau rendu posé.
      const rendre = () => doc.getElementById(idOnglet(voisin.id))?.focus();
      (globalThis.requestAnimationFrame || ((f) => setTimeout(f, 0)))(rendre);
    });
    barre.appendChild(b);
  }
  return barre;
}
