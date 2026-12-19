// Ce que l'écran fait des exécutions : confirmer les engagements, répondre à une pause, libérer le GPU,
// lire la vue d'ensemble. L'API est simulée : aucun réseau.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

installerDom();

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const { createExecutionsActions } = await import("../../mcp_gateway/atelier/web/js/controllers/executions.js");
const { createConnectorActions } = await import("../../mcp_gateway/atelier/web/js/controllers/connectors.js");

const erreur = (status, message) => Object.assign(new Error(message), { status });

/** Un petit monde : l'état, une API qui répond selon un script, les fenêtres ouvertes. */
function monde({ scripts = {}, confirmer = () => true } = {}) {
  const state = S.createState();
  state.token = "session";
  state.view = "connecteurs";
  const appels = [];
  const modales = [];
  const deconnexions = [];
  const file = Object.fromEntries(Object.entries(scripts).map(([k, v]) => [k, [...v]]));
  const par_defaut = {
    listCompositionRuns: { runs: [] },
    getCompositionRun: { id: "r1", status: "completed", events: [] },
    fileDuGpu: { file: [], ressources: [] },
    getComposition: { id: "c1", input_schema: {} },
    listCompositions: { compositions: [] },
    mcpTools: { services: [] },
    reprendreExecution: { ok: true },
    cancelCompositionRun: { ok: true },
    libererLeDetenteur: { ok: true },
    retryCompositionRun: { run_id: "r1", status: "running" },
    actOnComposition: { ok: true },
  };
  const api = {};
  for (const nom of Object.keys(par_defaut)) {
    api[nom] = async (_jeton, ...args) => {
      appels.push([nom, ...args]);
      const suivant = file[nom]?.length ? file[nom].shift() : par_defaut[nom];
      if (suivant instanceof Error) throw suivant;
      return suivant;
    };
  }
  let rendus = 0;
  const ctx = {
    state,
    api,
    render: () => {
      rendus += 1;
    },
    logout: (m) => deconnexions.push(m),
    openModal: (_s, opts) => modales.push(opts),
    confirm: confirmer,
    apresLaFenetre: (fn) => fn(),
  };
  return { state, api, appels, modales, deconnexions, ctx, rendus: () => rendus, appelsDe: (nom) => appels.filter((a) => a[0] === nom) };
}

const ENGAGEMENT = [{ etape: "video", genre: "gpu", reference: "h3video", effet: "Fait passer le GPU au projet « h3video », ou attend son tour." }];
const CONFIRMATION = (jeton, extra = {}) => ({ status: "confirmation_requise", engagements: ENGAGEMENT, jeton, raison: null, ...extra });

// ── Lancer : les engagements se confirment ─────────────────────────────────

{
  const m = monde({ scripts: { actOnComposition: [CONFIRMATION("J1"), { run_id: "r9", status: "completed", steps: {} }] } });
  const actions = createExecutionsActions(m.ctx);
  await actions.runComposition({ id: "c1", name: "Vidéo" });
  egal(m.appelsDe("actOnComposition").length, 1, "le premier appel ne lance rien d'autre");
  egal(m.appelsDe("actOnComposition")[0].slice(1), ["c1", "execute", { inputs: {} }], "d'abord sans confirmation");
  egal(m.modales.length, 1, "une fenêtre énumère les engagements");
  const f = m.modales[0];
  porte(f.title, "engagements", "elle dit de quoi il s'agit");
  porte(f.fields.map((x) => x.label).join("|"), "Étape « video » — Fait passer le GPU", "elle liste l'étape et l'effet");
  egal(f.fields.every((x) => x.type === "note"), true, "chaque engagement est une note lisible, pas une étiquette de section");
  egal(f.submitLabel, "Confirmer", "avec un bouton Confirmer");
  verifier(m.state.compositionRun === null, "rien n'est affiché comme lancé");

  await f.onSubmit({});
  egal(m.appelsDe("actOnComposition")[1].slice(1), ["c1", "execute", { inputs: {}, confirmation: "J1" }], "Confirmer rappelle la même action avec le jeton tel quel");
  egal(m.state.compositionRun?.run_id, "r9", "et l'exécution lancée s'affiche");
}

