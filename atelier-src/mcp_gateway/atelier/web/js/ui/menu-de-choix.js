/**
 * La fenêtre de choix d'une pastille du composeur (modèle, mode de travail).
 *
 * Une liste d'options à choix unique, rangées par groupes ; chacune a son titre,
 * une ligne qui l'explique, et une coche quand c'est la valeur courante. Au
 * clavier, c'est un menu (voir `menu-deroulant.js`) : ↑ ↓ Début Fin se déplacent,
 * Échap referme. Des gestes de pied (« Retenir pour le projet ») suivent, séparés.
 *
 * Tout texte est posé en `textContent`.
 */

import { icone } from "./icones.js";

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

/** Une empreinte de ce que la fenêtre montre : tant qu'elle ne change pas, on ne la reconstruit pas (le focus y reste). */
export function empreinteDuMenu({ titre = "", note = "", groupes = [], valeur = "", pied = [] } = {}) {
  return JSON.stringify([titre, note, valeur, groupes, pied.map((p) => [p.texte, p.aide || ""])]);
}

/**
 * @param {HTMLElement} menu
 * @param {object} p
 * @param {string} p.titre
 * @param {string} [p.note]
 * @param {{ titre: string, options: { valeur: string, titre: string, aide?: string, danger?: boolean }[] }[]} p.groupes
 * @param {string} p.valeur — l'option courante
 * @param {(valeur: string) => void} p.choisir
 * @param {{ texte: string, aide?: string, agir: () => void }[]} [p.pied]
 * @param {Document} [p.doc]
 */
export function rendreMenuDeChoix(menu, { titre, note = "", groupes, valeur, choisir, pied = [], doc = document }) {
  const noeuds = [el(doc, "p", "choix-tete", titre)];
  if (note) noeuds.push(el(doc, "p", "choix-note", note));
  for (const g of groupes) {
    const bloc = el(doc, "div", "choix-groupe");
    bloc.setAttribute("role", "group");
    if (g.titre) {
      bloc.setAttribute("aria-label", g.titre);
      bloc.appendChild(el(doc, "p", "choix-groupe-titre", g.titre));
    }
    for (const o of g.options) {
      const choisie = o.valeur === valeur;
      const b = el(doc, "button", `menu-item choix-item${o.danger ? " choix-item-danger" : ""}`);
      b.type = "button";
      b.setAttribute("role", "menuitemradio");
      b.setAttribute("aria-checked", choisie ? "true" : "false");
      b.dataset.valeur = o.valeur;
      const texte = el(doc, "span", "choix-texte");
      texte.appendChild(el(doc, "span", "choix-titre", o.titre));
      if (o.aide) texte.appendChild(el(doc, "span", "choix-aide", o.aide));
      b.appendChild(texte);
      const coche = el(doc, "span", "choix-coche");
      coche.setAttribute("aria-hidden", "true");
      if (choisie) coche.appendChild(icone("coche"));
      b.appendChild(coche);
      b.addEventListener("click", () => choisir(o.valeur));
      bloc.appendChild(b);
    }
    noeuds.push(bloc);
  }
  if (pied.length) {
    const sep = el(doc, "hr", "menu-separateur");
    sep.setAttribute("role", "separator");
    noeuds.push(sep);
    for (const p of pied) {
      const b = el(doc, "button", "menu-item choix-item choix-pied");
      b.type = "button";
      b.setAttribute("role", "menuitem");
      const texte = el(doc, "span", "choix-texte");
      texte.appendChild(el(doc, "span", "choix-titre", p.texte));
      if (p.aide) texte.appendChild(el(doc, "span", "choix-aide", p.aide));
      b.appendChild(texte);
      b.addEventListener("click", () => p.agir());
      noeuds.push(b);
    }
  }
  menu.replaceChildren(...noeuds);
}
