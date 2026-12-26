/** Chargement catalogue partagé (projets, sessions, MCP). */

import * as api from "../api.js";
import * as S from "../state.js";
import { reprendreLeTour } from "../ui/reprise-du-tour.js";

export async function refreshProjects(state) {
  const projects = await api.listProjects(state.token, {
    includeArchived: !!state.montrerArchives,
  });
  S.setProjects(state, projects);
}

// Deux lectures lancées de suite reviennent parfois dans le désordre : la plus
// ancienne remettait « en réponse » une conversation qui venait de finir.
let lectures = 0;
let derniereLecture = 0;

export async function refreshSessions(state) {
  const rang = ++lectures;
  const sessions = await api.listSessions(state.token, {
    syncTitles: true,
    includeArchived: !!state.montrerArchives,
  });
  if (rang < derniereLecture) return;
  derniereLecture = rang;
  S.setSessions(state, sessions);
}

export async function refreshMcp(state) {
  const servers = await api.listMcpServers(state.token);
  S.setMcpServers(state, servers);
}

export async function refreshMcpOverview(state) {
  const overview = await api.getMcpOverview(state.token);
  S.setMcpOverview(state, overview);
  const personal = overview?.catalog?.personal || [];
  const map = {};
  for (const row of personal) {
    map[row.id] = {
      enabled: row.enabled !== false,
      command: row.config?.command,
      url: row.url || row.config?.url,
      transport: row.transport,
      state: row.state,
      online: row.online,
      tools: row.tools,
      error: row.error,
    };
  }
  S.setMcpServers(state, map);
}

/** Profils gateway (config agents pilote). */
export async function refreshAgentProfiles(state) {
  state.mcpProfiles = await api.getMcpProfiles(state.token);
}

export async function refreshPiloteOverview(state) {
  const overview = await api.getAgentOverview(state.token);
  S.setPiloteOverview(state, overview);
  if (
    state.selectedAgentId &&
    overview?.agents?.length &&
    !overview.agents.some((a) => a.id === state.selectedAgentId)
  ) {
    S.setSelectedAgentId(state, null);
  }
}

/**
 * Le fil d'une conversation, prêt à poser à l'écran (`S.poserLeFil`), et le
 * point exact où le flux en direct le continue (`curseur`).
 */
export async function lireLeFil(state, sessionId) {
  const lu = await api.getTranscript(state.token, sessionId);
  const enCours = !!lu.en_cours;
  const messages = api.messagesFromTranscript(lu.transcript || "", { enCours });
  // Une question déjà dans le fil ne se rajoute pas en fin : après un
  // rechargement pendant une attente, la même carte se montrait deux fois,
  // avec deux jeux de boutons.
  const connues = new Set();
  for (const m of messages) {
    for (const b of m.blocks || []) {
      if (b.type === "decision" && b.demande?.request_id) connues.add(b.demande.request_id);
    }
  }
  const restees = [];
  for (const carte of await questionsRestees(state, sessionId)) {
    const bloc = carte.blocks[0];
    if (bloc?.type === "perimees") {
      const neuves = bloc.demandes.filter((d) => !connues.has(d.request_id));
      if (neuves.length) restees.push({ ...carte, blocks: [{ ...bloc, demandes: neuves }] });
    } else if (!connues.has(bloc?.demande?.request_id)) {
      restees.push(carte);
    }
  }
  const fil = {
    messages: [...messages, ...restees],
    flux: null,
    curseur: lu.curseur ?? null,
    reluJusqua: lu.relu_jusqu_a || 0,
    lignes: api.lignesDuTranscript(lu.transcript),
    enFile: lu.file || [],
    ouvert: lu.ouvert || null,
  };
  return enCours ? { ...fil, ...reprendreLeTour(fil.messages, fil) } : fil;
}

let veilleDesSessions = null;

/**
 * Relit la liste des conversations à intervalle, tant que l'onglet est visible.
 *
 * La liste ne bougeait qu'à la suite d'un geste de cet onglet : un tour lancé
 * depuis VS Code, une autorisation demandée dans un autre fil, restaient
 * invisibles jusqu'au rechargement. Une lecture toutes les quinze secondes
 * suffit — c'est une liste, pas un flux.
 */
export function veillerLesSessions(state, render, intervalleMs = 15000) {
  if (veilleDesSessions) return;
  veilleDesSessions = setInterval(async () => {
    if (document.visibilityState !== "visible" || !state.token) return;
    try {
      await refreshSessions(state);
      // La liste des conversations ne se montre que dans l'écran des
      // conversations. Redessiner ailleurs refaisait la fiche ouverte toutes
      // les quinze secondes : un formulaire de composition perdait son focus
      // et sa recherche en pleine saisie.
      if (state.view === "code") render();
    } catch {
      /* la prochaine lecture fera foi */
    }
  }, intervalleMs);
}

/**
 * Les questions qu'un tour attend encore, retrouvées à l'ouverture.
 *
 * Sans cela, fermer l'onglet perdrait la question : le tour continuerait
 * d'attendre sur le pod, sans plus personne pour la voir. C'est très
 * exactement ce que « une décision en attente doit pouvoir le rester »
 * interdit.
 *
 * Une question dont le processus a disparu — service redémarré depuis — se
 * dit telle quelle : elle reste lisible, mais ce tour-là ne reprendra pas.
 */
async function questionsRestees(state, sessionId) {
  let liste;
  try {
    liste = await api.decisionsEnAttente(state.token, sessionId);
  } catch {
    return [];
  }
  const cartes = [];
  for (const d of liste?.vives || []) {
    cartes.push({ role: "system", blocks: [{ type: "decision", demande: d, etat: "en_attente" }] });
  }
  // Les demandes dont le tour a disparu : une seule ligne repliée, pas une
  // carte chacune avec des boutons qui ne servent plus (lot H).
  // Une question dont le tour s'est endormi en attendant (ou que le service
  // précédent a laissée) reste une vraie question : sa réponse relance
  // l'agent. Les plus anciennes seulement sont rangées, repliées.
  const reveillees = (liste?.orphelines || []).filter((d) => d.veille);
  for (const d of reveillees) {
    cartes.push({ role: "system", blocks: [{ type: "decision", demande: d, etat: "en_attente" }] });
  }
  const orphelines = (liste?.orphelines || []).filter((d) => !d.veille);
  if (orphelines.length) {
    cartes.push({ role: "system", blocks: [{ type: "perimees", demandes: orphelines }] });
  }
  return cartes;
}
