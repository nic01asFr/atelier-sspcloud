// La disposition du panneau et « Demander un changement ».
//
// Ce qu'il doit tenir :
//   - la largeur se règle au clavier et à la souris, dans des bornes, et se
//     retient ; Entrée ou un double clic rend celle d'origine ;
//   - un stockage refusé ou abîmé n'empêche rien ;
//   - en pleine largeur, le fil couvert ne se parcourt plus au clavier ;
//   - « Demander un changement » cite la page, garde ce qui est déjà écrit,
//     n'envoie rien, et n'existe pas pour un service.

import { cliquer } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";
import {
  CLE_LARGEUR, MAXIMUM, MINIMUM, bornee, createLargeurDuPanneau, partPourLaTouche,
} from "../../mcp_gateway/atelier/web/js/controllers/largeur-panneau.js";
import { createPanneauView, debutDeDemande, seChange } from "../../mcp_gateway/atelier/web/js/views/panneau.js";
import { createComposerInputController } from "../../mcp_gateway/atelier/web/js/controllers/composer-input.js";

const attendre = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
const poser = (id, balise = "div", parent = document.body) => {
  const n = document.createElement(balise);
  n.id = id;
  parent.appendChild(n);
  return n;
};
const evenement = (type, plus = {}) => Object.assign(new Event(type, { bubbles: true, cancelable: true }), plus);

// ── Les bornes et les touches ──────────────────────────────────────────
egal([bornee("60"), bornee(5), bornee(99), bornee("abc"), bornee(null)], [60, MINIMUM, MAXIMUM, null, null], "une part bornée");
egal(["ArrowLeft", "ArrowRight", "Home", "End", "Enter"].map((t) => partPourLaTouche(t, 46)), [48, 44, MINIMUM, MAXIMUM, null], "les touches");
egal(partPourLaTouche("Tab", 46), undefined, "Tab passe son chemin");

// ── La poignée ─────────────────────────────────────────────────────────
{
  document.body.replaceChildren();
  const vue = poser("view-code");
  const panneau = poser("panneau", "aside", vue);
  const poignee = poser("panneau-poignee", "div", panneau);
  const proprietes = {};
  vue.style.setProperty = (n, v) => { proprietes[n] = v; };
  vue.style.removeProperty = (n) => { delete proprietes[n]; };
  vue.getBoundingClientRect = () => ({ left: 0, right: 1000, width: 1000 });
  panneau.getBoundingClientRect = () => ({ width: 10 * (Number.parseFloat(proprietes["--panneau-largeur"]) || 46) });
  const garde = new Map([[CLE_LARGEUR, "60"]]);
  const stockage = {
    getItem: (k) => garde.get(k) ?? null, setItem: (k, v) => garde.set(k, v), removeItem: (k) => garde.delete(k),
  };
  createLargeurDuPanneau({ doc: document, stockage }).bind();
  egal(proprietes["--panneau-largeur"], "60%", "la largeur retenue revient");
  egal(poignee.getAttribute("aria-valuenow"), "60", "et se dit");

  poignee.dispatchEvent(evenement("keydown", { key: "ArrowLeft" }));
  egal([proprietes["--panneau-largeur"], garde.get(CLE_LARGEUR)], ["62%", "62"], "la flèche gauche élargit et retient");

  poignee.dispatchEvent(evenement("pointermove", { clientX: 100 }));
  egal(proprietes["--panneau-largeur"], "62%", "passer dessus sans tenir ne règle rien");
  poignee.dispatchEvent(evenement("pointerdown", { button: 0, pointerId: 1 }));
  verifier(vue.classList.contains("panneau-se-regle"), "les cadres laissent passer le pointeur");
  poignee.dispatchEvent(evenement("pointermove", { clientX: 700 }));
  egal([proprietes["--panneau-largeur"], garde.get(CLE_LARGEUR)], ["30%", "62"], "le geste règle, sans écrire à chaque pas");
  poignee.dispatchEvent(evenement("pointerup"));
  egal(garde.get(CLE_LARGEUR), "30", "lâcher retient");
  verifier(!vue.classList.contains("panneau-se-regle"), "et rend le pointeur aux cadres");

  poignee.dispatchEvent(evenement("dblclick"));
  egal([proprietes["--panneau-largeur"], garde.has(CLE_LARGEUR)], [undefined, false], "double clic : la largeur d'origine");

  const refuse = () => { throw new Error("refusé"); };
  createLargeurDuPanneau({ doc: document, stockage: { getItem: refuse, setItem: refuse, removeItem: refuse } }).bind();
  poignee.dispatchEvent(evenement("keydown", { key: "Home" }));
  egal(proprietes["--panneau-largeur"], `${MINIMUM}%`, "un stockage refusé n'empêche pas de régler");
}

