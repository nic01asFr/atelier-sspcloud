// L'arbre des projets : où l'on est se voit, et le menu d'un projet s'atteint sans clic droit.

import { berceau } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";
import * as S from "../../mcp_gateway/atelier/web/js/state.js";

const { createCodeTreeView, empreinteDeLArbre } = await import("../../mcp_gateway/atelier/web/js/views/code-tree.js");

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
state.sessions = [];

const appels = [];
const actions = {
  ouvrirFiche: (slug) => appels.push(`fiche:${slug}`),
  newSessionForSlug: () => {},
};
const vue = createCodeTreeView({ state, render: () => {}, writeQuery: () => {}, actions });

vue.renderProjectTree({ forcer: true });
const titres = () => arbre.querySelectorAll("button").filter((b) => b.className.includes("project-title") && !b.className.includes("edit"));
const menus = () => arbre.querySelectorAll("button").filter((b) => b.className.includes("project-menu-btn"));

egal(titres().length, 2, "deux projets dans l'arbre");
egal(menus().length, 2, "chacun a son bouton de menu : le clic droit n'est pas le seul chemin");
verifier(menus()[0].getAttribute("aria-label").includes("Atlas"), "le bouton de menu dit de quel projet il parle");
egal(menus()[0].getAttribute("aria-haspopup"), "menu", "et annonce un menu");
verifier(titres().every((t) => t.getAttribute("aria-current") === null), "sans fiche ouverte, aucun projet n'est marqué");

state.ficheProjet = "b";
vue.renderProjectTree({ forcer: false });
const courant = titres().filter((t) => t.getAttribute("aria-current") === "page");
egal(courant.length, 1, "la fiche ouverte marque un projet, un seul");
verifier(courant[0].textContent.includes("Bati"), "et c'est le bon");
verifier(courant[0].className.includes("active"), "marqué aussi par une classe (le fond et le trait ne dépendent pas de la couleur seule)");

titres()[0].click();
egal(appels, ["fiche:a"], "un clic sur le nom ouvre la fiche du projet");

const e = { montrerArchives: false, editingProjectSlug: null, editingSessionId: null, expandedSlugs: new Set() };
const projets = [{ slug: "a" }];
verifier(
  empreinteDeLArbre({ ...e, ficheProjet: "a" }, projets, [], () => []) !== empreinteDeLArbre({ ...e, ficheProjet: null }, projets, [], () => []),
  "ouvrir une fiche refait l'arbre (sinon le marquage resterait sur l'ancien projet)",
);

arbre.remove();
bilan("arbre-projets");
