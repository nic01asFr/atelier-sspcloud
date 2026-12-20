// Ma mémoire : écrire soi-même ce qu'on veut qu'on retienne, et des erreurs dites en mots.

import { EvenementSimule, installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { PARTIES_A_ECRIRE, createMemoireActions, messageDeLaMemoire, rendreMemoire } from "../../mcp_gateway/atelier/web/js/views/memoire.js";

const doc = installerDom();

// ── Les erreurs ─────────────────────────────────────────────────────────
verifier(messageDeLaMemoire("wikichat : HTTP 404").includes("La mémoire ne répond pas"), "un code brut devient une phrase");
verifier(!/wikichat/i.test(messageDeLaMemoire("wikichat : HTTP 404")), "le nom du service ne s'affiche pas");
verifier(messageDeLaMemoire("wikichat : HTTP 502").includes("502"), "le code reste lisible, pour qui le relaie");
egal(messageDeLaMemoire("wikichat ne répond pas"), "la mémoire ne répond pas", "sans code, le nom du service est remplacé");
egal(messageDeLaMemoire("Texte trop long"), "Texte trop long", "une autre erreur passe telle quelle");
egal(messageDeLaMemoire(""), "", "pas d'erreur, rien à dire");

// ── L'écran ─────────────────────────────────────────────────────────────
const DONNEES = { elements: [], propositions_en_attente: [] };
function actionsDe(appels = []) {
  const f = (nom) => (...a) => appels.push([nom, ...a]);
  return { charger: f("charger"), editer: f("editer"), corriger: f("corriger"), demanderOubli: f("oubli"), oublier: f("oublier"), voirAValider: f("voir"), ajouter: f("ajouter"), ouvrirAjout: f("ouvrirAjout"), fermerAjout: f("fermerAjout") };
}
const bouton = (n, l) => n.querySelectorAll("button").find((b) => b.textContent === l);

{
  const appels = [];
  const c = doc.createElement("div");
  rendreMemoire(c, { memoire: { charge: true, donnees: DONNEES } }, actionsDe(appels));
  egal(c.querySelectorAll("button").filter((b) => b.textContent === "Ajouter").length, PARTIES_A_ECRIRE.length, "« Ajouter » sur « Qui vous êtes » et « Vos préférences » seulement");
  c.querySelectorAll("button").filter((b) => b.textContent === "Ajouter")[1].click();
  egal(appels[0], ["ouvrirAjout", "preference"], "le bouton ouvre l'ajout de la bonne partie");
}
{
  const appels = [];
  const m = { charge: true, donnees: DONNEES, ajout: { type: "preference", texte: "" } };
  const c = doc.createElement("div");
  rendreMemoire(c, { memoire: m }, actionsDe(appels));
  const champ = c.querySelector("#memoire-ajout-texte");
  verifier(champ && champ.maxLength === 300, "un champ limité à 300 signes, comme la commande");
  verifier(c.querySelectorAll("label").some((l) => l.getAttribute("for") === "memoire-ajout-texte"), "le champ a son libellé");
  champ.value = "Réponses courtes";
  champ.dispatchEvent(new EvenementSimule("input", { bubbles: true }));
  c.querySelector("form").dispatchEvent(new EvenementSimule("submit", { bubbles: true }));
  egal(appels.at(-1), ["ajouter", "preference", "Réponses courtes"], "valider retient la saisie dans la bonne partie");
  verifier(c.querySelectorAll("button").filter((b) => b.textContent === "Ajouter").length === 1, "pendant l'ajout, la partie ouverte n'offre plus « Ajouter »");
}
{
  const appels = [];
  const c = doc.createElement("div");
  rendreMemoire(c, { memoire: { charge: true, erreur: "wikichat : HTTP 404", donnees: {} } }, actionsDe(appels));
  verifier(c.textContent.includes("La mémoire ne répond pas"), "l'erreur se dit en mots");
  verifier(c.querySelectorAll("p").some((p) => p.getAttribute("role") === "alert"), "annoncée aux lecteurs d'écran");
  bouton(c, "Réessayer").click();
  egal(appels[0], ["charger"], "« Réessayer » relit la mémoire");
}

{
  // Ouvert par un geste, le champ prend le focus, une seule fois.
  const m = { charge: true, donnees: DONNEES, ajout: { type: "profil", texte: "", focus: true } };
  const c = doc.createElement("div");
  doc.body.appendChild(c);
  rendreMemoire(c, { memoire: m }, actionsDe());
  await Promise.resolve();
  verifier(doc.actif === c.querySelector("#memoire-ajout-texte"), "le champ prend le focus à l'ouverture");
  doc.actif = null;
  rendreMemoire(c, { memoire: m }, actionsDe());
  await Promise.resolve();
  verifier(doc.actif === null, "un rendu de plus ne reprend pas le focus");
}

// ── Les gestes ──────────────────────────────────────────────────────────
function monde({ refus = "" } = {}) {
  const state = {};
  const appels = [];
  const api = {
    executerCommande: async (nom, args) => {
      appels.push([nom, args]);
      if (nom === "atelier_memoire") return { resultat: DONNEES };
      if (refus) throw new Error(refus);
      return { resultat: {} };
    },
  };
  return { state, appels, a: createMemoireActions({ state, api, render: () => {} }) };
}
{
  const { state, appels, a } = monde();
  a.ouvrirAjout("profil");
  egal(state.memoire.ajout.type, "profil", "ouvrir l'ajout pose la partie");
  await a.ajouter("profil", "  Travaille au Cerema ");
  egal(appels[0], ["atelier_memoire_retenir", { type: "profil", texte: "Travaille au Cerema" }], "ajouter appelle la commande avec le texte nettoyé");
  egal(state.memoire.ajout, null, "le formulaire se ferme");
  verifier(appels.some((x) => x[0] === "atelier_memoire"), "puis la mémoire est relue");
}
{
  const { state, appels, a } = monde();
  await a.ajouter("profil", "   ");
  verifier(state.memoire.erreur.includes("Écrivez"), "un texte vide n'est pas envoyé et le dit");
  egal(appels.length, 0, "la passerelle n'est pas appelée");
}
{
  const { state, a } = monde({ refus: "type : profil, preference" });
  await a.ajouter("profil", "x");
  egal(state.memoire.erreur, "type : profil, preference", "le refus d'un geste reste lisible après la relecture");
}

bilan("memoire-ecrire");