{
  // Annuler : la fenêtre se ferme sans appel, rien ne part.
  const m = monde({ scripts: { actOnComposition: [CONFIRMATION("J1")] } });
  await createExecutionsActions(m.ctx).runComposition({ id: "c1", name: "Vidéo" });
  egal(m.modales.length, 1, "la fenêtre est ouverte");
  egal(m.appelsDe("actOnComposition").length, 1, "sans Confirmer, un seul appel : celui qui a demandé");
  egal(m.state.error, "", "annuler n'est pas une erreur");
}

{
  // Une confirmation refusée (jeton périmé) : le serveur en rend un neuf, on ne boucle pas en silence.
  const m = monde({ scripts: { actOnComposition: [CONFIRMATION("J1"), CONFIRMATION("J2", { raison: "Le jeton a expiré" })] } });
  await createExecutionsActions(m.ctx).runComposition({ id: "c1", name: "Vidéo" });
  let refus = "";
  try {
    await m.modales[0].onSubmit({});
  } catch (e) {
    refus = e.message;
  }
  porte(refus, "demande encore une confirmation", "la fenêtre dit que le serveur redemande un accord");
}

{
  // La limite de runs : le message du serveur, tel quel.
  const message = "Trop d'exécutions en cours (20) : attendez qu'une se termine.";
  const m = monde({ scripts: { actOnComposition: [erreur(429, message)] } });
  await createExecutionsActions(m.ctx).runComposition({ id: "c1", name: "Vidéo" });
  egal(m.state.error, message, "la limite de runs s'affiche telle que le serveur la dit");
  egal(m.modales.length, 0, "sans fenêtre d'engagements");
}

{
  // Une composition qui attend des valeurs : la fenêtre des entrées, puis celle des engagements APRÈS sa fermeture.
  const m = monde({ scripts: { getComposition: [{ id: "c1", input_schema: { properties: { zone: {} }, required: ["zone"] } }], actOnComposition: [CONFIRMATION("J1"), { run_id: "r2", status: "running" }] } });
  let differes = 0;
  m.ctx.apresLaFenetre = (fn) => {
    differes += 1;
    fn();
  };
  await createExecutionsActions(m.ctx).runComposition({ id: "c1", name: "Carte" });
  await m.modales[0].onSubmit({ zone: "Marseille" });
  egal(m.appelsDe("actOnComposition")[0].slice(1), ["c1", "execute", { inputs: { zone: "Marseille" } }], "les entrées partent");
  egal(m.modales.length, 2, "la fenêtre des engagements s'ouvre à son tour");
  egal(differes, 1, "après la fermeture de la première, qui la fermerait sinon");
  await m.modales[1].onSubmit({});
  egal(m.appelsDe("actOnComposition")[1].slice(1), ["c1", "execute", { inputs: { zone: "Marseille" }, confirmation: "J1" }], "la confirmation garde les mêmes entrées");
}

// ── Relancer ───────────────────────────────────────────────────────────────

{
  const m = monde({ scripts: { retryCompositionRun: [erreur(409, "L'étape « lent » a peut-être déjà eu lieu."), { run_id: "r1", status: "running" }] } });
  await createExecutionsActions(m.ctx).relancerExecution({ id: "r1", status: "interrupted" });
  egal(m.appelsDe("retryCompositionRun").map((a) => a.slice(1)), [["r1", {}], ["r1", { confirmer: true }]], "une étape incertaine se rejoue après accord");
}

{
  const m = monde({ confirmer: () => false, scripts: { retryCompositionRun: [erreur(409, "incertaine")] } });
  await createExecutionsActions(m.ctx).relancerExecution({ id: "r1", status: "interrupted" });
  egal(m.appelsDe("retryCompositionRun").length, 1, "refuser de rejouer ne rejoue pas");
}

