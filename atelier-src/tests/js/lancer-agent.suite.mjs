// « Lancer un agent » et les onglets de la vue Agents : la mission, l'aperçu avant le « Oui », et le clavier.

import { cliquer, installerDom, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const stockage = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};
globalThis.localStorage = stockage();
globalThis.sessionStorage = stockage();

const doc = installerDom();
const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const {
  DUREES,
  brancheDeLaMission,
  champsDeConfirmation,
  champsDuLancement,
  demandeDepuis,
  resumeDeLApercu,
} = await import("../../mcp_gateway/atelier/web/js/ui/lancer-un-agent.js");
const { createLancerAgentActions } = await import("../../mcp_gateway/atelier/web/js/controllers/lancer-agent.js");
const { construireOngletsDePage } = await import("../../mcp_gateway/atelier/web/js/ui/onglets-de-page.js");
const { createAgentView, ONGLETS_ACCUEIL, lancementsActifs, ongletAccueil } = await import(
  "../../mcp_gateway/atelier/web/js/views/agent.js"
);

// ── D'où vient l'agent ───────────────────────────────────────────────────
{
  const { libelleOrigine } = await import("../../mcp_gateway/atelier/web/js/views/lancements.js");
  egal(libelleOrigine("personne"), "Lancé par vous", "l'agent que la personne a lancé le dit");
}

// ── La branche d'une mission ─────────────────────────────────────────────
{
  egal(brancheDeLaMission("Refaire la page d'accueil !"), "agent/refaire-la-page-d-accueil", "le sujet en nom de branche");
  egal(brancheDeLaMission("Éléphants à l'écran"), "agent/elephants-a-l-ecran", "sans accents");
  egal(brancheDeLaMission("???"), "agent/mission", "sans sujet, un nom neutre");
  verifier(/^agent\/[a-z0-9-]{3,40}$/.test(brancheDeLaMission("une mission très très très très longue qui n'en finit pas")), "borné, et permis par le service");
  verifier(!brancheDeLaMission("a b c d e f g h i j").endsWith("-"), "sans tiret final");
}

// ── Les champs ───────────────────────────────────────────────────────────
{
  const projets = [{ slug: "a", title: "Atlas" }, { slug: "b", title: "Bati" }];
  const champs = champsDuLancement(projets, "b");
  egal(champs.map((c) => c.name), ["projet", "message", "mode", "travail", "duree", "supervision"], "les six réglages");
  egal(champs[0].value, "b", "le projet qu'on regarde est proposé");
  egal(champsDuLancement(projets, "zzz")[0].value, "a", "un projet inconnu : le premier");
  verifier(champs[1].required && champs[0].required, "projet et mission sont obligatoires");
  const modes = champs[2].options.map((o) => o.value);
  egal(modes, ["", "plan", "default", "acceptEdits"], "jamais « sans garde-fou » : le service le refuse");
  egal(champs[3].value, "copie", "par défaut, une copie du projet");
  egal(champs[4].options.map((o) => Number(o.value)), [...DUREES], "les durées proposées");
  egal(champs[5].value, "oui", "supervisé par défaut : la personne est là");
  verifier(champs.every((c) => !/[a-z]+[A-Z]/.test(c.label)), "aucun nom interne dans les libellés");
}

// ── Ce que la fenêtre envoie ─────────────────────────────────────────────
{
  egal(demandeDepuis({ projet: "", message: "x" }).refus, "Choisissez le projet où l'agent travaille.", "sans projet");
  verifier(demandeDepuis({ projet: "a", message: "   " }).refus.startsWith("Écrivez sa mission"), "sans mission");
  const { args } = demandeDepuis({ projet: "a", message: "Corrige le bug", mode: "", travail: "copie", duree: "15", supervision: "oui" });
  egal(args, { projet: "a", message: "Corrige le bug", supervise: true, branche: "agent/corrige-le-bug", duree_min: 15 }, "une demande en copie, supervisée");
  const direct = demandeDepuis({ projet: "a", message: "Vas-y", travail: "direct", duree: "5", supervision: "non", mode: "acceptEdits" }).args;
  egal(direct, { projet: "a", message: "Vas-y", supervise: false, mode: "acceptEdits", duree_min: 5 }, "directement, non supervisée : pas de branche");
  verifier(!("branche" in demandeDepuis({ projet: "a", message: "Lis", mode: "plan", travail: "copie" }).args), "en mode plan, une copie ne sert à rien");
}

