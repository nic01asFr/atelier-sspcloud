/**
 * La fenêtre de choix d'une pastille du composeur (modèle, mode de travail).
 *
 * Une liste d'options à choix unique, rangées par groupes ; chacune a son titre,
 * une ligne qui l'explique, et une coche quand c'est la valeur courante. Au
 * clavier, c'est un menu (voir `menu-deroulant.js`) : ↑ ↓ Début Fin se déplacent,
 * Échap referme. Des gestes de pied (« Retenir pour le projet ») suivent, séparés.
 *
 * Quand la liste est longue (8 options ou plus) et que l'appelant le demande (`recherche`), un champ de
 * recherche la précède : on tape, la liste se réduit (casse et accents ignorés, sur le titre, l'aide et
 * le nom du groupe), Entrée choisit la première option visible.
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

/** À partir de combien d'options on propose de chercher. */
export const SEUIL_DE_RECHERCHE = 8;

const normaliser = (t) =>
  String(t || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();

/**
 * Un texte répond-il à la recherche ? Chaque mot tapé doit se trouver quelque part dans les textes (titre, aide,
 * groupe), dans n'importe quel ordre ; casse et accents ignorés. Une recherche vide garde tout.
 */
export function correspondALaRecherche(requete, textes) {
  const mots = normaliser(requete).split(/\s+/).filter(Boolean);
  if (!mots.length) return true;
  const foin = normaliser((textes || []).join(" "));
  return mots.every((m) => foin.includes(m));
}

/** Une empreinte de ce que la fenêtre montre : tant qu'elle ne change pas, on ne la reconstruit pas (le focus y reste). */
export function empreinteDuMenu({ titre = "", note = "", groupes = [], valeur = "", pied = [] } = {}) {
  return JSON.stringify([titre, note, valeur, groupes, pied.map((p) => [p.texte, p.aide || ""])]);
}

function champDeRecherche(doc, { etiquette = "Chercher" }) {
  const champ = el(doc, "input", "choix-recherche");
  champ.type = "search";
  champ.placeholder = etiquette;
  champ.setAttribute("aria-label", etiquette);
  champ.setAttribute("autocomplete", "off");
  champ.setAttribute("spellcheck", "false");
  return champ;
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
 * @param {{ etiquette?: string, vide?: string, seuil?: number } | null} [p.recherche] — un champ de recherche au-delà du seuil
 * @param {Document} [p.doc]
 */
export function rendreMenuDeChoix(menu, { titre, note = "", groupes, valeur, choisir, pied = [], recherche = null, doc = document }) {
  const noeuds = [el(doc, "p", "choix-tete", titre)];
  if (note) noeuds.push(el(doc, "p", "choix-note", note));
  const total = groupes.reduce((n, g) => n + g.options.length, 0);
  const champ = recherche && total >= (recherche.seuil ?? SEUIL_DE_RECHERCHE) ? champDeRecherche(doc, recherche) : null;
  if (champ) noeuds.push(champ);
  const lignes = []; // { bouton, groupe, textes }
  const blocs = []; // { bloc, lignes }
  for (const g of groupes) {
    const bloc = el(doc, "div", "choix-groupe");
    bloc.setAttribute("role", "group");
    const duBloc = { bloc, lignes: [] };
    blocs.push(duBloc);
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
      const ligne = { bouton: b, textes: [o.titre, o.aide || "", g.titre || ""] };
      lignes.push(ligne);
      duBloc.lignes.push(ligne);
    }
    noeuds.push(bloc);
  }
  let vide = null;
  if (champ) {
    vide = el(doc, "p", "choix-vide", recherche.vide || "Aucun résultat.");
    vide.setAttribute("role", "status");
    vide.hidden = true;
    noeuds.push(vide);
    const filtrer = () => {
      const requete = champ.value || "";
      let restent = 0;
      for (const l of lignes) {
        l.bouton.hidden = !correspondALaRecherche(requete, l.textes);
        if (!l.bouton.hidden) restent += 1;
      }
      for (const b of blocs) b.bloc.hidden = b.lignes.every((l) => l.bouton.hidden);
      vide.hidden = restent > 0;
    };
    champ.addEventListener("input", filtrer);
    champ.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault?.();
      const premiere = lignes.find((l) => !l.bouton.hidden);
      if (premiere) choisir(premiere.bouton.dataset.valeur);
    });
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