{
  const m = monde({ scripts: { retryCompositionRun: [CONFIRMATION("J7"), { run_id: "r1", status: "running" }] } });
  await createExecutionsActions(m.ctx).relancerExecution({ id: "r1", status: "failed" });
  egal(m.modales.length, 1, "une relance qui engage le quota demande l'accord");
  egal(m.modales[0].submitLabel, "Confirmer", "même bouton Confirmer");
  await m.modales[0].onSubmit({});
  egal(m.appelsDe("retryCompositionRun").map((a) => a.slice(1)), [["r1", {}], ["r1", { confirmation: "J7" }]], "la relance repart avec le jeton");
}

{
  // Étape incertaine confirmée, puis engagements : la confirmation de l'étape est gardée.
  const m = monde({ scripts: { retryCompositionRun: [erreur(409, "incertaine"), CONFIRMATION("J8"), { run_id: "r1", status: "running" }] } });
  await createExecutionsActions(m.ctx).relancerExecution({ id: "r1", status: "interrupted" });
  await m.modales[0].onSubmit({});
  egal(m.appelsDe("retryCompositionRun").map((a) => a.slice(1))[2], ["r1", { confirmer: true, confirmation: "J8" }], "les deux accords se cumulent");
}

// ── Activer ────────────────────────────────────────────────────────────────

{
  const m = monde({ scripts: { actOnComposition: [{ ok: true, errors: [] }, CONFIRMATION("J3"), { id: "c1", status: "production" }] } });
  const actions = createConnectorActions({ ...m.ctx, renderMcp: () => {} });
  const comp = { id: "c1", name: "Vidéo", status: "tested" };
  m.state.selectedCompositionId = "c1";
  await actions.toggleComposition(comp);
  egal(m.appelsDe("actOnComposition").map((a) => a.slice(1, 3)), [["c1", "validate"], ["c1", "promote"]], "valider, puis promouvoir");
  egal(m.modales.length, 1, "Activer ne reste plus muet : la fenêtre des engagements s'ouvre");
  egal(m.modales[0].submitLabel, "Confirmer", "même bouton Confirmer pour Activer");
  await m.modales[0].onSubmit({});
  egal(m.appelsDe("actOnComposition")[2].slice(1), ["c1", "promote", { confirmation: "J3" }], "la promotion est rappelée avec le jeton");
  verifier(m.appelsDe("listCompositions").length >= 1, "la liste des compositions est relue après l'activation");
}

{
  const m = monde({ scripts: { actOnComposition: [{ ok: true, errors: [] }, CONFIRMATION("J3")] } });
  const actions = createConnectorActions({ ...m.ctx, renderMcp: () => {} });
  await actions.toggleComposition({ id: "c1", name: "Vidéo", status: "tested" });
  egal(m.appelsDe("actOnComposition").length, 2, "sans Confirmer, la composition n'est pas activée");
  egal(m.state.error, "", "annuler n'est pas une erreur");
}

// ── Répondre à une pause ───────────────────────────────────────────────────

const RUN = { id: "r1", status: "suspended", composition_id: "c1", state: { suspension: { reason: "approval", step_id: "ok" } }, events: [] };

{
  const m = monde({ scripts: { getCompositionRun: [{ ...RUN, status: "completed", state: {} }] } });
  m.state.compositionRunOuvert = RUN;
  m.state.selectedCompositionId = "c1";
  S.setPauseSaisie(m.state, "r1", "motif", "bof");
  await createExecutionsActions(m.ctx).repondre(RUN, { approved: true });
  egal(m.appelsDe("reprendreExecution")[0].slice(1), ["r1", { approved: true }], "la réponse part sous sa forme");
  egal(m.state.compositionRunOuvert.status, "completed", "l'exécution est relue après la réponse");
  egal(m.state.pauseSaisies.r1, undefined, "la saisie envoyée est oubliée");
  egal(m.state.pauseErreurs.r1, undefined, "sans erreur");
  egal(m.state.pauseEnvoi.r1, undefined, "et l'envoi est fini");
}

