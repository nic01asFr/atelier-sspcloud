/**
 * La fiche d'un projet : ouvrir la page, lire ce qu'elle montre.
 *
 * Des lectures indépendantes (mode, connecteurs, créations, dépôt, carte du
 * projet, catalogue des connecteurs) : l'échec de l'une n'empêche pas les
 * autres, et la fiche dit « Non lu » plutôt que d'attendre. Aucune n'écrit.
 */

import * as S from "../state.js";
import { bureauxDuProjet, lignesDuDepot, lignesDuDeploiement, liensEnMots } from "../ui/fiche-details.js";

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {() => void} ctx.writeQuery
 * @param {object} ctx.api — getProjectMode, getProjectMcp, listApps, getProjectGit, executerCommande, getMcpOverview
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
    const [mode, mcp, apps, git, carte, catalogue] = await Promise.allSettled([
      api.getProjectMode(state.token, slug),
      api.getProjectMcp(state.token, slug),
      api.listApps(slug),
      api.getProjectGit(state.token, slug),
      api.executerCommande("atelier_carte", { forme: "projet", projet: slug }),
      state.mcpOverview ? Promise.resolve(state.mcpOverview) : api.getMcpOverview(state.token),
    ]);
    const connecteurs =
      mcp.status === "fulfilled"
        ? { connecteurs: mcp.value.connectors || [], heriteDuPool: !!mcp.value.inherits_pool }
        : null;
    // La carte n'est lue que si elle porte le projet : sinon rien d'elle ne se dit.
    const vueCarte = carte.status === "fulfilled" ? carte.value?.resultat : null;
    const noeud = vueCarte?.noeud || null;
    const details = {
      gabarit: noeud?.atelier?.gabarit || "",
      depot: git.status === "fulfilled" ? lignesDuDepot(git.value) : null,
      structure: lignesDuDeploiement(noeud),
      bureaux: bureauxDuProjet({ connecteurs, overview: catalogue.status === "fulfilled" ? catalogue.value : null }),
      liens: noeud ? liensEnMots(vueCarte.liens || []) : null,
      alertes: noeud ? (vueCarte.alertes || []).length : 0,
      aValider: noeud ? (vueCarte.a_valider || []).length : 0,
    };
    state.fiches[slug] = {
      charge: true,
      details,
      mode: mode.status === "fulfilled" ? mode.value : null,
      connecteurs,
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
