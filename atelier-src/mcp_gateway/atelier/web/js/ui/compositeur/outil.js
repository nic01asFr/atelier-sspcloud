/**
 * Le choix d'un outil : une recherche et une liste groupée par connecteur.
 *
 * Plusieurs centaines d'outils dans une seule liste déroulante : on ne
 * trouvait le sien qu'en la parcourant. La recherche porte sur le libellé, le
 * nom technique et le connecteur ; un groupe vide se masque. Un outil
 * enregistré mais absent du pool du jour reste dans la liste : le taire ferait
 * perdre l'étape à l'enregistrement.
 */

import { nouvelId } from "./champs.js";

/** Comparaison sans accents ni casse : « memoris » trouve « Mémoriser ». */
export function sansAccent(t) {
  return String(t || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{M}/gu, "");
}

/**
 * Filtre les options d'une liste d'outils groupée par connecteur.
 *
 * @returns {number} le nombre d'outils encore visibles
 */
export function filtrerOutils(select, requete) {
  const q = sansAccent(requete).trim();
  let visibles = 0;
  for (const groupe of select.querySelectorAll("optgroup")) {
    let dedans = 0;
    for (const opt of groupe.querySelectorAll("option")) {
      const ok = !q || sansAccent(`${opt.textContent} ${opt.value} ${groupe.label}`).includes(q);
      opt.hidden = !ok;
      if (ok) dedans += 1;
    }
    groupe.hidden = dedans === 0;
    visibles += dedans;
  }
  return visibles;
}

/** Les outils connus à plat. */
export function outilsConnus(state) {
  return (state.toolsByService || []).flatMap((s) => s.tools || []);
}

/**
 * @param {object} o
 * @param {string} o.libelle      l'étiquette de la liste
 * @param {string} o.valeur       l'outil choisi
 * @param {object} o.state
 * @param {(nom: string) => void} o.surChoix
 */
export function selecteurOutil({ libelle, valeur, state, surChoix }) {
  const wrap = document.createElement("div");
  wrap.className = "field composition-outil";
  const idSelect = nouvelId("outil");
  const label = document.createElement("label");
  label.htmlFor = idSelect;
  label.textContent = libelle;
  wrap.appendChild(label);

  // Chercher avant de choisir : la liste compte plusieurs centaines d'outils.
  const recherche = document.createElement("input");
  recherche.type = "search";
  recherche.className = "composition-outil-recherche";
  recherche.placeholder = "Chercher un outil : action, connecteur…";
  recherche.setAttribute("aria-label", "Chercher un outil");
  const compte = document.createElement("span");
  compte.className = "modal-hint composition-outil-compte";
  compte.setAttribute("aria-live", "polite");

  const select = document.createElement("select");
  select.id = idSelect;
  const vide = document.createElement("option");
  vide.value = "";
  vide.textContent = "— choisir un outil —";
  select.appendChild(vide);

  let connu = !valeur;
  for (const svc of state.toolsByService || []) {
    if (String(svc.key).startsWith("meta:compositions")) continue;
    const groupe = document.createElement("optgroup");
    groupe.label = svc.label || svc.key;
    for (const t of svc.tools || []) {
      const opt = document.createElement("option");
      opt.value = t.name;
      opt.textContent = t.label || t.short || t.name;
      if (t.name === valeur) {
        opt.selected = true;
        connu = true;
      }
      groupe.appendChild(opt);
    }
    if (groupe.children.length) select.appendChild(groupe);
  }
  if (!connu) {
    const opt = document.createElement("option");
    opt.value = valeur;
    opt.textContent = `${valeur} (absent du pool)`;
    opt.selected = true;
    select.appendChild(opt);
  }
  select.value = valeur || "";
  select.addEventListener("change", () => surChoix(select.value));

  const total = select.querySelectorAll("option").length - 1;
  const groupes = select.querySelectorAll("optgroup").length;
  const direCompte = (n) => {
    compte.textContent = recherche.value.trim()
      ? `${n} outil${n > 1 ? "s" : ""} trouvé${n > 1 ? "s" : ""}`
      : `${total} outils, ${groupes} connecteurs`;
  };
  recherche.addEventListener("input", () => direCompte(filtrerOutils(select, recherche.value)));
  recherche.addEventListener("keydown", (e) => {
    // Entrée mène à la liste filtrée plutôt que d'envoyer quoi que ce soit.
    if (e.key === "Enter") {
      e.preventDefault();
      select.focus();
    }
  });
  direCompte(total);
  wrap.append(recherche, compte, select);

  // Ce que fait l'outil choisi, en une ligne, sous la liste.
  const choisi = outilsConnus(state).find((t) => t.name === valeur);
  const quoi = choisi ? choisi.resume || choisi.description || "" : "";
  if (quoi) {
    const aide = document.createElement("p");
    aide.className = "modal-hint composition-outil-aide";
    aide.textContent = quoi.length > 220 ? `${quoi.slice(0, 219)}…` : quoi;
    wrap.appendChild(aide);
  }
  wrap.saisie = select;
  return wrap;
}