// ── L'aperçu en phrases ──────────────────────────────────────────────────
{
  const r = resumeDeLApercu({
    apercu: { projet: "bati", mode: "acceptEdits", duree_s: 900, supervise: true, branche: "agent/x-y", message: "Fais ceci", avertissements: ["durée ramenée"] },
    confirmation: "jeton",
  });
  egal(r.lignes[0], "Projet : bati", "le projet");
  verifier(r.lignes.some((l) => l.startsWith("Droits : Édite")), "les droits en mot du produit");
  verifier(r.lignes.some((l) => l.includes("branche agent/x-y") && l.includes("Rien n'est poussé")), "la branche, et qu'elle n'est pas poussée");
  verifier(r.lignes.includes("Durée : 15 min au plus"), "la durée");
  verifier(r.lignes.some((l) => l.includes("« À traiter »")), "la supervision renvoie à « À traiter »");
  egal(r.avertissements, ["durée ramenée"], "les avertissements du service");
  const champs = champsDeConfirmation(r);
  verifier(champs.every((c) => c.type === "note"), "la confirmation ne demande rien");
  verifier(champs.some((c) => c.label === "À savoir : durée ramenée"), "les avertissements se lisent");
  nePorte(champs.map((c) => c.label).join(" "), "acceptEdits", "pas de nom interne");
  const direct = resumeDeLApercu({ apercu: { projet: "p", mode: "plan", duree_s: 45, supervise: false } });
  verifier(direct.lignes.some((l) => l === "Travail : directement dans le projet."), "sans branche : directement");
  verifier(direct.lignes.includes("Durée : 45 s au plus"), "une durée courte en secondes");
  egal(resumeDeLApercu({ apercu: { refus: "projet inconnu : x" } }).refus, "projet inconnu : x", "un refus est un refus");
}

// ── Le contrôleur ────────────────────────────────────────────────────────
function controleur({ api, projets = [{ slug: "a", title: "Atlas", kind: "code" }] } = {}) {
  const state = S.createState();
  state.projects = projets;
  const fenetres = [];
  const dit = [];
  const c = createLancerAgentActions({
    state, api, render: () => dit.push("render"),
    relire: async () => { dit.push("relire"); },
    ouvrirFenetre: (_s, f) => fenetres.push(f),
    apres: (f) => dit.push(f),
  });
  return { c, state, fenetres, dit };
}
{
  const { c, state, fenetres } = controleur({ api: {}, projets: [] });
  c.lancer();
  egal(fenetres.length, 0, "sans projet, pas de fenêtre");
  porte(state.error || "", "Créez d'abord un projet", "il dit pourquoi");
}
{
  const appels = [];
  const api = {
    apercuDeCommande: async (nom, args) => { appels.push(["apercu", nom, args]); return { apercu: { projet: "a", mode: "default", duree_s: 900, supervise: true, branche: args.branche }, confirmation: "J1" }; },
    confirmerCommande: async (jeton) => { appels.push(["confirmer", jeton]); return { statut: "fait" }; },
  };
  const { c, state, fenetres, dit } = controleur({ api });
  c.lancer("a");
  egal(fenetres[0].title, "Lancer un agent", "la première fenêtre");
  egal(fenetres[0].submitLabel, "Voir ce qui va se passer", "elle ne lance pas : elle montre");
  let refus = "";
  try { await fenetres[0].onSubmit({ projet: "a", message: "" }); } catch (e) { refus = e.message; }
  porte(refus, "Écrivez sa mission", "une mission vide est refusée avant tout appel");
  egal(appels.length, 0, "aucun appel");

  await fenetres[0].onSubmit({ projet: "a", message: "Corrige le bug", travail: "copie", duree: "15", supervision: "oui" });
  egal(appels.length, 1, "un seul appel : l'aperçu");
  egal(appels[0].slice(0, 2), ["apercu", "atelier_lancer_agent"], "c'est la commande engageante");
  verifier(!appels.some((a) => a[0] === "confirmer"), "rien ne part avant l'accord");
  const ouvrir = dit.find((x) => typeof x === "function");
  ouvrir();
  egal(fenetres[1].title, "Lancer cet agent ?", "la seconde fenêtre");
  egal(fenetres[1].submitLabel, "Lancer l'agent", "avec le geste qui engage");
  verifier(fenetres[1].fields.length >= 4, "l'aperçu se lit en phrases");
  await fenetres[1].onSubmit({});
  egal(appels.at(-1), ["confirmer", "J1"], "le « Oui » confirme avec le jeton de l'aperçu");
  egal(state.agentAccueilOnglet, "en-cours", "on voit le départ dans « En cours »");
  verifier(dit.includes("relire"), "les lancements sont relus");
}
{
  // Un refus du service se lit dans la première fenêtre.
  const api = { apercuDeCommande: async () => ({ apercu: { refus: "projet rangé : a" } }), confirmerCommande: async () => ({}) };
  const { c, fenetres, dit } = controleur({ api });
  c.lancer();
  let refus = "";
  try { await fenetres[0].onSubmit({ projet: "a", message: "x" }); } catch (e) { refus = e.message; }
  egal(refus, "projet rangé : a", "le refus du service se lit");
  verifier(!dit.some((x) => typeof x === "function"), "et la seconde fenêtre ne s'ouvre pas");
}
{
  // Un échec à la confirmation (plafond atteint) remonte à la fenêtre.
  const api = {
    apercuDeCommande: async () => ({ apercu: { projet: "a" }, confirmation: "J" }),
    confirmerCommande: async () => { throw new Error("plafond atteint : 3 agents lancés tournent déjà"); },
  };
  const { c, fenetres, dit } = controleur({ api });
  c.lancer();
  await fenetres[0].onSubmit({ projet: "a", message: "x" });
  dit.find((x) => typeof x === "function")();
  let refus = "";
  try { await fenetres[1].onSubmit({}); } catch (e) { refus = e.message; }
  porte(refus, "plafond atteint", "un plafond atteint se lit dans la fenêtre");
  const sansJeton = controleur({ api: { apercuDeCommande: async () => ({ apercu: { projet: "a" } }) } });
  sansJeton.c.lancer();
  await sansJeton.fenetres[0].onSubmit({ projet: "a", message: "x" });
  sansJeton.dit.find((x) => typeof x === "function")();
  refus = "";
  try { await sansJeton.fenetres[1].onSubmit({}); } catch (e) { refus = e.message; }
  porte(refus, "pas de jeton", "sans jeton, rien ne part");
}

