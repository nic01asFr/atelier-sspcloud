/**
 * « Bureaux et pages » d'un connecteur : ce qu'il montre dans le panneau, et son échange de fichiers par projet.
 *
 * Une fiche par vue (titre, ce que c'est, portée, service, jeton en mots), « Modifier » et « Retirer » ;
 * « Ajouter un bureau ou une page » ; l'échange de fichiers par projet en dessous. Plus de JSON à écrire :
 * « Édition avancée » ouvre encore la déclaration brute pour ce que les formulaires ne couvrent pas.
 */

import { lireLaDeclaration, resumeDeVue } from "../ui/declaration-atelier.js";

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

function bouton(doc, libelle, classe, action) {
  const b = el(doc, "button", classe, libelle);
  b.type = "button";
  b.addEventListener("click", action);
  return b;
}

/**
 * @param {object} p
 * @param {object} p.entry — le connecteur (`config.atelier` porte sa déclaration)
 * @param {object} p.actions — `ajouterVue`, `modifierVue`, `retirerVue`, `declarerLEchange`, `retirerLEchange`, `avance`
 * @param {Document} [p.doc]
 * @returns {HTMLElement}
 */
export function construireSectionBureaux({ entry, actions, doc = document }) {
  const section = el(doc, "section", "agent-section bureaux-connecteur");
  section.setAttribute("aria-labelledby", "bureaux-connecteur-titre");
  const titre = el(doc, "h3", "connectors-sub", "Bureaux et pages dans le panneau");
  titre.id = "bureaux-connecteur-titre";
  section.appendChild(titre);

  const { vues, projets } = lireLaDeclaration(entry?.config?.atelier);
  section.appendChild(
    el(
      doc,
      "p",
      "agent-note",
      "Ce que ce service montre à côté de la conversation : un bureau (noVNC) ou l'interface web du service. L'Atelier le relaie : ni l'adresse du service ni son jeton ne sont envoyés à la page du panneau (l'adresse se lit ici, dans la fiche, pour vous seul).",
    ),
  );

  if (!vues.length) {
    section.appendChild(el(doc, "p", "empty-hint", "Rien n'est déclaré : ce connecteur n'apparaît pas dans le panneau."));
  }
  const liste = el(doc, "ul", "bureaux-liste");
  for (const vue of vues) {
    const r = resumeDeVue(vue);
    const li = el(doc, "li", "bureaux-vue");
    li.dataset.vue = String(vue.nom);
    const tete = el(doc, "div", "bureaux-vue-tete");
    tete.appendChild(el(doc, "strong", "", r.titre));
    for (const m of r.marques) tete.appendChild(el(doc, "span", "mcp-badge mcp-badge-off", m));
    li.appendChild(tete);
    for (const l of r.lignes) li.appendChild(el(doc, "p", "bureaux-vue-ligne", l));
    const gestes = el(doc, "div", "bureaux-vue-gestes");
    gestes.appendChild(bouton(doc, "Modifier", "ghost btn-sm", () => actions.modifierVue?.(entry, vue.nom)));
    gestes.appendChild(bouton(doc, "Retirer", "ghost btn-sm", () => actions.retirerVue?.(entry, vue.nom)));
    li.appendChild(gestes);
    liste.appendChild(li);
  }
  section.appendChild(liste);

  const pied = el(doc, "div", "bureaux-gestes");
  pied.appendChild(bouton(doc, "Ajouter un bureau ou une page", vues.length ? "ghost btn-sm" : "primary btn-sm", () => actions.ajouterVue?.(entry)));
  section.appendChild(pied);

  const echange = el(doc, "div", "bureaux-echange");
  echange.appendChild(el(doc, "h4", "bureaux-echange-titre", "Échange de fichiers par projet"));
  if (projets) {
    echange.appendChild(
      el(doc, "p", "bureaux-vue-ligne", `Les fichiers d'un projet sont échangés avec ce service, au-delà de ${projets.lourds_au_dela_mo ?? 50} Mo par un transfert à part.`),
    );
    const g = el(doc, "div", "bureaux-vue-gestes");
    g.appendChild(bouton(doc, "Modifier", "ghost btn-sm", () => actions.declarerLEchange?.(entry)));
    g.appendChild(bouton(doc, "Retirer", "ghost btn-sm", () => actions.retirerLEchange?.(entry)));
    echange.appendChild(g);
  } else {
    echange.appendChild(el(doc, "p", "bureaux-vue-ligne", "Non déclaré : le service ne reçoit pas les fichiers des projets."));
    echange.appendChild(bouton(doc, "Déclarer l'échange de fichiers", "ghost btn-sm", () => actions.declarerLEchange?.(entry)));
  }
  section.appendChild(echange);

  if (actions.avance) {
    const avance = bouton(doc, "Édition avancée (JSON)", "ghost btn-sm bureaux-avance", () => actions.avance(entry));
    avance.title = "La déclaration brute, pour ce que les formulaires ne couvrent pas.";
    section.appendChild(avance);
  }
  return section;
}
