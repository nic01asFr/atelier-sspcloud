/**
 * « À traiter » : ce qui attend la personne, d'où que cela vienne.
 *
 * Quatre files existaient, sans vue commune : les propositions (« À valider »), les réponses que demandent
 * les compositions, les agents lancés qui attendent, et les autorisations d'un fil (qui restent dans leur
 * conversation, là où on les lit). Ce module ne garde que les règles : ce qui compte, et le nombre.
 */

import { attendLaPersonne } from "./executions.js";

/** Les trois parts de l'écran, dans l'ordre où on les lit. */
export const ONGLETS = [
  { id: "propositions", texte: "À valider" },
  { id: "reponses", texte: "Réponses attendues" },
  { id: "agents", texte: "Agents en attente" },
];

export const ONGLET_PAR_DEFAUT = "propositions";

export const estUnOnglet = (id) => ONGLETS.some((o) => o.id === id);

/**
 * Les exécutions qui attendent la PERSONNE : une question, une approbation, un pod qui demande une décision.
 * Un job, un agent ou une file de GPU se règlent seuls et ne comptent pas ; une attente que la personne a
 * choisi de laisser courir (« continuer d'attendre ») non plus.
 */
export function reponsesAttendues(runs, acquittees = {}) {
  return (Array.isArray(runs) ? runs : []).filter((r) => attendLaPersonne(r) && !acquittees?.[r.id]);
}

/** Les agents lancés par l'Atelier qui attendent la personne. */
export function lancementsEnAttente(lancements) {
  return (Array.isArray(lancements) ? lancements : []).filter((l) => l?.etat === "en_attente");
}

/** Les nombres de chaque onglet, et leur somme : celle du badge de la barre. */
export function comptesATraiter(state) {
  const at = state.aTraiter || {};
  const propositions = Math.max(0, Number(state.aValiderCompte) || 0);
  const reponses = reponsesAttendues(at.reponses, state.pauseAcquittees).length;
  const agents = lancementsEnAttente(at.agents).length;
  return { propositions, reponses, agents, total: propositions + reponses + agents };
}
