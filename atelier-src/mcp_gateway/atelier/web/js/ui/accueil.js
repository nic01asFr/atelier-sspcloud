/**
 * L'accueil d'une conversation : ce qu'on voit avant le premier message.
 *
 * Il dit où ira la conversation (le projet choisi, ou « un projet sera créé »)
 * et propose par où commencer :
 *   - sans projet choisi : une structure de départ (`structures-de-depart.js`)
 *     ou un dépôt GitHub, si le compte est connecté ;
 *   - avec un projet choisi : quelques départs, qui remplissent le champ de
 *     message et lui rendent le focus. Rien ne part tout seul.
 *
 * Tout ce qui vient d'ailleurs (nom d'un dépôt, description) est posé en
 * `textContent`.
 */

import { icone } from "./icones.js";
import { depotsDeLAccueil, noteDesConnecteurs } from "./structures-de-depart.js";
import { ilYA } from "../views/github.js";

/** Les départs proposés dans un projet ; courts, à compléter. */
export const DEPARTS = Object.freeze([
  "Explore ce projet et dis-moi comment il est organisé.",
  "Trouve la cause de ce bug : ",
  "Écris des tests pour ",
  "Explique-moi ce que fait ",
]);

/** Met un texte dans le champ de message et lui rend le focus, curseur à la fin. Rien n'est envoyé. */
export function remplirLeChamp(texte, doc = document) {
  const champ = doc.getElementById("composer-input");
  if (!champ || champ.disabled) return false;
  champ.value = texte;
  champ.dispatchEvent(new Event("input", { bubbles: true }));
  champ.focus();
  champ.setSelectionRange?.(texte.length, texte.length);
  return true;
}

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

function bouton(doc, libelle, classe, action, { desactive = false } = {}) {
  const b = el(doc, "button", classe, libelle);
  b.type = "button";
  b.disabled = !!desactive;
  b.addEventListener("click", action);
  return b;
}

function sectionDeStructures({ doc, structures, serveurs, partirDe }) {
  const section = el(doc, "section", "accueil-bloc accueil-structures");
  section.setAttribute("aria-labelledby", "accueil-structures-titre");
  const titre = el(doc, "h3", "accueil-bloc-titre", "Partir d'une structure");
  titre.id = "accueil-structures-titre";
  section.appendChild(titre);
  const grille = el(doc, "div", "accueil-grille");
  for (const s of structures) {
    const carte = bouton(doc, "", "accueil-structure", () => partirDe(s));
    carte.dataset.structure = s.id;
    carte.appendChild(icone(s.icone));
    const texte = el(doc, "span", "accueil-structure-texte");
    texte.appendChild(el(doc, "span", "accueil-structure-titre", s.titre));
    texte.appendChild(el(doc, "span", "accueil-structure-aide", s.aide));
    const note = noteDesConnecteurs(s, serveurs);
    if (note) texte.appendChild(el(doc, "span", "accueil-structure-note", note));
    carte.appendChild(texte);
    grille.appendChild(carte);
  }
  section.appendChild(grille);
  return section;
}

function ligneDeDepot(doc, d, github, { ouvrirDepot, choisir }) {
  const li = el(doc, "li", "accueil-depot");
  const tete = el(doc, "div", "accueil-depot-tete");
  tete.appendChild(el(doc, "code", "", d.nom));
  tete.appendChild(el(doc, "span", "accueil-depot-etat", d.prive ? "privé" : "public"));
  li.appendChild(tete);
  const detail = [d.description, ilYA(d.maj) && `dernière activité ${ilYA(d.maj)}`].filter(Boolean).join(" — ");
  if (detail) li.appendChild(el(doc, "p", "accueil-depot-detail", detail));
  if (d.projet) {
    li.appendChild(bouton(doc, `Reprendre le projet « ${d.projet} »`, "ghost btn-sm", () => choisir(d.projet)));
  } else {
    const ouvre = github.ouverture === d.nom;
    li.appendChild(
      bouton(doc, ouvre ? "Ouverture…" : "Ouvrir comme projet", "primary btn-sm", () => ouvrirDepot(d.nom), {
        desactive: !!github.ouverture,
      }),
    );
  }
  return li;
}

function sectionGithub({ doc, github, chercherDepot, ouvrirDepot, choisir, ouvrirReglages }) {
  if (!github || (!github.charge && !github.enCours)) return null;
  const section = el(doc, "section", "accueil-bloc accueil-github");
  section.setAttribute("aria-labelledby", "accueil-github-titre");
  const titre = el(doc, "h3", "accueil-bloc-titre", "Ou partir d'un dépôt GitHub");
  titre.id = "accueil-github-titre";
  section.appendChild(titre);

  if (!github.charge) {
    section.appendChild(el(doc, "p", "accueil-note", "Lecture de vos dépôts…"));
    return section;
  }
  if (!github.connecte) {
    section.appendChild(el(doc, "p", "accueil-note", "Connectez votre compte GitHub pour partir d'un de vos dépôts."));
    section.appendChild(bouton(doc, "Connecter GitHub", "ghost", ouvrirReglages));
    return section;
  }
  if (github.erreur) {
    const p = el(doc, "p", "accueil-erreur", github.erreur);
    p.setAttribute("role", "alert");
    section.appendChild(p);
  }

  const champ = el(doc, "input", "accueil-recherche");
  champ.type = "search";
  champ.placeholder = "Chercher un dépôt";
  champ.setAttribute("aria-label", "Chercher un dépôt GitHub");
  champ.autocomplete = "off";
  champ.value = github.recherche || "";
  const liste = el(doc, "ul", "accueil-depots");
  const reste = el(doc, "p", "accueil-note");

  // La liste se refait sur place quand on tape : l'accueil n'est pas redessiné, le champ garde le focus.
  const remplir = () => {
    const { visibles, masques, total } = depotsDeLAccueil(github.depots, github.recherche);
    liste.replaceChildren(...visibles.map((d) => ligneDeDepot(doc, d, github, { ouvrirDepot, choisir })));
    reste.textContent = !total
      ? github.recherche
        ? "Aucun dépôt ne correspond."
        : "Aucun dépôt dans ce compte."
      : masques
        ? `${masques} autre${masques > 1 ? "s" : ""} : précisez la recherche.`
        : "";
    reste.hidden = !reste.textContent;
  };
  champ.addEventListener("input", () => {
    chercherDepot(champ.value);
    remplir();
  });
  remplir();
  section.append(champ, liste, reste, bouton(doc, "Tous mes dépôts", "ghost btn-sm", ouvrirReglages));
  return section;
}

