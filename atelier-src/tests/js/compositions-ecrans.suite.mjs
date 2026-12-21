// Les écrans des compositions, vus sur des données comme le moteur les écrit (relevé sur écrans garnis, 21/12).
//
// Ce que la suite garantit :
//   - une composition « validated » (l'état que le moteur écrit) se range dans « Validées » et se dit « validée » ;
//     « tested », l'ancien nom, se range avec elle ; jamais un mot anglais brut sur l'écran ;
//   - une date d'exécution lisible quel que soit son format (base « AAAA-MM-JJ HH:MM:SS » ou ISO avec Z) ;
//   - une entrée de la file du GPU sans nom de projet ne s'écrit pas « undefined ».

import { installerDom, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

installerDom();

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const { badgeStatutComposition, createConnectorsView, STATUTS_COMPOSITION } = await import("../../mcp_gateway/atelier/web/js/views/connectors.js");
const { createConnectorActions } = await import("../../mcp_gateway/atelier/web/js/controllers/connectors.js");
const { heureLisible } = await import("../../mcp_gateway/atelier/web/js/ui/executions.js");
const { panneauDuGpu } = await import("../../mcp_gateway/atelier/web/js/ui/file-du-gpu.js");
const { champZone } = await import("../../mcp_gateway/atelier/web/js/ui/compositeur/champs.js");

// ── Les états ───────────────────────────────────────────────────────────
egal(STATUTS_COMPOSITION.validated, "validée", "« validated », l'état du moteur, a son mot");
egal(STATUTS_COMPOSITION.tested, "validée", "l'ancien nom dit la même chose");
egal(badgeStatutComposition("validated").textContent, "validée", "la pastille le dit");
verifier(badgeStatutComposition("validated").className.includes("mcp-badge-stdio"), "et n'a pas la couleur d'un brouillon");
egal(badgeStatutComposition("temporary").textContent, "brouillon", "un brouillon reste un brouillon");

// ── La liste, rangée par état ───────────────────────────────────────────
{
  document.body.children.length = 0;
  const corps = document.createElement("div");
  corps.id = "connectors-detail-body";
  document.body.appendChild(corps);
  const state = S.createState();
  state.token = "session";
  state.view = "connecteurs";
  state.compositions = [
    { id: "c1", name: "veille_du_port", status: "production", steps: 2 },
    { id: "c2", name: "carte_h3", status: "validated", steps: 2 },
    { id: "c3", name: "ancienne", status: "tested", steps: 2 },
    { id: "c4", name: "studio", status: "temporary", steps: 7 },
  ];
  const holder = {};
  const vue = createConnectorsView({ state, actions: holder });
  const api = {
    listCompositionRuns: async () => ({ runs: [] }),
    fileDuGpu: async () => ({ file: [], ressources: [] }),
    listCompositions: async () => ({ compositions: state.compositions }),
    mcpTools: async () => ({ services: [] }),
  };
  Object.assign(holder, createConnectorActions({ state, api, render: () => vue.renderMcp(), renderMcp: () => vue.renderMcp(), logout() {}, openModal() {}, confirm: () => true, apresLaFenetre: (f) => f() }));
  holder.select("atelier", "compositions");
  await new Promise((r) => setImmediate(r));
  const t = texte(corps);
  porte(t, "Actives", "les actives ont leur rang");
  porte(t, "Validées", "les validées ont le leur");
  porte(t, "Brouillons", "les brouillons aussi");
  nePorte(t, "Testées", "plus de rang « Testées » : le moteur n'écrit pas cet état");
  nePorte(t, "validated", "aucun mot anglais brut");
  const rang = (titre) => {
    const i = t.indexOf(titre);
    return i;
  };
  verifier(rang("Validées") < t.indexOf("carte_h3") && t.indexOf("carte_h3") < rang("Brouillons"), "carte_h3 est rangée sous « Validées »");
  verifier(t.indexOf("ancienne") < rang("Brouillons"), "l'ancien nom est rangé avec les validées");
  verifier(t.indexOf("studio") > rang("Brouillons"), "le brouillon est sous « Brouillons »");
}

// ── Les dates ───────────────────────────────────────────────────────────
{
  const base = heureLisible("2026-12-19 13:00:00");
  const iso = heureLisible("2026-12-19T13:00:00.000Z");
  verifier(!base.includes("T") && !base.includes("Z"), "une date de la base se lit");
  egal(iso, base, "la même date au format ISO se lit pareil");
  egal(heureLisible("pas une date"), "pas une date", "ce qui n'est pas une date reste tel quel");
  egal(heureLisible(""), "", "pas de date, rien");
}

// ── La file du GPU ──────────────────────────────────────────────────────
{
  const t = texte(panneauDuGpu({ file: [{ position: 1, step_id: "rendu", run_id: "r1", detenteur: "genimg" }], ressources: [] }, {}, { maintenant: Date.now() }));
  nePorte(t, "undefined", "une entrée sans projet ne s'écrit pas « undefined »");
  porte(t, "Étape « rendu »", "mais dit l'étape");
}

// ── Les zones de texte du compositeur ───────────────────────────────────
{
  const technique = champZone({ libelle: "Valeur", valeur: "", surSaisie() {} }).saisie;
  verifier(!technique.classList.contains("champ-prose") && technique.spellcheck === false, "une zone technique garde la police fixe et pas de correcteur");
  const prose = champZone({ libelle: "Description", valeur: "", surSaisie() {}, prose: true }).saisie;
  verifier(prose.classList.contains("champ-prose") && prose.spellcheck === true, "une description est une zone de phrases, avec correcteur");
}

bilan("compositions-ecrans");
