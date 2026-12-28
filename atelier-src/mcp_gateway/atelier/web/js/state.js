import { messagePourUtilisateur } from "./ui/messages-erreur.js";
import { appliquerLesVerdicts, idDeLOutil, rattacherLeVerdict } from "./ui/verdict-decision.js";
/** État applicatif pur — pas de fetch, pas de DOM. */

// L'ancien emplacement de la clé propriétaire. On ne l'écrit plus jamais : le
// script de n'importe quelle page servie dans l'origine de l'Atelier la lisait
// là. On ne le lit plus que pour migrer — échanger la clé contre le cookie de
// session, puis l'effacer (voir `api.migrerAncienneCle`).
const KEY_OWNER_ANCIENNE = "atelier.ownerKey";
const KEY_EXPANDED = "atelier.expandedSlugs";

// Ce que vaut `state.token` quand l'interface est connectée. Ce n'est plus la
// clé : la session vit dans un cookie `HttpOnly` que ce script ne voit pas.
// Le champ garde son nom pour ne pas changer les cent appels qui le passent.
export const SESSION_OUVERTE = "session";

/** La clé laissée par une version précédente de l'interface, s'il en reste une. */
export function lireAncienneCle() {
  try {
    return localStorage.getItem(KEY_OWNER_ANCIENNE) || "";
  } catch {
    return "";
  }
}

export function oublierAncienneCle() {
  try {
    localStorage.removeItem(KEY_OWNER_ANCIENNE);
  } catch {
    /* stockage indisponible : rien à effacer */
  }
}

