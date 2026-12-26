/**
 * Donner un fichier au navigateur, qui l'enregistre sur le poste.
 *
 * Le fichier est déjà lu (`api.telechargerApp`) : un refus du service se dit
 * alors dans l'interface, au lieu d'enregistrer une page d'erreur.
 */

// Certains navigateurs lisent l'adresse après le clic : la rendre aussitôt
// donnerait un fichier vide.
const VIE_DE_L_ADRESSE_MS = 60000;

/** @param {{nom: string, blob: Blob}} fichier */
export function enregistrerSurLePoste({ nom, blob }, { urls = URL, planifier = setTimeout } = {}) {
  const adresse = urls.createObjectURL(blob);
  const lien = document.createElement("a");
  lien.setAttribute("href", adresse);
  lien.setAttribute("download", nom);
  lien.hidden = true;
  document.body.appendChild(lien);
  lien.click();
  lien.remove();
  planifier(() => urls.revokeObjectURL(adresse), VIE_DE_L_ADRESSE_MS);
}
