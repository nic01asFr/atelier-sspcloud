// Le projet qui accueillera le premier message : celui qu'on a choisi dans la
// liste ne doit pas laisser le composeur sur « créer un projet ».

import { bilan, egal } from "./verifier.mjs";
import { projetDAccueil } from "../../mcp_gateway/atelier/web/js/state.js";

const projects = [{ slug: "atlas", kind: "code" }];
const etat = (plus) => ({ projects, slug: "", pendingProjectSlug: null, ...plus });

egal(projetDAccueil(etat({ slug: "atlas" })), "atlas", "le projet cliqué dans la liste");
egal(projetDAccueil(etat({ slug: "atlas", pendingProjectSlug: "" })), "", "« créer un projet » choisi exprès");
egal(projetDAccueil(etat({ slug: "atlas", pendingProjectSlug: "neuf" })), "neuf", "le menu l'emporte");
egal(projetDAccueil(etat({ slug: "disparu" })), "", "un projet qui n'est pas dans la liste");
egal(projetDAccueil(etat()), "", "rien de choisi");

bilan("projet-accueil");