// ── Le début du message ────────────────────────────────────────────────
egal(debutDeDemande({ projet: "demo", nom: "rapport", titre: "Rapport", chemin: "" }, "demo"),
  "Dans la création « Rapport » (artifacts/rapport/) : ", "la page est nommée, avec son dossier");
egal(debutDeDemande({ projet: "autre", nom: "site", chemin: "plan.html" }, "demo"),
  "Dans la création « site » (artifacts/site/plan.html, projet autre) : ", "sa page et son projet s'il diffère");
verifier(!seChange({ genre: "service", nom: "bureau", connecteur: "qgis" }) && !seChange(null), "un service ne se change pas ainsi");

// ── Dans le panneau ────────────────────────────────────────────────────
{
  document.body.replaceChildren();
  const vue = poser("view-code");
  const fil = poser("fil", "main", vue);
  const panneau = poser("panneau", "aside", vue);
  for (const id of ["panneau-replier", "panneau-onglets", "panneau-ajouter", "panneau-outils", "panneau-agrandir",
    "panneau-note", "panneau-catalogue", "panneau-corps"]) poser(id, "div", panneau);
  poser("session-panneau-button", "button");
  const page = { id: "v1", genre: "creation", projet: "demo", nom: "rapport", titre: "Rapport", chemin: "", epingle: "conversation" };
  const prepares = [];
  const vuePanneau = createPanneauView({
    state: { view: "code", sessionId: "s1", slug: "demo", sessions: [], messages: [] },
    api: { panneauVues: async () => ({ vues: [page] }), listApps: async () => ({ artefacts: [] }) },
    render: () => {},
    preparerLeMessage: (t) => prepares.push(t),
  });
  vuePanneau.bind();
  vuePanneau.renderPanneau();
  await attendre();
  vuePanneau.ouvrir(true);
  const agrandir = document.getElementById("panneau-agrandir");
  const cadre = document.querySelector(".panneau-cadre");
  egal(agrandir.getAttribute("aria-label"), "Afficher le panneau en pleine largeur", "le geste dit ce qu'il fera");
  cliquer(agrandir);
  verifier(vue.classList.contains("panneau-agrandi") && fil.hasAttribute("inert"), "pleine largeur : le fil couvert est hors d'atteinte");
  verifier(!panneau.hasAttribute("inert"), "le panneau, lui, répond");
  egal(agrandir.getAttribute("aria-label"), "Revenir à côté du fil", "et le geste s'inverse");

  const demande = () => document.getElementById("panneau-outils").querySelectorAll("button")
    .find((b) => b.getAttribute("aria-label").startsWith("Demander un changement"));
  cliquer(demande());
  egal(prepares, ["Dans la création « Rapport » (artifacts/rapport/) : "], "le message s'ouvre avec la page citée");
  verifier(!vue.classList.contains("panneau-agrandi") && !fil.hasAttribute("inert"), "et le fil revient");
  verifier(document.querySelector(".panneau-cadre") === cadre, "sans recharger la page");

  cliquer(agrandir);
  vuePanneau.ouvrir(false);
  verifier(!fil.hasAttribute("inert"), "replier rend le fil");

  globalThis.matchMedia = () => ({ matches: true });
  vuePanneau.ouvrir(true);
  cliquer(demande());
  verifier(panneau.hidden, "au téléphone, le panneau se replie pour laisser écrire");
  delete globalThis.matchMedia;
}

// ── Dans le composeur ──────────────────────────────────────────────────
{
  document.body.replaceChildren();
  const champ = poser("composer-input", "textarea");
  champ.value = "";
  let saisies = 0;
  champ.addEventListener("input", () => { saisies += 1; });
  const { preparer } = createComposerInputController({ state: {}, api: {}, render: () => {} });
  preparer("Dans la page : ");
  egal([champ.value, saisies], ["Dans la page : ", 1], "le champ reçoit le début, et la page le sait");
  champ.value = "Dans la page : plus grand";
  preparer("Dans la page : ");
  egal(champ.value, "Dans la page : plus grand", "deux fois le geste ne cite qu'une fois");
  champ.value = "Déjà écrit";
  preparer("Dans la page : ");
  egal(champ.value, "Déjà écrit\n\nDans la page : ", "ce qui était écrit reste");
}

bilan("disposition-panneau");
