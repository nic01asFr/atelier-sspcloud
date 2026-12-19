/**
 * La fiche d'une variante d'outil, et ce qui dit qu'elle est obsolète.
 *
 * Une variante est un outil réglé paramètre par paramètre. La fiche donne, une
 * ligne par paramètre, ce que chacun est devenu : exposé sous un nom, fixé à
 * une valeur, ou caché. Elle n'affiche que ce que le serveur donne — le
 * serveur masque lui-même les valeurs qui évoquent un secret, et ne joint rien
 * pour un paramètre caché : on ne reconstitue jamais une valeur.
 *
 * Quand l'outil source a changé ou disparu depuis qu'elle a été réglée, la
 * variante est « obsolète » : on le dit en toutes lettres (jamais par la
 * couleur seule), on ne laisse pas la lancer à l'aveugle, et on ne propose de
 * la reconfirmer que s'il y a quelque chose à reconfirmer.
 */

function el(nom, classe, texte) {
  const e = document.createElement(nom);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
}

/** Une valeur, dite pour une personne : oui/non, listes à plat, texte tel quel. */
export function formaterValeur(valeur) {
  if (valeur === null) return "vide";
  if (typeof valeur === "boolean") return valeur ? "oui" : "non";
  if (Array.isArray(valeur)) return valeur.map(formaterValeur).join(", ");
  if (typeof valeur === "object") return JSON.stringify(valeur);
  return String(valeur);
}

/**
 * Les paramètres d'une étape tels qu'on peut les montrer : ce que la fiche cache, la liste des étapes ne le dit pas.
 *
 * La définition complète revient telle quelle de l'API (l'éditeur en a besoin pour la réécrire sans
 * rien perdre). Pour une variante, la valeur d'un paramètre caché est donc remplacée par « valeur
 * cachée », celle d'un secret par ce que le serveur en donne (masquée) ; le reste est inchangé.
 */
export function parametresAffiches(parametres, variante) {
  const source = parametres || {};
  if (!variante || !Array.isArray(variante.parametres)) return source;
  const lignes = new Map(variante.parametres.map((l) => [l.source, l]));
  const sortie = {};
  for (const [nom, valeur] of Object.entries(source)) {
    const ligne = lignes.get(nom);
    if (ligne?.mode === "cache") sortie[nom] = "valeur cachée";
    else if (ligne?.mode === "fixe" && ligne.secret) sortie[nom] = ligne.valeur ?? "••••••";
    else sortie[nom] = valeur;
  }
  return sortie;
}

/** Le mode d'un paramètre, en mots : « exposé sous le nom X », « fixé à Y », « caché ». */
export function phraseDuMode(ligne) {
  if (ligne.mode === "expose") return `exposé sous le nom ${ligne.nom || ligne.source}`;
  if (ligne.mode === "fixe") {
    // Une valeur absente n'est pas inventée : on dit qu'on ne l'a pas.
    if (ligne.valeur === undefined) return "fixé (valeur non communiquée)";
    return `fixé à ${formaterValeur(ligne.valeur)}`;
  }
  if (ligne.mode === "cache") return "caché";
  return String(ligne.mode ?? "?");
}

/** La cellule « Détail » : ce que l'appelant lit d'un exposé, et rien d'un caché. */
function cellulesDeDetail(ligne, cellule) {
  if (ligne.mode === "expose") {
    if (ligne.description) cellule.appendChild(el("div", "variante-description", ligne.description));
    cellule.appendChild(
      el(
        "div",
        "variante-defaut",
        Object.hasOwn(ligne, "defaut") && ligne.defaut !== undefined
          ? `valeur par défaut : ${formaterValeur(ligne.defaut)}`
          : "sans valeur par défaut",
      ),
    );
  } else if (ligne.mode === "cache") {
    // Jamais de valeur : même si un serveur fautif en joignait une.
    cellule.appendChild(el("div", "variante-cachee", "valeur cachée"));
  } else if (ligne.secret) {
    cellule.appendChild(el("div", "variante-secret", "secret"));
  }
}

function cellule(libelle, ...enfants) {
  const td = el("td", "variante-cellule");
  td.dataset.label = libelle;
  td.append(...enfants);
  return td;
}

