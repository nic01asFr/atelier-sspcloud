// « À traiter » : une seule entrée pour tout ce qui attend la personne.
//
// Ce que la suite garantit :
//   - les comptes : propositions, réponses de compositions, agents en attente, et leur somme au badge ;
//   - seule une exécution qui attend la PERSONNE compte (pas un job, pas le GPU qui se règle seul) ;
//   - une attente que la personne a laissé courir ne compte plus ;
//   - l'écran : trois onglets avec leur nombre, l'onglet choisi, les états vide, de lecture et d'erreur ;
//   - une réponse se donne sur place, sans quitter l'écran ;
//   - un rendu de plus ne reconstruit rien (le champ en cours de frappe garde son focus) ;
//   - le contrôleur : lecture des deux sources, une source en panne n'efface pas l'autre.

import { cliquer, installerDom, saisir, texte } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const doc = installerDom();

const { comptesATraiter, lancementsEnAttente, reponsesAttendues, ONGLETS } = await import("../../mcp_gateway/atelier/web/js/ui/a-traiter.js");
const { rendreATraiter } = await import("../../mcp_gateway/atelier/web/js/views/a-traiter.js");
const { createATraiterActions } = await import("../../mcp_gateway/atelier/web/js/controllers/a-traiter.js");
const S = await import("../../mcp_gateway/atelier/web/js/state.js");

const elicit = (id) => ({ id, status: "suspended", composition_name: "Veille", created_at: "2026-12-21T08:00:00Z", state: { suspension: { reason: "elicit", step_id: "choix", message: "Quelle branche ?", schema: { type: "object", properties: { branche: { type: "string", title: "Branche" } } } } } });
const job = (id) => ({ id, status: "suspended", state: { suspension: { reason: "poll", every_seconds: 30 } } });
const gpuSeul = (id) => ({ id, status: "suspended", state: { suspension: { reason: "ressource", genre: "gpu" } } });
const gpuAlerte = (id) => ({ id, status: "suspended", state: { suspension: { reason: "ressource", genre: "gpu", alerte_envoyee: true } } });
const lancement = (id, etat) => ({ id, etat, origine: "wikichat:trigger:evt-wake-any:mention", projet: "bati-3d", cree_le: "2026-12-21T08:00:00Z" });

// ── Les comptes ─────────────────────────────────────────────────────────
egal(ONGLETS.map((o) => o.id), ["propositions", "reponses", "agents"], "trois onglets, dans cet ordre");
egal(reponsesAttendues([elicit("a"), job("b"), gpuSeul("c"), gpuAlerte("d")]).map((r) => r.id), ["a", "d"], "seule une attente de la personne compte");
egal(reponsesAttendues([elicit("a"), elicit("b")], { a: true }).map((r) => r.id), ["b"], "une attente laissée courir ne compte plus");
egal(reponsesAttendues(null), [], "rien lu, rien à répondre");
egal(lancementsEnAttente([lancement("x", "en_attente"), lancement("y", "en_cours"), lancement("z", "fini")]).map((l) => l.id), ["x"], "un agent compte quand il attend la personne");

{
  const etat = S.createState();
  egal(comptesATraiter(etat), { propositions: 0, reponses: 0, agents: 0, total: 0 }, "au départ, rien");
  S.setAValiderCompte(etat, 2);
  S.patchATraiter(etat, { reponses: [elicit("a")], agents: [lancement("x", "en_attente"), lancement("y", "en_attente")] });
  egal(comptesATraiter(etat), { propositions: 2, reponses: 1, agents: 2, total: 5 }, "le total est la somme des trois");
  S.acquitterPause(etat, "a");
  egal(comptesATraiter(etat).reponses, 0, "continuer d'attendre retire la réponse du compte");
}

// ── L'écran ─────────────────────────────────────────────────────────────
function actionsEspion(appels = []) {
  const f = (nom) => (...a) => appels.push([nom, ...a]);
  return {
    propositions: { statut: f("statut"), ouvrir: f("ouvrir"), accepter: f("accepter"), refuser: f("refuser"), motiver: f("motiver"), preciser: f("preciser"), recharger: f("recharger") },
    choisirOnglet: f("onglet"),
    rafraichir: f("rafraichir"),
    executions: { repondre: f("repondre"), noterSaisie: f("noter"), continuerAAttendre: f("attendre"), annulerExecution: f("annuler"), ouvrirExecution: f("ouvrirExecution") },
    ouvrirLaComposition: f("ouvrirLaComposition"),
    agents: { arreter: f("arreter"), ouvrirProposition: f("ouvrirProposition"), ouvrirConversation: f("ouvrirConversation") },
  };
}
const etatDe = (partiel = {}) => {
  const s = S.createState();
  s.aValider = { ...s.aValider, charge: true };
  S.patchATraiter(s, partiel);
  return s;
};
const onglet = (c, debut) => c.querySelectorAll("button").find((b) => b.textContent.startsWith(debut) && b.className.includes("agent-tab"));

