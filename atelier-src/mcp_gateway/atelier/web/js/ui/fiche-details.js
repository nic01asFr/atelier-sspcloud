/**
 * Ce que la fiche d'un projet dit en plus de ses conversations : le dépôt, la
 * structure et le pod, les bureaux que ses connecteurs déclarent, ses voisins.
 *
 * Fonctions pures : elles transforment ce que le serveur rend déjà (état du
 * dépôt, carte du projet, catalogue des connecteurs) en lignes à afficher.
 * Une lecture absente donne `null`, que la fiche dit « Non lu » ; une lecture
 * faite mais vide donne une liste vide, que la fiche dit en clair.
 */

import { resumeDeVue } from "./declaration-atelier.js";

function pluriel(n, un, plusieurs) {
  return `${n} ${n > 1 ? plusieurs : un}`;
}

/** L'état du dépôt du projet en lignes [libellé, valeur] ; `[]` quand le projet n'est pas un dépôt. */
export function lignesDuDepot(git) {
  if (!git || typeof git !== "object") return null;
  if (!git.repo) return [];
  const commits = Number(git.commits) || 0;
  const attente = Number(git.pending) || 0;
  const lignes = [];
  lignes.push(["Branche", git.branch || "—"]);
  lignes.push(["Historique", pluriel(commits, "enregistrement", "enregistrements")]);
  const enAttente = attente > 1 ? `${attente} fichiers modifiés non enregistrés` : "1 fichier modifié non enregistré";
  lignes.push(["En attente", attente ? enAttente : "Rien en attente"]);
  lignes.push(["Dépôt distant", git.remote || "Aucun : le projet n'est pas encore publié"]);
  return lignes;
}

/** La structure appliquée et le déploiement déclaré, d'après le nœud de la carte du projet. */
export function lignesDuDeploiement(noeud) {
  if (!noeud || typeof noeud !== "object") return null;
  const at = noeud.atelier || {};
  const dep = at.deploiement || null;
  const lignes = [["Structure", at.gabarit || "Aucune structure appliquée"]];
  if (!dep || (!dep.pod && !dep.service && !dep.gpu)) {
    lignes.push(["Déploiement", "Aucun déploiement déclaré"]);
    return lignes;
  }
  if (dep.pod) lignes.push(["Pod Onyxia", dep.pod]);
  if (dep.service) lignes.push(["Service", dep.service]);
  if (dep.gpu) lignes.push(["GPU", "Oui"]);
  return lignes;
}

/**
 * Les bureaux et pages que déclarent les connecteurs du projet.
 * @param {{ connecteurs: { connecteurs: { id: string, active?: boolean }[], heriteDuPool: boolean } | null, overview: object | null }} p
 */
export function bureauxDuProjet({ connecteurs, overview }) {
  const catalogue = overview?.catalog?.personal;
  if (!connecteurs || !Array.isArray(catalogue)) return null;
  const retenus = connecteurs.heriteDuPool
    ? catalogue
    : catalogue.filter((e) => connecteurs.connecteurs.some((c) => c.active && c.id === e.id));
  const sortie = [];
  for (const entree of retenus) {
    const vues = entree?.config?.atelier?.vues;
    if (!Array.isArray(vues)) continue;
    for (const vue of vues) {
      if (!vue || typeof vue !== "object") continue;
      const r = resumeDeVue(vue);
      sortie.push({ titre: r.titre, connecteur: entree.name || entree.id, marques: r.marques });
    }
  }
  return sortie;
}

/** Les projets liés, chacun avec un mot : relation, proche, mêmes connecteurs. */
export function liensEnMots(liens) {
  if (!Array.isArray(liens)) return null;
  return liens.map((l) => {
    let mot = "lié";
    if (l.type === "relation") {
      const sous = typeof l.sous_type === "string" && l.sous_type ? ` (${l.sous_type.replace(/_/g, " ")})` : "";
      mot = `relation${sous}`;
    } else if (l.type === "proximite") {
      mot = "proche";
    } else if (l.type === "meme_connecteur") {
      const noms = Array.isArray(l.connecteurs) ? l.connecteurs.filter((c) => typeof c === "string") : [];
      mot = noms.length ? `mêmes connecteurs : ${noms.join(", ")}` : "mêmes connecteurs";
    }
    return { projet: l.projet, mot };
  });
}
