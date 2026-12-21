/** Shell — écrans login/hub, navigation onglets, dispatch des vues. */

import * as S from "../state.js";
import { $, showBanner } from "../core/dom.js";
import { rendreBadge } from "./a-valider.js";
import { comptesATraiter } from "../ui/a-traiter.js";

/** Les vues qu'on ouvre depuis le menu « Moi ». */
const VUES_DE_MOI = ["journal", "reglages"];

const VIEW_IDS = {
  code: "view-code",
  assistant: "view-assistant",
  connecteurs: "view-connecteurs",
  agent: "view-agent",
  "a-valider": "view-a-valider",
  journal: "view-journal",
  memoire: "view-memoire",
  reglages: "view-reglages",
};

/**
 * @param {object} ctx
 * @param {ReturnType<typeof import("../state.js").createState>} ctx.state
 * @param {object} ctx.views
 */
export function createShellView(ctx) {
  const { state } = ctx;

  function renderScreens() {
    const logged = !!state.token;
    $("login").classList.toggle("hidden", logged);
    $("hub").classList.toggle("hidden", !logged);
  }

  function renderShellNav() {
    const nav = $("app-nav");
    if (!nav) return;
    const affichee = S.vueAffichee(state);
    // Les piliers (le rail), « À valider » et les gestes du menu « Moi » (la
    // barre) portent tous `data-view` : ils ne sont pas tous dans `#app-nav`.
    const racine = document.getElementById("hub") || nav;
    for (const btn of racine.querySelectorAll("[data-view]")) {
      const v = btn.getAttribute("data-view");
      btn.classList.toggle("active", v === affichee);
      if (v === affichee) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    }
    // « Moi » est actif quand on est dans l'un de ses gestes.
    $("btn-moi")?.classList.toggle("active", VUES_DE_MOI.includes(affichee));
    ctx.views.assistant?.renderNav?.(nav);
    renderBadge();
  }

  /** Le nombre en attente, sur l'entrée « À traiter », d'où qu'on soit : propositions, réponses, agents. */
  function renderBadge() {
    rendreBadge($("nav-badge-a-valider"), comptesATraiter(state).total);
  }

  function renderViews() {
    for (const [name, id] of Object.entries(VIEW_IDS)) {
      const el = $(id);
      if (!el) continue;
      const show = state.view === name;
      el.classList.toggle("hidden", !show);
      el.hidden = !show;
    }
  }

  function applyShellModes() {
    S.syncShellModeFromSelection(state);
    for (const name of Object.keys(VIEW_IDS)) {
      const el = $(VIEW_IDS[name]);
      if (!el) continue;
      const mode = S.getShellMode(state, name);
      el.classList.toggle("shell-mode-list", mode === "list");
      el.classList.toggle("shell-mode-detail", mode === "detail");
    }
  }

  function renderApp() {
    renderScreens();
    if (!state.token) return;

    renderShellNav();
    renderViews();
    applyShellModes();

    if (state.view === "code") {
      if (S.estAssistant(state)) ctx.views.assistant?.render();
      else ctx.views.codeTree.renderProjectTree();
      ctx.views.codeChat.renderCodeChat();
      ctx.views.composerMcp?.renderComposerMcp();
      showBanner(state.error);
    } else if (state.view === "connecteurs") {
      ctx.views.connectors.renderMcp();
      showBanner(state.error);
    } else if (state.view === "agent") {
      ctx.views.agent.renderAgent();
      showBanner(state.error);
    } else if (state.view === "a-valider") {
      ctx.views.aValider?.render();
      showBanner(state.error);
    } else if (state.view === "journal") {
      ctx.views.journal?.render();
      showBanner(state.error);
    } else if (state.view === "memoire") {
      ctx.views.memoire?.render();
      showBanner(state.error);
    } else if (state.view === "reglages") {
      ctx.views.reglages?.render();
      showBanner(state.error);
    } else {
      showBanner(state.error);
    }
  }

  return { renderApp, renderScreens, applyShellModes, renderBadge };
}
