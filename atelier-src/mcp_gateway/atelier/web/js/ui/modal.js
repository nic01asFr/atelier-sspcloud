/** Modales formulaire — hints, sections, tailles, selects soignés. */

import * as S from "../state.js";
import { $ } from "../core/dom.js";

export function closeModal(state) {
  S.setModal(state, null);
  porteeCourante = null;
  const backdrop = $("modal-backdrop");
  if (backdrop) {
    backdrop.style.inset = "";
    backdrop.classList.remove("modal-backdrop-scoped");
    backdrop.hidden = true;
    backdrop.classList.add("hidden");
    backdrop.setAttribute("aria-hidden", "true");
  }
  const err = $("modal-error");
  if (err) err.hidden = true;
  const fields = $("modal-fields");
  if (fields) fields.innerHTML = "";
  const modal = $("modal");
  if (modal) {
    modal.classList.remove("modal-lg", "modal-md");
  }
  const submit = $("modal-submit");
  if (submit) {
    submit.textContent = "Confirmer";
    // Le bouton est désactivé le temps de l'envoi, et la modale se ferme
    // ensuite sans jamais le réarmer : il restait mort pour toutes les
    // modales suivantes, avec son libellé juste et un curseur d'attente
    // trompeur. Un enregistrement réussi bloquait donc tous les suivants,
    // jusqu'au rechargement de la page.
    //
    // La marque d'envoi se retire ici aussi : elle n'était ôtée qu'en cas
    // d'erreur, si bien qu'après un succès le bouton gardait son curseur
    // d'attente — le même mensonge, par une autre porte.
    submit.disabled = false;
    submit.classList.remove("modal-submit-envoi");
  }
  const lead = $("modal-lead");
  if (lead) {
    lead.hidden = true;
    lead.textContent = "";
  }
}

/**
 * @param {object} state
 * @param {{
 *   title: string,
 *   lead?: string,
 *   size?: "md" | "lg",
 *   submitLabel?: string,
 *   fields: Array<object>,
 *   onSubmit: (data: Record<string, string>) => Promise<void> | void,
 * }} opts
 */
/**
 * Circonscrit la modale à la zone d'où elle est ouverte.
 *
 * Une question posée depuis une conversation porte sur cette conversation :
 * couvrir l'écran entier la détacherait de son contexte et masquerait ce
 * qu'on est en train de lire. Sur mobile, où la conversation occupe déjà
 * tout, le cadrage n'a plus d'objet.
 */
function cadrerModale(portee) {
  const backdrop = $("modal-backdrop");
  if (!backdrop) return;
  const cible = portee ? document.querySelector(portee) : null;
  if (!cible || window.innerWidth < 720 || cible.offsetParent === null) {
    backdrop.style.inset = "";
    backdrop.classList.remove("modal-backdrop-scoped");
    return;
  }
  const r = cible.getBoundingClientRect();
  backdrop.style.inset = `${Math.round(r.top)}px ${Math.round(
    window.innerWidth - r.right
  )}px ${Math.round(window.innerHeight - r.bottom)}px ${Math.round(r.left)}px`;
  backdrop.classList.add("modal-backdrop-scoped");
}

let porteeCourante = null;

/**
 * Quels champs sont montrés, d'après ce que valent les autres.
 *
 * Un champ porte `showWhen: {name, value}` ou `{name, values: [...]}` : il
 * n'est montré que si le champ `name` vaut cette valeur (ou l'une d'elles).
 * La condition se propage : un champ commandé par un champ lui-même masqué est
 * masqué aussi, quelle que soit la valeur que ce dernier a gardée — sans quoi
 * un réglage qui ne s'applique plus continuerait de partir avec le formulaire.
 * Une condition qui nomme un champ absent masque le champ.
 *
 * @param {Array<object>} fields les champs de la modale, dans leur ordre
 * @param {(nom: string) => string} valeurDe la valeur courante d'un champ nommé
 * @returns {boolean[]} un booléen par champ, dans le même ordre
 */
export function champsVisibles(fields, valeurDe) {
  const parNom = new Map();
  fields.forEach((f, i) => {
    if (f && f.name) parNom.set(f.name, i);
  });
  const memo = new Map();
  const visible = (i, pile) => {
    if (memo.has(i)) return memo.get(i);
    const cond = fields[i]?.showWhen;
    let ok = true;
    if (cond) {
      const j = parNom.get(cond.name);
      if (j === undefined || pile.has(j)) ok = false;
      else {
        const permises = (cond.values ?? [cond.value]).map(String);
        ok = visible(j, new Set([...pile, i])) && permises.includes(String(valeurDe(cond.name) ?? ""));
      }
    }
    memo.set(i, ok);
    return ok;
  };
  return fields.map((_, i) => visible(i, new Set()));
}