for (const statut of [400, 409]) {
  const message = statut === 400 ? "Réponse approval doit contenir approved (bool)" : "Run r1 n'est pas suspendu (status=completed)";
  const m = monde({ scripts: { reprendreExecution: [erreur(statut, message)] } });
  m.state.compositionRunOuvert = RUN;
  S.setPauseSaisie(m.state, "r1", "motif", "à garder");
  await createExecutionsActions(m.ctx).repondre(RUN, { approved: false });
  egal(m.state.pauseErreurs.r1, message, `le refus ${statut} du serveur est gardé, tel quel, pour la carte`);
  egal(m.state.pauseSaisies.r1, { motif: "à garder" }, "la saisie reste");
  egal(m.state.pauseEnvoi.r1, undefined, "la carte se rouvre à la saisie");
  egal(m.state.error, "", "sans bannière : l'erreur est dans la carte");
  egal(m.state.compositionRunOuvert.id, "r1", "l'exécution reste ouverte");
}

{
  const m = monde({ scripts: { reprendreExecution: [erreur(401, "no")] } });
  await createExecutionsActions(m.ctx).repondre(RUN, { approved: true });
  egal(m.deconnexions.length, 1, "une session expirée déconnecte");
}

{
  // Pas de double réponse pendant l'envoi.
  const m = monde();
  let pendant = null;
  m.api.reprendreExecution = async () => {
    pendant = { ...m.state.pauseEnvoi };
    return { ok: true };
  };
  await createExecutionsActions(m.ctx).repondre(RUN, { approved: true });
  egal(pendant, { r1: true }, "l'envoi est marqué pendant l'appel");
  const m2 = monde();
  m2.state.pauseEnvoi = { r1: true };
  await createExecutionsActions(m2.ctx).repondre(RUN, { approved: true });
  egal(m2.appelsDe("reprendreExecution").length, 0, "une réponse déjà en route n'est pas doublée");
}

{
  const m = monde();
  const actions = createExecutionsActions(m.ctx);
  actions.noterSaisie("r1", "ville", "Paris");
  egal(m.state.pauseSaisies, { r1: { ville: "Paris" } }, "la saisie est retenue sans rien redessiner");
  egal(m.rendus(), 0, "noter une saisie ne redessine pas");
  actions.continuerAAttendre({ id: "r1" });
  egal(m.state.pauseAcquittees, { r1: true }, "continuer d'attendre est retenu");
}

// ── Libérer le détenteur : décision de la personne ─────────────────────────

{
  const m = monde();
  const actions = createExecutionsActions(m.ctx);
  await actions.libererLeDetenteur({ id: "r1" }, "autre-projet");
  egal(m.appelsDe("libererLeDetenteur").length, 0, "rien ne part avant la confirmation");
  egal(m.modales.length, 1, "une fenêtre demande");
  const f = m.modales[0];
  porte(f.title, "Libérer le détenteur", "elle dit le geste");
  porte(f.lead, "« autre-projet »", "elle nomme le détenteur");
  porte(f.lead, "perd le GPU", "elle dit la conséquence");
  porte(f.lead, "votre décision", "et à qui revient le choix");
  egal(f.submitLabel, "Libérer le détenteur", "le bouton nomme le geste");
  await f.onSubmit({});
  egal(m.appelsDe("libererLeDetenteur")[0].slice(1), ["r1"], "confirmé, le serveur est appelé");
}

{
  // Un service interactif : la fenêtre dit qu'on arrête sa session, que son volume reste, et à qui revient le choix.
  const m = monde();
  const actions = createExecutionsActions(m.ctx);
  await actions.libererLeDetenteur({ id: "r1" }, "unreal", { service: true });
  egal(m.appelsDe("libererLeDetenteur").length, 0, "rien ne part avant la confirmation");
  const f = m.modales[0];
  porte(f.title, "Suspendre le service", "elle dit le geste");
  porte(f.lead, "« unreal »", "elle nomme le service");
  porte(f.lead, "session", "elle dit que sa session s'arrête");
  porte(f.lead, "volume", "et que son volume est conservé");
  porte(f.lead, "votre décision", "et à qui revient le choix");
  egal(f.submitLabel, "Suspendre le service", "le bouton nomme le geste");
  await f.onSubmit({});
  egal(m.appelsDe("libererLeDetenteur")[0].slice(1), ["r1"], "confirmé, le serveur est appelé");
}

