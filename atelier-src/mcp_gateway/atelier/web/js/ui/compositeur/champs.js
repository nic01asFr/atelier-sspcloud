/**
 * Les briques de formulaire du compositeur.
 *
 * Chaque champ est une étiquette `<label for>` liée à son contrôle, avec son
 * aide reliée par `aria-describedby`. Aucun champ ne redessine le formulaire :
 * il appelle le rappel qu'on lui donne et c'est tout. Les identifiants de page
 * sont tirés d'un compteur, pour qu'ils restent uniques d'un rendu à l'autre.
 */

import { icone } from "../icones.js";

let compteur = 0;

/** Un identifiant de page, unique. */
export function nouvelId(prefixe = "cf") {
  compteur += 1;
  return `${prefixe}-${compteur}`;
}

function enveloppe(libelle, id, aide) {
  const wrap = document.createElement("div");
  wrap.className = "field composition-champ";
  const label = document.createElement("label");
  label.htmlFor = id;
  label.textContent = libelle;
  wrap.appendChild(label);
  if (aide) {
    const h = document.createElement("span");
    h.className = "modal-hint";
    h.id = `${id}-aide`;
    h.textContent = aide;
    wrap.appendChild(h);
  }
  return wrap;
}

function relier(controle, id, aide) {
  controle.id = id;
  if (aide) controle.setAttribute("aria-describedby", `${id}-aide`);
}

/**
 * Un champ de texte (ou de nombre).
 *
 * @param {object} o
 * @param {string} o.libelle
 * @param {*} o.valeur
 * @param {(texte: string) => void} o.surSaisie  appelé à chaque frappe
 * @param {string} [o.aide]
 * @param {string} [o.placeholder]
 * @param {"text"|"number"|"search"} [o.type]
 * @param {string} [o.mode] inputmode
 * @param {(champ: HTMLInputElement) => void} [o.surFocus]
 * @param {string} [o.liste] id d'une datalist
 */
export function champTexte({ libelle, valeur, surSaisie, aide = "", placeholder = "", type = "text", mode = "", surFocus = null, liste = "", min = null, max = null }) {
  const id = nouvelId();
  const wrap = enveloppe(libelle, id, aide);
  const input = document.createElement("input");
  input.type = type;
  input.value = valeur === undefined || valeur === null ? "" : String(valeur);
  if (placeholder) input.placeholder = placeholder;
  if (mode) input.setAttribute("inputmode", mode);
  if (liste) input.setAttribute("list", liste);
  if (min !== null) input.setAttribute("min", String(min));
  if (max !== null) input.setAttribute("max", String(max));
  relier(input, id, aide);
  input.addEventListener("input", () => surSaisie(input.value));
  if (surFocus) input.addEventListener("focus", () => surFocus(input));
  wrap.appendChild(input);
  wrap.saisie = input;
  return wrap;
}

/**
 * Une zone de texte sur plusieurs lignes. Les zones tiennent des valeurs techniques (JSON, expressions) :
 * police fixe et pas de correcteur. `prose` en fait une zone de phrases (une description), à la police de l'écran.
 */
export function champZone({ libelle, valeur, surSaisie, aide = "", placeholder = "", lignes = 4, surFocus = null, prose = false }) {
  const id = nouvelId();
  const wrap = enveloppe(libelle, id, aide);
  const zone = document.createElement("textarea");
  zone.rows = lignes;
  zone.spellcheck = prose;
  if (prose) zone.classList.add("champ-prose");
  zone.value = valeur === undefined || valeur === null ? "" : String(valeur);
  if (placeholder) zone.placeholder = placeholder;
  relier(zone, id, aide);
  zone.addEventListener("input", () => surSaisie(zone.value));
  if (surFocus) zone.addEventListener("focus", () => surFocus(zone));
  wrap.appendChild(zone);
  wrap.saisie = zone;
  return wrap;
}

/**
 * Une liste déroulante.
 *
 * @param {{value: string, texte: string}[]} o.choix
 */
