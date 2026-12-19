/**
 * L'essai d'une étape seule : appeler son outil avec des valeurs saisies, pour
 * voir ce qu'il rend et écrire la suite avec de vrais chemins.
 *
 * Trois garde-fous viennent du serveur et l'écran les dit mot pour mot :
 *   - une étape qui agit sur le monde demande d'abord un accord ;
 *   - une étape qui prend le GPU ou réveille un pod ne s'essaie pas seule (un
 *     appel direct contournerait la file d'attente) : on essaie la composition
 *     entière, par « Enregistrer et lancer » ;
 *   - une référence sans valeur est refusée (400), avec son explication.
 */

import { aplatirEchantillon, entreesCiteesDans, etapesCiteesDans } from "./references.js";

const SUITE_DU_REFUS = "Enregistrez la composition puis lancez-la en entier : « Enregistrer et lancer ».";

/** Les entrées et les étapes qu'une étape cite. */
export function referencesDeLEtape(etape) {
  return { entrees: entreesCiteesDans(etape), etapes: etapesCiteesDans(etape) };
}

/** Ce qu'il faut encore avoir avant d'essayer : valeurs d'entrée, échantillons d'étapes. */
export function manquants({ etape, indice, steps, echantillons = {}, entrees = {} }) {
  const cite = referencesDeLEtape(etape);
  const anterieures = new Set((steps || []).slice(0, indice).map((s) => s.step_id));
  return {
    entrees: cite.entrees.filter((nom) => String(entrees[nom] ?? "").trim() === ""),
    etapes: cite.etapes.filter((id) => anterieures.has(id) && !echantillons[id]),
  };
}

/** Une étape s'essaie seule si c'est un outil qui ne mobilise ni GPU ni pod. */
export function peutEtreEssayee(etape) {
  if (!etape || (etape.type || "tool") !== "tool") {
    return { ok: false, raison: "Seule une étape « Outil » s’essaie seule : les pauses et les boucles s’essaient avec la composition entière." };
  }
  if (!String(etape.tool || "").trim()) return { ok: false, raison: "Choisissez d’abord l’outil." };
  if (etape.gpu || etape.reveil) {
    return {
      ok: false,
      raison: `Cette étape prend le GPU ou réveille un pod : elle ne s’essaie pas seule. ${SUITE_DU_REFUS}`,
    };
  }
  return { ok: true, raison: "" };
}

/** Les valeurs saisies (des textes), reprenant le type que la composition déclare ; une valeur vide est omise. */
export function entreesTypees(saisies, schema) {
  const proprietes = (schema && schema.properties) || {};
  const sortie = {};
  for (const [nom, brut] of Object.entries(saisies || {})) {
    const texte = String(brut ?? "");
    if (texte.trim() === "") continue;
    const type = proprietes[nom]?.type;
    if (type === "number" || type === "integer") {
      const n = Number(texte.replace(",", "."));
      sortie[nom] = Number.isFinite(n) ? n : texte;
    } else if (type === "boolean") {
      sortie[nom] = texte === "true" || texte === "oui";
    } else {
      sortie[nom] = texte;
    }
  }
  return sortie;
}

/**
 * Appelle le serveur et ramène la réponse à un état que l'écran sait dire.
 *
 * @returns {Promise<{etat: "ok"|"echec"|"confirmation"|"refuse"|"erreur"|"non_autorise"} & object>}
 */
export async function lancerEssai({ api, token, etape, entrees, echantillons, confirmer }) {
  let reponse;
  try {
    reponse = await api.essayerEtape(token, { etape, entrees, etapes: echantillons, confirmer: !!confirmer });
  } catch (err) {
    if (err && err.status === 401) return { etat: "non_autorise" };
    if (err && err.status === 400) {
      return { etat: "refuse", erreur: err.message || String(err), suite: SUITE_DU_REFUS };
    }
    return { etat: "erreur", erreur: (err && err.message) || String(err) };
  }
  if (reponse?.status === "ok") {
    const resultat = reponse.resultat || {};
    return {
      etat: "ok",
      resultat,
      duree_ms: reponse.duree_ms,
      chemins: aplatirEchantillon(etape.step_id, resultat),
    };
  }
  if (reponse?.status === "confirmation_requise") return { etat: "confirmation", raison: reponse.raison || "" };
  if (reponse?.status === "echec") return { etat: "echec", erreur: reponse.erreur || "", duree_ms: reponse.duree_ms };
  return { etat: "erreur", erreur: "Réponse inattendue du serveur." };
}

const APERCU_MAX = 4000;

/** Ce que l'outil a rendu, lisible et borné : le structuré en JSON, sinon le texte. */
export function apercuDuResultat(resultat) {
  if (!resultat) return "";
  let texte;
  if (resultat.structured !== undefined && resultat.structured !== null) {
    texte = JSON.stringify(resultat.structured, null, 2);
  } else {
    texte = String(resultat.text ?? "");
  }
  return texte.length > APERCU_MAX ? `${texte.slice(0, APERCU_MAX - 1)}…` : texte;
}
