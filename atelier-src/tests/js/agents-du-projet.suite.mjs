// Les agents déclarés d'un projet : leur ligne dans l'arbre, leur carte sur la fiche, et la conversation qu'on ouvre avec eux.

import { berceau, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";
import * as S from "../../mcp_gateway/atelier/web/js/state.js";

const rangees = new Map();
globalThis.localStorage = {
  getItem: (k) => (rangees.has(k) ? rangees.get(k) : null),
  setItem: (k, v) => rangees.set(k, String(v)),
  removeItem: (k) => rangees.delete(k),
};

const base = "../../mcp_gateway/atelier/web/js/";
const { agentDe, champsDeLaDemande, cleDeLAgent, lignesDeLApercu, nomDeLAgent, rangerParAgent, resumeDeLAgent, titreSousLAgent } =
  await import(`${base}ui/agents-du-projet.js`);
const { createCodeTreeView } = await import(`${base}views/code-tree.js`);
const { construireFiche } = await import(`${base}ui/fiche-projet.js`);
const { createAgentsDuProjet } = await import(`${base}controllers/agents-du-projet.js`);

const RELECTEUR = {
  id: "agent-relecteur",
  nom: "Relecteur",
  description: "Relit les pages.",
  projet: "a",
  horaire: null,
  actif: false,
  parametres: {
    properties: {
      page: { type: "string", enum: ["accueil", "contact"] },
      passes: { type: "integer", minimum: 1, maximum: 5, default: 2 },
    },
    required: ["page"],
  },
};
const VEILLEUR = { id: "agent-veilleur", nom: "Veilleur", description: "", projet: "b", horaire: "0 8 * * *", actif: true };
const session = (id, plus = {}) => ({ session_id: id, slug: "a", kind: "code", title: id, state: "idle", turns: 1, ...plus });
const DE_L_AGENT = { lance_par: "agent:agent-relecteur" };

// ── Le rangement ─────────────────────────────────────────────────────────
{
  egal(agentDe(DE_L_AGENT), "agent-relecteur", "l'origine nomme l'agent");
  egal([agentDe({ lance_par: "conversation:x" }), agentDe({}), agentDe(null)], ["", "", ""], "un autre lancement n'est pas un agent déclaré");
  const r = rangerParAgent(
    [RELECTEUR, VEILLEUR],
    [session("s1"), session("s2", DE_L_AGENT), session("s3", { lance_par: "agent:agent-parti" })],
    "a",
  );
  egal(r.agents.map((a) => [a.id, a.declare, a.sessions.length]), [["agent-relecteur", true, 1], ["agent-parti", false, 1]], "l'agent du projet, puis celui qu'on a retiré");
  egal(r.conversations.map((s) => s.session_id), ["s1"], "le projet garde les siennes");
  egal(rangerParAgent(null, [session("s2", DE_L_AGENT)], "a").agents.length, 1, "sans lecture, les conversations restent rangées");
  egal(resumeDeLAgent({ ...VEILLEUR, actif: false, declare: true, sessions: [1, 2] }), "2 conversations · tous les jours à 08:00 · désactivé", "ce qu'on sait de lui");

  egal(nomDeLAgent([RELECTEUR], DE_L_AGENT), "Relecteur", "l'en-tête de la conversation dit avec qui l'on parle");
  egal([nomDeLAgent(null, DE_L_AGENT), nomDeLAgent([RELECTEUR], {})], ["agent-relecteur", ""], "à défaut son identifiant ; rien sans agent");

  const agent = r.agents[0];
  egal(titreSousLAgent({ title: "Revois l'accueil" }, agent), "Revois l'accueil", "une demande donne son titre");
  porte(titreSousLAgent({ title: "agent-relecteur", created_at: "2026-12-24T09:05:00" }, agent), "Mission du 24 d", "sinon, sa date : son nom est déjà écrit au-dessus");
}

{
  const { cronHuman } = await import(`${base}ui/horaire.js`);
  egal(cronHuman("0 0 31 2 *"), "À la demande", "un horaire qui n'arrive jamais ne se dit pas « tous les jours »");
}

// ── L'arbre ──────────────────────────────────────────────────────────────
const arbre = berceau();
arbre.id = "project-tree";
document.body.appendChild(arbre);
const state = S.createState();
state.meta = { ui: {} };
S.setView(state, "code");
state.projects = [
  { slug: "a", kind: "code", title: "Atlas", path: "/a" },
  { slug: "b", kind: "code", title: "Bati", path: "/b" },
];
state.expandedSlugs = new Set(["a"]);
const appels = [];
const vue = createCodeTreeView({
  state,
  render() {},
  writeQuery() {},
  actions: {
    ouvrirAgent: (id) => appels.push(`agent:${id}`),
    solliciterAgent: (a) => appels.push(`parler:${a.id}`),
    selectSession: (id) => appels.push(`session:${id}`),
  },
});
const dans = (classe) => arbre.querySelectorAll(classe);
// L'Assistant du projet a sa propre ligne, en tête : ce n'est pas une de ses conversations.
const conversations = () => dans(".session-btn").filter((b) => b.dataset.session);
{
  state.sessions = [session("s1"), session("s2", { ...DE_L_AGENT, attend_une_decision: true })];
  vue.renderProjectTree();
  egal(dans(".agent-block").length, 1, "une conversation d'agent suffit à montrer l'agent");
  S.setAgentsDeclares(state, [RELECTEUR, VEILLEUR]);
  vue.renderProjectTree();
  egal(dans(".agent-title").length, 1, "un seul agent sous le projet déplié");
  const titre = dans(".agent-title")[0];
  verifier(titre.querySelectorAll(".icone-agent").length === 1, "son icône le distingue d'une conversation");
  porte(titre.getAttribute("aria-label"), "Agent Relecteur", "et son libellé le dit aussi");
  porte(titre.getAttribute("aria-label"), "autorisation demandée", "replié, il dit qu'on l'attend");
  egal(conversations().map((b) => b.dataset.session), ["s1"], "ses conversations ne se mêlent pas à celles du projet");

  titre.click();
  dans(".agent-head")[0].querySelector(".project-new").click();
  egal(appels.splice(0), ["agent:agent-relecteur", "parler:agent-relecteur"], "le nom ouvre l'agent, le « + » lui parle");

  dans(".agent-head")[0].querySelector(".chevron").click();
  egal(conversations().map((b) => b.dataset.session), ["s2", "s1"], "déplié, il montre les siennes");
  verifier(!dans(".agent-title")[0].querySelector(".status-dot"), "la pastille passe alors sur la conversation");
  conversations()[0].click();
  egal(appels.splice(0), ["session:s2"], "une conversation d'avant se rouvre");
}
{
  const cle = cleDeLAgent("a", "agent-relecteur");
  state.expandedSlugs.delete(cle);
  state.sessionId = "s2";
  vue.renderProjectTree();
  verifier(state.expandedSlugs.has(cle), "ouvrir sa conversation le déplie");
  dans(".agent-head")[0].querySelector(".chevron").click();
  vue.renderProjectTree();
  verifier(!state.expandedSlugs.has(cle), "et il se laisse replier");
  state.sessionId = null;
}

// ── La fiche ─────────────────────────────────────────────────────────────
{
  const gestes = [];
  const fiche = (agents) =>
    construireFiche({
      projet: { slug: "a", title: "Atlas" },
      mode: null,
      connecteurs: null,
      creations: [],
      agents,
      actions: {
        nouvelle() {},
        services() {},
        solliciterAgent: (a) => gestes.push(`parler:${a.id}`),
        ouvrirAgent: (id) => gestes.push(`agent:${id}`),
        ouvrirConversation: (id) => gestes.push(`session:${id}`),
      },
    });
  const { agents } = rangerParAgent([RELECTEUR], [session("s9", DE_L_AGENT), session("s2", DE_L_AGENT)], "a");
  const f = fiche(agents);
  porte(texte(f), "Relit les pages.", "la carte dit son rôle");
  const boutons = f.querySelector(".fiche-agent-gestes").querySelectorAll("button");
  egal(boutons.map((b) => b.textContent), ["Nouvelle conversation", "Reprendre la dernière", "Réglages"], "de quoi commencer, ou suivre");
  for (const b of boutons) b.click();
  egal(gestes, ["parler:agent-relecteur", "session:s9", "agent:agent-relecteur"], "la dernière est la plus récente");
  porte(texte(fiche([])), "Aucun agent", "sans agent, on dit où en créer un");
  porte(texte(fiche(null)), "Non lus.", "non lu n'est pas « aucun »");
  nePorte(texte(fiche(undefined)), "Agents", "sans la donnée, pas de carte");
}

// ── Lui parler ───────────────────────────────────────────────────────────
{
  const champs = champsDeLaDemande(RELECTEUR);
  egal(champs.map((c) => [c.name, c.type, !!c.required, c.value || ""]), [
    ["demande", "textarea", false, ""],
    ["p_page", "select", true, ""],
    ["p_passes", "number", false, "2"],
  ], "la demande, puis ses paramètres");
  egal(champs[1].options.map((o) => o.value), ["", "accueil", "contact"], "un choix obligatoire ne se fait pas tout seul");

  const fenetres = [];
  const envois = [];
  const ctrl = createAgentsDuProjet({
    state,
    render() {},
    ouvrirConversation: async (id) => envois.push(["ouvrir", id]),
    ouvrirFenetre: (_s, f) => fenetres.push(f),
    apres: (f) => f(),
    api: {
      apercuDeCommande: async (nom, args) => {
        envois.push([nom, args]);
        return { confirmation: "jeton", apercu: { agent: "agent-relecteur", duree_s: 1200, consigne: "Relis.\n\nRevois l'accueil" } };
      },
      confirmerCommande: async (jeton) => {
        envois.push(["confirmer", jeton]);
        return { statut: "fait", resultat: { lancement: { conversation: "neuve" } } };
      },
    },
  });
  ctrl.solliciter(RELECTEUR);
  porte(fenetres[0].title, "Relecteur", "la fenêtre dit à qui l'on parle");
  await fenetres[0].onSubmit({ demande: "Revois l'accueil", p_page: "accueil", p_passes: "3" });
  egal(envois.splice(0), [[
    "atelier_agent_lancer",
    { agent: "agent-relecteur", valeurs: { page: "accueil", passes: 3 }, supervise: true, demande: "Revois l'accueil" },
  ]], "rien ne part : un aperçu seulement");
  porte(fenetres[1].fields.map((c) => c.label).join("\n"), "20 min", "l'aperçu dit la durée");
  porte(fenetres[1].fields.map((c) => c.label).join("\n"), "Revois l'accueil", "et ce qu'il recevra");
  await fenetres[1].onSubmit({});
  egal(envois, [["confirmer", "jeton"], ["ouvrir", "neuve"]], "au second « Oui », il part et sa conversation s'ouvre");
  verifier(!lignesDeLApercu({ consigne: "x" }, "a").some((l) => l.includes("NaN")), "sans durée, aucune ligne fausse");
}
{
  S.setAgentsDeclares(state, [RELECTEUR]);
  await createAgentsDuProjet({ state, render() {}, api: { agentsDeclares: async () => { throw new Error("503"); } } }).rafraichir();
  egal(state.agentsDeclares.length, 1, "wikichat muet : la liste garde ses agents");
}

arbre.remove();
bilan("agents-du-projet");