{
  const m = monde({ scripts: { libererLeDetenteur: [erreur(400, "Le GPU est tenu par « x », hors de l'Atelier : il ne se libère pas d'ici.")] } });
  const actions = createExecutionsActions(m.ctx);
  await actions.libererLeDetenteur({ id: "r1" }, "x");
  let dit = "";
  try {
    await m.modales[0].onSubmit({});
  } catch (e) {
    dit = e.message;
  }
  porte(dit, "hors de l'Atelier", "un refus du serveur reste affiché dans la fenêtre, qui ne se ferme pas");
}

// ── Annuler ────────────────────────────────────────────────────────────────

{
  const m = monde({ confirmer: () => false });
  await createExecutionsActions(m.ctx).annulerExecution({ id: "r1" });
  egal(m.appelsDe("cancelCompositionRun").length, 0, "sans accord, rien n'est annulé");
  const m2 = monde();
  await createExecutionsActions(m2.ctx).annulerExecution({ id: "r1" });
  egal(m2.appelsDe("cancelCompositionRun")[0].slice(1), ["r1", "Annulée depuis l'écran"], "annulée avec sa raison");
}

// ── Où l'on est, et ce qu'on lit ───────────────────────────────────────────

{
  const m = monde();
  const actions = createExecutionsActions(m.ctx);
  egal(actions.porteeDesExecutions(), null, "sur un autre écran, rien à lire");
  m.state.selectedCompositionId = "c1";
  egal(actions.porteeDesExecutions(), { type: "composition", id: "c1" }, "une composition ouverte");
  m.state.selectedCompositionId = null;
  m.state.selectedConnectorId = "atelier:compositions";
  egal(actions.porteeDesExecutions(), { type: "toutes" }, "la fiche du service Compositions");
  m.state.view = "agent";
  egal(actions.porteeDesExecutions(), null, "hors de l'écran des connecteurs, rien à lire");
}

{
  const m = monde({
    scripts: {
      listCompositionRuns: [{ runs: [{ id: "a", status: "suspended" }, { id: "b", status: "completed" }] }],
      getCompositionRun: [{ id: "a", status: "suspended", state: { suspension: { reason: "poll" } }, events: [] }],
    },
  });
  m.state.selectedCompositionId = "c1";
  m.state.compositionRunOuvert = { id: "a", status: "suspended" };
  const actions = createExecutionsActions(m.ctx);
  const lecture = await actions.lireLesExecutions();
  egal(m.appelsDe("listCompositionRuns")[0].slice(1), [{ composition_id: "c1", limit: 15 }], "la liste de la composition");
  egal(m.appelsDe("getCompositionRun")[0].slice(1), ["a"], "l'exécution ouverte est relue");
  egal(m.appelsDe("fileDuGpu").length, 0, "la file du GPU n'est lue que si elle compte");
  egal(m.state.compositionRuns.map((r) => r.id), ["a", "b"], "la liste est rangée dans l'état");
  egal(lecture.rapide, true, "une exécution en attente : lecture rapide");
}

{
  const m = monde({ scripts: { listCompositionRuns: [{ runs: [{ id: "b", status: "completed" }, { id: "c", status: "failed" }] }] } });
  m.state.selectedCompositionId = "c1";
  const lecture = await createExecutionsActions(m.ctx).lireLesExecutions();
  egal(lecture.rapide, false, "rien en cours : lecture lente");
}

{
  // Une exécution ouverte qui attend le GPU : la file se lit aussi.
  const m = monde({ scripts: { listCompositionRuns: [{ runs: [{ id: "a", status: "suspended" }] }], getCompositionRun: [{ id: "a", status: "suspended", state: { suspension: { reason: "ressource", genre: "gpu" } }, events: [] }] } });
  m.state.selectedCompositionId = "c1";
  m.state.compositionRunOuvert = { id: "a", status: "suspended" };
  await createExecutionsActions(m.ctx).lireLesExecutions();
  egal(m.appelsDe("fileDuGpu").length, 1, "la file du GPU est lue pour l'exécution qui l'attend");
}