/** La fiche : un tableau, un paramètre par ligne. `null` si ce n'est pas une variante. */
export function construireFicheVariante(comp) {
  if (!comp || !comp.variant) return null;
  const section = el("section", "agent-section variante-fiche");
  section.appendChild(el("h3", "connectors-sub", "Paramètres"));
  section.appendChild(
    el("p", "agent-section-hint", `Variante de ${comp.source_tool || comp.variante?.source || "?"}, réglée paramètre par paramètre.`),
  );
  const lignes = comp.variante?.parametres;
  if (!Array.isArray(lignes) || !lignes.length) {
    section.appendChild(el("p", "agent-section-hint", "Le détail des paramètres n’est pas disponible."));
    return section;
  }
  const enveloppe = el("div", "variante-table-enveloppe");
  const table = el("table", "variante-table");
  table.setAttribute("aria-label", "Paramètres de la variante");
  const tete = el("thead");
  const ligneTete = el("tr");
  for (const titre of ["Paramètre", "Mode", "Détail"]) {
    const th = el("th", "", titre);
    th.setAttribute("scope", "col");
    ligneTete.appendChild(th);
  }
  tete.appendChild(ligneTete);
  table.appendChild(tete);
  const corps = el("tbody");
  for (const ligne of lignes) {
    const tr = el("tr", `variante-ligne variante-ligne-${ligne.mode}`);
    const nom = cellule("Paramètre", el("code", "variante-source", ligne.source));
    if (ligne.mode === "expose" && ligne.obligatoire) {
      nom.appendChild(el("span", "variante-obligatoire", "obligatoire"));
    }
    const detail = cellule("Détail");
    cellulesDeDetail(ligne, detail);
    tr.append(nom, cellule("Mode", el("span", "variante-mode", phraseDuMode(ligne))), detail);
    corps.appendChild(tr);
  }
  table.appendChild(corps);
  enveloppe.appendChild(table);
  section.appendChild(enveloppe);
  return section;
}

/** La pastille « obsolète » : du texte, avec le message du serveur en infobulle. `null` si à jour. */
export function pastilleObsolete(comp) {
  if (!comp?.obsolete) return null;
  const p = el("span", "mcp-badge mcp-badge-err variante-badge-obsolete", "obsolète");
  p.title = comp.obsolete.message || "L’outil source a changé ou disparu.";
  return p;
}

/**
 * Pourquoi « Lancer » est fermé, ou `null` s'il est ouvert. Le serveur refuserait de
 * toute façon (409) : fermer le bouton évite un aller-retour et dit quoi faire.
 */
export function motifDuLancement(comp) {
  if (!comp?.obsolete) return null;
  if (comp.obsolete.raison === "disparu") {
    return "Variante obsolète : son outil n’existe plus, elle ne peut plus être lancée.";
  }
  return "Variante obsolète : reconfirmez-la avant de la lancer.";
}

/**
 * Le bandeau d'une variante obsolète : le message du serveur, les différences,
 * et « Reconfirmer » quand il y a quelque chose à reconfirmer. `null` si à jour.
 *
 * @param {object} comp
 * @param {{onReconfirmer?: Function, reconfirmation?: {id: string, message: string, problemes: string[]} | null}} o
 */
export function bandeauObsolete(comp, { onReconfirmer, reconfirmation } = {}) {
  const obsolete = comp?.obsolete;
  if (!obsolete) return null;
  const bandeau = el("section", "variante-obsolete");
  bandeau.setAttribute("role", "status");
  bandeau.appendChild(el("h3", "variante-obsolete-titre", "Variante obsolète"));
  if (obsolete.message) bandeau.appendChild(el("p", "variante-obsolete-message", obsolete.message));
  // Le serveur dit déjà les différences dans son message : on ne liste que ce qu'il n'a pas dit.
  const differences = (obsolete.differences || []).filter(
    (d) => Boolean(d) && !String(obsolete.message || "").includes(d),
  );
  if (differences.length) {
    const ul = el("ul", "variante-differences");
    for (const d of differences) ul.appendChild(el("li", "", d));
    bandeau.appendChild(ul);
  }

  // Le serveur a refusé de reconfirmer : rien n'a été écrit, voici pourquoi.
  if (reconfirmation && reconfirmation.id === comp.id) {
    const refus = el("div", "variante-refus");
    refus.setAttribute("role", "alert");
    refus.appendChild(el("p", "variante-refus-message", reconfirmation.message));
    const problemes = (reconfirmation.problemes || []).filter(Boolean);
    if (problemes.length) {
      const ul = el("ul", "variante-differences");
      for (const p of problemes) ul.appendChild(el("li", "", p));
      refus.appendChild(ul);
    }
    bandeau.appendChild(refus);
  }

  if (obsolete.raison === "disparu") {
    bandeau.appendChild(
      el(
        "p",
        "variante-obsolete-consigne",
        "L’outil n’existe plus, il n’y a rien à reconfirmer. Supprimez cette variante, ou refaites-la à partir d’un autre outil.",
      ),
    );
  } else {
    bandeau.appendChild(
      el(
        "p",
        "variante-obsolete-consigne",
        "Elle ne peut pas être lancée tant qu’elle n’est pas reconfirmée : vérifiez qu’elle fait encore ce que vous attendez, puis reconfirmez-la.",
      ),
    );
    const bouton = el("button", "primary btn-sm", "Reconfirmer");
    bouton.type = "button";
    bouton.addEventListener("click", () => onReconfirmer?.(comp));
    bandeau.appendChild(bouton);
  }
  return bandeau;
}