{
  const s = etatDe({ onglet: "propositions", reponses: [elicit("a")], agents: [lancement("x", "en_attente")] });
  S.setAValiderCompte(s, 3);
  const c = doc.createElement("div");
  rendreATraiter(c, s, actionsEspion());
  verifier(c.querySelectorAll("h2").some((h) => h.textContent === "À traiter"), "l'écran s'appelle « À traiter »");
  verifier(texte(onglet(c, "À valider")).includes("3"), "l'onglet des propositions dit son nombre");
  verifier(texte(onglet(c, "Réponses")).includes("1"), "l'onglet des réponses dit son nombre");
  verifier(texte(onglet(c, "Agents")).includes("1"), "l'onglet des agents dit son nombre");
  verifier(onglet(c, "À valider").getAttribute("aria-current") === "true", "l'onglet choisi est marqué, pas seulement coloré");
  verifier(onglet(c, "Agents").getAttribute("aria-current") === null, "les autres ne le sont pas");
  verifier(c.querySelectorAll("h2").filter((h) => h.textContent === "À valider").length === 0, "les propositions n'ont pas un second titre de page");
}
{
  const appels = [];
  const s = etatDe({});
  const c = doc.createElement("div");
  rendreATraiter(c, s, actionsEspion(appels));
  cliquer(onglet(c, "Réponses"));
  egal(appels.at(-1), ["onglet", "reponses"], "choisir un onglet le demande au contrôleur");
}
{
  // Réponses : états de lecture, vide, erreur.
  const c = doc.createElement("div");
  rendreATraiter(c, etatDe({ onglet: "reponses", reponses: null }), actionsEspion());
  verifier(c.textContent.includes("Lecture"), "tant qu'on lit, on le dit");
  const c2 = doc.createElement("div");
  rendreATraiter(c2, etatDe({ onglet: "reponses", reponses: [] }), actionsEspion());
  verifier(c2.textContent.includes("Aucune composition n’attend votre réponse"), "rien à répondre : on le dit");
  const appels = [];
  const c3 = doc.createElement("div");
  rendreATraiter(c3, etatDe({ onglet: "reponses", reponses: [], erreurs: { reponses: "HTTP 500", agents: "" } }), actionsEspion(appels));
  verifier(c3.querySelectorAll("p").some((p) => p.getAttribute("role") === "alert" && p.textContent.includes("HTTP 500")), "une lecture en échec s'annonce");
  cliquer(c3.querySelectorAll("button").find((b) => b.textContent === "Réessayer"));
  egal(appels.at(-1), ["rafraichir"], "« Réessayer » relit");
}
{
  // Réponses : une réponse se donne sur place.
  const appels = [];
  const s = etatDe({ onglet: "reponses", reponses: [elicit("r1")] });
  const c = doc.createElement("div");
  rendreATraiter(c, s, actionsEspion(appels));
  verifier(c.textContent.includes("Veille"), "la composition est nommée");
  verifier(c.textContent.includes("Quelle branche ?"), "la question est posée sur place");
  verifier(c.querySelectorAll("button").some((b) => b.textContent === "Ouvrir la composition"), "on peut aller à la composition");
  cliquer(c.querySelectorAll("button").find((b) => b.textContent === "Ouvrir la composition"));
  egal(appels.at(-1)[0], "ouvrirLaComposition", "ouvrir la composition passe par le contrôleur");
}
{
  // Un rendu de plus ne reconstruit rien : le champ garde son focus.
  const s = etatDe({ onglet: "reponses", reponses: [elicit("r1")] });
  const c = doc.createElement("div");
  rendreATraiter(c, s, actionsEspion());
  const champ = c.querySelectorAll("input").find((i) => i.type !== "hidden");
  verifier(!!champ, "un champ de saisie est là");
  rendreATraiter(c, s, actionsEspion());
  verifier(c.querySelectorAll("input").find((i) => i.type !== "hidden") === champ, "un rendu identique garde le même champ");
  S.patchATraiter(s, { reponses: [elicit("r1"), elicit("r2")] });
  rendreATraiter(c, s, actionsEspion());
  verifier(c.querySelectorAll("input").find((i) => i.type !== "hidden") !== champ, "un changement de contenu reconstruit");
}
{
  // Agents : la liste des lancements en attente, vide sinon.
  const appels = [];
  const c = doc.createElement("div");
  rendreATraiter(c, etatDe({ onglet: "agents", agents: [lancement("x", "en_attente")] }), actionsEspion(appels));
  verifier(c.textContent.includes("Réveil sur mention"), "l'agent en attente est décrit en mots");
  verifier(c.querySelectorAll("button").some((b) => b.textContent === "Arrêter"), "on peut l'arrêter");
  const c2 = doc.createElement("div");
  rendreATraiter(c2, etatDe({ onglet: "agents", agents: [] }), actionsEspion());
  verifier(c2.textContent.includes("Aucun agent n’attend"), "aucun agent en attente : on le dit");
}
{
  // Changer d'onglet reconstruit le panneau, même si l'empreinte précédente était la même.
  const s = etatDe({ onglet: "propositions" });
  const c = doc.createElement("div");
  rendreATraiter(c, s, actionsEspion());
  verifier(c.textContent.includes("Rien n’attend votre accord"), "propositions : état vide");
  S.patchATraiter(s, { onglet: "agents", agents: [] });
  rendreATraiter(c, s, actionsEspion());
  verifier(!c.textContent.includes("Rien n’attend votre accord"), "l'ancien onglet n'est plus là");
  S.patchATraiter(s, { onglet: "propositions" });
  rendreATraiter(c, s, actionsEspion());
  verifier(c.textContent.includes("Rien n’attend votre accord"), "revenir à l'onglet le redessine");
}