{
  const m = monde({ scripts: { listCompositionRuns: [{ runs: [{ id: "x", status: "running", composition_name: "A" }] }], fileDuGpu: [{ file: [{ run_id: "x" }], ressources: [] }] } });
  m.state.selectedConnectorId = "atelier:compositions";
  S.setExecutionsFiltre(m.state, { status: "running", composition_id: "c1" });
  const lecture = await createExecutionsActions(m.ctx).lireLesExecutions();
  egal(m.appelsDe("listCompositionRuns")[0].slice(1), [{ status: "running", composition_id: "c1", limit: 30 }], "la vue d'ensemble applique ses filtres");
  egal(m.state.executionsGlobales.length, 1, "elle range sa liste à part");
  egal(m.state.fileDuGpu.file.length, 1, "la file du GPU se lit avec elle");
  egal(lecture.rapide, true, "un run en cours : lecture rapide");
}

{
  const m = monde({ scripts: { listCompositionRuns: [{ runs: [] }] } });
  m.state.selectedConnectorId = "atelier:compositions";
  await createExecutionsActions(m.ctx).lireLesExecutions();
  egal(m.appelsDe("listCompositionRuns")[0].slice(1), [{ limit: 30 }], "sans filtre, aucun critère vide n'est envoyé");
}

{
  // Une lecture qui échoue remonte (c'est la veille qui la dit) et ne touche pas à l'état.
  const m = monde({ scripts: { listCompositionRuns: [erreur(500, "panne")] } });
  m.state.selectedCompositionId = "c1";
  S.setCompositionRuns(m.state, [{ id: "ancienne", status: "completed" }]);
  let dit = "";
  try {
    await createExecutionsActions(m.ctx).lireLesExecutions();
  } catch (e) {
    dit = e.message;
  }
  egal(dit, "panne", "l'échec remonte à la veille");
  egal(m.state.compositionRuns[0].id, "ancienne", "ce qui était affiché reste affiché");
}

{
  // L'exécution ouverte a disparu : on la referme sans bruit.
  const m = monde({ scripts: { getCompositionRun: [erreur(404, "exécution introuvable")] } });
  m.state.selectedCompositionId = "c1";
  m.state.compositionRunOuvert = { id: "a", status: "running" };
  await createExecutionsActions(m.ctx).lireLesExecutions();
  egal(m.state.compositionRunOuvert, null, "une exécution disparue se referme");
}

{
  // La personne a changé d'écran pendant la lecture : on ne range pas ce qui n'est plus affiché.
  const m = monde();
  m.state.selectedCompositionId = "c1";
  m.api.listCompositionRuns = async () => {
    m.state.selectedCompositionId = "c2";
    return { runs: [{ id: "tardive", status: "running" }] };
  };
  await createExecutionsActions(m.ctx).lireLesExecutions();
  verifier(m.state.compositionRuns === null || m.state.compositionRuns.every((r) => r.id !== "tardive"), "une lecture périmée est jetée");
}

// ── Ouvrir et fermer ───────────────────────────────────────────────────────

{
  const m = monde({ scripts: { getCompositionRun: [{ id: "r1", status: "running", events: [] }, { id: "f1", status: "running", events: [] }] } });
  m.state.selectedCompositionId = "c1";
  const actions = createExecutionsActions(m.ctx);
  await actions.ouvrirExecution("r1");
  egal(m.state.compositionRunOuvert?.id, "r1", "ouvrir");
  await actions.ouvrirExecution("r1");
  egal(m.state.compositionRunOuvert, null, "un second appel referme");
  await actions.ouvrirExecution("f1", { basculer: false });
  await actions.ouvrirExecution("f1", { basculer: false });
  egal(m.state.compositionRunOuvert?.id, "f1", "sans bascule, on ne referme pas : « Ouvrir l'exécution fille » reste ouvert");
}

{
  const m = monde({ scripts: { getCompositionRun: [{ id: "g", status: "suspended", state: { suspension: { reason: "ressource", genre: "gpu" } }, events: [] }] } });
  m.state.selectedCompositionId = "c1";
  await createExecutionsActions(m.ctx).ouvrirExecution("g");
  egal(m.appelsDe("fileDuGpu").length, 1, "ouvrir une exécution qui attend le GPU lit sa file");
}

