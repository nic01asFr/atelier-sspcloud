/**
 * L'aide à la saisie des références.
 *
 * On ne fait pas taper `${lister.structured.images[0]}` : un sélecteur propose
 * ce qu'on peut citer à cet endroit (voir `references.js`) et l'écrit dans le
 * dernier champ où l'on se trouvait. Une faute de frappe dans un nom d'étape ne
 * se voit qu'à l'exécution ; un choix dans une liste ne se trompe pas.
 *
 * Le `contexte` est partagé par tous les champs d'une étape : chacun s'y
 * inscrit au focus (`retenir`), le sélecteur y écrit.
 */

import { ecrireReference } from "./references.js";
import { champTexte, nouvelId } from "./champs.js";

/** Le contexte de saisie d'une étape : le dernier champ qui a eu le focus. */
export function contexteDeSaisie() {
  return { dernier: null };
}

/**
 * Inscrit un champ texte dans le contexte : il reçoit désormais les références.
 *
 * @param {object} contexte
 * @param {HTMLInputElement|HTMLTextAreaElement} saisie
 * @param {(texte: string) => void} ecrire  met l'état à jour avec le nouveau texte
 * @param {{boucle?: boolean}} [options]  `boucle` : ce champ est dans le `do` d'un « pour chaque »
 */
export function retenir(contexte, saisie, ecrire, { boucle = false } = {}) {
  contexte.dernier = { saisie, ecrire, boucle };
}

/** Insère `texte` à la position du curseur de la saisie, puis prévient l'état. */
export function inserer(cible, texte) {
  const { saisie, ecrire } = cible;
  const valeur = String(saisie.value ?? "");
  const debut = Math.min(saisie.selectionStart ?? valeur.length, valeur.length);
  const fin = Math.min(saisie.selectionEnd ?? debut, valeur.length);
  saisie.value = valeur.slice(0, debut) + texte + valeur.slice(Math.max(debut, fin));
  const pos = debut + texte.length;
  if (typeof saisie.focus === "function") saisie.focus();
  saisie.selectionStart = pos;
  saisie.selectionEnd = pos;
  ecrire(saisie.value);
}

/**
 * Le sélecteur : une liste groupée et, facultatif, un repli.
 *
 * @param {object} o
 * @param {object} o.contexte
 * @param {(dansBoucle: boolean) => object[]} o.calculer  les groupes de `referencesDisponibles`
 */
export function selecteurDeReferences({ contexte, calculer }) {
  const zone = document.createElement("div");
  zone.className = "composition-refs";

  const idListe = nouvelId("ref");
  const etiquette = document.createElement("label");
  etiquette.htmlFor = idListe;
  etiquette.className = "composition-refs-label";
  etiquette.textContent = "Insérer une référence";
  const liste = document.createElement("select");
  liste.id = idListe;
  liste.className = "composition-refs-liste";

  const repli = champTexte({
    libelle: "Valeur de repli (facultative)",
    valeur: "",
    surSaisie: () => {},
    placeholder: "si la référence est absente",
    aide: "Écrit ${référence ?? valeur} : la valeur sert quand la référence est absente ou nulle.",
  });

  const etat = document.createElement("p");
  etat.className = "modal-hint composition-refs-etat";
  etat.setAttribute("aria-live", "polite");

  const remplir = () => {
    liste.innerHTML = "";
    const vide = document.createElement("option");
    vide.value = "";
    vide.textContent = "— choisir ce qu’il faut citer —";
    liste.appendChild(vide);
    const groupes = calculer(!!(contexte.dernier && contexte.dernier.boucle));
    for (const g of groupes) {
      const og = document.createElement("optgroup");
      og.label = g.titre;
      for (const r of g.refs) {
        const o = document.createElement("option");
        o.value = r.chemin;
        o.textContent = r.chemin === r.titre ? r.chemin : `${r.chemin} — ${r.titre}`;
        og.appendChild(o);
      }
      liste.appendChild(og);
    }
  };
  remplir();

  // Les entrées déclarées et les essais changent sans que l'étape soit redessinée : on relit à l'ouverture.
  for (const evenement of ["focus", "pointerdown"]) liste.addEventListener(evenement, remplir);

  liste.addEventListener("change", () => {
    const chemin = liste.value;
    if (!chemin) return;
    const cible = contexte.dernier;
    if (!cible) {
      etat.textContent = "Cliquez d’abord dans le champ où écrire la référence.";
      liste.value = "";
      return;
    }
    const texte = ecrireReference(chemin, repli.saisie.value);
    inserer(cible, texte);
    etat.textContent = `${texte} écrit dans le champ.`;
    liste.value = "";
  });

  zone.append(etiquette, liste, repli, etat);
  zone.rafraichir = remplir;
  return zone;
}

