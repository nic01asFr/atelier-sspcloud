/**
 * Gardiens et tâches automatiques : lire, choisir, lancer, couper, réactiver.
 *
 * Le service tranche les droits (couper un gardien, activer une tâche : la
 * personne seule) ; ici on n'ajoute que la confirmation d'un geste qui retire
 * un filet, et l'on relit l'état après chaque geste.
 */

import * as S from "../state.js";

/**
 * @param {object} ctx
 * @param {object} ctx.state
 * @param {object} ctx.api  getGardiens, getAutomates, agirSurAutomate
 * @param {() => void} ctx.render
 * @param {() => void} [ctx.renderAgent]
 * @param {(msg: string) => void} [ctx.logout]
 * @param {(msg: string) => boolean} [ctx.confirmer]
 */
export function createAutomatesActions(ctx) {
  const { state, api, render } = ctx;
  const renderAgent = ctx.renderAgent || render;
  const confirmer = ctx.confirmer || ((msg) => globalThis.confirm?.(msg) ?? true);

  function erreur(err) {
    if (err?.status === 401) return ctx.logout?.("Session expirée : saisissez à nouveau la clé.");
    S.setError(state, err?.message || String(err));
    render();
  }

  /** Relit gardiens, tâches et lancements ; une source absente n'empêche pas les autres. */
  async function rafraichir() {
    const [gardiens, automates, lancements] = await Promise.allSettled([
      api.getGardiens(),
      api.getAutomates(),
      api.listerLancements ? api.listerLancements({ limite: 30 }) : Promise.resolve(null),
    ]);
    if (gardiens.status === "fulfilled") S.setGardiens(state, gardiens.value);
    else if (gardiens.reason?.status === 401) return erreur(gardiens.reason);
    if (automates.status === "fulfilled") S.setAutomates(state, automates.value);
    if (lancements.status === "fulfilled" && lancements.value) state.lancements = lancements.value;
    if (
      state.selectedGardienId &&
      state.gardiens?.gardiens &&
      !state.gardiens.gardiens.some((g) => g.id === state.selectedGardienId)
    ) {
      S.setSelectedGardienId(state, null);
      if (state.agentPanel === "gardien") S.setAgentPanel(state, "home");
    }
  }

  async function rafraichirEtRendre() {
    await rafraichir();
    renderAgent();
  }

  function choisirGardien(id) {
    S.setSelectedAgentId(state, null);
    S.setSelectedGardienId(state, id);
    S.setAgentPanel(state, "gardien");
    S.setShellMode(state, "agent", "detail");
    render();
    rafraichirEtRendre();
  }

  /** `id` : `gardien.<nom>`, `controle.<id>` ou `trigger.<id>`. */
  async function agir(id, geste) {
    const fiche = (state.automates?.automates || []).find((a) => a.id === id);
    const agent = id.replace(/^trigger\./, "");
    if (geste === "jetons") {
      // Le panneau seulement : rien n'est appelé. Le fermer efface la valeur
      // d'un jeton tout juste émis, qui ne se montre qu'une fois.
      state.jetonsOuverts = state.jetonsOuverts === id ? "" : id;
      state.jetonNeuf = null;
      renderAgent();
      return;
    }
    if (geste === "exposer" && fiche?.agent) {
      // Rendre un agent appelable de l'extérieur engage autant que l'activer.
      const ok = confirmer(
        `Exposer « ${fiche.titre || agent} » comme outil ${fiche.outil || ""} ? ` +
          "Les clients de la passerelle pourront le lancer avec ses paramètres, dans son budget. " +
          "Il ne part que s’il est activé."
      );
      if (!ok) return;
    }
    state.automateEnCours = id;
    renderAgent();
    try {
      if (geste === "activer" && fiche?.agent && api.executerCommande) {
        // Un agent du Pilote s'active par la commande réservée : elle vérifie
        // aussi qu'il a un budget lisible avant de le laisser partir seul.
        await api.executerCommande("atelier_agent_activer", { agent });
      } else if ((geste === "exposer" || geste === "masquer") && fiche?.agent && api.executerCommande) {
        await api.executerCommande(geste === "exposer" ? "atelier_agent_exposer" : "atelier_agent_masquer", { agent });
      } else {
        await api.agirSurAutomate(id, geste);
      }
      S.setError(state, "");
      await rafraichir();
    } catch (err) {
      erreur(err);
    } finally {
      state.automateEnCours = "";
      renderAgent();
    }
  }

  /** Émet un jeton qui n'ouvre que cet agent ; sa valeur n'est gardée que pour l'afficher une fois. */
  async function emettreJeton(id, libelle, duree) {
    const texte = String(libelle || "").trim();
    if (!texte) {
      S.setError(state, "Un libellé est requis : il dit à qui le jeton est confié.");
      return renderAgent();
    }
    const agent = id.replace(/^trigger\./, "");
    state.automateEnCours = id;
    renderAgent();
    try {
      const corps = await api.executerCommande("atelier_agent_jeton_emettre", {
        agent,
        libelle: texte,
        duree_jours: Number(duree) || 30,
      });
      const r = corps?.resultat || {};
      state.jetonNeuf = { id, valeur: r.jeton || "", outil: r.outil || "", note: r.note || "" };
      S.setError(state, "");
      await rafraichir();
    } catch (err) {
      erreur(err);
    } finally {
      state.automateEnCours = "";
      renderAgent();
    }
  }

  /** Révoquer coupe ceux qui s'en servent : on le dit avant. */
  async function revoquerJeton(id, ident, libelle) {
    const ok = confirmer(
      `Révoquer le jeton « ${libelle || ident} » ? Ce qui s’en sert ne pourra plus lancer l’agent.`
    );
    if (!ok) return;
    const agent = id.replace(/^trigger\./, "");
    state.automateEnCours = id;
    renderAgent();
    try {
      await api.executerCommande("atelier_agent_jeton_revoquer", { agent, ident });
      S.setError(state, "");
      await rafraichir();
    } catch (err) {
      erreur(err);
    } finally {
      state.automateEnCours = "";
      renderAgent();
    }
  }

  /** Couper retire un filet : on le dit avant, en clair. */
  async function couper(id, nom) {
    const quoi = id.startsWith("gardien.") ? `le gardien ${String(nom).toLowerCase()}` : `« ${nom} »`;
    const ok = confirmer(
      `Couper ${quoi} ? Il ne vérifiera plus rien jusqu’à ce que vous le réactiviez.`
    );
    if (!ok) return;
    await agir(id, "couper");
  }

  /** Arrêter un agent lancé : ce qu'il a déjà fait reste. */
  async function arreter(id) {
    const ok = confirmer(
      "Arrêter cet agent ? Ce qu’il a déjà fait reste ; une réparation sur branche ne sera pas proposée."
    );
    if (!ok) return;
    state.lancementEnCours = id;
    renderAgent();
    try {
      await api.arreterLancement(id);
      S.setError(state, "");
      await rafraichir();
    } catch (err) {
      erreur(err);
    } finally {
      state.lancementEnCours = "";
      renderAgent();
    }
  }

  const ouvrirProposition = (id) => ctx.ouvrirProposition?.(id);
  const ouvrirConversation = (projet, id) => ctx.ouvrirConversation?.(projet, id);

  return {
    rafraichir,
    rafraichirEtRendre,
    choisirGardien,
    agir,
    emettreJeton,
    revoquerJeton,
    couper,
    arreter,
    ouvrirProposition,
    ouvrirConversation,
  };
}