export function openModal(
  state,
  { title, lead, size, submitLabel, fields, onSubmit, scope }
) {
  S.setModal(state, { title, lead, size, submitLabel, fields, onSubmit, scope });
  porteeCourante = scope || null;
  cadrerModale(porteeCourante);
  $("modal-title").textContent = title;

  const modal = $("modal");
  if (modal) {
    modal.classList.toggle("modal-lg", size === "lg");
    modal.classList.toggle("modal-md", size !== "lg");
  }

  const leadEl = $("modal-lead");
  if (leadEl) {
    if (lead) {
      leadEl.hidden = false;
      leadEl.textContent = lead;
    } else {
      leadEl.hidden = true;
      leadEl.textContent = "";
    }
  }

  const submit = $("modal-submit");
  if (submit) {
    submit.textContent = submitLabel || "Confirmer";
    // Ceinture et bretelles : une modale qui s'ouvre a toujours son bouton
    // vivant, quel que soit l'état laissé par la précédente — et sans la
    // marque d'envoi, qui pourrait avoir survécu à une fermeture par un autre
    // chemin qu'un envoi réussi.
    submit.disabled = false;
    submit.classList.remove("modal-submit-envoi");
  }

  const container = $("modal-fields");
  container.innerHTML = "";
  // Pour les champs conditionnels : le bloc de chaque champ (ce qu'on masque),
  // et sa saisie (ce qu'on désactive pour que le navigateur ne la valide pas).
  const blocs = [];
  const saisies = new Map();
  const valeurs = new Map();
  for (const field of fields) {
    const avant = container.children.length;
    construireChamp(container, field, saisies, valeurs);
    // Un champ produit un seul nœud direct : section, note, liste ou étiquette.
    const bloc = container.children[avant] || null;
    if (bloc) bloc.hidden = false;
    blocs.push(bloc);
  }
  const appliquerLesConditions = () => {
    const visibles = champsVisibles(fields, (nom) => valeurs.get(nom));
    fields.forEach((field, i) => {
      if (!field.showWhen) return;
      const bloc = blocs[i];
      if (bloc) bloc.hidden = !visibles[i];
      const saisie = field.name ? saisies.get(field.name) : null;
      if (saisie) saisie.disabled = !visibles[i];
    });
  };
  if (fields.some((f) => f.showWhen)) {
    for (const [nom, saisie] of saisies) {
      const relire = () => {
        valeurs.set(nom, String(saisie.value ?? ""));
        appliquerLesConditions();
      };
      saisie.addEventListener("change", relire);
      saisie.addEventListener("input", relire);
    }
    appliquerLesConditions();
  }
  finirOuverture(container);
}

