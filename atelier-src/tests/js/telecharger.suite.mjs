// Télécharger une création : depuis sa fiche du catalogue et depuis son onglet.
//
//   - le nom du fichier est celui que dit l'Atelier ;
//   - le bouton n'existe que là où il y a des fichiers à donner : ni
//     application serveur, ni manifeste invalide, ni bureau ;
//   - un échec se dit et rend le bouton ; un double clic ne télécharge pas deux fois ;
//   - un échec arrivé après un changement de conversation ne s'affiche pas dans l'autre.

import { berceau, cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, porte, verifier } from "./verifier.mjs";

import { nomDuFichier, telechargerApp } from "../../mcp_gateway/atelier/web/js/api.js";
import { enregistrerSurLePoste } from "../../mcp_gateway/atelier/web/js/ui/telechargement.js";
import { NOMS_ICONES } from "../../mcp_gateway/atelier/web/js/ui/icones.js";
import { rendrePanneauApplications } from "../../mcp_gateway/atelier/web/js/views/applications.js";
import { createPanneauView, vueDeService } from "../../mcp_gateway/atelier/web/js/views/panneau.js";

const attendre = async () => {
  for (let i = 0; i < 12; i++) await Promise.resolve();
};
const bouton = (racine, libelle) => racine.querySelectorAll("button").find((b) => texte(b) === libelle);

// ── Le nom du fichier ───────────────────────────────────────────────────
{
  egal(nomDuFichier('attachment; filename="site.zip"', "x"), "site.zip", "nom simple");
  egal(nomDuFichier("attachment; filename*=utf-8''site.%C3%A9t%C3%A9", "x"), "site.été", "nom encodé");
  egal(nomDuFichier("attachment; filename*=utf-8''%E0%A4%A", "x"), "x", "encodage cassé : le nom de la création");
  egal(nomDuFichier(null, "x"), "x", "sans en-tête : le nom de la création");
}

// ── La requête ──────────────────────────────────────────────────────────
{
  const demandes = [];
  globalThis.fetch = async (url, init) => {
    demandes.push([url, init.headers["X-Atelier-Interface"]]);
    return new Response("abc", { status: 200, headers: { "Content-Disposition": 'attachment; filename="site.zip"' } });
  };
  const fichier = await telechargerApp("demo", "site");
  egal(demandes, [["/v1/apps/demo/site/telecharger", "1"]], "une requête, avec l'en-tête de l'interface");
  egal([fichier.nom, await fichier.blob.text()], ["site.zip", "abc"], "le nom et les octets");
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: "aucun fichier" }), { status: 409 });
  let refus = "";
  await telechargerApp("demo", "vide").catch((e) => (refus = e.message));
  egal(refus, "aucun fichier", "un refus dit sa raison");
}

// ── Le fichier donné au navigateur ──────────────────────────────────────
{
  berceau();
  const liens = [];
  const creer = document.createElement.bind(document);
  document.createElement = (balise) => {
    const n = creer(balise);
    if (balise === "a") n.addEventListener("click", () => liens.push([n.getAttribute("download"), n.getAttribute("href")]));
    return n;
  };
  const rendues = [];
  const urls = { createObjectURL: () => "blob:1", revokeObjectURL: (u) => rendues.push(u) };
  const plus_tard = [];
  enregistrerSurLePoste({ nom: "site.zip", blob: new Blob(["a"]) }, { urls, planifier: (f) => plus_tard.push(f) });
  document.createElement = creer;
  egal(liens, [["site.zip", "blob:1"]], "un lien de téléchargement, au bon nom");
  egal(rendues, [], "l'adresse vit encore le temps que le navigateur la lise");
  plus_tard.forEach((f) => f());
  egal(rendues, ["blob:1"], "puis elle est rendue");
  egal(document.body.querySelectorAll("a").length, 0, "le lien ne reste pas dans la page");
}

