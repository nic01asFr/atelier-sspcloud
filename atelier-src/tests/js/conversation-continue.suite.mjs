// Une conversation se suit sans trou, d'un écran à l'autre.
//
// Capture du 26/12 : la réponse finie, la conversation « en réponse », le
// message suivant « en attente » pour de bon ; et quitter puis rouvrir une
// conversation en cours figeait l'écran. Les scènes ci-dessous rejouent ces
// gestes sur le vrai contrôleur, avec un service et un flux factices.

import "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

globalThis.window ??= { addEventListener: () => {}, removeEventListener: () => {} };
globalThis.requestAnimationFrame ??= (fn) => setTimeout(fn, 0);
globalThis.localStorage ??= { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const appels = [];
let service = {};
globalThis.fetch = async (url, options = {}) => {
  const methode = options.method || "GET";
  const chemin = String(url).replace(/^\/v1/, "").split("?")[0];
  appels.push(`${methode} ${chemin}`);
  const cle = Object.keys(service).find((c) => {
    const [m, motif] = c.split(" ");
    return m === methode && chemin.endsWith(motif);
  });
  const rendu = cle ? await service[cle](options.body ? JSON.parse(options.body) : null) : {};
  if (rendu?.statut) return { ok: false, status: rendu.statut, statusText: "x", json: async () => ({ detail: rendu.detail }) };
  return { ok: true, status: 200, json: async () => rendu };
};

const lignes = [];
globalThis.EventSource = class {
  constructor(url) {
    this.url = url;
    this.readyState = 1;
    this.ecoutes = {};
    lignes.push(this);
  }
  addEventListener(genre, fn) {
    this.ecoutes[genre] = fn;
  }
  close() {
    this.readyState = 2;
  }
  dire(ev) {
    this.ecoutes[ev.kind]?.({ data: JSON.stringify(ev) });
  }
};
const ligne = () => lignes[lignes.length - 1];

const champ = { value: "" };
globalThis.document.getElementById = (id) => (id === "composer-input" ? champ : null);

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const api = await import("../../mcp_gateway/atelier/web/js/api.js");
const { createChatController } = await import("../../mcp_gateway/atelier/web/js/controllers/chat.js");
const { createSessionActions } = await import("../../mcp_gateway/atelier/web/js/controllers/sessions.js");
const { createComposerInputController } = await import("../../mcp_gateway/atelier/web/js/controllers/composer-input.js");
const { reprendreLeTour } = await import("../../mcp_gateway/atelier/web/js/ui/reprise-du-tour.js");
const { tourDeLaConversation } = await import("../../mcp_gateway/atelier/web/js/ui/etat-du-tour.js");

const repos = () => new Promise((r) => setTimeout(r, 5));
const j = (...objets) => objets.map((o) => JSON.stringify(o)).join("\n");
const dit = (texte, uuid) => ({ type: "user", uuid, timestamp: "2026-12-26T03:00:00Z", message: { role: "user", content: [{ type: "text", text: texte }] } });
const parle = (uuid, ...content) => ({ type: "assistant", uuid, message: { id: "msg_" + uuid, content } });

function ecran(fils = {}) {
  appels.length = 0;
  const sessions = [
    { session_id: "A", slug: "p", kind: "code", state: "idle" },
    { session_id: "B", slug: "p", kind: "code", state: "idle" },
  ];
  service = {
    "GET /sessions": () => ({ sessions: sessions.map((s) => ({ ...s })) }),
    "GET /transcript": () => fils.lu || { transcript: "", curseur: 10, en_cours: false, file: [] },
    "GET /decisions": () => ({ vives: fils.vives || [], orphelines: [] }),
    "GET /A": () => sessions[0],
    "GET /B": () => sessions[1],
    "POST /envois": () => ({ etat: "parti", message_id: "" }),
  };
  const state = S.createState();
  Object.assign(state, { token: "session", view: "code", sessions });
  const ctx = {
    state,
    writeQuery: () => {},
    logout: () => {},
    views: { codeChat: { renderThread: () => {} }, fils: { renderFils: () => {} }, panneau: { surEvenement: () => false } },
  };
  let chat = null;
  ctx.render = () => chat?.observer(state.sessionId);
  chat = createChatController(ctx);
  const actions = createSessionActions(ctx);
  const composeur = createComposerInputController(ctx);
  const envoyer = async (texte) => {
    champ.value = texte;
    await chat.onSend({ preventDefault() {} });
  };
  return { state, chat, sessions, actions, composeur, envoyer };
}

const forme = (state) =>
  state.messages.map((m) => `${m.role}${m.streaming ? "*" : ""}:${m.blocks?.length ? m.blocks.map((b) => b.name || b.text || b.type).join("+") : m.text}`);

// ── 1. Rouvrir une conversation dont l'agent travaille ─────────────────────

{
  const lu = {
    transcript: j(
      dit("range les fichiers", "m1"),
      parle("a1", { type: "text", text: "Je regarde." }),
      parle("a2", { type: "tool_use", id: "t1", name: "Bash", input: { command: "ls" } }),
      { type: "user", uuid: "a3", message: { content: [{ type: "tool_result", tool_use_id: "t1", content: "a.txt" }] } },
      parle("a4", { type: "tool_use", id: "t2", name: "Read", input: {} }),
    ),
    curseur: 50,
    relu_jusqu_a: 52,
    en_cours: true,
    ouvert: { id: "m1", texte: "range les fichiers", envoi: "" },
    file: [{ id: "q1", texte: "et les images" }],
  };
  const { state, actions } = ecran({ lu });
  await actions.selectSession("A");
  await repos();

  egal(forme(state), ["user:range les fichiers", "assistant*:Je regarde.+Bash+Read"], "la réponse en cours est reprise, pas refermée");
  egal(state.messages[1].blocks.map((b) => b.status || ""), ["", "done", "running"], "l’outil sans résultat travaille encore");
  verifier(state.busy && tourDeLaConversation(state).enCours, "et la conversation se sait en réponse");
  egal(state.enFile.map((m) => m.texte), ["et les images"], "ce qui attend est montré");
  verifier(ligne().url.endsWith("/A/live?depuis=50"), "le flux reprend où la lecture s’arrête");

  ligne().dire({ kind: "outil_debut", tool: "Read", tool_id: "t2", text: "{}", uuid: "a4", seq: 51 });
  ligne().dire({ kind: "outil_fin", raw_type: "tool_result", tool_id: "t2", text: "contenu", uuid: "a5", seq: 53 });
  ligne().dire({ kind: "texte", raw_type: "assistant", text: "C’est rangé.", uuid: "a6", seq: 54 });
  egal(forme(state), ["user:range les fichiers", "assistant*:Je regarde.+Bash+Read+C’est rangé."], "la suite continue la même réponse, sans doublon");
  egal(state.messages[1].blocks[2].status, "done", "l’outil repris reçoit son résultat");

  ligne().dire({ kind: "systeme", cause: "message_suivant", tool_id: "q1", uuid: "q1", text: "et les images", seq: 55 });
  egal(state.enFile, [], "le message lu par l’agent quitte l’attente");
  egal(forme(state).slice(-2), ["user:et les images", "assistant*:"], "il entre dans le fil, avec sa réponse");
  ligne().dire({ kind: "texte", raw_type: "assistant", text: "Aussi.", uuid: "a7", seq: 56 });
  ligne().dire({ kind: "fin", cause: "success", uuid: "r1", seq: 57 });
  verifier(!state.busy && !tourDeLaConversation(state).enCours, "à la fin, la main est rendue aussitôt");
}

// ── 2. Quitter, revenir : le fil se relit et se suit de nouveau ────────────

{
  const { state, actions, envoyer } = ecran();
  await actions.selectSession("A");
  await envoyer("bonjour");
  const enA = ligne();
  enA.dire({ kind: "systeme", cause: "message_parti", tool_id: "m1", text: "bonjour", seq: 11 });
  await actions.selectSession("B");
  await repos();
  egal(enA.readyState, 2, "le flux de la conversation quittée est refermé");
  verifier(!state.busy, "la conversation au repos n’hérite pas du tour de l’autre");
  enA.dire({ kind: "texte", raw_type: "assistant", text: "Pour A.", seq: 12 });
  egal(forme(state), [], "et n’en reçoit rien");
  service["GET /transcript"] = () => ({
    transcript: j(dit("bonjour", "m1"), parle("a1", { type: "text", text: "Pour A." })),
    curseur: 12, relu_jusqu_a: 12, en_cours: true, ouvert: { id: "m1", texte: "bonjour" }, file: [],
  });
  await actions.selectSession("A");
  await repos();
  ligne().dire({ kind: "texte", raw_type: "assistant", text: "La suite.", uuid: "a2", seq: 13 });
  egal(forme(state), ["user:bonjour", "assistant*:Pour A.+La suite."], "revenu, on voit ce qui s’est dit et ce qui continue");
}

// ── 3. Envoyer : tout de suite à l'écran, une seule fois ───────────────────

{
  const { state, actions, envoyer } = ecran();
  await actions.selectSession("A");
  let recu = null;
  service["POST /envois"] = (corps) => {
    recu = corps;
    egal(forme(state), ["user:bonjour", "assistant*:"], "le message se voit avant la réponse du service");
    verifier(state.busy, "et la conversation se dit en réponse");
    return { etat: "parti", message_id: "" };
  };
  await envoyer("bonjour");
  egal(champ.value, "", "le champ est vidé");
  ligne().dire({ kind: "systeme", cause: "message_parti", tool_id: "m1", text: "bonjour", envoi: recu.envoi, seq: 11 });
  egal(forme(state), ["user:bonjour", "assistant*:"], "le départ annoncé par le flux ne double rien");
  egal(state.messages[0].rang, 0, "le message pourra être corrigé");
  ligne().dire({ kind: "texte", raw_type: "assistant", text: "Bonjour.", uuid: "a1", seq: 12 });

  // Pendant ce temps, un second message, avec une pièce jointe.
  service["POST /envois"] = (corps) => {
    recu = corps;
    egal(state.enFile.map((m) => [m.id, m.texte]), [["", "précision"]], "écrit pendant le tour, il attend, montré aussitôt");
    return { etat: "en_file", message_id: "q1" };
  };
  state.composerAttachments = [{ id: "pj1", name: "plan.pdf" }];
  await envoyer("précision");
  egal(recu.attachments, ["pj1"], "sa pièce jointe part avec lui");
  egal(state.enFile.map((m) => m.id), ["q1"], "le service l’a nommé");
  ligne().dire({ kind: "systeme", cause: "message_en_file", tool_id: "q1", text: "précision", seq: 13 });
  egal(state.enFile.length, 1, "annoncé par le flux, il n’apparaît pas deux fois");
  ligne().dire({ kind: "systeme", cause: "message_suivant", raw_type: "pendant_le_tour", tool_id: "q1", text: "précision", seq: 14 });
  egal(state.messages[2].pendantLeTour, true, "lu en plein travail, il n’ouvre pas un autre tour");
  egal(state.messages[2].attachments.map((a) => a.name), ["plan.pdf"], "dans le fil, il garde sa pièce jointe");
  egal(state.messages[2].rang, 1, "et son rang");
}

{
  // Le flux nomme le message, et le montre parti, avant la réponse à l'envoi.
  const { state, actions, envoyer } = ecran();
  await actions.selectSession("A");
  ligne().dire({ kind: "systeme", cause: "message_parti", tool_id: "m0", text: "d’un autre onglet", seq: 11 });
  egal(forme(state), ["user:d’un autre onglet", "assistant*:"], "un tour lancé ailleurs s’affiche avec sa question");
  service["POST /envois"] = () => {
    ligne().dire({ kind: "systeme", cause: "message_en_file", tool_id: "q1", text: "vite", seq: 12 });
    ligne().dire({ kind: "systeme", cause: "message_suivant", tool_id: "q1", text: "vite", seq: 13 });
    return { etat: "en_file", message_id: "q1" };
  };
  await envoyer("vite");
  egal(state.enFile, [], "rien ne reste « en attente » une fois lu");
  egal(forme(state), ["user:d’un autre onglet", "user:vite", "assistant*:"], "et la réponse restée vide ne laisse pas de trou");
}

{
  // Un autre tour est parti le premier : le nôtre rejoint l'attente.
  const { state, actions, envoyer } = ecran();
  await actions.selectSession("A");
  service["POST /envois"] = () => {
    ligne().dire({ kind: "systeme", cause: "message_parti", tool_id: "m0", text: "l’autre", envoi: "autre", seq: 11 });
    return { etat: "en_file", message_id: "q1" };
  };
  await envoyer("le mien");
  egal(forme(state), ["user:l’autre", "assistant*:"], "le fil suit le tour qui a vraiment lieu");
  egal(state.enFile.map((m) => [m.id, m.texte]), [["q1", "le mien"]], "le nôtre attend, sous son nom");
}

{
  // Refusé par le service : rien ne se perd.
  const { state, actions, envoyer } = ecran();
  await actions.selectSession("A");
  service["POST /envois"] = () => ({ statut: 400, detail: "non" });
  await envoyer("mon long message");
  egal(forme(state), [], "un envoi refusé ne laisse pas de fausse réponse");
  egal(champ.value, "mon long message", "le texte revient dans le champ");
  verifier(!state.busy && !!state.error, "la main est rendue, l’erreur est dite");
}

// ── 4. Arrêter ─────────────────────────────────────────────────────────────

{
  const { state, actions, composeur, envoyer } = ecran();
  globalThis.document.getElementById = (id) =>
    id === "composer-input" ? champ : id === "btn-stop" ? { addEventListener: (_, fn) => (state.cliquerArreter = fn) } : null;
  champ.addEventListener = () => {};
  champ.style = {};
  composeur.bind();
  await actions.selectSession("A");
  await envoyer("longue tâche");
  ligne().dire({ kind: "systeme", cause: "message_parti", tool_id: "m1", text: "longue tâche", envoi: state.messages[0].envoi, seq: 11 });
  ligne().dire({ kind: "outil_debut", raw_type: "assistant", tool: "Bash", tool_id: "t1", text: "{}", uuid: "a1", seq: 12 });
  service["POST /interrupt"] = () => {
    egal(state.arretDemande, "A", "l’arrêt se voit au clic, avant la réponse du service");
    return {};
  };
  await state.cliquerArreter();
  ligne().dire({ kind: "fin", cause: "interrompu", uuid: "r1", seq: 13 });
  egal(forme(state), ["user:longue tâche", "assistant:Bash+Réponse arrêtée."], "l’arrêt se lit dans la réponse");
  egal(state.messages[1].blocks[0].status, "arrete", "l’outil coupé ne tourne plus");
  verifier(!state.busy && !state.arretDemande && !state.error, "la main est rendue, sans erreur affichée");
  globalThis.document.getElementById = (id) => (id === "composer-input" ? champ : null);
}

// ── 5. Autorisations : une carte, à sa place, une seule fois ───────────────

{
  const demande = { request_id: "rq1", session_id: "A", outil: "Bash", tool_use_id: "t1", genre: "autorisation" };
  const lu = {
    transcript: j(dit("lance", "m1"), parle("a1", { type: "tool_use", id: "t1", name: "Bash", input: {} })),
    curseur: 20, relu_jusqu_a: 21, en_cours: true, ouvert: { id: "m1", texte: "lance" }, file: [],
  };
  const { state, actions } = ecran({ lu, vives: [demande] });
  await actions.selectSession("A");
  await repos();
  egal(state.messages[1].blocks.map((b) => b.type), ["tool", "decision"], "la demande trouvée à l’ouverture est dans la réponse, sous son outil");
  ligne().dire({ kind: "decision_attendue", tool_id: "rq1", text: JSON.stringify(demande), seq: 21 });
  egal(state.messages[1].blocks.filter((b) => b.type === "decision").length, 1, "annoncée aussi par le flux, elle ne se double pas");
  state.tranchees = { rq1: { etat: "allow" } };
  ligne().dire({ kind: "texte", raw_type: "text_delta", text: "…", seq: 22 });
  egal(state.messages[1].blocks.find((b) => b.type === "decision").etat, "allow", "accordée ici, la carte ne se rouvre pas à l’événement suivant");
  ligne().dire({ kind: "decision_rendue", tool_id: "rq1", cause: "allow", seq: 23 });
  ligne().dire({ kind: "outil_fin", raw_type: "tool_result", tool_id: "t1", text: "ok", uuid: "a2", seq: 24 });
  egal(state.messages.length, 2, "tout se passe dans la même réponse");
}

// ── 6. La liste ne contredit pas la conversation ───────────────────────────

{
  const { state, actions, envoyer } = ecran();
  await actions.selectSession("A");
  await envoyer("un");
  const etat = () => state.sessions.find((s) => s.session_id === "A").state;
  egal(etat(), "running", "la liste suit l’envoi sans attendre d’être relue");
  ligne().dire({ kind: "systeme", cause: "message_parti", tool_id: "m1", text: "un", envoi: state.messages[0].envoi, seq: 11 });
  ligne().dire({ kind: "fin", cause: "success", seq: 12 });
  S.setSessions(state, [{ session_id: "A", state: "running" }]);
  egal(etat(), "idle", "une lecture en retard ne remet pas « en réponse »");
}

// ── 7. Le service redémarre, la ligne tombe ────────────────────────────────

{
  const { state, actions } = ecran();
  await actions.selectSession("A");
  service["GET /transcript"] = () => ({ transcript: j(dit("un", "m1"), parle("a1", { type: "text", text: "Relu." })), curseur: 90, en_cours: false, file: [] });
  ligne().dire({ kind: "systeme", cause: "relire", seq: 0 });
  await repos();
  egal(forme(state), ["user:un", "assistant:Relu."], "le fil est relu quand la suite n’est plus disponible");
  verifier(ligne().url.endsWith("depuis=90"), "et suivi de là");
}

{
  const nb = lignes.length;
  const fermer = api.suivreSession("Z", { depuis: 5, onEvent: () => {} });
  const premiere = ligne();
  premiere.dire({ kind: "texte", text: "x", seq: 8 });
  premiere.readyState = 2;
  premiere.onerror();
  await new Promise((r) => setTimeout(r, 1100));
  egal(lignes.length, nb + 2, "une ligne refusée se rouvre");
  verifier(ligne().url.endsWith("depuis=8"), "après le dernier événement reçu");
  fermer();
}

// ── 8. Le fil relu, seul ───────────────────────────────────────────────────

{
  const lu = api.messagesFromTranscript(
    j(
      dit("un", "m1"),
      parle("a1", { type: "text", text: "Je commence." }),
      { type: "user", uuid: "x", message: { content: [{ type: "text", text: "[Request interrupted by user]" }] } },
      { type: "result", subtype: "error_during_execution", is_error: false },
      dit("deux", "m2"),
      parle("a2", { type: "text", text: "Oui." }),
    ),
  );
  egal(lu.map((m) => m.role), ["user", "assistant", "user", "assistant"], "un arrêt n’est ni une parole ni une erreur");
  egal(lu[1].blocks.map((b) => b.text), ["Je commence.", "Réponse arrêtée."], "ce qui était dit reste, suivi de l’arrêt");
  egal(lu[2].rang, 1, "et ne décale pas le rang des messages");

  const ligneDatee = (type, texte, minute, plus = {}) =>
    JSON.stringify({ type, timestamp: `2026-12-26T10:0${minute}:00Z`, message: { content: [{ type: "text", text: texte }] }, ...plus });
  const date = api.messagesFromTranscript(
    [ligneDatee("user", "un", 0), ligneDatee("assistant", "je lis", 1), ligneDatee("user", "deux", 3, { pendantLeTour: true }), ligneDatee("assistant", "fini", 4)].join("\n")
  );
  egal(date.map((m) => m.horodatage.slice(14, 16)), ["00", "01", "03", "04"], "chaque réponse porte sa propre heure");
  egal(date.map((m) => !!m.pendantLeTour), [false, false, true, false], "relu, un message lu en plein travail se reconnaît");

  const erreur = api.messagesFromTranscript(
    j(dit("un", "m1"), parle("a1", { type: "text", text: "Je commence." }), { type: "result", is_error: true, result: "panne" }),
  );
  egal(erreur.map((m) => m.role), ["user", "assistant", "error"], "une erreur n’efface pas ce que l’agent avait dit");
}

{
  // Le tour vient de s'ouvrir : le message n'est pas encore écrit au fil.
  const avant = [{ role: "user", text: "un" }, { role: "assistant", text: "Fait.", blocks: [{ type: "text", text: "Fait." }] }];
  const { messages, flux } = reprendreLeTour(avant, { ouvert: { id: "m2", texte: "deux" }, lignes: new Set(["m1"]) });
  egal(messages.map((m) => m.role), ["user", "assistant", "user", "assistant"], "la question ouverte s’ajoute, avec une réponse vide");
  egal(flux.blocs, [], "la réponse précédente n’est pas reprise par erreur");
}

// ── Une conversation rangée, ouverte par son adresse ───────────────────────

{
  const { state, actions } = ecran();
  const rangee = { session_id: "R", slug: "p", kind: "assistant_projet", state: "archived" };
  service["GET /R"] = () => rangee;
  await actions.selectSession("R");
  await repos();
  verifier(!!S.assistantDeProjetOuvert(state), "la liste ne la donne pas, l’écran sait quand même que c’est un Assistant");
  egal(S.sessionsForSlug(state, "p").map((s) => s.session_id), ["A", "B"], "et elle reste absente de la colonne");
  await actions.selectSession("A");
  await repos();
  egal(state.sessions.map((s) => s.session_id), ["A", "B"], "une fois quittée, elle n’est plus gardée");
  S.setSessions(state, [{ session_id: "B", slug: "p", kind: "code", state: "idle" }]);
  egal(S.sessionsForSlug(state, "p").map((s) => s.session_id), ["B"], "rangée depuis un autre écran, la conversation ouverte quitte la colonne");
}

bilan("conversation-continue");
