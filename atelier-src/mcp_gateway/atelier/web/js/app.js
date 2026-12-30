/** Point d'entrée — assemble modules et démarre l'app. */

import * as api from "./api.js";
import * as S from "./state.js";
import { $ } from "./core/dom.js";
import { readQuery, writeQuery as writeQueryState } from "./core/router.js";
import { bindContextMenu } from "./ui/context-menu.js";
import { bindModal } from "./ui/modal.js?v=modal2";
import { refreshMcpOverview, refreshPiloteOverview, refreshSessions } from "./services/catalog.js";
import { createShellView } from "./views/shell.js?v=coque";
import { createCodeTreeView } from "./views/code-tree.js";
import { createCodeChatView } from "./views/code-chat.js";
import { createConnectorsView } from "./views/connectors.js?v=modal";
import { createAgentView } from "./views/agent.js?v=vague2";
import { rendreATraiter } from "./views/a-traiter.js";
import { createATraiterActions } from "./controllers/a-traiter.js";
import { rendreJournal } from "./views/journal.js";
import { createMemoireActions, rendreMemoire } from "./views/memoire.js";
import { createReglagesActions, rendreReglages } from "./views/reglages.js";
import { createAppels } from "./views/appels.js";
import { creerHistorique } from "./views/historique-instance.js";
import { createComposerMcpView } from "./views/composer-mcp.js";
import { createPanneauView } from "./views/panneau.js";
import { createFilsView } from "./views/fils.js";
import { createAssistantView, createAssistantActions } from "./views/assistant.js";
import { createCartesActions } from "./views/assistant-cartes.js";
import { createProjectActions } from "./controllers/projects.js";
import { createAccueilActions } from "./controllers/accueil.js";
import { createLancerAgentActions } from "./controllers/lancer-agent.js";
import { createBureauxConnecteurActions } from "./controllers/bureaux-connecteur.js";
import { createGithubActions } from "./views/github.js";
import { createSessionActions } from "./controllers/sessions.js";
import { createChatController } from "./controllers/chat.js";
import { createConnectorActions } from "./controllers/connectors.js?v=modal";
import { createAgentActions } from "./controllers/agent.js?v=vague2";
import { createAutomatesActions } from "./controllers/automates.js";
import { createValidationActions } from "./controllers/validation.js";
import { createAccordsActions } from "./controllers/accords.js";
import { openModal } from "./ui/modal.js?v=modal2";
import { createComposerMcpController } from "./controllers/composer-mcp.js";
import { createComposerInputController } from "./controllers/composer-input.js";
import { createAuthController } from "./controllers/auth.js";
import { createReglagesFil } from "./controllers/reglages-fil.js";
import { createTheme } from "./controllers/theme.js";
import { createFicheProjet } from "./controllers/fiche-projet.js";
import { createAgentsDuProjet } from "./controllers/agents-du-projet.js";
import { createAssistantDuProjet } from "./controllers/assistant-du-projet.js";
import { createVolet } from "./controllers/volet.js";
import { createVoix } from "./controllers/voix.js";
import { createLargeurDuPanneau } from "./controllers/largeur-panneau.js";
import { createMenuDeroulant } from "./ui/menu-deroulant.js";
import { createNotifications } from "./controllers/notifications.js";
import { installerRaccourcis } from "./ui/raccourcis.js";
import { surveillerLaVersion, afficherLaBanniere } from "./services/version-interface.js";
import { veillerLesExecutions } from "./services/veille-executions.js";