// ── La fiche du catalogue ───────────────────────────────────────────────
{
  verifier(NOMS_ICONES.includes("telecharger"), "l'icône existe");
  const conteneur = berceau();
  const demandes = [];
  let finir;
  const rendre = (telecharger) =>
    rendrePanneauApplications(
      conteneur,
      {
        slug: "demo", expose: true, artefactsUrl: "/a/",
        artefacts: [
          { nom: "site", titre: "Site", mode: "autonome", etat: "statique" },
          { nom: "voix", titre: "Voix", mode: "serveur", etat: "arrete" },
          { nom: "casse", titre: "Cassé", mode: "invalide", etat: "invalide" },
        ],
      },
      { montrer: () => {}, recharger: async () => {}, telecharger },
    );
  const fiche = (nom) => conteneur.querySelectorAll(".apps-ligne").find((l) => l.dataset.app === nom);
  rendre((nom) => (demandes.push(nom), new Promise((ok, non) => (finir = { ok, non }))));
  verifier(!bouton(fiche("voix"), "Télécharger"), "pas sur une application serveur");
  verifier(!bouton(fiche("casse"), "Télécharger"), "pas sur un manifeste invalide");
  const b = bouton(fiche("site"), "Télécharger");
  verifier(b, "une page autonome se télécharge");
  cliquer(b);
  cliquer(b);
  await attendre();
  egal(demandes, ["site"], "un double clic ne demande qu'une fois");
  egal(texte(b), "Préparation…", "l'attente se dit");
  finir.non(new Error("aucun fichier"));
  await attendre();
  porte(texte(fiche("site")), "Téléchargement impossible : aucun fichier", "l'échec se dit sur la fiche");
  verifier(texte(b) === "Télécharger" && !b.hasAttribute("disabled"), "le bouton se rend");
  cliquer(b);
  finir.ok();
  await attendre();
  verifier(!texte(fiche("site")).includes("impossible"), "une réussite efface l'échec d'avant");
  rendre(undefined);
  verifier(!bouton(fiche("site"), "Télécharger"), "sans l'action, pas de bouton mort");
}

// ── L'onglet ────────────────────────────────────────────────────────────
{
  for (const id of ["panneau", "view-code", "session-panneau-button", "panneau-onglets", "panneau-outils",
    "panneau-catalogue", "panneau-corps", "panneau-note", "panneau-ajouter", "panneau-replier"]) {
    const n = document.createElement("div");
    n.id = id;
    document.body.appendChild(n);
  }
  const vue = (nom, plus = {}) => ({ id: `v_${nom}`, genre: "creation", projet: "autre", nom, titre: nom, epingle: "conversation", ...plus });
  const demandes = [];
  let finir;
  const api = {
    panneauVues: async () => ({ vues: [] }),
    listApps: async () => ({ expose: true, artefacts: [] }),
    artifactsUrl: () => "/a/",
    telechargerApp: (slug, nom) => (demandes.push([slug, nom]), new Promise((ok, non) => (finir = { ok, non }))),
  };
  const state = { view: "code", sessionId: "s1", slug: "demo", sessions: [] };
  const panneau = createPanneauView({ state, api, render: () => {} });
  panneau.renderPanneau();
  await attendre();
  const outils = () => document.getElementById("panneau-outils");
  const note = document.getElementById("panneau-note");

  panneau.montrer(vueDeService({ connecteur: "blender", nom: "bureau", genre: "bureau", titre: "Bureau" }));
  verifier(!bouton(outils(), "Télécharger"), "un bureau ne se télécharge pas");
  panneau.montrer(vue("voix", { serveur: true }));
  verifier(!bouton(outils(), "Télécharger"), "ni une application serveur");

  panneau.montrer(vue("site", { serveur: false }));
  const cadre = document.querySelectorAll(".panneau-cadre").length;
  cliquer(bouton(outils(), "Télécharger"));
  await attendre();
  egal(demandes, [["autre", "site"]], "le projet de la vue, pas celui de la conversation");
  const attente = bouton(outils(), "Préparation…");
  verifier(attente && attente.disabled, "l'attente se dit, le bouton est inerte");
  finir.non(new Error("aucun fichier"));
  await attendre();
  porte(texte(note), "Téléchargement impossible : aucun fichier", "l'échec se dit dans le panneau");
  verifier(bouton(outils(), "Télécharger"), "le bouton revient");
  egal(document.querySelectorAll(".panneau-cadre").length, cadre, "télécharger ne touche pas à la page affichée");

  cliquer(bouton(outils(), "Télécharger"));
  state.sessionId = "s2";
  panneau.renderPanneau();
  await attendre();
  panneau.ouvrir(true);
  finir.non(new Error("trop tard"));
  await attendre();
  verifier(!texte(note).includes("trop tard"), "l'échec d'une conversation ne s'affiche pas dans une autre");
}

bilan("telecharger");