export function loadExpandedSlugs() {
  try {
    const raw = localStorage.getItem(KEY_EXPANDED);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export function saveExpandedSlugs(slugs) {
  localStorage.setItem(KEY_EXPANDED, JSON.stringify(slugs));
}

/** Vues shell Atelier — alignées avec atelier-wikichat-alignment.md */
export const VIEWS = ["code", "assistant", "connecteurs", "agent", "a-valider", "journal", "memoire", "reglages"];

export function normalizeView(view) {
  const v = (view || "").trim().toLowerCase();
  return VIEWS.includes(v) ? v : "code";
}

export function createState() {
  return {
    // Montrer ce qui a été rangé : éteint par défaut, comme un tiroir fermé.
    montrerArchives: false,
    // Vide tant que la session n'est pas confirmée par le service (au
    // démarrage, `enterHub` le vérifie par le cookie) ; `SESSION_OUVERTE` ensuite.
    token: "",
    view: "code",
    // `projets` ou `assistant` : quel fil l'écran de conversation montre.
    espace: "projets",
    slug: "",
    sessionId: null,
    // Le répertoire des Assistants : ce qu'on y cherche, et ce qu'il a répondu (`null` : rien de cherché).
    repertoire: { texte: "", enCours: false, fiches: null, erreur: "", avertissement: "" },
    projects: [],
    sessions: [],
    /** La fiche lue à l'ouverture : elle complète la liste quand la conversation est rangée. */
    sessionLue: null,
    expandedSlugs: new Set(loadExpandedSlugs()),
    messages: [],
    // La conversation dont le fil est en cours de lecture : le fil montre un
    // squelette plutôt que « aucun message » tant que le transcrit n'est pas là.
    chargementFil: null,
    // Ce qu'on a écrit pendant qu'un tour travaillait : déposé côté service,
    // pas encore parti. On le garde ici pour le montrer, et pour pouvoir le
    // retirer tant qu'il n'a pas quitté la file.
    enFile: [],
    // Le fil affiché, tel qu'on l'a lu : d'où le suivre en direct (`poserLeFil`).
    fil: null,
    // La conversation dont on vient de demander l'arrêt, jusqu'à ce qu'il soit fait.
    arretDemande: null,
    // Les demandes tranchées ici, avant que le service l'ait confirmé.
    tranchees: {},
    // Ce que la page Connecteurs est en train de faire. Ajouter un service
    // suppose de le joindre et de lui demander ses outils : c'est long, et
    // rien ne le disait — on ne savait pas s'il était analysé ou ignoré.
    mcpTravail: "",
    mcpServers: {},
    mcpOverview: null,
    mcpProfiles: null,
    // L'ajout guidé d'un connecteur : la façon choisie et ce qui est saisi.
    ajoutConnecteur: { mode: "adresse", erreur: "", valeurs: { nom: "", url: "", jeton: "", description: "", commande: "", args: "", json: "" } },
    // La page des profils d'outils : formulaire en cours, travail, erreur, indisponibilité.
    profilsOutils: { edition: null, erreur: "", travail: "", indisponible: "" },
    piloteOverview: null,
    // Les agents déclarés sur un projet (`GET /v1/agent/declares`) ; `null` tant qu'on ne les a pas lus.
    agentsDeclares: null,
    selectedAgentId: null,
    // Les gardiens, un agent chacun (`GET /v1/gardiens`), et toutes les
    // tâches automatiques dans une liste (`GET /v1/automates`).
    gardiens: null,
    automates: null,
    selectedGardienId: null,
    // Un geste en cours sur un gardien ou une tâche : son id, pour griser.
    automateEnCours: "",
    // Les agents lancés par l'Atelier (`GET /v1/lancements`), et celui
    // qu'on est en train d'arrêter.
    lancements: null,
    lancementEnCours: "",
    // Ce que vaut le dernier changement de mode : `{sessionId, note}`.
    modeProcessus: null,
    // La file « À valider » : une seule, pour tout ce qui attend la personne.
    aValider: {
      statut: "en_attente",
      propositions: [],
      note: "",
      charge: false,
      ouverte: null,
      motifs: {},
      completes: {},
      enCours: "",
      erreur: "",
    },
    // Le nombre de propositions en attente, pour le badge de la navigation.
    aValiderCompte: 0,
    // « À traiter » : ce qui attend la personne hors des propositions. `reponses` : les exécutions de
    // composition qui attendent sa réponse ; `agents` : les agents lancés qui l'attendent ; `null` tant
    // qu'on ne les a pas lus. `erreurs` : ce que chaque lecture a répondu de pire.
    aTraiter: { onglet: "propositions", reponses: null, agents: null, erreurs: { reponses: "", agents: "" } },
    // Le journal unique, lu en langage humain.
    journal: {
      filtres: { projet: "", acteur: "", source: "" },
      evenements: [],
      charge: false,
      erreur: "",
    },
    selectedConnectorId: null,
    // Conversation neuve en cours de redaction :
    //   null   = aucune, la liste est a l'ecran
    //   ""     = nouvelle conversation, projet cree a l'envoi
    //   "slug" = nouvelle conversation dans ce projet
    pendingProjectSlug: null,
    // Projet dont le nom est en cours d'edition dans la liste laterale.
    editingProjectSlug: null,
    // Conversation dont le titre est en cours d'edition.
    editingSessionId: null,
    // Fil de l'agent ouvert : { agentId, turns, note, sessionId, at }
    agentTranscript: null,
    agentTranscriptBusy: false,
    connectorPanel: "home",
    // Brouillon du builder de compositions : nom, description, étapes.
    compositionDraft: null,
    // Résultat de la dernière exécution lancée depuis l'écran : on lançait
    // sans rien montrer d'autre qu'un mot d'état.
    compositionRun: null,
    // Le refus d'une reconfirmation de variante : `{id, message, problemes}`, ou null.
    reconfirmation: null,
    // Les exécutions de la composition ouverte (null tant qu'on les lit), et celle dont on lit la chronologie.
    compositionRuns: null,
    compositionRunOuvert: null,
    // Lot 5 : vérification du brouillon, résultats d'essai par étape, vue d'ensemble des exécutions.
    compositionVerification: null,
    compositionEchantillons: {},
    executionsGlobales: null,
    executionsFiltre: { status: "", composition_id: "" },
    fileDuGpu: null,
    veilleExecutions: { lue_a: null, erreur: "", active: false },
    // Ce que la personne a saisi dans une carte de pause sans l'envoyer, par exécution : une relecture de
    // l'écran ne doit jamais l'effacer. Les erreurs rendues par le serveur, les envois en cours et les
    // attentes acceptées (« continuer d'attendre ») se rangent de la même façon.
    pauseSaisies: {},
    pauseErreurs: {},
    pauseEnvoi: {},
    pauseAcquittees: {},
    // Composition ouverte dans l'onglet Connecteurs.
    compositions: [],
    // Les clients distants branchés sur cet Atelier (Claude et consorts).
    clientsDistants: [],
    delegationAConfirmer: "",
    // Demander ou executer : la table par defaut, et les lectures declarees.
    autorisations: { reglages: {}, lectures: {} },
    toolsByService: [],
    selectedCompositionId: null,
    /** @type {"home" | "create" | "detail"} */
    agentPanel: "home",
    agentTab: "discussion",
    agentCreateForm: null,
    agentCreateBusy: false,
    agentCreateError: "",
    modelsCatalog: null,
    /** @type {Record<string, "list" | "detail">} */
    shellModeByView: {
      code: "list",
      assistant: "list",
      connecteurs: "detail",
      agent: "detail",
      "a-valider": "detail",
      journal: "detail",
      memoire: "detail",
    },
    sessionMcp: null,
    meta: {
      vscode_url: null,
      projects_root: "",
      assistant_slug: "wikichat-memory",
    },
    composerAttachments: [],
    busy: false,
    mcpOverlayBusy: false,
    error: "",
    contextMenu: null,
    modal: null,
  };
}

export function setMeta(state, meta) {
  state.meta = meta || {
    vscode_url: null,
    projects_root: "",
    assistant_slug: "wikichat-memory",
  };
}

/** Connecté ou non. Rien n'est écrit dans le navigateur : la session est un cookie. */
export function setToken(state, token) {
  state.token = token ? SESSION_OUVERTE : "";
}

export function setError(state, msg) {
  // Dite en français, avec quoi faire : les erreurs arrivent brutes de partout.
  state.error = messagePourUtilisateur(msg);
}

export function setBusy(state, busy) {
  state.busy = !!busy;
  if (!busy) state.arretDemande = null;
  state.sessions = accorderLaFiche(state, state.sessions);
}

/**
 * La conversation affichée est suivie en direct : son flux dit si l'agent y
 * travaille, et le dit avant la liste, relue de temps en temps. La liste s'y
 * accorde, pour que le bouton, l'arbre et l'en-tête ne se contredisent pas.
 */
function accorderLaFiche(state, sessions) {
  const suivie = state.fil?.sessionId;
  if (!suivie || suivie !== state.sessionId) return sessions;
  return (sessions || []).map((s) => {
    if (s.session_id !== suivie || (s.state === "running") === !!state.busy) return s;
    return { ...s, state: state.busy ? "running" : "idle" };
  });
}

export function setMcpOverlayBusy(state, busy) {
  state.mcpOverlayBusy = !!busy;
}

/**
 * L'Assistant est un fil de conversation comme ceux des projets : il en
 * emprunte l'écran (fil, composeur, panneau), et `state.view` y vaut `code`.
 * Ce qui le distingue est l'espace : `assistant` ou `projets`. L'adresse, elle,
 * dit `?view=assistant` (voir `core/router.js` et `views/assistant.js`).
 */
export const ESPACE_ASSISTANT = "assistant";
export const ESPACE_PROJETS = "projets";

export function setView(state, view) {
  const v = normalizeView(view);
  const avant = state.espace || ESPACE_PROJETS;
  if (v === "assistant") {
    state.view = "code";
    state.espace = ESPACE_ASSISTANT;
  } else {
    if (v === "code") state.espace = ESPACE_PROJETS;
    state.view = v;
  }
  if (state.view === "code" && state.espace !== avant) {
    // Passer des projets à l'Assistant (ou l'inverse) ne garde pas le fil de
    // l'autre espace : il n'y a pas sa place.
    // Par `setSessionId` : « occupé » est celui de la conversation affichée.
    // Le laisser tel quel rendait l'Assistant muet (champ désactivé, « Arrêter »
    // affiché) quand on y passait pendant un tour d'une conversation de projet.
    setSessionId(state, null);
    state.messages = [];
    state.pendingProjectSlug = null;
    oublierLesChoixConnecteurs(state);
  }
}

export function estAssistant(state) {
  return state.view === "code" && state.espace === ESPACE_ASSISTANT;
}

/** La vue telle que la navigation la montre : `assistant` pour le fil de l'Assistant. */
export function vueAffichee(state) {
  return estAssistant(state) ? "assistant" : state.view;
}

/** Les conversations de l'Assistant, les plus récentes d'abord (le service les trie). */
export function assistantSessions(state) {
  return (state.sessions || []).filter(
    (s) => !isCodeSession(s, state) && (state.montrerArchives || s.state !== "archived")
  );
}

/**
 * La vue d'arrivée : celle de l'adresse, sinon l'Assistant si la personne a
 * choisi « Ouvrir l'Atelier sur l'Assistant » (désactivé par défaut, A-3).
 */
export function vueDArrivee(recherche, meta) {
  const q = new URLSearchParams(recherche || "");
  if (q.get("view") || q.get("session") || q.get("slug")) return normalizeView(q.get("view"));
  return meta?.ui?.accueil_assistant === true ? "assistant" : "code";
}

export function setSlug(state, slug) {
  state.slug = (slug || "").trim();
}

export function setModal(state, modal) {
  state.modal = modal || null;
}

export function assistantSlug(state) {
  return (state.meta?.assistant_slug || "wikichat-memory").trim();
}

export function isAssistantProject(project, state) {
  if (!project) return false;
  return project.kind === "assistant" || project.slug === assistantSlug(state);
}

export function isCodeProject(project, state) {
  return project && !isAssistantProject(project, state);
}

export function codeProjects(state) {
  return state.projects.filter((p) => isCodeProject(p, state));
}

export function isCodeSession(session, state) {
  if (!session) return false;
  if (session.kind === "assistant") return false;
  if (session.kind === "code") return true;
  return session.slug !== assistantSlug(state);
}

export function codeSessions(state) {
  return state.sessions.filter(
    (s) =>
      isCodeSession(s, state) &&
      (state.montrerArchives || s.state !== "archived") &&
      // L'Assistant du projet a sa propre ligne ; ses conversations rangées se retrouvent avec les autres.
      !(estDUnAssistantDeProjet(s) && s.state !== "archived")
  );
}

// ── L'Assistant d'un projet (`assistant_projet.py`) ─────────────────────────

export function estDUnAssistantDeProjet(session) {
  return session?.kind === "assistant_projet";
}

/** Les Assistants de projet ouverts : une conversation active par projet, au plus. */
export function assistantsDeProjet(state) {
  return (state.sessions || []).filter((s) => estDUnAssistantDeProjet(s) && s.state !== "archived");
}

/** La conversation active de l'Assistant de ce projet, ou `null` s'il n'est pas ouvert. */
export function assistantDuProjet(state, slug) {
  return assistantsDeProjet(state).find((s) => s.slug === slug) || null;
}

/** « Assistant Reconstitution » : le nom qui se lit et se dit, d'après le titre du projet. */
export function nomDeLAssistantDuProjet(state, slug) {
  const projet = (state.projects || []).find((p) => p.slug === slug);
  return `Assistant ${projet?.title || slug}`;
}

const sansAccents = (texte) =>
  String(texte || "")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase();

/** Les projets non rangés dont le nom contient ce texte, sans tenir compte des accents ; cinq au plus. */
export function projetsParLeNom(state, texte) {
  const cherche = sansAccents(texte).trim();
  if (!cherche) return [];
  return codeProjects(state)
    .filter((p) => !p.archived && sansAccents(p.title || p.slug).includes(cherche))
    .slice(0, 5);
}

/** Sa conversation, si c'est elle qu'on regarde. */
export function assistantDeProjetOuvert(state) {
  if (state.view !== "code" || !state.sessionId) return null;
  const s = (state.sessions || []).find((x) => x.session_id === state.sessionId);
  return estDUnAssistantDeProjet(s) ? s : null;
}

/** C'est un Assistant qui parle dans le fil affiché : le général, ou celui d'un projet. */
export function parleALAssistant(state) {
  return estAssistant(state) || !!assistantDeProjetOuvert(state);
}

/**
 * La vue où montrer cette conversation. Celle d'un Assistant de projet s'ouvre là d'où on la demande :
 * son projet, ou la vue Assistant. Changer de colonne au passage ferait perdre la liste qu'on lisait.
 */
export function espaceDeLaConversation(state, session) {
  if (estDUnAssistantDeProjet(session)) return estAssistant(state) ? "assistant" : "code";
  return isCodeSession(session, state) ? "code" : "assistant";
}

/** Montrer, ou non, ce qui a été rangé — projets comme conversations. */
export function setMontrerArchives(state, montrer) {
  state.montrerArchives = !!montrer;
}

export function setProjects(state, projects) {
  state.projects = projects || [];
}

/**
 * La liste du service, plus la conversation ouverte si elle n'y est pas : rangée, elle n'est pas rendue, et
 * l'écran ne saurait plus à qui il parle. Les colonnes l'écartent d'elles-mêmes, parce qu'elle est dite rangée.
 */
export function setSessions(state, sessions) {
  const liste = sessions || [];
  const lue = state.sessionLue;
  const manque = lue && lue.session_id === state.sessionId && !liste.some((s) => s.session_id === lue.session_id);
  state.sessions = accorderLaFiche(state, manque ? [...liste, { ...lue, state: "archived" }] : liste);
}

/** La fiche de la conversation qu'on vient d'ouvrir, telle que le service l'a rendue. */
export function garderLaConversationLue(state, rec) {
  state.sessionLue = rec || null;
  const connue = (state.sessions || []).some((s) => s.session_id === rec?.session_id);
  if (rec && !connue) state.sessions = accorderLaFiche(state, [...(state.sessions || []), rec]);
}

export function setMcpServers(state, servers) {
  state.mcpServers = servers || {};
}

export function setMcpOverview(state, overview) {
  state.mcpOverview = overview;
}

export function setPiloteOverview(state, overview) {
  state.piloteOverview = overview;
}

export function setAgentsDeclares(state, agents) {
  state.agentsDeclares = Array.isArray(agents) ? agents : null;
}

export function setSelectedAgentId(state, id) {
  state.selectedAgentId = id || null;
}

export function setGardiens(state, vue) {
  state.gardiens = vue || null;
}

export function setAutomates(state, liste) {
  state.automates = liste || null;
}

export function setSelectedGardienId(state, id) {
  state.selectedGardienId = id || null;
}

/** Fusionne dans l'état de l'écran « À valider ». */
export function patchAValider(state, partiel) {
  state.aValider = { ...state.aValider, ...(partiel || {}) };
}

export function patchATraiter(state, partiel) {
  state.aTraiter = { ...state.aTraiter, ...(partiel || {}) };
}

export function setAValiderCompte(state, n) {
  state.aValiderCompte = Math.max(0, Number(n) || 0);
}

export function patchJournal(state, partiel) {
  state.journal = { ...state.journal, ...(partiel || {}) };
}

export function setAgentPanel(state, panel) {
  const p = (panel || "").toLowerCase();
  state.agentPanel = ["home", "create", "detail", "gardien"].includes(p) ? p : "home";
}

export function setAgentCreateForm(state, form) {
  state.agentCreateForm = form || null;
}

export function setAgentCreateBusy(state, busy) {
  state.agentCreateBusy = !!busy;
}

export function setAgentCreateError(state, msg) {
  state.agentCreateError = msg || "";
}

export function setModelsCatalog(state, catalog) {
  state.modelsCatalog = catalog || null;
}

export function setSelectedConnectorId(state, id) {
  state.selectedConnectorId = id || null;
}

export function setToolsByService(state, services) {
  state.toolsByService = Array.isArray(services) ? services : [];
}

export function setCompositions(state, liste) {
  state.compositions = Array.isArray(liste) ? liste : [];
}

export function setClientsDistants(state, liste) {
  state.clientsDistants = Array.isArray(liste) ? liste : [];
}

export function setSelectedCompositionId(state, id) {
  state.selectedCompositionId = id || null;
}

/** Le refus du serveur à « Reconfirmer » : le message et ce qui ne s'accorde plus. */
export function setReconfirmation(state, refus) {
  state.reconfirmation = refus || null;
}

export function setCompositionRun(state, run) {
  state.compositionRun = run;
}

export function setCompositionRuns(state, runs) {
  state.compositionRuns = Array.isArray(runs) ? runs : null;
}

export function setCompositionRunOuvert(state, run) {
  state.compositionRunOuvert = run || null;
}

export function setCompositionDraft(state, draft) {
  state.compositionDraft = draft;
}

/** Le verdict du serveur sur le brouillon : `{ok, errors}`, ou null tant qu'il n'a pas répondu. */
export function setCompositionVerification(state, verdict) {
  state.compositionVerification = verdict || null;
}

/** Ce que chaque étape a réellement rendu à l'essai, par identifiant d'étape. */
export function setCompositionEchantillons(state, echantillons) {
  state.compositionEchantillons = echantillons && typeof echantillons === "object" ? echantillons : {};
}

export function setExecutionsGlobales(state, runs) {
  state.executionsGlobales = Array.isArray(runs) ? runs : null;
}

export function setExecutionsFiltre(state, filtre) {
  state.executionsFiltre = { status: "", composition_id: "", ...(filtre || {}) };
}

export function setFileDuGpu(state, file) {
  state.fileDuGpu = file || null;
}

/** La veille de l'écran : quand la dernière lecture a réussi, et la dernière erreur. */
export function setVeilleExecutions(state, veille) {
  state.veilleExecutions = { lue_a: null, erreur: "", active: false, ...(veille || {}) };
}

/** Retient la saisie d'un champ d'une carte de pause, pour qu'un redessin la restitue. */
export function setPauseSaisie(state, runId, champ, valeur) {
  state.pauseSaisies = { ...state.pauseSaisies, [runId]: { ...(state.pauseSaisies[runId] || {}), [champ]: valeur } };
}

/** Oublie la saisie d'une exécution : elle est partie, ou n'a plus lieu d'être. */
export function viderPauseSaisies(state, runId) {
  const { [runId]: _oubliee, ...reste } = state.pauseSaisies;
  state.pauseSaisies = reste;
}

/** Le message que le serveur a rendu en refusant une réponse ; vide pour l'effacer. */
export function setPauseErreur(state, runId, message) {
  const reste = { ...state.pauseErreurs };
  if (message) reste[runId] = message;
  else delete reste[runId];
  state.pauseErreurs = reste;
}

export function setPauseEnvoi(state, runId, enCours) {
  const reste = { ...state.pauseEnvoi };
  if (enCours) reste[runId] = true;
  else delete reste[runId];
  state.pauseEnvoi = reste;
}

/** « Continuer d'attendre » : la personne a vu l'attente et la laisse courir. */
export function acquitterPause(state, runId) {
  state.pauseAcquittees = { ...state.pauseAcquittees, [runId]: true };
}

export function setConnectorPanel(state, panel) {
  const p = (panel || "").toLowerCase();
  state.connectorPanel = ["home", "new", "detail", "composer"].includes(p)
    ? p
    : "home";
}

export function setAgentTab(state, tab) {
  const t = (tab || "").toLowerCase();
  state.agentTab = ["discussion", "queue", "settings"].includes(t)
    ? t
    : "discussion";
}

export function getShellMode(state, view) {
  const v = normalizeView(view || state.view);
  return state.shellModeByView[v] || "list";
}

export function setShellMode(state, view, mode) {
  const v = normalizeView(view || state.view);
  state.shellModeByView[v] = mode === "detail" ? "detail" : "list";
}

/** Sync list/detail from selection for the current view. */
export function syncShellModeFromSelection(state) {
  if (state.view === "code") {
    const enPanneau = !!state.sessionId || state.pendingProjectSlug != null || !!state.ficheProjet;
    setShellMode(state, "code", enPanneau ? "detail" : "list");
  } else if (state.view === "agent") {
    if (
      state.agentPanel === "create" ||
      state.agentPanel === "detail" ||
      state.agentPanel === "gardien"
    ) {
      setShellMode(state, "agent", "detail");
    } else if (state.selectedAgentId) {
      setShellMode(state, "agent", "detail");
    }
  } else if (state.view === "connecteurs") {
    if (
      state.selectedConnectorId ||
      state.connectorPanel === "new" ||
      state.connectorPanel === "composer"
    ) {
      setShellMode(state, "connecteurs", "detail");
    }
  } else if (state.view === "assistant") {
    setShellMode(state, "assistant", state.sessionId ? "detail" : "list");
  }
}

export function setSessionId(state, id) {
  const change = (id || null) !== (state.sessionId || null);
  state.sessionId = id || null;
  if (!id) state.sessionMcp = null;
  // Une conversation ouverte prend la place de la fiche du projet.
  if (id) state.ficheProjet = null;
  if (change) {
    // « Occupé » est l'état de la conversation affichée, pas de l'écran : le
    // flux d'une autre ne la rend pas occupée, et ce qui attendait dans la
    // file de l'une ne s'affiche pas dans l'autre.
    state.busy = false;
    state.enFile = [];
    state.fil = null;
    state.arretDemande = null;
  }
}

export function setSessionMcp(state, data) {
  state.sessionMcp = data || null;
}

export function setMessages(state, messages) {
  // Les verdicts déjà rendus se remettent sur les outils : le journal ne les dit pas.
  state.messages = appliquerLesVerdicts(messages || [], state.verdicts);
}

/**
 * Une demande tranchée : sa carte se retire et son verdict rejoint la ligne de
 * l'outil, puis se retient pour les relectures du journal. Vrai si le fil a changé.
 */
/** Un choix de connecteur fait avant le premier message : il attend la conversation. */
export function noterChoixConnecteur(state, id, active) {
  state.mcpEnAttente = { ...(state.mcpEnAttente || {}), [id]: !!active };
}

/** Les choix attendent d'être posés ou d'être oubliés (autre espace, autre projet). */
export function oublierLesChoixConnecteurs(state) {
  state.mcpEnAttente = {};
  if (state.sessionMcp?.apercu) state.sessionMcp = null;
}

/** Retient de quel outil une demande parle : la carte peut disparaître avant son verdict. */
export function noterLaDemande(state, demande) {
  const rid = demande?.request_id;
  const tid = demande?.tool_use_id;
  if (!rid || !tid || demande?.genre === "question") return;
  state.outilsDesDemandes = { ...(state.outilsDesDemandes || {}), [rid]: tid };
}

/**
 * Une demande tranchée : sa carte se retire et son verdict rejoint la ligne de
 * l'outil, puis se retient pour les relectures du journal. Vrai si le fil a changé.
 *
 * L'outil se lit sur la carte ; si une relecture du journal l'a déjà emportée,
 * sur ce qu'on avait retenu (`noterLaDemande`).
 */
export function rattacherUnVerdict(state, requestId, etat) {
  if (etat !== "allow" && etat !== "deny") return false;
  const avant = state.messages;
  const id = idDeLOutil(avant, requestId) || state.outilsDesDemandes?.[requestId] || "";
  if (!id) return false;
  state.verdicts = { ...(state.verdicts || {}), [id]: etat };
  const retiree = rattacherLeVerdict(avant, requestId, etat);
  const posee = appliquerLesVerdicts(retiree, state.verdicts);
  if (posee === avant) return false;
  state.messages = posee;
  return true;
}

export function setChargementFil(state, sessionId) {
  state.chargementFil = sessionId || null;
}

export function setMcpTravail(state, quoi) {
  state.mcpTravail = quoi || "";
}

/**
 * Pose un fil lu du service (`lireLeFil`), et d'où le suivre en direct.
 *
 * `state.fil` change d'identité à chaque lecture : c'est ce qui fait rebrancher
 * le flux au bon endroit (`controllers/chat.js`, `observer`).
 */
export function poserLeFil(state, sessionId, lu = {}) {
  state.fil = {
    sessionId,
    curseur: lu.curseur ?? null,
    reluJusqua: lu.reluJusqua || 0,
    lignes: lu.lignes || new Set(),
    flux: lu.flux || null,
  };
  setMessages(state, lu.messages || []);
  // Un message que cet onglet vient d'écrire et que le service n'a pas encore
  // nommé reste montré, sauf s'il a justement ouvert le tour qu'on relit.
  const provisoires = (state.enFile || []).filter((m) => !m.id && m.envoi !== lu.ouvert?.envoi);
  state.enFile = [...(lu.enFile || []), ...provisoires];
  setBusy(state, !!lu.flux);
}

/** Le fil d'une conversation qu'on ouvre n'est pas encore lu : rien à montrer, rien à suivre. */
export function viderLeFil(state) {
  state.fil = null;
  state.messages = [];
  state.enFile = [];
  state.busy = false;
  state.arretDemande = null;
}

/**
 * Un message attend dans le tour en cours. Écrit ici, il se montre aussitôt,
 * sans `id` ; le service le nomme ensuite, par sa réponse ou par le flux.
 */
export function noterEnFile(state, { id = "", texte = "", envoi = "", attachments = [] }) {
  const file = state.enFile || [];
  if (id && file.some((m) => m.id === id)) return;
  const rang = id ? file.findIndex((m) => !m.id && m.texte === texte) : -1;
  if (rang >= 0) {
    state.enFile = file.map((m, i) => (i === rang ? { ...m, id } : m));
    return;
  }
  state.enFile = [...file, { id, texte, envoi, attachments }];
}

/** Le service a nommé le message écrit ici, s'il attend encore. */
export function nommerEnFile(state, envoi, id) {
  const file = state.enFile || [];
  if (!file.some((m) => m.envoi === envoi && !m.id)) return;
  state.enFile = file.some((m) => m.id === id)
    ? file.filter((m) => m.id || m.envoi !== envoi)
    : file.map((m) => (m.envoi === envoi ? { ...m, id } : m));
}

/** Retire de la file le message qui vient de partir, et le rend s'il y était. */
export function retirerDeLaFile(state, { id = "", envoi = "", texte = "" }) {
  const file = state.enFile || [];
  const trouver = (test) => file.findIndex(test);
  let rang = id ? trouver((m) => m.id === id) : -1;
  if (rang < 0 && envoi) rang = trouver((m) => m.envoi === envoi);
  if (rang < 0) rang = trouver((m) => !m.id && m.texte === texte);
  if (rang < 0) return null;
  state.enFile = file.filter((_, i) => i !== rang);
  return file[rang];
}

export function retirerDeLaFileParId(state, id) {
  state.enFile = (state.enFile || []).filter((m) => m.id !== id);
}

export function toggleExpanded(state, slug) {
  if (state.expandedSlugs.has(slug)) {
    state.expandedSlugs.delete(slug);
  } else {
    state.expandedSlugs.add(slug);
  }
  saveExpandedSlugs([...state.expandedSlugs]);
}

export function ensureExpanded(state, slug) {
  if (!state.expandedSlugs.has(slug)) {
    state.expandedSlugs.add(slug);
    saveExpandedSlugs([...state.expandedSlugs]);
  }
}

export function appendMessage(state, msg) {
  state.messages = [...state.messages, msg];
}

/** Un mot de la personne entre dans le fil, avec le rang qui permettra de le corriger. */
export function ajouterParole(state, { text, attachments = [], envoi = "", pendantLeTour = false }) {
  const rangs = state.messages.filter((m) => m.role === "user").map((m) => m.rang);
  const connu = rangs.every((r) => typeof r === "number");
  appendMessage(state, {
    role: "user",
    text: text || "Fichiers joints",
    horodatage: new Date().toISOString(),
    ...(connu ? { rang: rangs.length ? Math.max(...rangs) + 1 : 0 } : {}),
    ...(attachments.length ? { attachments: attachments.map((a) => ({ ...a })) } : {}),
    ...(envoi ? { envoi } : {}),
    // Lu en plein travail : le tour continue, il n'en ouvre pas un autre.
    ...(pendantLeTour ? { pendantLeTour } : {}),
  });
}

export function updateLastAssistant(state, payload) {
  const text =
    typeof payload === "string" ? payload : (payload?.text ?? "");
  const blocks =
    typeof payload === "object" && payload?.blocks ? payload.blocks : undefined;

  const msgs = [...state.messages];
  for (let i = msgs.length - 1; i >= 0; i--) {
    if (msgs[i].role === "assistant" && msgs[i].streaming) {
      msgs[i] = {
        ...msgs[i],
        text,
        ...(blocks ? { blocks: [...blocks] } : {}),
        // Où en est le tour, pour que la bulle le dise tant qu'elle n'a rien
        // d'autre à montrer.
        ...(typeof payload === "object" && payload?.phase
          ? { phase: payload.phase }
          : {}),
      };
      state.messages = msgs;
      return;
    }
  }
  msgs.push({
    role: "assistant",
    text,
    blocks: blocks ? [...blocks] : [],
    streaming: true,
  });
  state.messages = msgs;
}

/** La réponse en cours est finie. Restée vide (deux messages lus d'un coup, un arrêt), elle se retire. */
export function finalizeAssistant(state) {
  const maintenant = new Date().toISOString();
  state.messages = state.messages
    .filter((m) => !m.streaming || !!m.text || !!m.blocks?.length)
    .map((m) => (m.streaming ? { ...m, streaming: false, horodatage: maintenant } : m));
}

export function sessionsForSlug(state, slug) {
  return codeSessions(state).filter((s) => s.slug === slug);
}

export function orphanCodeSessions(state) {
  const slugs = new Set(codeProjects(state).map((p) => p.slug));
  return codeSessions(state).filter((s) => !slugs.has(s.slug));
}

/** Le projet qui recevra le premier message : le menu d'accueil s'il a été
 * réglé (« » veut dire « en créer un »), sinon celui qu'on regarde dans la liste. */
export function projetDAccueil(state) {
  if (state.pendingProjectSlug != null) return state.pendingProjectSlug;
  return codeProjects(state).some((p) => p.slug === state.slug) ? state.slug : "";
}

export function setPendingProjectSlug(state, slug) {
  state.pendingProjectSlug = slug == null ? null : String(slug);
}

export function setEditingProjectSlug(state, slug) {
  state.editingProjectSlug = slug || null;
}

export function setEditingSessionId(state, id) {
  state.editingSessionId = id || null;
}

export function setAgentTranscript(state, data) {
  state.agentTranscript = data || null;
}

export function setAgentTranscriptBusy(state, busy) {
  state.agentTranscriptBusy = !!busy;
}

/**
 * ProjectStore.create() fait mkdir(exist_ok=True) : deux projets de meme nom
 * reutiliseraient le meme dossier. On garantit donc l'unicite ici.
 */
export function uniqueProjectSlug(state, base) {
  const pris = new Set((state.projects || []).map((p) => p.slug));
  const racine = base || "projet";
  if (!pris.has(racine)) return racine;
  for (let i = 2; i < 500; i += 1) {
    const essai = `${racine}-${i}`;
    if (!pris.has(essai)) return essai;
  }
  return `${racine}-${Date.now()}`;
}

/** Titre de projet derive du premier message envoye. */
export function projectNameFromMessage(text) {
  const mots = String(text || "")
    .replace(/\s+/g, " ")
    .trim()
    .split(" ")
    .filter(Boolean);
  if (!mots.length) return "";
  let titre = "";
  for (const mot of mots) {
    const suivant = titre ? `${titre} ${mot}` : mot;
    if (suivant.length > 40) break;
    titre = suivant;
  }
  if (!titre) titre = mots[0].slice(0, 40);
  return titre.charAt(0).toUpperCase() + titre.slice(1);
}

export function slugifyProjectName(name) {
  const s = (name || "")
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return s;
}

export function sessionLabel(session) {
  const title = (session?.title || "").trim();
  if (title) return title;
  const sid = session?.session_id || "";
  return sid.slice(0, 8) || "session";
}

// Ce qu'un état vaut en français. Le service parle la langue du CLI ; l'écran
// parle celle de qui le lit, et les deux disaient autre chose l'un que l'autre
// — la pastille annonçait « au repos » quand la ligne en dessous lisait
// « idle ».
export const ETATS = {
  running: "en réponse",
  failed: "en erreur",
  timeout: "en erreur",
  interrupted: "interrompue",
  archived: "rangée",
  created: "jamais lancée",
  idle: "au repos",
  done: "au repos",
};

export function etatLisible(etat) {
  return ETATS[etat] || etat || "";
}

export function sessionMetaLine(session) {
  const parts = [];
  if (session?.attend_une_decision) {
    parts.push(session?.en_attente_de ? "en attente de vous" : "autorisation demandée");
  }
  else if (session?.state) parts.push(etatLisible(session.state));
  if (session?.turns != null) {
    parts.push(session.turns === 1 ? "1 tour" : `${session.turns} tours`);
  }
  return parts.join(" · ");
}
