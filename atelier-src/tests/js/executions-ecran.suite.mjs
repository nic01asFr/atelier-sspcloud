// L'écran de bout en bout (vue, contrôleur, zone), l'API simulée : la fiche du service Compositions,
// la carte d'une approbation, un redessin qui ne doit pas arracher la saisie.

import { cliquer, installerDom, saisir, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

installerDom();

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const { createConnectorsView } = await import("../../mcp_gateway/atelier/web/js/views/connectors.js");
const { createConnectorActions } = await import("../../mcp_gateway/atelier/web/js/controllers/connectors.js");

const erreur = (status, message) => Object.assign(new Error(message), { status });
const attendre = () => new Promise((r) => setImmediate(r));

function monde({ sansVue = false } = {}) {
  document.body.children.length = 0;
  const corps = document.createElement("div");
  corps.id = "connectors-detail-body";
  document.body.appendChild(corps);

  const state = S.createState();
  state.token = "session";
  state.view = "connecteurs";
  state.compositions = [
    { id: "c1", name: "Veille du port", status: "production", steps: 3 },
    { id: "c2", name: "Carte H3", status: "tested", steps: 2 },
  ];
  const donnees = {
    runs: [],
    ouvert: null,
    gpu: { file: [], ressources: [] },
    reprise: null,
  };
  const appels = [];
  const api = {
    listCompositionRuns: async (_t, args) => {
      appels.push(["list", args]);
      return { runs: donnees.runs };
    },
    getCompositionRun: async (_t, id) => {
      appels.push(["get", id]);
      if (!donnees.ouvert || donnees.ouvert.id !== id) throw erreur(404, "exécution introuvable");
      return donnees.ouvert;
    },
    fileDuGpu: async () => donnees.gpu,
    reprendreExecution: async (_t, id, reponse) => {
      appels.push(["reprendre", id, reponse]);
      if (donnees.reprise instanceof Error) throw donnees.reprise;
      if (typeof donnees.reprise === "function") donnees.reprise();
      return { ok: true };
    },
    listCompositions: async () => ({ compositions: state.compositions }),
    mcpTools: async () => ({ services: [] }),
    getComposition: async (_t, id) => ({ id, input_schema: {} }),
  };
  const holder = {};
  const vue = createConnectorsView({ state, actions: holder });
  const ctrl = createConnectorActions({
    state,
    api,
    // La fiche d'une composition construit une liste par `innerHTML`, que ce DOM n'analyse pas : on n'y dessine rien.
    render: () => (sansVue ? undefined : vue.renderMcp()),
    renderMcp: () => (sansVue ? undefined : vue.renderMcp()),
    logout: () => {},
    openModal: () => {},
    confirm: () => true,
    apresLaFenetre: (fn) => fn(),
  });
  Object.assign(holder, ctrl);
  return { state, donnees, appels, ctrl, vue, corps };
}

const APPROBATION = {
  id: "a1", status: "suspended", composition_id: "c1", composition_name: "Veille du port", created_at: "2026-12-19 13:00:00",
  state: { suspension: { reason: "approval", step_id: "ok", message: "Publier la synthèse ?", reponse_par: "personne" } },
};
const boutons = (n) => n.querySelectorAll("button");
const bouton = (n, libelle) => boutons(n).find((b) => b.textContent === libelle);
const zone = () => document.getElementById("zone-executions");

// ── La fiche du service Compositions ───────────────────────────────────────

{
  const m = monde();
  m.state.selectedConnectorId = "atelier:compositions";
  m.state.connectorPanel = "detail";
  m.vue.renderMcp();
  verifier(!!zone(), "la fiche du service montre la zone des exécutions");
  porte(texte(zone()), "Lecture des exécutions…", "avant la lecture, elle le dit");

  m.donnees.runs = [APPROBATION, { id: "t1", status: "completed", composition_name: "Carte H3", created_at: "2026-12-19 12:00:00" }];
  await m.ctrl.chargerVueDEnsemble();
  const t = texte(zone());
  porte(t, "À vous de répondre", "le bandeau apparaît");
  porte(t, "Veille du port", "la vue d'ensemble nomme les compositions");
  porte(t, "Carte H3", "toutes");
  porte(t, "Le GPU est libre.", "et la file du GPU est lue");
  egal(zone().querySelectorAll("select").length, 2, "avec ses deux filtres");
  verifier(m.appels.some((a) => a[0] === "list" && a[1].limit === 30), "la liste de la vue d'ensemble est demandée avec sa limite");
}

// ── Répondre à une approbation, de la liste à la réponse ───────────────────

{
  const m = monde();
  m.state.selectedConnectorId = "atelier:compositions";
  m.state.connectorPanel = "detail";
  m.donnees.runs = [APPROBATION];
  m.donnees.ouvert = { ...APPROBATION, events: [], progression: { etape_courante: "ok", etapes_faites: 1, etapes_total: 2, ecoule_s: 12 } };
  m.vue.renderMcp();
  await m.ctrl.chargerVueDEnsemble();

  cliquer(bouton(zone(), "Répondre"));
  await attendre();
  verifier(!!zone().querySelectorAll("textarea").find((t) => t.name === "motif"), "« Répondre » ouvre la carte de l'approbation");
  porte(texte(zone()), "Refuser arrête l'exécution", "avec son avertissement");

  // Le serveur refuse : l'erreur s'affiche, la carte reste.
  m.donnees.reprise = erreur(400, "Réponse approval doit contenir approved (bool)");
  cliquer(bouton(zone(), "Accepter"));
  await attendre();
  porte(texte(zone()), "Réponse approval doit contenir approved (bool)", "le refus du serveur est affiché");
  verifier(!!bouton(zone(), "Accepter"), "la carte n'est pas fermée");
  egal(m.state.error, "", "sans bannière");

  // Elle part, l'exécution est finie à la relecture.
  m.donnees.reprise = () => {
    m.donnees.ouvert = { ...m.donnees.ouvert, status: "completed", state: {} };
    m.donnees.runs = [{ ...APPROBATION, status: "completed", state: {} }];
  };
  cliquer(bouton(zone(), "Accepter"));
  await attendre();
  egal(m.appels.filter((a) => a[0] === "reprendre").map((a) => a[2]), [{ approved: true }, { approved: true }], "la réponse part sous sa forme");
  nePorte(texte(zone()), "Accepter", "la carte disparaît quand l'exécution n'attend plus");
  nePorte(texte(zone()), "À vous de répondre", "et le bandeau avec elle");
}

// ── Une relecture ne doit pas arracher la saisie ───────────────────────────

{
  const m = monde();
  m.state.selectedConnectorId = "atelier:compositions";
  m.state.connectorPanel = "detail";
  m.donnees.runs = [APPROBATION];
  m.donnees.ouvert = { ...APPROBATION, events: [] };
  m.vue.renderMcp();
  await m.ctrl.chargerVueDEnsemble();
  await m.ctrl.ouvrirExecution("a1");

  const motif = () => zone().querySelectorAll("textarea").find((t) => t.name === "motif");
  const avant = motif();
  saisir(avant, "pas encore envoyé");
  avant.focus();
  avant.selectionStart = 4;
  avant.selectionEnd = 9;
  const veille = document.getElementById("veille-executions");

  // Une autre exécution se termine : la liste change, donc l'écran se redessine.
  m.donnees.runs = [APPROBATION, { id: "t9", status: "completed", composition_name: "Carte H3", created_at: "2026-12-19 12:30:00" }];
  await m.ctrl.lireLesExecutions();
  const apres = motif();
  verifier(apres !== avant, "la carte a bien été reconstruite");
  egal(apres.value, "pas encore envoyé", "la saisie est conservée");
  verifier(document.actif === apres, "le focus est resté dans le champ");
  egal([apres.selectionStart, apres.selectionEnd], [4, 9], "la sélection aussi");
  verifier(document.getElementById("veille-executions") === veille, "l'état de la veille n'est pas recréé");
  porte(texte(zone()), "Carte H3", "et la nouvelle ligne est là");

  // Même lecture, mêmes données : rien n'est redessiné.
  const memeCarte = motif();
  await m.ctrl.lireLesExecutions();
  verifier(motif() === memeCarte, "des données identiques ne redessinent rien");
}

// ── Une liste qu'on choisit ne se referme pas sous les doigts ───────────────

{
  const m = monde();
  m.state.selectedConnectorId = "atelier:compositions";
  m.state.connectorPanel = "detail";
  m.donnees.runs = [];
  m.vue.renderMcp();
  await m.ctrl.chargerVueDEnsemble();
  const statut = () => zone().querySelectorAll("select")[0];
  const avant = statut();
  avant.focus();
  m.donnees.runs = [{ id: "n1", status: "completed", composition_name: "Phare nord", created_at: "2026-12-19 12:30:00" }];
  await m.ctrl.lireLesExecutions();
  verifier(statut() === avant, "tant que la liste a le focus, rien n'est redessiné");
  nePorte(texte(zone()), "Phare nord", "la ligne nouvelle attend");
  avant.blur();
  await m.ctrl.lireLesExecutions();
  porte(texte(zone()), "Phare nord", "elle paraît dès que la liste est lâchée");
}

// ── La fiche d'une composition ─────────────────────────────────────────────

{
  const m = monde({ sansVue: true });
  m.donnees.runs = [{ id: "t1", status: "completed", composition_id: "c1", created_at: "2026-12-19 12:00:00" }];
  await m.ctrl.selectComposition("c1");
  egal(m.state.compositionRuns.map((r) => r.id), ["t1"], "la composition ouverte range ses exécutions");
  verifier(m.appels.some((a) => a[0] === "list" && a[1].composition_id === "c1" && a[1].limit === 15), "ses exécutions sont celles de la composition");
  const portee = m.ctrl.porteeDesExecutions();
  egal(portee, { type: "composition", id: "c1" }, "la veille sait quoi relire");
}

bilan("executions-ecran");