/**
 * @param {object} p
 * @param {{ slug: string, title?: string }[]} [p.projets] — les projets où la conversation peut s'ouvrir
 * @param {string} [p.valeur] — le projet choisi ; vide : un projet sera créé avec le premier message
 * @param {(slug: string) => void} [p.choisir] — le choix du projet a changé
 * @param {(texte: string) => void} p.remplir — met le texte dans le champ de message
 * @param {object[]} [p.structures] — les structures de départ (`structures-de-depart.js`)
 * @param {Record<string, unknown>} [p.serveurs] — les connecteurs connus
 * @param {(structure: object) => void} [p.partirDe]
 * @param {object} [p.github] — `{charge, enCours, connecte, depots, recherche, ouverture, erreur}`
 * @param {(texte: string) => void} [p.chercherDepot]
 * @param {(nom: string) => void} [p.ouvrirDepot]
 * @param {() => void} [p.ouvrirReglages]
 * @param {string} [p.note] — ce que la dernière création a dit (connecteur absent…)
 * @param {string} [p.erreur]
 * @param {boolean} [p.sansDeparts] — le premier message est déjà dans le champ : pas d'autres départs
 * @param {Document} [p.doc]
 * @returns {HTMLElement}
 */
export function construireAccueil({
  projets = [],
  valeur = "",
  choisir = () => {},
  remplir,
  structures = [],
  serveurs = null,
  partirDe = () => {},
  github = null,
  chercherDepot = () => {},
  ouvrirDepot = () => {},
  ouvrirReglages = () => {},
  note = "",
  erreur = "",
  sansDeparts = false,
  doc = document,
}) {
  const projet = projets.find((p) => p.slug === valeur);
  const racine = doc.createElement("section");
  racine.className = "accueil";
  racine.setAttribute("aria-label", "Nouvelle conversation");

  const titre = doc.createElement("h2");
  titre.className = "accueil-titre";
  titre.textContent = "Par où commencer ?";
  racine.appendChild(titre);

  const sous = doc.createElement("p");
  sous.className = "accueil-sous";
  sous.textContent = projet
    ? `La conversation s'ouvrira dans le projet « ${projet.title || projet.slug} ».`
    : "Un projet sera créé avec votre premier message.";
  racine.appendChild(sous);

  // Où va la conversation : un choix explicite, avec son libellé, ici où l'on décide
  // de commencer plutôt que dans la barre.
  if (projets.length) {
    const ligne = doc.createElement("div");
    ligne.className = "accueil-projet";
    const etiquette = doc.createElement("label");
    etiquette.setAttribute("for", "accueil-projet");
    etiquette.textContent = "Projet";
    const choix = doc.createElement("select");
    choix.id = "accueil-projet";
    const neuf = doc.createElement("option");
    neuf.value = "";
    neuf.textContent = "Nouveau projet, créé avec votre message";
    choix.appendChild(neuf);
    for (const p of projets) {
      const o = doc.createElement("option");
      o.value = p.slug;
      o.textContent = p.title || p.slug;
      choix.appendChild(o);
    }
    choix.value = projet ? projet.slug : "";
    choix.addEventListener("change", () => choisir(choix.value));
    ligne.appendChild(etiquette);
    ligne.appendChild(choix);
    racine.appendChild(ligne);
  }

  if (erreur) {
    const p = el(doc, "p", "accueil-erreur", erreur);
    p.setAttribute("role", "alert");
    racine.appendChild(p);
  }
  if (note) {
    const p = el(doc, "p", "accueil-note", note);
    p.setAttribute("role", "status");
    racine.appendChild(p);
  }

  if (!projet) {
    // Un projet à créer : par une structure, ou depuis un dépôt.
    if (structures.length) racine.appendChild(sectionDeStructures({ doc, structures, serveurs, partirDe }));
    const depots = sectionGithub({ doc, github, chercherDepot, ouvrirDepot, choisir, ouvrirReglages });
    if (depots) racine.appendChild(depots);
    return racine;
  }

  if (sansDeparts) return racine;
  const liste = doc.createElement("div");
  liste.className = "accueil-departs";
  liste.setAttribute("role", "group");
  liste.setAttribute("aria-label", "Départs possibles");
  for (const texte of DEPARTS) {
    const b = doc.createElement("button");
    b.type = "button";
    b.className = "accueil-depart";
    b.textContent = texte.trim().replace(/[:\s]+$/, "");
    b.addEventListener("click", () => remplir(texte));
    liste.appendChild(b);
  }
  racine.appendChild(liste);
  return racine;
}
