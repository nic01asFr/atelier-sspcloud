/**
 * L'Assistant d'un projet : l'ouvrir, le reprendre, en commencer un neuf, et trouver lequel.
 *
 * Il naît à la première ouverture ; ensuite, sa conversation active s'affiche sans rien demander au
 * service. Une neuve range l'actuelle : le service le refuse s'il répond encore, et l'écran le dit.
 * La recherche est celle du général (`atelier_assistants`), dans les mêmes termes.
 */

import * as S from "../state.js";

const REPERTOIRE_VIDE = Object.freeze({ texte: "", enCours: false, fiches: null, erreur: "", avertissement: "" });

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {object} ctx.api — `ouvrirAssistantDuProjet`, `executerCommande`
 * @param {() => Promise<void>} ctx.relire — relit la liste des conversations
 * @param {(id: string) => Promise<void>} ctx.selectSession
 */
export function createAssistantDuProjet({ state, render, api, relire, selectSession }) {
  let recherche = 0;
  let ouverture = 0;

  async function ouvrir(slug, { neuve = false } = {}) {
    const rang = ++ouverture;
    S.setError(state, "");
    const actuelle = S.assistantDuProjet(state, slug);
    if (actuelle && !neuve) return selectSession(actuelle.session_id);
    let rec;
    try {
      rec = await api.ouvrirAssistantDuProjet(slug, neuve);
      await relire();
    } catch (err) {
      S.setError(state, err.message || String(err));
      render();
      return undefined;
    }
    // Une autre ouverture demandée entre-temps l'emporte.
    return rang === ouverture ? selectSession(rec.session_id) : undefined;
  }

  async function chercher(brut) {
    const texte = String(brut || "").trim();
    const rang = ++recherche;
    if (!texte) {
      state.repertoire = { ...REPERTOIRE_VIDE };
      render();
      return;
    }
    state.repertoire = { ...REPERTOIRE_VIDE, texte, enCours: true };
    render();
    let suite;
    try {
      const { resultat } = await api.executerCommande("atelier_assistants", { recherche: texte });
      suite = { fiches: resultat?.fiches || [], avertissement: resultat?.avertissement || "" };
    } catch (err) {
      suite = { erreur: err.message || String(err) };
    }
    if (rang !== recherche) return;
    state.repertoire = { ...REPERTOIRE_VIDE, texte, ...suite };
    render();
  }

  return { ouvrir, chercher };
}
