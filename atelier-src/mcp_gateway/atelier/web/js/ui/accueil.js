/**
 * L'accueil d'une conversation : ce qu'on voit avant le premier message.
 *
 * Il dit où ira la conversation (le projet choisi, ou « un projet sera créé »)
 * et propose quelques départs. Un départ ne part pas tout seul : il remplit le
 * champ de message et lui rend le focus, la personne l'ajuste puis envoie.
 */

/** Les départs proposés en Code ; courts, à compléter. */
export const DEPARTS = Object.freeze([
  "Explore ce projet et dis-moi comment il est organisé.",
  "Trouve la cause de ce bug : ",
  "Écris des tests pour ",
  "Explique-moi ce que fait ",
]);

/**
 * @param {object} p
 * @param {{ slug: string, title?: string }[]} [p.projets] — les projets où la conversation peut s'ouvrir
 * @param {string} [p.valeur] — le projet choisi ; vide : un projet sera créé avec le premier message
 * @param {(slug: string) => void} [p.choisir] — le choix du projet a changé
 * @param {(texte: string) => void} p.remplir — met le texte dans le champ de message
 * @param {Document} [p.doc]
 * @returns {HTMLElement}
 */
export function construireAccueil({ projets = [], valeur = "", choisir = () => {}, remplir, doc = document }) {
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

  const liste = doc.createElement("div");
  liste.className = "accueil-departs";
  liste.setAttribute("role", "group");
  liste.setAttribute("aria-label", "Départs possibles");
  for (const texte of DEPARTS) {
    const bouton = doc.createElement("button");
    bouton.type = "button";
    bouton.className = "accueil-depart";
    bouton.textContent = texte.trim().replace(/[:\s]+$/, "");
    bouton.addEventListener("click", () => remplir(texte));
    liste.appendChild(bouton);
  }
  racine.appendChild(liste);
  return racine;
}
