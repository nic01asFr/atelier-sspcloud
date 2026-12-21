// Le projet qui accueillera le premier message : celui qu'on a choisi dans la
// liste ne doit pas laisser le composeur sur « créer un projet ».

import { berceau, texte } from "./dom-minimal.mjs";
import { bilan, egal, porte } from "./verifier.mjs";
import * as S from "../../mcp_gateway/atelier/web/js/state.js";
import { projetDAccueil } from "../../mcp_gateway/atelier/web/js/state.js";

const projects = [{ slug: "atlas", kind: "code" }];
const etat = (plus) => ({ projects, slug: "", pendingProjectSlug: null, ...plus });

egal(projetDAccueil(etat({ slug: "atlas" })), "atlas", "le projet cliqué dans la liste");
egal(projetDAccueil(etat({ slug: "atlas", pendingProjectSlug: "" })), "", "« créer un projet » choisi exprès");
egal(projetDAccueil(etat({ slug: "atlas", pendingProjectSlug: "neuf" })), "neuf", "le menu l'emporte");
egal(projetDAccueil(etat({ slug: "disparu" })), "", "un projet qui n'est pas dans la liste");
egal(projetDAccueil(etat()), "", "rien de choisi");

// Le fil vide dit la même chose que le menu : avec un projet retenu, rien
// ne sera créé.
{
  const { createCodeChatView } = await import("../../mcp_gateway/atelier/web/js/views/code-chat.js");
  globalThis.requestAnimationFrame = (f) => f();
  const fil = berceau();
  fil.id = "thread";
  document.body.appendChild(fil);
  const state = S.createState();
  S.setView(state, "code");
  state.projects = projects;
  const vue = createCodeChatView({ state, render: () => {}, composerInput: null, actions: {} });

  state.slug = "atlas";
  vue.renderThread();
  porte(texte(fil), "La conversation s'ouvrira dans le projet", "projet cliqué dans la liste");

  S.setPendingProjectSlug(state, "");
  vue.renderThread();
  porte(texte(fil), "Un projet sera créé avec votre premier message", "« créer un projet » choisi");
  fil.remove();
}

bilan("projet-accueil");