// ── Les onglets ──────────────────────────────────────────────────────────
{
  const choisis = [];
  const onglets = [{ id: "x", libelle: "Un" }, { id: "y", libelle: "Deux", compte: 3 }, { id: "z", libelle: "Trois" }];
  const barre = construireOngletsDePage({ etiquette: "Test", onglets, actif: "y", choisir: (id) => choisis.push(id), doc });
  egal(barre.getAttribute("role"), "tablist", "une rangée d'onglets");
  const boutons = barre.querySelectorAll("button");
  egal(boutons.map((b) => b.getAttribute("aria-selected")), ["false", "true", "false"], "un seul est ouvert");
  egal(boutons.map((b) => b.tabIndex), [-1, 0, -1], "un seul dans l'ordre de tabulation");
  egal(boutons[1].getAttribute("aria-label"), "Deux, 3", "le compte est dit aux lecteurs d'écran");
  porte(boutons[1].textContent, "3", "et se lit");
  cliquer(boutons[0]);
  egal(choisis, ["x"], "un clic ouvre l'onglet");
  const touche = (b, key) => b.dispatchEvent(new Event("keydown", { bubbles: true, key }));
  touche(boutons[1], "ArrowRight");
  touche(boutons[1], "ArrowLeft");
  touche(boutons[1], "Home");
  touche(boutons[1], "End");
  touche(boutons[2], "ArrowRight");
  egal(choisis.slice(1), ["z", "x", "x", "z", "x"], "flèches, Début, Fin, en boucle");
  touche(boutons[1], "a");
  egal(choisis.length, 6, "une autre touche ne fait rien");
}

// ── La vue d'ensemble des agents ─────────────────────────────────────────
{
  for (const id of ["agent-list", "agent-detail-body", "view-agent", "btn-shell-back-agent", "btn-shell-forward-agent", "btn-agent-to-home", "context-menu"]) {
    const n = document.createElement("div");
    n.id = id;
    document.body.appendChild(n);
  }
  const state = S.createState();
  state.token = "session";
  state.view = "agent";
  state.piloteOverview = { agents: [], daemon: { armed: 1, total: 2 }, system_agents: [] };
  state.lancements = { lancements: [{ id: "l1", etat: "en_cours", projet: "a", origine: "wikichat:routine:x", cree_le: new Date().toISOString() }, { id: "l2", etat: "fini", projet: "a" }] };
  state.automates = { automates: [], joignable: true };
  state.aValiderCompte = 0;
  const appels = [];
  const vue = createAgentView({ state, actions: { lancerUnAgent: () => appels.push("lancer"), openCreate: () => appels.push("creer"), ouvrirAValider: () => {} }, automates: {} });
  vue.renderAgent();
  const corps = document.getElementById("agent-detail-body");
  egal(ONGLETS_ACCUEIL.map((o) => o.id), ["en-cours", "taches", "planificateur"], "trois onglets");
  egal(ongletAccueil(state), "en-cours", "« En cours » s'ouvre d'abord");
  egal(lancementsActifs(state), 1, "le compte ne garde que ce qui tourne ou attend");
  const lancer = corps.querySelector("#btn-agent-lancer");
  verifier(lancer, "le geste « Lancer un agent » est en tête");
  cliquer(lancer);
  egal(appels, ["lancer"], "il ouvre la fenêtre");
  verifier(!texte(corps).includes("Rien n’attend"), "rien à dire quand la file est vide");
  verifier(!corps.querySelector(".agent-a-valider"), "pas de ligne « À traiter » sans proposition");
  const onglets = corps.querySelectorAll("button").filter((b) => b.getAttribute("role") === "tab");
  egal(onglets.length, 3, "les trois onglets sont là");
  verifier(onglets[0].getAttribute("aria-label")?.endsWith(", 1"), "« En cours » dit qu'un agent tourne");
  cliquer(onglets[2]);
  egal(state.agentAccueilOnglet, "planificateur", "un clic ouvre le planificateur");
  porte(texte(document.getElementById("agent-detail-body")), "Planificateur", "il se montre");
  const panneau = document.getElementById("agent-detail-body").querySelector("#panneau-agents");
  egal(panneau.getAttribute("aria-labelledby"), "onglet-agents-planificateur", "le panneau est relié à son onglet");
  state.agentAccueilOnglet = "n'importe quoi";
  egal(ongletAccueil(state), "en-cours", "un onglet inconnu retombe sur « En cours »");
}

bilan("lancer-agent");
