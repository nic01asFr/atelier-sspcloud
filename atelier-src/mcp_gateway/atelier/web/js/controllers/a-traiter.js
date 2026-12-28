/**
 * « À traiter » : lire ce qui attend la personne hors des propositions, y répondre sur place.
 *
 * Deux sources, lues ensemble et indépendamment : les exécutions de composition suspendues (dont on ne garde
 * que celles qui attendent la personne) et les agents lancés en attente. Une source en panne n'efface pas
 * l'autre ni sa dernière lecture : elle dit sa panne, et la lecture suivante retente.
 *
 * Une réponse se donne ici même : les gestes d'une exécution sont ceux du contrôleur des exécutions, relus
 * ensuite pour que la liste suive.
 */

import * as S from "../state.js";
import { estUnOnglet, reponsesAttendues, lancementsEnAttente } from "../ui/a-traiter.js";

const LIMITE_EXECUTIONS = 50;
const LIMITE_LANCEMENTS = 30;
// Les gestes après lesquels ce qui attend a pu changer.
const GESTES_QUI_CHANGENT_LA_LISTE = ["repondre", "annulerExecution", "relancerExecution", "libererLeDetenteur"];

/**
 * @param {object} ctx
 * @param {object} ctx.state
 * @param {object} ctx.api  listCompositionRuns, listerLancements
 * @param {object} ctx.executions  les gestes du contrôleur des exécutions
 * @param {Function} ctx.render
 * @param {Function} [ctx.renderBadge]
 * @param {(msg: string) => void} [ctx.logout]
 * @param {object} [ctx.propositions]  les gestes de la file des propositions
 * @param {object} [ctx.agents]  les gestes sur les agents lancés (arrêter, ouvrir)
 * @param {(vue: string) => void} [ctx.naviguer]
 * @param {(run: object) => void} [ctx.ouvrirComposition]
 */
export function createATraiterActions(ctx) {
  const { state, api, executions, render } = ctx;
  const renderBadge = ctx.renderBadge || (() => {});
  let veille = null;

  const nonAutorise = (err) => {
    if (err?.status === 401) {
      ctx.logout?.("Session expirée : saisissez à nouveau la clé.");
      return true;
    }
    return false;
  };

  /** Relit les deux sources. Rien n'est rangé si la clé est refusée. */
  async function rafraichir() {
    if (!state.token) return;
    const [runs, lancements] = await Promise.allSettled([
      api.listCompositionRuns(state.token, { status: "suspended", limit: LIMITE_EXECUTIONS }),
      api.listerLancements({ etat: "en_attente", limite: LIMITE_LANCEMENTS }),
    ]);
    for (const r of [runs, lancements]) {
      if (r.status === "rejected" && nonAutorise(r.reason)) return;
    }
    const partiel = { erreurs: { ...(state.aTraiter?.erreurs || {}) } };
    if (runs.status === "fulfilled") {
      partiel.reponses = reponsesAttendues(runs.value?.runs);
      partiel.erreurs.reponses = "";
    } else {
      partiel.erreurs.reponses = runs.reason?.message || String(runs.reason);
    }
    if (lancements.status === "fulfilled") {
      partiel.agents = lancementsEnAttente(lancements.value?.lancements);
      partiel.erreurs.agents = "";
    } else {
      partiel.erreurs.agents = lancements.reason?.message || String(lancements.reason);
    }
    S.patchATraiter(state, partiel);
    renderBadge();
    if (state.view === "a-valider") render();
  }

  function choisirOnglet(id) {
    if (!estUnOnglet(id)) return;
    S.patchATraiter(state, { onglet: id });
    render();
  }

  /** Aller à la composition dont l'exécution attend, pour la lire en entier. */
  function ouvrirLaComposition(run) {
    ctx.ouvrirComposition?.(run);
  }

  /** Les gestes d'une exécution, tels que l'écran les appelle ; la liste est relue après ceux qui la changent. */
  function gestesDExecution() {
    const gestes = {};
    for (const [nom, fn] of Object.entries(executions || {})) {
      if (typeof fn !== "function") continue;
      gestes[nom] = GESTES_QUI_CHANGENT_LA_LISTE.includes(nom)
        ? async (...a) => {
            const r = await fn(...a);
            await rafraichir();
            return r;
          }
        : fn;
    }
    // « Continuer d'attendre » retire la ligne du compte sans appeler le service : on redessine.
    const attendre = gestes.continuerAAttendre;
    if (attendre) {
      gestes.continuerAAttendre = (...a) => {
        attendre(...a);
        renderBadge();
        render();
      };
    }
    return gestes;
  }

  /** Arrêter un agent : relu ensuite, il n'attend plus. */
  function gestesDAgent() {
    const base = ctx.agents || {};
    return {
      ...base,
      arreter: async (id) => {
        await base.arreter?.(id);
        await rafraichir();
      },
    };
  }

  /** Tout ce que l'écran appelle, en un objet. */
  function actions() {
    return {
      propositions: ctx.propositions,
      choisirOnglet,
      rafraichir,
      executions: gestesDExecution(),
      ouvrirLaComposition,
      agents: gestesDAgent(),
    };
  }

  function veiller(intervalleMs = 30000) {
    if (veille) return;
    veille = setInterval(() => {
      if (globalThis.document?.visibilityState === "hidden" || !state.token) return;
      rafraichir();
    }, intervalleMs);
  }

  return { rafraichir, choisirOnglet, ouvrirLaComposition, actions, veiller };
}