{
  // Venu du bandeau, le focus arrive sur la carte.
  const m = monde({ scripts: { getCompositionRun: [{ id: "r5", status: "suspended", state: { suspension: { reason: "elicit" } }, events: [] }] } });
  m.state.selectedCompositionId = "c1";
  const titre = document.createElement("h4");
  titre.id = "pause-titre-r5";
  document.body.appendChild(titre);
  await createExecutionsActions(m.ctx).ouvrirExecution("r5", { basculer: false });
  verifier(document.actif === titre, "le focus est posé sur le titre de la carte");
  titre.remove();
}

// ── La vue d'ensemble ──────────────────────────────────────────────────────

{
  const m = monde({ scripts: { listCompositionRuns: [{ runs: [{ id: "z", status: "failed" }] }] } });
  m.state.selectedConnectorId = "atelier:compositions";
  const actions = createExecutionsActions(m.ctx);
  await actions.filtrerExecutions({ status: "failed" });
  egal(m.state.executionsFiltre, { status: "failed", composition_id: "" }, "le filtre est retenu");
  egal(m.appelsDe("listCompositionRuns")[0].slice(1), [{ status: "failed", limit: 30 }], "et la liste relue avec lui");
  egal(m.state.executionsGlobales.map((r) => r.id), ["z"], "sa liste remplace la précédente");
}

// ── Ce qui part sur le réseau ──────────────────────────────────────────────

{
  const reel = await import("../../mcp_gateway/atelier/web/js/api.js");
  const envoyes = [];
  let reponse = { ok: true, status: 200, json: async () => ({ ok: true }) };
  globalThis.fetch = async (url, init = {}) => {
    envoyes.push({ url, methode: init.method || "GET", corps: init.body ? JSON.parse(init.body) : null });
    return reponse;
  };
  await reel.retryCompositionRun("session", "r1", { depuis: "debut", confirmer: true, confirmation: "J" });
  egal(envoyes[0], { url: "/v1/composition-runs/r1/retry", methode: "POST", corps: { depuis: "debut", confirmer: true, confirmation: "J" } }, "la relance porte son jeton");
  await reel.retryCompositionRun("session", "r1", {});
  egal(envoyes[1].corps, { depuis: "etape", confirmer: false }, "sans jeton, le corps n'en porte pas");
  await reel.actOnComposition("session", "c1", "promote", { confirmation: "J" });
  egal(envoyes[2], { url: "/v1/compositions/c1/promote", methode: "POST", corps: { confirmation: "J" } }, "la promotion porte son jeton");
  await reel.actOnComposition("session", "c1", "execute", { inputs: { a: "1" }, confirmation: "J" });
  egal(envoyes[3].corps, { inputs: { a: "1" }, confirmation: "J" }, "le lancement porte ses entrées et son jeton");
  await reel.reprendreExecution("session", "r1", { approved: false, reason: "non" });
  egal(envoyes[4], { url: "/v1/composition-runs/r1/resume", methode: "POST", corps: { response: { approved: false, reason: "non" } } }, "la réponse part dans `response`");
  await reel.listCompositionRuns("session", { status: "failed", composition_id: "c1", limit: 30 });
  egal(envoyes[5].url, "/v1/composition-runs?composition_id=c1&status=failed&limit=30", "les filtres partent dans l'adresse");
  await reel.libererLeDetenteur("session", "r1");
  egal(envoyes[6], { url: "/v1/composition-runs/r1/liberer-le-detenteur", methode: "POST", corps: null }, "libérer le détenteur");
  reponse = { ok: false, status: 429, statusText: "Too Many", json: async () => ({ detail: "Trop d'exécutions en cours (20)." }) };
  let refus = null;
  try {
    await reel.actOnComposition("session", "c1", "execute", { inputs: {} });
  } catch (e) {
    refus = e;
  }
  egal([refus?.status, refus?.message], [429, "Trop d'exécutions en cours (20)."], "la limite de runs arrive telle que le serveur la dit");
}

nePorte(JSON.stringify(monde().state.veilleExecutions), "erreur\":\"x", "l'état de la veille démarre vide");
bilan("executions-controleur");
