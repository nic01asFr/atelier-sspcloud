// L'onglet « En cours » : où en est l'agent de la conversation.
//
//   - il lit ce que le fil a déjà, sans rien demander au service ;
//   - le plan se lit sous ses deux formes (TodoWrite, TaskCreate et TaskUpdate) ;
//   - un fichier refusé ou en échec n'est pas « écrit » ;
//   - arrêter, montrer, retirer se font d'ici ;
//   - un nouveau dessin garde les boutons en place : le focus ne se perd pas ;
//   - rien ne tourne au repos.

import { berceau, cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

import { dernierTour, fichiersEcrits, planDuFil } from "../../mcp_gateway/atelier/web/js/ui/lecture-du-tour.js";
import { creerTour } from "../../mcp_gateway/atelier/web/js/views/tour.js";
import { createPanneauView } from "../../mcp_gateway/atelier/web/js/views/panneau.js";

const MAINTENANT = Date.parse("2026-12-24T10:04:12Z");
const outil = (name, input, plus = {}) => ({ type: "tool", id: `${name}-${JSON.stringify(input)}`, name, input, status: "done", output: "", ...plus });
const agent = (...blocks) => ({ role: "assistant", text: "", blocks });
const moi = (text, plus = {}) => ({ role: "user", text, ...plus });
const boutons = (n, t) => n.querySelectorAll("button").filter((b) => texte(b).trim() === t);
const attendre = async () => {
  for (let i = 0; i < 12; i++) await Promise.resolve();
};

// ── Le dernier tour ─────────────────────────────────────────────────────
{
  const messages = [moi("un"), agent(outil("Read", {})), moi("deux", { horodatage: "2026-12-24T10:00:00Z" }), agent(outil("Read", { a: 1 })), agent(outil("Bash", {}))];
  const t = dernierTour(messages);
  egal([t.debut, t.blocs.length, t.commence], [2, 2, "2026-12-24T10:00:00Z"], "du dernier mot de la personne à la fin");
  egal(dernierTour([]).blocs.length, 0, "un fil vide n'a pas de tour");
  egal(dernierTour([agent(outil("Read", {}))]).blocs.length, 1, "un agent lancé peut parler le premier");
  egal(dernierTour([moi("x"), agent(), { role: "error", text: "Tour arrêté." }]).erreur, "Tour arrêté.", "un arrêt se dit");
  egal(dernierTour([moi("x"), agent(outil("Bash", {}), { type: "systeme", text: "Réponse arrêtée." })]).erreur, "Réponse arrêtée.", "dans les mots du fil aussi");
  const lu = dernierTour([moi("un", { horodatage: "2026-12-24T10:00:00Z" }), agent(outil("Write", { file_path: "a.py" })), moi("précision", { pendantLeTour: true }), agent(outil("Bash", {}))]);
  egal([lu.debut, lu.blocs.length, lu.commence], [0, 2, "2026-12-24T10:00:00Z"], "un message lu en plein travail garde ce qui précède");
}

// ── Le plan, sous ses deux formes ───────────────────────────────────────
{
  const todo = (...s) => outil("TodoWrite", { todos: s.map((status, i) => ({ content: `t${i}`, status })) });
  egal(planDuFil([moi("x"), agent(todo("pending")), agent(todo("completed", "in_progress"))]).map((t) => t.status), ["completed", "in_progress"], "le dernier plan fait foi");
  egal(planDuFil([moi("x"), agent(outil("TodoWrite", undefined, { status: "running" }))]), [], "un plan pas encore arrivé ne casse rien");

  const cree = (n, subject) => outil("TaskCreate", { subject, activeForm: `${subject} en cours` }, { output: `Task #${n} created successfully: ${subject}` });
  const change = (taskId, plus) => outil("TaskUpdate", { taskId, ...plus });
  const fil = [moi("x"), agent(cree(1, "Lire"), cree(2, "Tracer"), cree(3, "Trop"), change("1", { status: "completed" }), change("2", { status: "in_progress" }), change("3", { status: "deleted" }))];
  egal(planDuFil(fil).map((t) => [t.content, t.status]), [["Lire", "completed"], ["Tracer", "in_progress"]], "tâches créées, avancées, retirées");
  const suite = [...fil, moi("y"), agent(change("2", { status: "completed" }))];
  egal(planDuFil(suite).length, 2, "un plan achevé dans ce tour se montre encore");
  egal(planDuFil([...suite, moi("z"), agent()]).length, 0, "achevé avant ce tour, il ne se montre plus");
  egal(planDuFil([...suite, moi("z"), agent(cree(4, "Neuf"))]).map((t) => t.content), ["Neuf"], "un plan neuf ne traîne pas l'ancien");
  egal(planDuFil([...fil, moi("z"), agent()]).length, 2, "inachevé, il passe d'un tour à l'autre");
}

// ── Les fichiers écrits ─────────────────────────────────────────────────
{
  const p = "/home/onyxia/work/projects/demo/";
  const lus = fichiersEcrits([
    outil("Write", { file_path: `${p}artifacts/rapport/index.html` }),
    outil("Edit", { file_path: `${p}artifacts/rapport/a.css` }),
    outil("Edit", { file_path: `${p}src/facade.py` }),
    outil("Edit", { file_path: `${p}src/facade.py`, old_string: "b" }),
    outil("Write", { file_path: `${p}non.py` }, { status: "denied" }),
    outil("Edit", { file_path: `${p}rate.py` }, { status: "error" }),
    outil("Write", { file_path: `${p}encours.py` }, { status: "running" }),
    outil("Read", { file_path: `${p}lu.py` }),
    outil("Write", { file_path: "/home/onyxia/work/projects/autre/artifacts/x/index.html" }),
    outil("Write", { file_path: "C:\\p\\projects\\demo\\artifacts\\carte\\index.html" }),
  ], "demo");
  egal(lus.map((f) => f.nom), ["index.html", "a.css", "facade.py", "index.html", "index.html"], "écrits et aboutis, une fois chacun");
  egal(lus.map((f) => f.creation), ["rapport", "", "", "", "carte"], "une création se montre une fois, et seulement celle du projet");
  egal(lus.map((f) => f.dossier), ["artifacts/rapport", "artifacts/rapport", "src", "/home/onyxia/work/projects/autre/artifacts/x", "artifacts/carte"], "le dossier se lit depuis le projet");
}

// ── À l'écran ───────────────────────────────────────────────────────────
function monter(state, actions = {}) {
  const appels = [];
  const minuteries = [];
  const tour = creerTour({
    state,
    actions: {
      arreter: async () => appels.push("arreter"),
      retirer: async (id) => appels.push(["retirer", id]),
      montrer: (nom) => appels.push(["montrer", nom]),
      ...actions,
    },
    maintenant: () => MAINTENANT,
    planifier: (f, ms) => minuteries.push({ f, ms }),
    annuler: (n) => n && (minuteries[n - 1].annulee = true),
  });
  const zone = berceau();
  zone.append(tour.tete, tour.suite);
  return { zone, tour, appels, vives: () => minuteries.filter((m) => !m.annulee && !m.jouee) };
}
{
  const state = {
    sessionId: "s1", slug: "demo", busy: true, sessions: [], enFile: [{ id: "f1", texte: "pense aux volets" }],
    messages: [
      moi("va", { horodatage: "2026-12-24T10:00:00Z" }),
      { ...agent(
        outil("TodoWrite", { todos: [{ content: "Lire", status: "completed" }, { content: "Tracer", activeForm: "Tracé des baies", status: "in_progress" }] }),
        outil("Write", { file_path: "/w/projects/demo/artifacts/rapport/index.html" }),
        outil("Edit", { file_path: "/w/projects/demo/facade.py" }, { status: "running" }),
      ), streaming: true, phase: "outil" },
    ],
  };
  const { zone, tour, appels, vives } = monter(state);
  tour.montrer(true);
  verifier(tour.existe() && tour.enCours(), "un tour en cours");
  const t = texte(zone);
  porte(t, "Modification de facade.py", "l'étape en cours, dans les mots du fil");
  porte(t, "4 min 12 s depuis votre message", "sa durée");
  porte(t, "3 étapes", "son travail");
  porte(t, "1 sur 2", "l'avancée du plan");
  porte(t, "Tracé des baies", "la tâche en cours dans sa forme en cours");
  porte(t, "pense aux volets", "ce qui attend");
  egal(vives().map((m) => m.ms), [1000], "le temps avance, une seule minuterie");

  const montrer = boutons(zone, "Montrer")[0];
  egal(montrer.getAttribute("aria-label"), "Montrer rapport", "le bouton dit quoi");
  cliquer(montrer);
  cliquer(boutons(zone, "Retirer")[0]);
  const stop = boutons(zone, "Arrêter")[0];
  cliquer(stop);
  cliquer(stop);
  egal(appels, [["montrer", "rapport"], ["retirer", "f1"], "arreter"], "les gestes partent, un double clic n'arrête qu'une fois");
  await attendre();

  state.messages = [state.messages[0], { ...state.messages[1], blocks: [...state.messages[1].blocks, outil("Write", { file_path: "/w/projects/demo/b.py" })] }];
  tour.rendre();
  verifier(boutons(zone, "Montrer")[0] === montrer && boutons(zone, "Arrêter")[0] === stop, "un nouveau dessin garde les boutons");
  porte(texte(zone), "b.py", "et ajoute ce qui arrive");

  // Au repos.
  state.busy = false;
  state.enFile = [];
  state.messages = [state.messages[0], { ...state.messages[1], streaming: false, horodatage: "2026-12-24T10:03:05Z" }];
  tour.rendre();
  porte(texte(zone), "Au repos", "le repos se dit");
  porte(texte(zone), "Dernier tour : 3 min 05 s · 4 étapes", "avec son bilan");
  verifier(stop.hidden, "plus rien à arrêter");
  verifier(!zone.contains?.(boutons(zone, "Retirer")[0]) || boutons(zone, "Retirer").length === 0, "plus rien à retirer");
  egal(vives().length, 0, "au repos, plus de minuterie");
}

// ── Sans heure connue, une demande qui attend, beaucoup de fichiers ─────
{
  const state = { sessionId: "s1", slug: "demo", busy: true, sessions: [], enFile: [], messages: [moi("va"), { ...agent({ type: "decision", demande: {}, etat: "en_attente" }), streaming: true, phase: "decision" }] };
  const { zone, tour } = monter(state);
  porte(texte(zone), "0 s depuis votre message", "sans heure, on compte depuis qu'on le voit");
  porte(texte(zone), "En attente de votre décision", "l'attente se dit");
  state.messages = [moi("va"), agent(...Array.from({ length: 11 }, (_, i) => outil("Write", { file_path: `/w/projects/demo/f${i}.py` })))];
  tour.rendre();
  porte(texte(zone.querySelector(".tour-reste")), "Voir les 3 autres", "au-delà de huit, le reste se replie");
  egal(zone.querySelectorAll(".tour-fichier").length, 11, "sans rien perdre");
}

// ── Du texte, jamais du HTML ────────────────────────────────────────────
{
  const state = { sessionId: "s1", slug: "demo", busy: true, sessions: [], enFile: [{ id: "a", texte: "<img src=x>" }], messages: [moi("va"), agent(outil("Write", { file_path: "/p/<b>x</b>.py" }))] };
  const { zone } = monter(state);
  egal(zone.querySelectorAll("img").length + zone.querySelectorAll("b").length, 0, "un nom de fichier ou un message reste du texte");
}

// ── Dans le panneau ─────────────────────────────────────────────────────
{
  for (const id of ["panneau", "view-code", "session-panneau-button", "panneau-onglets", "panneau-outils",
    "panneau-catalogue", "panneau-corps", "panneau-note", "panneau-ajouter", "panneau-replier"]) {
    const n = document.createElement("div");
    n.id = id;
    document.body.appendChild(n);
  }
  document.getElementById("panneau").hidden = true;
  document.getElementById("panneau-catalogue").hidden = true;
  const lectures = [];
  const api = {
    panneauVues: async () => ({ vues: [] }),
    ecranEtat: async () => ({ disponible: false }),
    listApps: async () => ({ expose: true, artefacts: [] }),
    artifactsUrl: () => "",
    panneauEnregistrer: async (_s, v) => (lectures.push(["montrer", v.projet, v.nom]), { ...v, id: "v_r", genre: "creation" }),
    equipe: async () => (lectures.push("equipe"), { membres: [], demandes: [], tour_en_cours: true }),
    messagesFromTranscript: () => [],
  };
  const state = { view: "code", sessionId: "s1", slug: "demo", sessions: [], messages: [], enFile: [], busy: false };
  const panneau = createPanneauView({ state, api, render: () => {}, arreterLeTour: async () => {}, retirerDeLaFile: async () => {} });
  panneau.bind();
  panneau.renderPanneau();
  await attendre();
  await attendre();
  const bascule = document.getElementById("session-panneau-button");
  const onglets = () => document.getElementById("panneau-onglets").querySelectorAll("button").filter((b) => b.getAttribute("role") === "tab").map((b) => texte(b));
  egal(texte(bascule), "Panneau", "une conversation neuve n'a rien en cours");

  state.busy = true;
  state.messages = [moi("va"), { ...agent(outil("Write", { file_path: "/w/projects/demo/artifacts/rapport/index.html" })), streaming: true }];
  panneau.renderPanneau();
  verifier(document.getElementById("panneau").hidden, "un tour n'ouvre pas le panneau");
  egal(texte(bascule), "Panneau · en cours", "le bouton dit qu'il travaille");
  cliquer(bascule);
  egal(onglets(), ["En cours"], "l'onglet est là");
  verifier(document.getElementById("panneau-catalogue").hidden, "et c'est lui qu'on voit, pas le catalogue");
  const corps = document.getElementById("panneau-corps");
  porte(texte(corps), "index.html", "avec ce que fait l'agent");
  nePorte(texte(corps), "Aucun autre agent", "sans parler d'une équipe absente");

  lectures.length = 0;
  cliquer(boutons(corps, "Montrer")[0]);
  await attendre();
  egal(lectures.find((l) => l[0] === "montrer"), ["montrer", "demo", "rapport"], "« Montrer » ouvre la création du projet");
  egal(onglets(), ["En cours", "rapport"], "dans son onglet, « En cours » restant le premier");
  egal(texte(bascule), "Panneau (1) · en cours", "« En cours » ne compte pas parmi les pages");

  // Le fil avance sans que toute la page se redessine.
  const actif = () => document.getElementById("panneau-onglets").querySelectorAll("button").filter((b) => b.getAttribute("aria-selected") === "true").map((b) => texte(b));
  const onglet = (t) => document.getElementById("panneau-onglets").querySelectorAll("button").find((b) => b.getAttribute("role") === "tab" && texte(b) === t);
  cliquer(onglet("En cours"));
  state.messages = [state.messages[0], { ...agent(outil("Write", { file_path: "/w/projects/demo/neuf.py" })), streaming: true }];
  panneau.suivreLeFil();
  porte(texte(corps), "neuf.py", "l'onglet suit le fil sans attendre");

  // Une autre conversation, vide, montre le catalogue ; au retour, l'onglet quitté.
  const pages = { s1: [{ id: "v_r", genre: "creation", projet: "demo", nom: "rapport", titre: "rapport" }, { id: "v_s", genre: "creation", projet: "demo", nom: "site", titre: "site" }], s2: [] };
  api.panneauVues = async (sid) => ({ vues: pages[sid] });
  const fil = state.messages;
  const aller = async (sid, messages) => {
    Object.assign(state, { sessionId: sid, messages: [], busy: false, chargementFil: sid });
    panneau.renderPanneau();
    await attendre();
    Object.assign(state, { messages, chargementFil: null });
    panneau.renderPanneau();
    await attendre();
  };
  const catalogue = document.getElementById("panneau-catalogue");
  await aller("s2", []);
  verifier(!catalogue.hidden, "une conversation vide montre le catalogue");
  await aller("s1", fil);
  verifier(catalogue.hidden, "il ne suit pas dans la conversation qu'on retrouve");
  egal(actif(), ["En cours"], "l'onglet qu'on regardait revient");
  cliquer(onglet("rapport"));
  await aller("s2", []);
  await aller("s1", fil);
  egal(actif(), ["rapport"], "une page aussi, même si une autre est venue après");
  await aller("s2", []);
  state.messages = [moi("va"), { ...agent(), streaming: true }];
  state.busy = true;
  panneau.renderPanneau();
  verifier(!catalogue.hidden, "le catalogue qu'on regardait reste quand un premier tour part");
}

bilan("tour");
