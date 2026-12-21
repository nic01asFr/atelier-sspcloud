/**
 * La fiche d'un projet : ouvrir la page, lire ce qu'elle montre.
 *
 * Trois lectures indépendantes (mode, connecteurs, créations) : l'échec de l'une
 * n'empêche pas les autres, et la fiche dit « Non lu » plutôt que d'attendre.
 */

import * as S from "../state.js";

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {() => void} ctx.writeQuery
 * @param {object} ctx.api — getProjectMode, getProjectMcp, listApps
 */
export function createFicheProjet(ctx) {
  const { state, render, writeQuery, api } = ctx;
  state.fiches = state.fiches || {};

  /** Les données lues, ou null tant qu'on ne les a pas ; lance la lecture au premier appel. */
  function donnees(slug) {
    const f = state.fiches[slug];
    if (f) return f.charge ? f : null;
    state.fiches[slug] = { charge: false };
    lire(slug);
    return null;
  }

  async function lire(slug) {
    const [mode, mcp, apps] = await Promise.allSettled([
      api.getProjectMode(state.token, slug),
      api.getProjectMcp(state.token, slug),
      api.listApps(slug),
    ]);
    state.fiches[slug] = {
      charge: true,
      mode: mode.status === "fulfilled" ? mode.value : null,
      connecteurs:
        mcp.status === "fulfilled"
          ? { connecteurs: mcp.value.connectors || [], heriteDuPool: !!mcp.value.inherits_pool }
          : null,
      creations:
        apps.status === "fulfilled"
          ? (apps.value.artefacts || []).map((a) => ({
              nom: a.nom || "",
              titre: a.titre || "",
              etat: a.etat || "",
              mode: a.mode || "",
              ouvrir: apps.value.expose ? a.ouvrir || "" : "",
            }))
          : null,
    };
    if (state.ficheProjet === slug) render();
  }

  /** Ouvre la fiche : aucune conversation ouverte, le projet choisi. */
  function ouvrir(slug) {
    S.setView(state, "code");
    S.ensureExpanded(state, slug);
    S.setSlug(state, slug);
    S.setSessionId(state, null);
    S.setMessages(state, []);
    S.setSessionMcp(state, null);
    S.setPendingProjectSlug(state, null);
    state.ficheProjet = slug;
    // Une fiche déjà lue se relit : ce que le projet emploie a pu changer depuis.
    delete state.fiches[slug];
    writeQuery();
    render();
  }

  /** Quitter la fiche : une conversation s'ouvre, ou un départ neuf. */
  function fermer() {
    state.ficheProjet = null;
  }

  /** Le projet dont la fiche est à montrer maintenant, ou null. */
  function projetAMontrer() {
    if (!state.ficheProjet || state.sessionId || state.pendingProjectSlug != null) return null;
    return state.projects.find((p) => p.slug === state.ficheProjet) || null;
  }

  return { ouvrir, fermer, donnees, projetAMontrer, lire };
}