function createApp() {
  const state = S.createState();
  const ctx = { state, views: {} };

  const writeQuery = () => writeQueryState(state);

  const shell = createShellView(ctx);
  // Le contrôleur de chat naît plus bas, mais le rendu doit pouvoir lui
  // demander de suivre la conversation ouverte. On le laisse s'installer.
  let chat = null;
  // La veille des exécutions naît après les contrôleurs qu'elle relit.
  let veilleDesExecutions = null;
  // Le panneau de gauche naît plus bas ; le rendu le sollicite dès qu'il existe.
  let volet = null;
  let voix = null;
  let appels = null;
  const render = () => {
    shell.renderApp();
    volet?.appliquer();
    // Hors du fil : le panneau et les échanges ne se redessinent que dans
    // ce qui change, et ne recréent jamais un cadre ouvert.
    ctx.views.panneau?.renderPanneau();
    ctx.views.fils?.renderFils();
    // Une conversation qu'on regarde sans l'avoir lancée doit se remplir
    // quand même : c'est ici qu'on branche l'écoute, à chaque rendu, puisque
    // c'est le rendu qui suit le changement de fil. L'appel est sans effet
    // si l'on écoute déjà le bon.
    chat?.observer?.(state.view === "code" ? state.sessionId : null);
    // La veille suit l'écran : elle démarre là où l'on regarde des exécutions, et s'arrête ailleurs.
    veilleDesExecutions?.synchroniser();
    // La voix aussi : elle s'éteint dès qu'on quitte sa conversation.
    voix?.rendre();
    // Le bouton d'appel suit l'interrupteur de Réglages ; le lien de liaison s'oublie dès qu'on en sort.
    appels?.rendre();
  };

  let logout = (msg) => {
    S.setToken(state, "");
    render();
    if (msg) console.warn(msg);
  };

  const sessionActions = createSessionActions({
    state,
    render,
    writeQuery,
    logout: (msg) => logout(msg),
  });

  const projectActions = createProjectActions({ state, render, writeQuery });

  const treeActions = {
    ...sessionActions,
    newProject: projectActions.newProject,
    startRenameProject: projectActions.startRename,
    archiveProject: projectActions.archiveProject,
    designerSysteme: projectActions.designerSysteme,
    basculerArchives: projectActions.basculerArchives,
    deleteProject: projectActions.deleteProject,
    cancelRenameProject: projectActions.cancelRename,
    commitRenameProject: projectActions.commitRename,
  };

  // La fiche d'un projet : la page qu'ouvre un clic sur son nom dans l'arbre.
  const ficheProjet = createFicheProjet({ state, render, writeQuery, api });
  // Ses agents déclarés : une ligne chacun sous leur projet, une carte sur sa fiche.
  const agentsDuProjet = createAgentsDuProjet({
    state,
    api,
    render,
    ouvrirConversation: (id) => {
      ficheProjet.fermer();
      return sessionActions.selectSession(id);
    },
  });
  treeActions.ouvrirFiche = (slug) => {
    ficheProjet.ouvrir(slug);
    agentsDuProjet.rafraichir();
  };
  // L'Assistant d'un projet : sa ligne en tête du projet, sa fiche, la vue Assistant et la carte du général y mènent.
  const assistantDuProjet = createAssistantDuProjet({
    state,
    render,
    api,
    relire: () => refreshSessions(state),
    selectSession: (id) => {
      ficheProjet.fermer();
      return sessionActions.selectSession(id);
    },
  });
  treeActions.ouvrirAssistant = assistantDuProjet.ouvrir;
  treeActions.solliciterAgent = agentsDuProjet.solliciter;
  treeActions.ouvrirAgent = (id) => {
    navigateView("agent");
    agentActions.select(id);
  };

  const codeTree = createCodeTreeView({
    state,
    render,
    writeQuery,
    actions: treeActions,
  });
  const composerInput = createComposerInputController({ state, render });
  // Rempli une fois le contrôleur de conversation créé : la vue doit
  // pouvoir reprendre un fil, ce qui demande d'envoyer, donc de connaître
  // un contrôleur qui n'existe pas encore ici.
  const filActions = {};
  filActions.ficheProjet = ficheProjet;
  filActions.accueil = createAccueilActions({
    state,
    render,
    writeQuery,
    api,
    github: createGithubActions({ state, api, render }),
    ouvrirReglages: () => navigateView("reglages"),
  });
  const codeChat = createCodeChatView({
    state,
    render,
    composerInput,
    actions: filActions,
    // L'onglet « En cours » dit la même chose que le fil, au même moment.
    apresLeFil: () => {
      ctx.views.panneau?.suivreLeFil();
      voix?.rendre();
    },
  });

  const composerMcpHolder = {};
  const composerMcp = createComposerMcpView({
    state,
    onToggle: (id, active) => composerMcpHolder.toggleConnector?.(id, active),
    onManage: () => composerMcpHolder.onManage?.(),
    onAdvanced: () => composerMcpHolder.onAdvanced?.(),
    onApercu: () => composerMcpHolder.chargerApercu?.(),
  });

  const connectorActionsHolder = {};
  const connectors = createConnectorsView({
    state,
    actions: connectorActionsHolder,
  });

  const connectorActions = createConnectorActions({
    state,
    render,
    renderMcp: () => connectors.renderMcp(),
    logout: (msg) => logout(msg),
    // Une attente d'agent mène à la conversation de son lancement.
    ouvrirConversation: (id) => {
      navigateView("code");
      sessionActions.selectSession(id);
    },
  });
  Object.assign(connectorActionsHolder, connectorActions);
  connectorActionsHolder.accorderSecret = (entry) => accords.accorderSecret(entry);
  connectorActionsHolder.renouvelerSecret = (entry) => accords.renouvelerSecret(entry);
  connectorActionsHolder.reserverConnecteur = (entry, reserver) => accords.reserverConnecteur(entry, reserver);
  connectorActionsHolder.modifierConnecteur = (entry) => accords.modifierConnecteur(entry);
  Object.assign(
    connectorActionsHolder,
    createBureauxConnecteurActions({
      state,
      api,
      render,
      openModal,
      apresConnecteur: () => refreshMcpOverview(state).catch(() => {}),
    }),
  );

  const agentActionsHolder = {};
  const automatesHolder = {};
  const agent = createAgentView({
    state,
    actions: agentActionsHolder,
    automates: automatesHolder,
  });

  // Gardiens et tâches automatiques (vue Agents), « À valider » et journal.
  const automatesActions = createAutomatesActions({
    state,
    api,
    render,
    renderAgent: () => {
      if (state.view === "agent") agent.renderAgent();
    },
    logout: (msg) => logout(msg),
    // Un réparateur a déposé sa proposition : on l'ouvre dans la file.
    ouvrirProposition: (id) => {
      S.patchAValider(state, { statut: "en_attente", ouverte: id });
      ouvrirLesPropositions();
    },
    ouvrirConversation: (projet, id) => {
      if (projet) S.setSlug(state, projet);
      navigateView("code");
      sessionActions.selectSession(id);
    },
  });
  Object.assign(automatesHolder, automatesActions);
  const validation = createValidationActions({
    state,
    api,
    render,
    renderBadge: () => shell.renderBadge(),
    logout: (msg) => logout(msg),
  });

  agentActionsHolder.ouvrirAValider = () => ouvrirLesPropositions();
  // Les accords réservés à la personne : activer un agent, accorder un secret.
  const accords = createAccordsActions({
    state,
    api,
    render,
    openModal,
    logout: (msg) => logout(msg),
    apresAgent: async () => {
      try {
        await refreshPiloteOverview(state);
      } catch {
        /* le pilote absent : l'erreur de la commande est déjà affichée */
      }
      await automatesActions.rafraichir();
    },
    apresConnecteur: () => refreshMcpOverview(state).catch(() => {}),
  });
  const agentActions = createAgentActions({
    state,
    render,
    renderAgent: () => agent.renderAgent(),
    logout: (msg) => logout(msg),
    rafraichirAutomates: () => automatesActions.rafraichir(),
    apresDecision: () => validation.rafraichirCompte(),
    accords,
  });
  Object.assign(agentActionsHolder, agentActions);
  // « Lancer un agent » : la mission, l'aperçu, puis le départ (commande engageante, accord de la personne).
  const lancerAgent = createLancerAgentActions({
    state,
    api,
    render,
    relire: () => automatesActions.rafraichir(),
  });
  agentActionsHolder.lancerUnAgent = () => lancerAgent.lancer();

  // « Reprendre ici » : on ne corrige pas un message — une session Claude ne
  // se rembobine pas — on repart d'avant lui dans une conversation qui garde
  // tout l'acquis, puis on envoie la version corrigée.
  filActions.reprendreIci = async (rang, texte) => {
    try {
      S.setError(state, "");
      const fork = await api.forkSession(state.token, state.sessionId, rang);
      await sessionActions.selectSession(fork.session_id);
      const champ = $("composer-input");
      if (!champ) return;
      champ.value = texte;
      champ.dispatchEvent(new Event("input", { bubbles: true }));
      $("composer").requestSubmit();
    } catch (err) {
      S.setError(state, err.message || String(err));
      render();
    }
  };

  const panneau = createPanneauView({
    state,
    api,
    render,
    // Les gestes de l'onglet « En cours » : ceux du composeur et du fil.
    ouvrirConversation: automatesActions.ouvrirConversation,
    arreterLeTour: () => composerInput.arreterLeTour(),
    retirerDeLaFile: (id) => chat.annulerEnFile(id),
    preparerLeMessage: (texte) => composerInput.preparer(texte),
  });
  const fils = createFilsView({ state, api });
  // « À traiter » : les propositions, les réponses des compositions, les agents qui attendent.
  const aTraiter = createATraiterActions({
    state,
    api,
    executions: connectorActions,
    render,
    renderBadge: () => shell.renderBadge(),
    logout: (msg) => logout(msg),
    propositions: validation,
    agents: automatesActions,
    // Aller lire la composition dont l'exécution attend : sa fiche, et l'exécution ouverte.
    ouvrirComposition: async (run) => {
      navigateView("connecteurs");
      if (run?.composition_id) await connectorActions.selectComposition(run.composition_id);
      if (run?.id) await connectorActions.ouvrirExecution(run.id, { basculer: false });
    },
  });
  const aValider = { render: () => rendreATraiter($("a-valider-corps"), state, aTraiter.actions()) };
  const journal = { render: () => rendreJournal($("journal-corps"), state, validation) };
  const memoireActions = createMemoireActions({
    state,
    api,
    render,
    naviguer: (v) => (v === "a-valider" ? ouvrirLesPropositions() : navigateView(v)),
  });
  const memoire = { render: () => rendreMemoire($("memoire-corps"), state, memoireActions) };
  const reglagesActions = createReglagesActions({
    state,
    api,
    render,
    // La conversation des SMS est une conversation de l'Assistant général.
    voirConversation: (id) => {
      navigateView("assistant");
      return sessionActions.selectSession(id);
    },
  });
  // « Appeler l'Assistant » : les réglages, et le bouton de l'en-tête.
  appels = createAppels({ state, api, render, ligne: reglagesActions.ligne });
  reglagesActions.appels = appels;
  const historique = creerHistorique({ rerender: () => reglages.render() });
  const reglages = {
    render: () => {
      rendreReglages($("reglages-corps"), state, reglagesActions);
      $("reglages-corps").appendChild(historique.section());
    },
  };
  const assistantActions = createAssistantActions({ state, render, writeQuery, api });
  // Une conversation neuve de l'Assistant abandonne, elle aussi, une lecture
  // en route (voir `abandonnerLOuverture`).
  const nouvelleDeLAssistant = assistantActions.nouvelle;
  assistantActions.nouvelle = () => {
    sessionActions.abandonnerLOuverture();
    nouvelleDeLAssistant();
  };
  const assistant = createAssistantView({
    state,
    render,
    actions: {
      ...sessionActions,
      ...assistantActions,
      ouvrirAssistant: assistantDuProjet.ouvrir,
      chercherAssistant: assistantDuProjet.chercher,
    },
  });
  const cartes = createCartesActions({
    api,
    apresUnOui: () => panneau.relireLePartage(),
    racine: () => $("thread"),
    erreur: (msg) => {
      S.setError(state, msg);
      render();
    },
  });
  ctx.views = { codeTree, codeChat, connectors, composerMcp, agent, panneau, fils, aValider, journal, assistant, memoire, reglages };

  // « Détails techniques » : raisonnement et actions brutes, dans le fil.
  const reglagesFil = createReglagesFil({
    api,
    rendreLeFil: () => ctx.views.codeChat?.renderThread(),
    erreur: (msg) => {
      S.setError(state, msg);
      render();
    },
  });

  // « Notifications » : être prévenu quand un agent a besoin de vous.
  const notifications = createNotifications({
    token: () => state.token,
    erreur: (msg) => {
      S.setError(state, msg);
      render();
    },
  });

  // « Affichage » : le thème, suivi du système par défaut, clair ou sombre.
  const theme = createTheme({
    api,
    erreur: (msg) => {
      S.setError(state, msg);
      render();
    },
  });

  // Le panneau de gauche se replie ; le menu « Moi » porte Journal, Réglages et la sortie.
  volet = createVolet({ vue: () => S.vueAffichee(state) });
  const menuMoi = createMenuDeroulant({ idBouton: "btn-moi", idMenu: "moi", idZone: "moi-zone" });

  const auth = createAuthController({
    state,
    render,
    writeQuery,
    sessionActions,
    connectorActions,
    apresMeta: (meta) => {
      reglagesFil.appliquerMeta(meta);
      theme.appliquerMeta(meta);
    },
    apresEntree: () => {
      voix.charger().then(render);
      appels.relire();
      validation.rafraichirCompte();
      validation.veiller();
      aTraiter.rafraichir();
      aTraiter.veiller();
      chargerLaVue(state.view);
      agentsDuProjet.rafraichir();
      veillerLesGardiens();
      veillerLaVersion();
      veillerLesExecutionsAffichees();
    },
  });
  logout = auth.logout;

  chat = createChatController({
    state,
    render,
    views: ctx.views,
    composerInput,
    writeQuery,
  });

  // « Parler » à un Assistant, « Dicter » dans la zone de saisie.
  voix = createVoix({
    state,
    api,
    render,
    ouvrirAssistant: assistantDuProjet.ouvrir,
    ouvrirGeneral: () => navigateView("assistant"),
    assurerConversation: (suivre) => chat.assurerConversation("", { suivre }),
    arreterLeTour: () => composerInput.arreterLeTour(),
  });

  /**
   * Les gardiens tournent chaque minute : leur fiche et la liste des tâches
   * se relisent toutes les trente secondes tant qu'on les regarde. Jamais
   * pendant la création d'un agent, dont le formulaire perdrait sa saisie.
   */
  let veilleGardiens = null;
  function veillerLesGardiens() {
    if (veilleGardiens) return;
    veilleGardiens = setInterval(() => {
      if (document.visibilityState !== "visible" || !state.token) return;
      if (state.view !== "agent" || !["home", "gardien"].includes(state.agentPanel)) return;
      automatesActions.rafraichirEtRendre();
    }, 30000);
  }

  /** Ce que chaque vue relit en arrivant (hors Code et Connecteurs). */
  function chargerLaVue(view) {
    if (view === "agent") {
      automatesActions.rafraichirEtRendre();
      validation.rafraichirCompte();
    } else if (view === "a-valider") {
      validation.charger();
      aTraiter.rafraichir();
    } else if (view === "journal") {
      validation.chargerJournal();
    } else if (view === "memoire") {
      memoireActions.charger();
    } else if (view === "reglages") {
      reglagesActions.charger();
      historique.charger();
    }
  }

  /** « À traiter », sur l'onglet des propositions : là où mènent « Voir sa proposition » et les rappels. */
  function ouvrirLesPropositions() {
    S.patchATraiter(state, { onglet: "propositions" });
    navigateView("a-valider");
  }

  function navigateView(view) {
    S.setView(state, S.normalizeView(view));
    writeQuery();
    render();
    if (state.token) chargerLaVue(state.view);
    if (state.view === "connecteurs" && state.token) {
      connectorActions.chargerLaPage(render);
      refreshMcpOverview(state).then(() => {
        if (!state.selectedConnectorId) {
          S.setShellMode(state, "connecteurs", "detail");
        }
        render();
      });
    }
    if (state.view === "agent" && state.token) {
      refreshPiloteOverview(state)
        .catch(() => {
          /* pilote absent : gardiens et tâches se lisent quand même */
        })
        .then(() => {
          if (!state.selectedAgentId && !state.selectedGardienId) {
            S.setShellMode(state, "agent", "detail");
          }
          S.syncShellModeFromSelection(state);
          render();
        });
    }
  }

  const composerMcpCtrl = createComposerMcpController({
    state,
    render,
    composerMcp,
    navigateView,
  });
  Object.assign(composerMcpHolder, composerMcpCtrl);

  // Les gestes de la fiche d'un projet : une conversation neuve, une conversation ouverte, les connecteurs.
  filActions.nouvelleConversation = (slug) => {
    ficheProjet.fermer();
    sessionActions.newSessionForSlug(slug);
  };
  filActions.ouvrirConversation = (id) => {
    ficheProjet.fermer();
    sessionActions.selectSession(id);
  };
  filActions.ouvrirAssistant = treeActions.ouvrirAssistant;
  filActions.solliciterAgent = treeActions.solliciterAgent;
  filActions.ouvrirAgent = treeActions.ouvrirAgent;
  filActions.choisirLesConnecteurs = () => composerMcpCtrl.onAdvanced();

  function bind() {
    $("login-form").addEventListener("submit", auth.onLogin);
    $("login-adresse").textContent = location.host;
    $("btn-logout").addEventListener("click", () => logout());
    $("btn-mcp-reprobe")?.addEventListener("click", connectorActions.reprobePool);
    $("btn-connector-new")?.addEventListener("click", () => connectorActions.openNew());
    $("connectors-sidebar-title")?.addEventListener("click", () => connectorActions.showHome());
    $("connectors-sidebar-title")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        connectorActions.showHome();
      }
    });
    $("btn-agent-new")?.addEventListener("click", () => agentActions.openCreate());
    $("btn-agent-refresh")?.addEventListener("click", () => agentActions.refreshAll());
    $("agent-sidebar-title")?.addEventListener("click", () => agentActions.showAgentHome());
    $("agent-sidebar-title")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        agentActions.showAgentHome();
      }
    });
    $("btn-agent-to-home")?.addEventListener("click", () => agentActions.showAgentHome());
    $("btn-shell-forward-agent")?.addEventListener("click", () =>
      agentActions.showAgentList()
    );
    $("btn-shell-back-code")?.addEventListener("click", () => {
      sessionActions.abandonnerLOuverture();
      S.setSessionId(state, null);
      S.setMessages(state, []);
      S.setPendingProjectSlug(state, null);
      S.setShellMode(state, "code", "list");
      writeQuery();
      render();
    });

    // Choix du projet d'accueil : « Nouveau projet » ou un projet existant.
    $("session-project-select")?.addEventListener("change", (e) => {
      S.setPendingProjectSlug(state, e.target.value);
      render();
    });
    $("btn-shell-back-agent")?.addEventListener("click", () => {
      if (state.agentPanel === "create") agentActions.cancelCreate();
      else if (state.agentPanel === "detail") agentActions.showAgentList();
      else agentActions.showAgentList();
    });
    $("btn-shell-back-connecteurs")?.addEventListener("click", () => {
      if (state.connectorPanel === "new") connectorActions.cancelNew();
      else if (state.selectedCompositionId) {
        S.setSelectedCompositionId(state, null);
        S.setShellMode(state, "connecteurs", "list");
        render();
      } else if (state.selectedConnectorId) connectorActions.clearSelection();
      else {
        S.setShellMode(state, "connecteurs", "list");
        render();
      }
    });
    composerMcpCtrl.bind();
    ctx.views.panneau.bind();
    ctx.views.fils.bind();
    cartes.bind();
    composerInput.bind();
    $("composer").addEventListener("submit", chat.onSend);
    // Le fil est reconstruit à chaque rendu : on écoute sur le document, que
    // les cartes ne survivent pas mais qui, lui, reste.
    document.addEventListener("atelier:annuler-file", (e) => {
      chat.annulerEnFile(e.detail?.id);
    });
    // Un Assistant a trouvé à qui passer la main : la personne clique, rien ne bascule seul.
    document.addEventListener("atelier:ouvrir-assistant", (e) => {
      if (e.detail?.projet) assistantDuProjet.ouvrir(e.detail.projet);
    });
    // Le bouton Envoyer suit la saisie. Rendu cible : un render() complet
    // reconstruirait le panneau et ferait perdre le focus a chaque frappe.
    $("composer-input").addEventListener("input", () => {
      ctx.views.codeChat?.renderComposer();
    });
    $("composer-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        $("composer").requestSubmit();
      }
    });
    for (const btn of document.querySelectorAll("#hub [data-view]")) {
      btn.addEventListener("click", () =>
        navigateView(btn.getAttribute("data-view"))
      );
    }
    bindModal(state);
    bindContextMenu(state);
    reglagesFil.bind();
    theme.bind();
    volet.bind();
    voix.bind();
    appels.bind();
    createLargeurDuPanneau().bind();
    menuMoi.bind();
    notifications.bind();
    installerRaccourcis({
      state,
      naviguer: (v) => navigateView(v),
      nouvelleConversation: () =>
        S.estAssistant(state) ? assistantActions.nouvelle() : sessionActions.newConversation(),
      fermerLesPanneaux: () => {
        reglagesFil.fermer({ rendreLeFocus: true });
        theme.fermer({ rendreLeFocus: true });
        notifications.fermer({ rendreLeFocus: true });
        appels.fermer({ rendreLeFocus: true });
        menuMoi.fermer({ rendreLeFocus: true });
      },
    });
  }

  /**
   * Les exécutions affichées se relisent toutes les 4 s tant que l'une d'elles travaille ou attend, toutes les
   * 15 s sinon, et seulement là où on les regarde (voir `services/veille-executions.js`).
   */
  function veillerLesExecutionsAffichees() {
    if (veilleDesExecutions) return;
    veilleDesExecutions = veillerLesExecutions({
      state,
      lire: () => connectorActions.lireLesExecutions(),
      actif: () => !!state.token && connectorActions.porteeDesExecutions() !== null,
      quandChange: () => connectorActions.majVeille(),
      battement: () => connectorActions.majCompteursARebours(),
    });
    // Un onglet qu'on quitte ne relit plus ; celui qu'on retrouve relit aussitôt.
    document.addEventListener("visibilitychange", () => veilleDesExecutions.synchroniser());
    veilleDesExecutions.synchroniser();
  }

  let versionSurveillee = false;
  function veillerLaVersion() {
    if (versionSurveillee) return;
    versionSurveillee = true;
    const veille = surveillerLaVersion({
      lire: api.empreinteInterface,
      avertir: () => afficherLaBanniere(document, () => location.reload()),
    });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") veille.passer();
    });
  }

  async function boot() {
    bind();
    const q = readQuery();
    S.setView(state, q.view);
    if (q.slug) S.setSlug(state, q.slug);
    // Un lien vers un projet sans conversation veut dire « écris ici » : le
    // premier message y ouvre une conversation. Sans cela il créait un projet
    // neuf, nommé d'après ses premiers mots — un dossier fantôme par lien.
    if (q.slug && !q.session) S.setPendingProjectSlug(state, q.slug);
    if (await auth.reprendre()) {
      await auth.enterHub();
    } else {
      render();
    }
  }

  return { boot };
}

createApp().boot();
