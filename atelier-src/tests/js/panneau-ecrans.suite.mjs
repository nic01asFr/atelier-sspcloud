// Le panneau et les applications, relevés sur un panneau garni.
//
// Ce que ces défauts avaient en commun : on ne les voyait qu'avec plusieurs
// créations, dont une cassée, une qui ne démarre pas, et des onglets qui débordent.
//   - un démarrage ou un arrêt qui échoue le dit sur la fiche, et rend son bouton ;
//   - « Copier l'URL » dit « Copiée », puis reprend son nom ;
//   - une fiche au manifeste invalide dit pourquoi, et n'offre ni Ouvrir, ni Démarrer ;
//   - les onglets se parcourent aux flèches, en boucle, Début et Fin ;
//   - un bureau dit sa portée (un par projet, commun, ou qui suit le projet) ;
//   - les cibles du panneau font au moins 44 px.

import { berceau, cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, porte, verifier } from "./verifier.mjs";

import { ongletVoisin, porteeDuService } from "../../mcp_gateway/atelier/web/js/views/panneau.js";
import { rendrePanneauApplications } from "../../mcp_gateway/atelier/web/js/views/applications.js";
import { readFileSync } from "node:fs";

const attendre = async () => {
  for (let i = 0; i < 8; i++) await Promise.resolve();
};
const bouton = (racine, libelle) => racine.querySelectorAll("button").find((b) => b.textContent === libelle);
const ligne = (racine, nom) => racine.querySelectorAll(".apps-ligne").find((l) => l.dataset.app === nom);

// ── Un geste qui échoue se dit ──────────────────────────────────────────
{
  const conteneur = berceau();
  const appels = [];
  const actions = {
    demarrer: async () => {
      throw new Error("port 8000 déjà pris");
    },
    arreter: async () => appels.push("arreter"),
    journal: async () => "",
    copier: async () => appels.push("copier"),
    recharger: async () => appels.push("recharger"),
  };
  rendrePanneauApplications(
    conteneur,
    { slug: "demo", expose: true, artefacts: [{ nom: "export", titre: "Export", mode: "serveur", etat: "arrete" }], artefactsUrl: "/a/" },
    actions,
  );
  const fiche = ligne(conteneur, "export");
  cliquer(bouton(fiche, "Démarrer"));
  await attendre();
  porte(texte(fiche), "Démarrage impossible : port 8000 déjà pris", "l'échec se dit sur la fiche");
  verifier(fiche.querySelectorAll("div").some((d) => d.getAttribute("role") === "alert"), "l'échec est annoncé (role=alert)");
  verifier(!bouton(fiche, "Démarrer").hasAttribute("disabled"), "le bouton se rend : on peut réessayer");
  verifier(!appels.includes("recharger"), "un échec ne redessine pas la fiche, son message resterait invisible");
}

// ── Copier l'URL ────────────────────────────────────────────────────────
{
  const conteneur = berceau();
  const planifies = [];
  const actions = {
    demarrer: async () => {},
    arreter: async () => {},
    journal: async () => "",
    copier: async () => {},
    recharger: async () => {},
    planifier: (fn) => planifies.push(fn),
  };
  rendrePanneauApplications(
    conteneur,
    { slug: "demo", expose: true, artefacts: [{ nom: "carte", titre: "Carte", mode: "serveur", etat: "pret", url: "https://apps.test/carte/" }], artefactsUrl: "/a/" },
    actions,
  );
  const b = bouton(ligne(conteneur, "carte"), "Copier l'URL");
  cliquer(b);
  await attendre();
  egal(b.textContent, "Copiée", "la copie se confirme");
  planifies.forEach((fn) => fn());
  egal(b.textContent, "Copier l'URL", "puis le bouton reprend son nom");
}

// ── Un manifeste invalide dit pourquoi ──────────────────────────────────
{
  const conteneur = berceau();
  const actions = { demarrer: async () => {}, arreter: async () => {}, journal: async () => "", copier: async () => {}, recharger: async () => {} };
  rendrePanneauApplications(
    conteneur,
    { slug: "demo", expose: true, artefacts: [{ nom: "vieux", titre: "", mode: "serveur", etat: "invalide", raison: "artefact.json illisible" }], artefactsUrl: "/a/" },
    actions,
  );
  const fiche = ligne(conteneur, "vieux");
  porte(texte(fiche), "artefact.json illisible", "la raison se lit");
  verifier(!bouton(fiche, "Démarrer") && !bouton(fiche, "Ouvrir"), "ni Démarrer ni Ouvrir");
  verifier(bouton(fiche, "Journal"), "le journal reste lisible : c'est là qu'on cherche pourquoi");
}

// ── Les onglets aux flèches ─────────────────────────────────────────────
{
  const vues = [{ id: "a" }, { id: "b" }, { id: "c" }];
  egal(ongletVoisin(vues, "a", "ArrowRight").id, "b", "→ passe au suivant");
  egal(ongletVoisin(vues, "c", "ArrowRight").id, "a", "→ au dernier reboucle");
  egal(ongletVoisin(vues, "a", "ArrowLeft").id, "c", "← au premier reboucle");
  egal(ongletVoisin(vues, "b", "Home").id, "a", "Début va au premier");
  egal(ongletVoisin(vues, "b", "End").id, "c", "Fin va au dernier");
  egal(ongletVoisin(vues, "b", "x"), null, "une autre touche ne déplace rien");
  egal(ongletVoisin([{ id: "a" }], "a", "ArrowRight"), null, "un seul onglet : rien à parcourir");
  egal(ongletVoisin(vues, "inconnu", "ArrowRight"), null, "un onglet inconnu ne déplace rien");
}

// ── La portée d'un bureau ───────────────────────────────────────────────
egal(porteeDuService({ par_projet: true }), "un par projet", "un bureau par projet");
egal(porteeDuService({ suit_le_projet: true }), "commun, ouvre la scène du projet", "un bureau commun qui suit le projet");
egal(porteeDuService({}), "commun à tous les projets", "un bureau commun");

// ── Les cibles : 44 px, déclarées ───────────────────────────────────────
{
  const css = readFileSync(new URL("../../mcp_gateway/atelier/web/css/app.css", import.meta.url), "utf8").replace(/\r\n/g, "\n");
  const regle = (selecteur) => {
    const i = css.indexOf(`\n${selecteur} {`);
    return i < 0 ? "" : css.slice(i, css.indexOf("}", i));
  };
  verifier(regle(".panneau-btn").includes("min-height: var(--cible)"), "les gestes du panneau font 44 px");
  verifier(regle(".panneau-ajouter").includes("width: var(--cible)"), "le « + » fait 44 px");
  verifier(regle(".panneau-onglet-fermer").includes("width: var(--cible)"), "la croix d'un onglet fait 44 px");
  verifier(!regle(".apps-gestes").includes("grid-row"), "les gestes d'une fiche passent sous son nom");
}

bilan("panneau-ecrans");
