// L'ajout guidé d'un connecteur : le bloc construit, le formulaire, et le chemin jusqu'à la passerelle.

import { EvenementSimule, installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { createState } from "../../mcp_gateway/atelier/web/js/state.js";
import { createConnectorActions } from "../../mcp_gateway/atelier/web/js/controllers/connectors.js";
import { blocDepuisAdresse, blocDepuisProgramme, formulaireAjout } from "../../mcp_gateway/atelier/web/js/ui/ajout-connecteur.js";

const doc = installerDom();
// Le catalogue lit l'aperçu par le réseau : une page vide suffit à ces épreuves.
globalThis.fetch = async () => new Response("{}", { status: 200, headers: { "content-type": "application/json" } });

// ── Le bloc d'un service distant ────────────────────────────────────────
egal(
  blocDepuisAdresse({ nom: "Météo France", url: " https://exemple.fr/mcp ", jeton: "abc", description: "Prévisions" }),
  { bloc: { "meteo-france": { url: "https://exemple.fr/mcp", _metadata: { name: "Météo France", description: "Prévisions" }, headers: { Authorization: "Bearer abc" } } } },
  "une adresse, un jeton et une description font un bloc complet, identifiant tiré du nom",
);
egal(blocDepuisAdresse({ nom: "X", url: "https://x.fr", jeton: "Bearer deja" }).bloc.x.headers, { Authorization: "Bearer deja" }, "un jeton déjà préfixé n'est pas préfixé deux fois");
egal(Object.keys(blocDepuisAdresse({ nom: "X", url: "https://x.fr" }).bloc.x), ["url", "_metadata"], "sans jeton, aucun en-tête d'accès");
verifier(blocDepuisAdresse({ nom: "", url: "https://x.fr" }).erreur.includes("nom"), "sans nom, la demande est refusée et dit pourquoi");
verifier(blocDepuisAdresse({ nom: "X", url: "" }).erreur.includes("adresse"), "sans adresse, idem");
verifier(blocDepuisAdresse({ nom: "X", url: "ftp://x.fr" }).erreur.includes("https"), "une adresse qui n'est pas web est refusée");
verifier(blocDepuisAdresse({ nom: "!!!", url: "https://x.fr" }).erreur.includes("identifiant"), "un nom sans lettre ni chiffre est refusé");
verifier(!JSON.stringify(blocDepuisAdresse({ nom: "X", url: "ftp://x", jeton: "secret-123" })).includes("secret-123"), "une erreur ne recopie jamais le jeton");

// ── Le bloc d'un programme local ────────────────────────────────────────
egal(
  blocDepuisProgramme({ nom: "Fichiers", commande: " npx ", args: "-y\r\n@srv/fichiers\n\n/data " }),
  { bloc: { fichiers: { command: "npx", args: ["-y", "@srv/fichiers", "/data"], _metadata: { name: "Fichiers" } } } },
  "les arguments se saisissent un par ligne, lignes vides ignorées",
);
verifier(blocDepuisProgramme({ nom: "F", commande: "" }).erreur.includes("commande"), "sans commande, refusé");

// ── Le formulaire ───────────────────────────────────────────────────────
{
  const vu = [];
  const actions = { mode: (m) => vu.push(["mode", m]), changer: (c, v) => vu.push([c, v]), ajouter: () => vu.push("ajouter"), annuler: () => vu.push("annuler") };
  const valeurs = { nom: "", url: "", jeton: "", description: "", commande: "", args: "", json: "" };
  const f = formulaireAjout({ mode: "adresse", valeurs, actions, doc });
  egal(f.querySelectorAll("input").filter((i) => i.type === "radio").map((r) => r.checked), [true, false, false], "trois façons, l'adresse choisie");
  verifier(f.querySelector("#ajout-jeton").type === "password", "le jeton est un champ masqué");
  verifier(f.querySelectorAll("label").some((l) => l.getAttribute("for") === "ajout-url"), "chaque champ a son libellé");
  f.querySelector("#ajout-nom").value = "Météo";
  f.querySelector("#ajout-nom").dispatchEvent(new EvenementSimule("input", { bubbles: true }));
  egal(vu.at(-1), ["nom", "Météo"], "saisir un champ le dit");
  f.querySelectorAll("input").filter((i) => i.type === "radio")[1].dispatchEvent(new EvenementSimule("change", { bubbles: true }));
  egal(vu.at(-1), ["mode", "programme"], "choisir une autre façon le dit");
  f.dispatchEvent(new EvenementSimule("submit", { bubbles: true }));
  egal(vu.at(-1), "ajouter", "valider le formulaire ajoute");
  verifier(formulaireAjout({ mode: "programme", valeurs, actions, doc }).querySelector("#ajout-commande") !== null, "le mode programme demande la commande");
  verifier(formulaireAjout({ mode: "json", valeurs, actions, doc }).querySelector("#mcp-import") !== null, "le mode déclaration garde son champ historique");
  verifier(formulaireAjout({ mode: "adresse", valeurs, actions, erreur: "Donnez un nom", doc }).textContent.includes("Donnez un nom"), "une erreur se dit dans le formulaire");
  const occupe = formulaireAjout({ mode: "adresse", valeurs, actions, travail: "Analyse : on demande ses outils…", doc });
  verifier(occupe.querySelector("#btn-mcp-import").disabled, "pendant l'analyse, on ne peut pas ajouter de nouveau");
}

// ── Le contrôleur, avec une passerelle simulée ──────────────────────────
function monde({ refus = null } = {}) {
  const state = createState();
  state.token = "t";
  const appels = [];
  const api = {
    importMcpServers: async (_t, bloc) => {
      appels.push(["import", bloc]);
      if (refus) throw Object.assign(new Error(refus), { status: 400 });
      return {};
    },
    reprobeMcpPool: async () => appels.push(["sonde"]),
    getMcpProfiles: async () => ({ org: [], custom: [] }),
    listCompositions: async () => ({ compositions: [] }),
  };
  const ctrl = createConnectorActions({ state, api, render: () => {}, renderMcp: () => {}, logout: () => {}, openModal: () => {}, confirm: () => true, apresLaFenetre: (f) => f() });
  return { state, ctrl, appels };
}

{
  const m = monde();
  m.ctrl.ajoutChanger("nom", "");
  await m.ctrl.ajouterGuide();
  verifier(m.state.ajoutConnecteur.erreur.includes("nom"), "sans nom, rien ne part et le formulaire le dit");
  egal(m.appels.length, 0, "la passerelle n'est pas appelée");

  m.ctrl.ajoutChanger("nom", "Météo");
  m.ctrl.ajoutChanger("url", "https://exemple.fr/mcp");
  m.ctrl.ajoutChanger("jeton", "s3cret");
  await m.ctrl.ajouterGuide();
  egal(m.appels[0][0], "import", "un formulaire valide envoie le bloc");
  egal(m.appels[0][1].meteo.url, "https://exemple.fr/mcp", "le bloc est celui de l'adresse");
  egal(m.appels[1], ["sonde"], "puis la passerelle sonde ses outils");
  egal(m.state.ajoutConnecteur.valeurs.jeton, "", "le jeton n'est plus en mémoire de la page après l'ajout");
  egal(m.state.ajoutConnecteur.valeurs.nom, "", "ni le reste de la saisie");
}
{
  const m = monde({ refus: "Nom déjà pris" });
  m.ctrl.ajoutChanger("nom", "Météo");
  m.ctrl.ajoutChanger("url", "https://exemple.fr/mcp");
  m.ctrl.ajoutChanger("jeton", "s3cret");
  await m.ctrl.ajouterGuide();
  egal(m.state.ajoutConnecteur.erreur, "Nom déjà pris", "un refus se dit dans le formulaire");
  egal(m.state.ajoutConnecteur.valeurs.url, "https://exemple.fr/mcp", "et la saisie reste pour être corrigée");
}
{
  const m = monde();
  m.ctrl.ajoutMode("json");
  m.ctrl.ajoutChanger("json", "pas du json");
  await m.ctrl.ajouterGuide();
  egal(m.state.ajoutConnecteur.erreur, "JSON invalide", "une déclaration illisible est refusée");
  m.ctrl.ajoutChanger("json", '{"mcpServers":{"a":{"url":"https://a.fr"}}}');
  await m.ctrl.ajouterGuide();
  egal(m.appels[0], ["import", { a: { url: "https://a.fr" } }], "une déclaration collée part telle quelle, sans l'enveloppe");
  m.ctrl.ajoutMode("adresse");
  m.ctrl.ajoutChanger("jeton", "x");
  m.ctrl.cancelNew();
  egal(m.state.ajoutConnecteur.valeurs.jeton, "", "annuler efface la saisie, jeton compris");
}

bilan("ajout-connecteur");
