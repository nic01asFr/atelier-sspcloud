/**
 * Le modèle et le mode de travail d'un message, dits en peu de place.
 *
 * Ils tenaient dans deux sélecteurs permanents qui répétaient « par défaut » et
 * mangeaient une rangée du composeur. Ce sont maintenant deux pastilles, comme
 * « Connecteurs » : chacune dit sa valeur, et ouvre une fenêtre de choix où
 * chaque option s'explique (le mode dit ce qu'il fait, le modèle son fournisseur).
 *
 * Fonctions pures : le DOM, le catalogue et la conversation sont donnés.
 */

import { descriptionDuModele, optionsDuModele } from "./choix-du-modele.js";
import { libelleMode } from "./mode-processus.js";

/** Les quatre modes de travail, du plus prudent au plus permissif (les mêmes partout). */
export const MODES_DE_TRAVAIL = Object.freeze(["plan", "default", "acceptEdits", "bypassPermissions"]);

const AIDES_DES_MODES = {
  plan: "Réfléchit et propose, ne modifie rien.",
  default: "Vous validez chaque geste.",
  acceptEdits: "Modifie les fichiers seul, demande pour le reste.",
  bypassPermissions: "Agit sans rien demander, y compris hors du projet.",
};

/** Le nom du mode « par défaut » : l'Assistant n'a pas de projet. */
export function nomDuModeParDefaut(assistant) {
  return assistant ? "Mode par défaut" : "Défaut du projet";
}

/** Les options de la fenêtre du mode : le défaut, puis les quatre modes. */
export function optionsDuMode(assistant = false) {
  return [
    {
      valeur: "",
      titre: nomDuModeParDefaut(assistant),
      aide: assistant ? "Le mode réglé par défaut pour l'Assistant." : "Le mode réglé pour ce projet.",
    },
    ...MODES_DE_TRAVAIL.map((valeur) => ({
      valeur,
      titre: libelleMode(valeur),
      aide: AIDES_DES_MODES[valeur],
      danger: valeur === "bypassPermissions",
    })),
  ];
}

/** La pastille du mode : sa valeur, une infobulle, et l'alerte si c'est « sans garde-fou ». */
export function pastilleDuMode({ mode = "", assistant = false } = {}) {
  const nom = mode ? libelleMode(mode) : nomDuModeParDefaut(assistant);
  const aide = AIDES_DES_MODES[mode] || (assistant ? "Le mode par défaut de l'Assistant." : "Le mode réglé pour ce projet.");
  return {
    texte: nom,
    titre: `Mode de travail : ${nom}. ${aide} S'applique aux tours à venir.`,
    danger: mode === "bypassPermissions",
  };
}

/** Le nom court d'un modèle : celui du catalogue, sinon l'identifiant tel quel (alias, modèle retiré). */
export function nomCourtDuModele(id, catalogue) {
  const m = (Array.isArray(catalogue?.models) ? catalogue.models : []).find((x) => x?.id === id);
  return m ? descriptionDuModele(m).nom : String(id || "");
}

/** La pastille du modèle : « Modèle par défaut », ou le nom du modèle choisi. */
export function pastilleDuModele({ modele = "", catalogue = null } = {}) {
  const defaut = catalogue?.default ? nomCourtDuModele(catalogue.default, catalogue) : "";
  const nom = modele ? nomCourtDuModele(modele, catalogue) : "Modèle par défaut";
  const precision = modele ? "" : defaut ? ` (${defaut})` : "";
  return {
    texte: nom,
    titre: `Modèle : ${nom}${precision}. S'applique aux tours à venir.`,
  };
}

/**
 * Les groupes de la fenêtre du modèle : le défaut en tête, puis les modèles du
 * catalogue rangés sous leur fournisseur. Un modèle choisi mais absent du
 * catalogue reste proposé, pour que la conversation ne change pas à l'affichage.
 */
export function groupesDesModeles(catalogue, valeur = "") {
  const groupes = [];
  const parTitre = new Map();
  const defaut = catalogue?.default ? nomCourtDuModele(catalogue.default, catalogue) : "";
  const modeles = Array.isArray(catalogue?.models) ? catalogue.models : [];
  for (const o of optionsDuModele(catalogue, valeur)) {
    let option;
    if (o.value === "") {
      option = { valeur: "", titre: "Modèle par défaut", aide: defaut ? `Aujourd'hui : ${defaut}` : "Celui du service" };
    } else {
      const m = modeles.find((x) => x?.id === o.value);
      const d = m ? descriptionDuModele(m) : null;
      option = { valeur: o.value, titre: d ? d.nom : o.value, aide: d?.role ? d.role.toLowerCase() : m ? "" : "hors du catalogue" };
    }
    const titre = o.groupe || "";
    let g = parTitre.get(titre);
    if (!g) {
      g = { titre, options: [] };
      parTitre.set(titre, g);
      groupes.push(g);
    }
    g.options.push(option);
  }
  return groupes;
}