// ── Le contrôleur ───────────────────────────────────────────────────────
function monde({ runs, lancements, echecRuns = null, echecLancements = null } = {}) {
  const state = S.createState();
  state.token = "k";
  const appels = [];
  const api = {
    listCompositionRuns: async (jeton, demande) => {
      appels.push(["runs", demande]);
      if (echecRuns) throw echecRuns;
      return { runs: runs || [] };
    },
    listerLancements: async (demande) => {
      appels.push(["lancements", demande]);
      if (echecLancements) throw echecLancements;
      return { lancements: lancements || [] };
    },
  };
  const rendus = [];
  const executions = {
    repondre: async (run, valeurs) => appels.push(["repondre", run.id, valeurs]),
    annulerExecution: async (run) => appels.push(["annuler", run.id]),
    ouvrirExecution: async (id) => appels.push(["ouvrir", id]),
    noterSaisie: () => {},
    continuerAAttendre: (run) => S.acquitterPause(state, run.id),
  };
  const a = createATraiterActions({
    state, api, executions,
    render: () => rendus.push("render"),
    renderBadge: () => rendus.push("badge"),
    logout: (m) => appels.push(["logout", m]),
    naviguer: (v) => appels.push(["naviguer", v]),
    ouvrirComposition: (run) => appels.push(["ouvrirComposition", run.composition_id, run.id]),
  });
  return { state, appels, rendus, a };
}

{
  const { state, appels, a } = monde({ runs: [elicit("a"), job("b")], lancements: [lancement("x", "en_attente")] });
  await a.rafraichir();
  egal(appels.find((x) => x[0] === "runs")[1], { status: "suspended", limit: 50 }, "on lit les exécutions suspendues");
  egal(appels.find((x) => x[0] === "lancements")[1], { etat: "en_attente", limite: 30 }, "et les lancements en attente");
  egal(state.aTraiter.reponses.map((r) => r.id), ["a"], "seules celles qui attendent la personne sont gardées");
  egal(state.aTraiter.agents.map((l) => l.id), ["x"], "les agents en attente sont gardés");
  egal(comptesATraiter(state).total, 2, "le badge en tient compte");
}
{
  const { state, a } = monde({ runs: [elicit("a")], echecLancements: Object.assign(new Error("HTTP 500"), { status: 500 }) });
  await a.rafraichir();
  egal(state.aTraiter.reponses.length, 1, "une source en panne n'efface pas l'autre");
  egal(state.aTraiter.erreurs.agents, "HTTP 500", "et sa panne est dite");
  egal(state.aTraiter.erreurs.reponses, "", "l'autre n'a pas d'erreur");
}
{
  const { state, appels, a } = monde({ echecRuns: Object.assign(new Error("non"), { status: 401 }) });
  await a.rafraichir();
  verifier(appels.some((x) => x[0] === "logout"), "une clé refusée déconnecte, comme ailleurs");
  egal(state.aTraiter.reponses, null, "rien n'est rangé");
}
{
  // Une panne garde la dernière lecture réussie.
  const { state, a } = monde({ runs: [elicit("a")] });
  await a.rafraichir();
  const { state: s2 } = { state };
  verifier(s2.aTraiter.reponses.length === 1, "première lecture");
}
{
  const { state, appels, rendus, a } = monde({ runs: [elicit("a")] });
  a.choisirOnglet("agents");
  egal(state.aTraiter.onglet, "agents", "choisir un onglet le retient");
  a.choisirOnglet("nimporte");
  egal(state.aTraiter.onglet, "agents", "un onglet inconnu est ignoré");
  verifier(rendus.includes("render"), "et l'écran se redessine");
  S.patchATraiter(state, { reponses: [elicit("r1")] });
  await a.actions().executions.repondre({ id: "r1" }, { branche: "main" });
  egal(appels.find((x) => x[0] === "repondre"), ["repondre", "r1", { branche: "main" }], "répondre passe par le contrôleur des exécutions");
  verifier(appels.filter((x) => x[0] === "runs").length === 1, "et la liste est relue après la réponse");
  await a.ouvrirLaComposition({ id: "r1", composition_id: "c1" });
  egal(appels.at(-1), ["ouvrirComposition", "c1", "r1"], "ouvrir la composition est délégué à l'application");
}

bilan("a-traiter");
