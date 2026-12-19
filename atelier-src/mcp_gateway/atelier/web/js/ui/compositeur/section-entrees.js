/**
 * « Cette composition reçoit » : les entrées, éditables.
 *
 * Nom, type, description, obligatoire. Une entrée que les étapes citent sans
 * l'avoir déclarée est montrée aussi : le serveur l'ajoute en texte, et
 * l'écran le dit plutôt que de le faire en silence. Modifier une ligne la
 * déclare.
 */

import { aideTexte, bouton, champCase, champListe, champTexte } from "./champs.js";
import { entreesAffichees, entreesCitees } from "./definition.js";

const TYPES = [
  { value: "string", texte: "Texte" },
  { value: "number", texte: "Nombre" },
  { value: "integer", texte: "Entier" },
  { value: "boolean", texte: "Oui ou non" },
];

/** Vide `zone` puis y dessine les entrées du brouillon. */
export function remplirEntrees(zone, { draft, actions }) {
  zone.innerHTML = "";
  const lignes = entreesAffichees(draft);
  const citees = new Set(entreesCitees(draft.steps));

  if (!lignes.length) {
    zone.appendChild(aideTexte("Rien pour l’instant : écrivez ${input.nom} dans un paramètre, ou ajoutez une entrée."));
  }
  for (const e of lignes) {
    const ligne = document.createElement("div");
    ligne.className = "composition-entree-ligne";
    const choixTypes = TYPES.some((t) => t.value === e.type) ? TYPES : [...TYPES, { value: e.type, texte: `${e.type} (autre)` }];
    const erreur = document.createElement("p");
    erreur.className = "composition-step-erreur";
    erreur.setAttribute("role", "alert");
    erreur.hidden = true;

    const nom = champTexte({
      libelle: "Nom de l’entrée",
      valeur: e.nom,
      aide: e.declaree ? "" : "Citée par les étapes : ajoutée en texte à l’enregistrement.",
      surSaisie: () => {},
    });
    // Renommer réécrit les citations des étapes : on ne le fait qu'à la validation du champ.
    nom.saisie.addEventListener("change", () => {
      const resultat = actions.renommerEntree(e.nom, nom.saisie.value.trim());
      if (resultat !== true) {
        erreur.textContent = resultat;
        erreur.hidden = false;
        nom.saisie.value = e.nom;
      }
    });
    ligne.appendChild(nom);
    ligne.appendChild(
      champListe({
        libelle: "Type de l’entrée",
        valeur: e.type,
        choix: choixTypes,
        surChoix: (v) => actions.majEntree(e.nom, { type: v }),
      })
    );
    ligne.appendChild(
      champTexte({
        libelle: "Description de l’entrée",
        valeur: e.description,
        surSaisie: (v) => actions.majEntree(e.nom, { description: v }),
      })
    );
    ligne.appendChild(
      champCase({
        libelle: "Obligatoire",
        coche: e.requis,
        surChoix: (v) => actions.majEntree(e.nom, { requis: v }),
      })
    );
    const retirable = !citees.has(e.nom);
    ligne.appendChild(
      bouton({
        libelle: `Retirer l’entrée ${e.nom}`,
        icone: "croix",
        iconeSeule: true,
        actif: retirable && e.declaree,
        titre: retirable ? `Retirer l’entrée ${e.nom}` : "Une étape cite cette entrée : retirez d’abord la citation.",
        surClic: () => actions.retirerEntree(e.nom),
      })
    );
    ligne.appendChild(erreur);
    zone.appendChild(ligne);
  }
  zone.appendChild(
    bouton({
      libelle: "Ajouter une entrée",
      icone: "plus",
      surClic: () => actions.ajouterEntree(),
    })
  );
}