/** Construit un champ (ou section, note, liste de cases) dans la modale. */
function construireChamp(container, field, saisies, valeurs) {
  if (field.type === "section") {
    const sec = document.createElement("p");
    sec.className = "modal-section";
    sec.textContent = field.label || "";
    container.appendChild(sec);
    return;
  }

  if (field.type === "note") {
    // Une phrase à lire : ni champ, ni titre de section (qui s'écrit en
    // capitales et ne convient qu'à un mot ou deux).
    const note = document.createElement("p");
    note.className = "modal-note";
    note.textContent = field.label || "";
    container.appendChild(note);
    return;
  }

  if (field.type === "checklist") {
    // Une liste de cases n'est pas un champ de saisie : elle a son propre
    // conteneur, et sa valeur se relit dans le DOM au moment d'envoyer.
    const bloc = document.createElement("div");
    bloc.className = "field modal-field modal-field-full modal-checklist";
    const titre = document.createElement("span");
    titre.className = "modal-label";
    titre.textContent = field.label || "";
    bloc.appendChild(titre);
    if (field.hint) {
      const hint = document.createElement("span");
      hint.className = "modal-hint";
      hint.textContent = field.hint;
      bloc.appendChild(hint);
    }
    const ul = document.createElement("ul");
    ul.className = "modal-checklist-list";
    for (const opt of field.options || []) {
      const li = document.createElement("li");
      const lab = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = String(opt.value);
      cb.checked = !!opt.checked;
      cb.disabled = !!opt.disabled;
      cb.dataset.checklist = field.name;
      const nom = document.createElement("span");
      nom.className = "modal-checklist-name";
      nom.textContent = opt.label;
      lab.appendChild(cb);
      lab.appendChild(nom);
      li.appendChild(lab);
      if (opt.hint) {
        const h = document.createElement("span");
        h.className = "modal-checklist-hint";
        h.textContent = opt.hint;
        li.appendChild(h);
      }
      ul.appendChild(li);
    }
    bloc.appendChild(ul);
    container.appendChild(bloc);
    return;
  }

  const wrap = document.createElement("label");
  wrap.className = "field modal-field";
  if (field.full) wrap.classList.add("modal-field-full");

  const span = document.createElement("span");
  span.className = "modal-label";
  span.textContent = field.label;
  wrap.appendChild(span);

  if (field.hint) {
    const hint = document.createElement("span");
    hint.className = "modal-hint";
    hint.textContent = field.hint;
    wrap.appendChild(hint);
  }

  let input;
  if (field.type === "textarea") {
    input = document.createElement("textarea");
    input.rows = field.rows || 3;
  } else if (field.type === "select") {
    input = document.createElement("select");
    const options = field.options || [];
    // Ce que le navigateur retient : l'option demandée, sinon la première.
    const choisie =
      options.find((opt) => String(opt.value) === String(field.value ?? "")) || options[0];
    for (const opt of options) {
      const o = document.createElement("option");
      o.value = opt.value;
      o.textContent = opt.label;
      if (opt === choisie) o.selected = true;
      input.appendChild(o);
    }
    if (choisie) input.value = String(choisie.value);
  } else {
    input = document.createElement("input");
    input.type = field.type || "text";
    // Liste de suggestions : on propose ce qui existe sans interdire de
    // saisir autre chose — taper un identifiant de mémoire n'a pas de sens.
    if (Array.isArray(field.datalist) && field.datalist.length) {
      const dl = document.createElement("datalist");
      dl.id = `modal-list-${field.name}`;
      for (const opt of field.datalist) {
        const o = document.createElement("option");
        o.value = String(opt.value ?? opt);
        if (opt.label && opt.label !== opt.value) o.label = opt.label;
        dl.appendChild(o);
      }
      input.setAttribute("list", dl.id);
      wrap.appendChild(dl);
    }
  }
  input.id = `modal-field-${field.name}`;
  input.name = field.name;
  if (field.type !== "select") {
    input.value = field.value || "";
  }
  input.placeholder = field.placeholder || "";
  if (field.required) input.required = true;
  if (field.maxlength) input.maxLength = field.maxlength;
  if (field.pattern) input.pattern = field.pattern;
  if (field.autocomplete) input.autocomplete = field.autocomplete;
  wrap.appendChild(input);
  container.appendChild(wrap);
  saisies.set(field.name, input);
  valeurs.set(field.name, String(input.value ?? ""));
}

/** Montre la modale une fois ses champs posés, et met le focus sur le premier. */
function finirOuverture(container) {
  $("modal-error").hidden = true;
  const backdrop = $("modal-backdrop");
  backdrop.hidden = false;
  backdrop.classList.remove("hidden");
  backdrop.setAttribute("aria-hidden", "false");
  const first = container.querySelector("input, textarea, select");
  if (first) first.focus();
}

async function onModalSubmit(state, ev) {
  ev.preventDefault();
  const modal = state.modal;
  if (!modal?.onSubmit) return;
  const form = $("modal-form");
  const data = {};
  // Un champ masqué ne s'envoie pas, même s'il a gardé une valeur.
  const visibles = champsVisibles(modal.fields, (nom) => form.elements[nom]?.value);
  for (const [i, field] of modal.fields.entries()) {
    if (field.type === "section" || field.type === "note" || !field.name) continue;
    if (!visibles[i]) continue;
    if (field.type === "checklist") {
      data[field.name] = [
        ...form.querySelectorAll(`input[data-checklist="${field.name}"]:checked`),
      ].map((cb) => cb.value);
      continue;
    }
    const el = form.elements[field.name];
    data[field.name] = el?.value?.trim() || "";
  }
  const submit = $("modal-submit");
  if (submit) {
    submit.disabled = true;
    submit.classList.add("modal-submit-envoi");
    submit.textContent = "Envoi…";
  }
  try {
    await modal.onSubmit(data);
    closeModal(state);
  } catch (err) {
    $("modal-error").hidden = false;
    $("modal-error").textContent = err.message || String(err);
    if (submit) {
      submit.disabled = false;
      submit.classList.remove("modal-submit-envoi");
      submit.textContent = modal.submitLabel || "Confirmer";
    }
  }
}

export function bindModal(state) {
  window.addEventListener("resize", () => {
    if (state.modal) cadrerModale(porteeCourante);
  });
  $("modal-form").addEventListener("submit", (ev) => onModalSubmit(state, ev));
  $("modal-cancel").addEventListener("click", () => closeModal(state));
  $("modal-close").addEventListener("click", () => closeModal(state));
  $("modal-backdrop").addEventListener("click", (e) => {
    if (e.target === $("modal-backdrop")) closeModal(state);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.modal) closeModal(state);
  });
}
