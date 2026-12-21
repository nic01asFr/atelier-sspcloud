// Le menu contextuel (clic droit, bouton « … ») se manie aussi au clavier.

import { EvenementSimule, installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const doc = installerDom();
const { bindContextMenu, hideContextMenu, showContextMenu } = await import("../../mcp_gateway/atelier/web/js/ui/context-menu.js");

const menu = doc.createElement("div");
menu.id = "context-menu";
menu.setAttribute("role", "menu");
menu.hidden = true;
doc.body.appendChild(menu);
const ouvreur = doc.createElement("button");
doc.body.appendChild(ouvreur);

const state = { contextMenu: null };
globalThis.window = globalThis.window || { innerWidth: 1000, innerHeight: 800 };
bindContextMenu(state);

const touche = (key) => doc.body.dispatchEvent(new EvenementSimule("keydown", { bubbles: true, key }));
const faits = [];
const ouvrir = () => {
  ouvreur.focus();
  showContextMenu(state, 10, 10, [
    { label: "Un", action: () => faits.push("un") },
    { label: "Deux", disabled: true },
    { label: "Trois", action: () => faits.push("trois") },
  ]);
};

ouvrir();
const items = () => menu.querySelectorAll("button");
verifier(items().every((b) => b.getAttribute("role") === "menuitem"), "chaque geste a le rôle menuitem");
verifier(doc.actif === items()[0], "ouvert, le menu prend le focus sur le premier geste");

touche("ArrowDown");
verifier(doc.actif === items()[2], "↓ saute le geste désactivé");
touche("ArrowDown");
verifier(doc.actif === items()[0], "↓ boucle à la fin");
touche("End");
verifier(doc.actif === items()[2], "Fin va au dernier geste");
touche("ArrowUp");
verifier(doc.actif === items()[0], "↑ revient au précédent actif");

touche("Escape");
verifier(menu.hidden === true, "Échap referme le menu");
verifier(doc.actif === ouvreur, "et rend le focus à ce qui l'avait ouvert");

ouvrir();
touche("Tab");
verifier(menu.hidden === true, "Tab referme le menu");

ouvrir();
items()[2].click();
egal(faits, ["trois"], "un geste choisi agit, une fois");
verifier(menu.hidden === true, "et referme le menu");

ouvrir();
ouvreur.dispatchEvent(new EvenementSimule("click", { bubbles: true }));
verifier(menu.hidden === false, "le clic sur le bouton qui a ouvert le menu ne le referme pas aussitôt");
doc.body.dispatchEvent(new EvenementSimule("click", { bubbles: true }));
hideContextMenu(state);

bilan("menu-contextuel");
