/**
 * L'éditeur d'une condition : « Seulement si… », et la fin ou l'échec d'un job.
 *
 * Une condition se dit en trois temps : ce qu'on lit (`path`), comment on le
 * compare (un des opérateurs du moteur) et avec quoi (une CONSTANTE). Une
 * case inverse le tout (`not`). Ce que le formulaire ne sait pas dessiner (un
 * `not` imbriqué, deux opérateurs) est montré tel quel et gardé.
 *
 * Les champs ne se reconstruisent pas quand on change d'opérateur : on montre
 * ou masque ceux qui servent, pour que le focus reste où il était.
 */

import { champCase, champListe, champTexte, groupeNomme, aideTexte, bouton, nouvelId } from "./champs.js";
import {
  AIDE_CONSTANTES,
  OPERATEURS,
  conditionVierge,
  ecrireCondition,
  lireCondition,
  texteDeValeur,
  typeDeValeur,
  valeurAvecReference,
  valeurDepuisTexte,
  valeursDepuisTexte,
} from "./conditions.js";

const MESSAGE_REFERENCE = "Les valeurs d’une condition sont des constantes : une référence ${…} n’y est pas lue. Écrivez une valeur fixe.";

const TYPES_DE_VALEUR = [
  { value: "texte", texte: "Texte" },
  { value: "nombre", texte: "Nombre" },
  { value: "oui_non", texte: "Oui ou non" },
];

/**
 * @param {object} o
 * @param {string} o.legende
 * @param {object|undefined} o.condition      la condition écrite dans l'étape
 * @param {() => string[]} o.chemins          les chemins à proposer
 * @param {(condition: object) => void} o.surChangement   écrit la nouvelle condition
 * @param {() => void} o.redessiner
 * @param {string} [o.aide]                   ce que le chemin désigne ici
 */
export function editeurDeCondition({ legende, condition, chemins, surChangement, redessiner, aide = "" }) {
  const groupe = groupeNomme(legende, "composition-condition");
  const l = lireCondition(condition);

  if (!l || !l.representable) {
    groupe.appendChild(aideTexte("Condition avancée : l’écran ne sait pas la dessiner, elle est gardée telle quelle."));
    const pre = document.createElement("pre");
    pre.className = "composition-run-sortie";
    pre.textContent = JSON.stringify(condition, null, 2);
    groupe.appendChild(pre);
    groupe.appendChild(
      bouton({
        libelle: "Remplacer par une condition simple",
        surClic: () => {
          surChangement(conditionVierge());
          redessiner();
        },
      })
    );
    return groupe;
  }

  const etat = {
    inverse: l.inverse,
    path: l.path,
    operateur: l.operateur,
    typeV: l.operateur === "exists" ? "texte" : typeDeValeur(l.valeur),
    texte: l.operateur === "exists" ? "" : texteDeValeur(l.valeur),
    existe: l.operateur === "exists" ? l.valeur !== false : true,
  };

  const alerte = document.createElement("p");
  alerte.className = "composition-step-erreur";
  alerte.setAttribute("role", "alert");

  const valeur = () => {
    if (etat.operateur === "exists") return etat.existe;
    if (etat.operateur === "in") return valeursDepuisTexte(etat.texte, etat.typeV);
    if (etat.operateur === "equals") return valeurDepuisTexte(etat.texte, etat.typeV);
    return valeurDepuisTexte(etat.texte, "nombre");
  };
  const ecrire = () => {
    const c = ecrireCondition({ inverse: etat.inverse, path: etat.path, operateur: etat.operateur, valeur: valeur() });
    alerte.textContent = valeurAvecReference(c)
      ? MESSAGE_REFERENCE
      : "";
    alerte.hidden = !alerte.textContent;
    surChangement(c);
  };

  // Le chemin : une liste de ce qu'on peut lire, et la possibilité d'en écrire un autre.
  const idListe = nouvelId("chemins");
  const liste = document.createElement("datalist");
  liste.id = idListe;
  const remplirChemins = () => {
    liste.innerHTML = "";
    for (const c of chemins()) {
      const o = document.createElement("option");
      o.value = c;
      liste.appendChild(o);
    }
  };
  remplirChemins();
  const champChemin = champTexte({
    libelle: "Valeur à tester",
    valeur: etat.path,
    liste: idListe,
    aide: aide || "Une entrée (input.nom) ou un champ d’une étape précédente (étape.structured.champ).",
    surSaisie: (v) => {
      etat.path = v;
      ecrire();
    },
    surFocus: remplirChemins,
  });

  const champOperateur = champListe({
    libelle: "Opérateur",
    valeur: etat.operateur,
    choix: OPERATEURS.map((o) => ({ value: o.cle, texte: o.titre })),
    surChoix: (v) => {
      etat.operateur = v;
      montrer();
      ecrire();
    },
  });

  const champExiste = champListe({
    libelle: "Existence",
    valeur: etat.existe ? "true" : "false",
    choix: [
      { value: "true", texte: "La valeur existe" },
      { value: "false", texte: "La valeur n’existe pas" },
    ],
    surChoix: (v) => {
      etat.existe = v === "true";
      ecrire();
    },
  });

  const champEgal = champTexte({
    libelle: "Valeur de comparaison",
    valeur: etat.texte,
    surSaisie: (v) => {
      etat.texte = v;
      ecrire();
    },
  });
  const champListeDeValeurs = champTexte({
    libelle: "Valeurs possibles (séparées par des virgules)",
    valeur: etat.texte,
    surSaisie: (v) => {
      etat.texte = v;
      ecrire();
    },
  });
  const champType = champListe({
    libelle: "Type de la valeur",
    valeur: etat.typeV,
    choix: TYPES_DE_VALEUR,
    surChoix: (v) => {
      etat.typeV = v;
      ecrire();
    },
  });
  const champInverse = champCase({
    libelle: "Inverser la condition (« sauf si »)",
    coche: etat.inverse,
    surChoix: (v) => {
      etat.inverse = v;
      ecrire();
    },
  });

  const montrer = () => {
    const op = etat.operateur;
    champExiste.hidden = op !== "exists";
    champListeDeValeurs.hidden = op !== "in";
    champEgal.hidden = op === "exists" || op === "in";
    champType.hidden = op !== "equals" && op !== "in";
  };
  montrer();

  groupe.append(champChemin, liste, champOperateur, champExiste, champEgal, champListeDeValeurs, champType, champInverse);
  groupe.appendChild(aideTexte(AIDE_CONSTANTES));
  groupe.appendChild(alerte);
  alerte.textContent = valeurAvecReference(condition) ? MESSAGE_REFERENCE : "";
  alerte.hidden = !alerte.textContent;
  return groupe;
}