export function champListe({ libelle, valeur, choix, surChoix, aide = "" }) {
  const id = nouvelId();
  const wrap = enveloppe(libelle, id, aide);
  const select = document.createElement("select");
  relier(select, id, aide);
  const connu = choix.some((c) => c.value === String(valeur ?? ""));
  const tous = connu || valeur === undefined || valeur === null || valeur === "" ? choix : [...choix, { value: String(valeur), texte: `${valeur} (valeur actuelle)` }];
  for (const c of tous) {
    const o = document.createElement("option");
    o.value = c.value;
    o.textContent = c.texte;
    if (c.value === String(valeur ?? "")) o.selected = true;
    select.appendChild(o);
  }
  select.value = String(valeur ?? "");
  select.addEventListener("change", () => surChoix(select.value));
  wrap.appendChild(select);
  wrap.saisie = select;
  return wrap;
}

/** Une case à cocher, son texte à côté. */
export function champCase({ libelle, coche, surChoix, aide = "" }) {
  const id = nouvelId();
  const wrap = document.createElement("div");
  wrap.className = "composition-case";
  const input = document.createElement("input");
  input.type = "checkbox";
  input.checked = !!coche;
  relier(input, id, aide);
  input.addEventListener("change", () => surChoix(input.checked));
  const label = document.createElement("label");
  label.htmlFor = id;
  label.textContent = libelle;
  wrap.append(input, label);
  if (aide) {
    const h = document.createElement("span");
    h.className = "modal-hint";
    h.id = `${id}-aide`;
    h.textContent = aide;
    wrap.appendChild(h);
  }
  wrap.saisie = input;
  return wrap;
}

/**
 * Un bouton. Avec une icône et sans texte visible, `libelle` devient le nom
 * accessible ; avec un texte, le bouton le montre.
 *
 * @param {object} o
 * @param {string} o.libelle
 * @param {() => void} o.surClic
 * @param {string} [o.icone]
 * @param {boolean} [o.iconeSeule]
 * @param {string} [o.classe]
 * @param {string} [o.titre]
 * @param {boolean} [o.actif]
 */
export function bouton({ libelle, surClic, icone: nomIcone = "", iconeSeule = false, classe = "ghost btn-sm", titre = "", actif = true }) {
  const b = document.createElement("button");
  b.type = "button";
  const classes = [classe];
  if (iconeSeule) classes.push("icon-btn composition-step-btn");
  b.className = classes.join(" ");
  if (nomIcone) b.appendChild(icone(nomIcone));
  if (iconeSeule) {
    b.setAttribute("aria-label", libelle);
  } else {
    const t = document.createElement("span");
    t.textContent = libelle;
    b.appendChild(t);
  }
  if (titre || iconeSeule) b.title = titre || libelle;
  b.disabled = !actif;
  b.addEventListener("click", surClic);
  return b;
}

/** Un lien-bouton, pour une action discrète au fil d'un formulaire. */
export function lienAction({ libelle, surClic, titre = "", nomAccessible = "" }) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "linklike composition-lien";
  b.textContent = libelle;
  if (titre) b.title = titre;
  if (nomAccessible) b.setAttribute("aria-label", nomAccessible);
  b.addEventListener("click", surClic);
  return b;
}

/** Un groupe de champs qui porte un nom (légende). */
export function groupeNomme(legende, classe = "") {
  const f = document.createElement("fieldset");
  f.className = `composition-groupe ${classe}`.trim();
  const l = document.createElement("legend");
  l.textContent = legende;
  f.appendChild(l);
  return f;
}

/** Un bloc repliable : `<details>` et son résumé. */
export function blocRepliable(titre, { ouvert = false, classe = "" } = {}) {
  const d = document.createElement("details");
  d.className = `composition-reglages ${classe}`.trim();
  d.open = !!ouvert;
  const s = document.createElement("summary");
  s.textContent = titre;
  d.appendChild(s);
  return d;
}

/** Un paragraphe d'aide. */
export function aideTexte(texte, classe = "") {
  const p = document.createElement("p");
  p.className = `modal-hint composition-aide ${classe}`.trim();
  p.textContent = texte;
  return p;
}
