// L'Assistant d'un projet, à l'écran.
//
//   - il est la première ligne de son projet, ouvert ou non, et ne se montre pas deux fois ;
//   - il s'ouvre dans l'espace d'où on le demande, sans perdre la liste qu'on regardait ;
//   - la vue Assistant montre ceux des projets sous la recherche, puis le général, et cherche dans le répertoire ;
//   - le général qui trouve un projet offre un bouton pour ouvrir son Assistant ; rien ne bascule seul.

import { berceau, cliquer, ecouter, saisir, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const JS = "../../mcp_gateway/atelier/web/js/";
const S = await import(`${JS}state.js`);
const { createCodeTreeView } = await import(`${JS}views/code-tree.js`);
const { createAssistantView } = await import(`${JS}views/assistant.js`);
const { createAssistantDuProjet } = await import(`${JS}controllers/assistant-du-projet.js`);
const { construireDepartDeLAssistant } = await import(`${JS}ui/assistant-du-projet.js`);
const { carteDAction, aUneCarte } = await import(`${JS}views/assistant-cartes.js`);
const { appendMessageBody } = await import(`${JS}ui/message-render.js`);
const { nomDeLAuteur } = await import(`${JS}ui/auteur-du-message.js`);
const { construireFiche } = await import(`${JS}ui/fiche-projet.js`);

const DU_PROJET = { session_id: "ap-1", kind: "assistant_projet", slug: "a", state: "idle", title: "Assistant Atlas", turns: 2 };

function atelier(sessions = []) {
  const state = S.createState();
  state.token = "x";
  state.meta = { assistant_slug: "wikichat-memory", ui: {} };
  state.projects = [
    { slug: "a", kind: "code", title: "Atlas", path: "/a" },
    { slug: "b", kind: "code", title: "Bati", path: "/b" },
    { slug: "wikichat-memory", kind: "assistant", title: "Assistant" },
  ];
  state.sessions = sessions;
  return state;
}

function colonne() {
  const n = berceau();
  n.id = "project-tree";
  document.body.appendChild(n);
  return n;
}

// ── L'état : lequel est ouvert, et où il se range ──────────────────────
{
  const state = atelier([
    DU_PROJET,
    { ...DU_PROJET, session_id: "ap-0", state: "archived" },
    { session_id: "c-1", kind: "code", slug: "a", state: "idle", title: "Correction" },
    { session_id: "g-1", kind: "assistant", slug: "wikichat-memory", state: "idle", title: "Point du lundi" },
  ]);
  egal(S.assistantDuProjet(state, "a")?.session_id, "ap-1", "la conversation active, pas une rangée");
  egal(S.assistantDuProjet(state, "b"), null, "aucune tant qu'il n'a pas été ouvert");
  egal(S.sessionsForSlug(state, "a").map((s) => s.session_id), ["c-1"], "il ne se montre pas aussi parmi les conversations du projet");
  egal(S.assistantSessions(state).map((s) => s.session_id), ["g-1"], "ni parmi celles du général");
  egal(S.assistantsDeProjet(state).map((s) => s.session_id), ["ap-1"], "la vue Assistant les liste à part");
  state.montrerArchives = true;
  egal(S.sessionsForSlug(state, "a").map((s) => s.session_id), ["ap-0", "c-1"], "une conversation rangée se retrouve avec « Rangés »");
  egal(S.nomDeLAssistantDuProjet(state, "a"), "Assistant Atlas", "son nom suit le titre du projet");

  S.setView(state, "code");
  S.setSessionId(state, "ap-1");
  verifier(S.assistantDeProjetOuvert(state)?.session_id === "ap-1", "on sait qu'il est à l'écran");
  verifier(S.parleALAssistant(state), "c'est un Assistant qui parle");
  S.setSessionId(state, "c-1");
  verifier(!S.parleALAssistant(state), "un agent du projet n'en est pas un");
  egal(S.espaceDeLaConversation(state, DU_PROJET), "code", "ouvert depuis les projets, on y reste");
  S.setView(state, "assistant");
  egal(S.espaceDeLaConversation(state, DU_PROJET), "assistant", "ouvert depuis la vue Assistant, on y reste");
  egal(S.espaceDeLaConversation(state, { kind: "code", slug: "a" }), "code", "une conversation de projet ramène aux projets");
}

// ── La première ligne du projet ────────────────────────────────────────
{
  const arbre = colonne();
  const state = atelier([{ session_id: "c-1", kind: "code", slug: "a", state: "idle", title: "Correction" }]);
  state.expandedSlugs = new Set(["a", "b"]);
  S.setView(state, "code");
  const appels = [];
  const vue = createCodeTreeView({
    state,
    render: () => {},
    writeQuery: () => {},
    actions: { ouvrirAssistant: (slug, o) => appels.push([slug, !!o?.neuve]), ouvrirFiche: () => {}, selectSession: () => {} },
  });
  vue.renderProjectTree();
  const lignes = () => arbre.querySelectorAll(".ligne-assistant");
  egal(lignes().length, 2, "une par projet déplié");
  porte(texte(lignes()[0]), "Assistant du projet", "elle dit ce qu'elle est");
  porte(texte(lignes()[0]), "à ouvrir", "et qu'il n'est pas encore ouvert");
  const bloc = arbre.querySelectorAll(".project-block")[0];
  verifier(texte(bloc).indexOf("Assistant du projet") < texte(bloc).indexOf("Correction"), "avant les conversations");
  cliquer(lignes()[0].querySelector(".session-btn"));
  egal(appels, [["a", false]], "un clic l'ouvre ou le reprend");
  egal(lignes()[0].querySelectorAll(".session-menu-btn").length, 0, "pas de menu tant qu'il n'y a rien à ranger");

  state.sessions = [{ ...DU_PROJET, state: "running" }];
  S.setSessionId(state, "ap-1");
  vue.renderProjectTree();
  porte(texte(lignes()[0]), "en réponse", "ouvert, elle dit ce qu'il fait");
  egal(lignes()[0].querySelector(".session-btn").getAttribute("aria-current"), "true", "et qu'on y est");
  egal(lignes()[0].querySelectorAll(".session-menu-btn").length, 1, "avec un menu : une neuve, ou le ranger");
  verifier(lignes()[0].querySelector(".session-menu-btn").getAttribute("aria-label").includes("Atlas"), "le menu dit de quel projet");

  state.sessions = [{ ...DU_PROJET, state: "created", turns: 0 }];
  vue.renderProjectTree();
  porte(texte(lignes()[0]), "aucun message", "ouvert sans qu'on lui ait écrit, elle le dit");

  state.projects = [{ slug: "a", kind: "code", title: "Atlas", path: "/a", archived: true }];
  state.sessions = [];
  vue.renderProjectTree();
  egal(lignes().length, 0, "un projet rangé n'en propose pas");
  arbre.remove();
}

// ── L'ouvrir, le reprendre, en commencer un neuf ───────────────────────
{
  const state = atelier([]);
  const appels = [];
  let refus = null;
  const c = createAssistantDuProjet({
    state,
    render: () => appels.push("rendu"),
    api: {
      ouvrirAssistantDuProjet: async (slug, neuve) => {
        appels.push(["service", slug, neuve]);
        if (refus) throw new Error(refus);
        return { ...DU_PROJET };
      },
      executerCommande: async () => ({}),
    },
    relire: async () => appels.push("relire"),
    selectSession: async (id) => appels.push(["ouvrir", id]),
  });
  await c.ouvrir("a");
  egal(appels.filter((x) => x !== "rendu"), [["service", "a", false], "relire", ["ouvrir", "ap-1"]], "il naît à la première ouverture, puis s'affiche");
  appels.length = 0;
  state.sessions = [DU_PROJET];
  await c.ouvrir("a");
  egal(appels.filter((x) => x !== "rendu"), [["ouvrir", "ap-1"]], "déjà ouvert, sa conversation s'affiche aussitôt");
  appels.length = 0;
  await c.ouvrir("a", { neuve: true });
  egal(appels.filter((x) => x !== "rendu")[0], ["service", "a", true], "une neuve passe par le service, qui range l'actuelle");
  appels.length = 0;
  refus = "« Assistant Atlas » répond encore : attendez la fin, ou arrêtez-le";
  await c.ouvrir("a", { neuve: true });
  porte(state.error, "répond encore", "un refus se dit");
  verifier(!appels.some((x) => x[0] === "ouvrir"), "et l'écran ne bouge pas");
}

// ── Chercher dans le répertoire ────────────────────────────────────────
{
  const state = atelier([]);
  const attentes = [];
  const c = createAssistantDuProjet({
    state,
    render: () => {},
    api: { executerCommande: (nom, args) => new Promise((ok, non) => attentes.push({ nom, args, ok, non })) },
    relire: async () => {},
    selectSession: async () => {},
  });
  const un = c.chercher("pano");
  const deux = c.chercher("panoramas");
  egal([attentes[0].nom, attentes[0].args], ["atelier_assistants", { recherche: "pano" }], "la même recherche que le général");
  attentes[1].ok({ resultat: { fiches: [{ projet: "a", nom: "Assistant Atlas" }], total: 2 } });
  await deux;
  attentes[0].ok({ resultat: { fiches: [], total: 2 } });
  await un;
  egal(state.repertoire.fiches.length, 1, "une réponse en retard ne remplace pas la dernière");
  await c.chercher("  ");
  egal([state.repertoire.texte, state.repertoire.fiches], ["", null], "vider le champ rend la liste");
  const trois = c.chercher("x");
  attentes.at(-1).non(new Error("délai dépassé"));
  await trois;
  porte(state.repertoire.erreur, "délai dépassé", "un échec se dit au lieu de passer pour « rien trouvé »");
}

// ── La vue Assistant : le général, puis ceux des projets ───────────────
{
  const col = colonne();
  const state = atelier([
    { session_id: "g-1", kind: "assistant", slug: "wikichat-memory", state: "idle", title: "Point du lundi" },
    DU_PROJET,
  ]);
  S.setView(state, "assistant");
  const appels = [];
  const vue = createAssistantView({
    state,
    render: () => {},
    actions: {
      selectSession: (id) => appels.push(["session", id]),
      nouvelle: () => {},
      reglerAccueil: () => {},
      ouvrirAssistant: (slug) => appels.push(["assistant", slug]),
      chercherAssistant: (t) => appels.push(["chercher", t]),
    },
  });
  vue.render();
  const t = texte(col);
  verifier(t.indexOf("Atlas") < t.indexOf("Point du lundi"), "sous la recherche, avant les conversations du général : elles sont nombreuses");
  nePorte(t, "Assistant Atlas", "sous « Assistants de projet », le titre suffit : la colonne est étroite");
  porte(col.querySelectorAll(".session-btn")[0].getAttribute("aria-label"), "Assistant Atlas", "le nom entier est dit au lecteur d'écran");
  porte(t, "Assistants de projet", "ils ont leur titre");
  porte(t, "1 autre projet", "et combien n'en ont pas encore");
  cliquer(col.querySelectorAll(".session-btn")[0]);
  egal(appels, [["assistant", "a"]], "un clic ouvre celui du projet");

  const champ = col.querySelector("#assistant-recherche");
  egal(champ.getAttribute("aria-label"), "Chercher un Assistant de projet", "le champ dit ce qu'il cherche");
  saisir(champ, "bati");
  await new Promise((ok) => setTimeout(ok, 400));
  egal(appels.at(-1), ["chercher", "bati"], "la recherche part après la frappe");

  state.repertoire = { texte: "bati", enCours: true, fiches: null, erreur: "" };
  vue.render();
  verifier(col.querySelector("#assistant-recherche") === champ, "le champ garde son nœud, donc le focus et la frappe");
  porte(texte(col), "Recherche", "l'attente se dit");
  porte(texte(col), "Bati", "sans attendre, les projets de ce nom sont déjà là");
  nePorte(texte(col), "Atlas", "et eux seuls");
  state.repertoire = {
    texte: "bati",
    enCours: false,
    erreur: "",
    avertissement: "wikichat ne répond pas : des résumés et des thèmes manquent",
    fiches: [{ projet: "b", titre: "<b>Bati</b>", nom: "Assistant <b>Bati</b>", resume: "Rebâtir des immeubles.", assistant: "a_ouvrir", attend: 2 }],
  };
  vue.render();
  porte(texte(col), "<b>Bati</b>", "le titre est posé en texte");
  porte(texte(col), "Rebâtir des immeubles.", "avec son résumé");
  porte(texte(col), "2 demandes vous attendent", "et ce qui attend la personne");
  porte(texte(col), "Wikichat ne répond pas", "un répertoire incomplet le dit");
  nePorte(texte(col), "Point du lundi", "la liste laisse la place aux réponses");
  cliquer(col.querySelector(".session-btn"));
  egal(appels.at(-1), ["assistant", "b"], "un clic sur une réponse l'ouvre");
  state.repertoire = { texte: "zzz", enCours: false, erreur: "", fiches: [] };
  vue.render();
  porte(texte(col), "Aucun projet ne ressemble à « zzz »", "rien trouvé se dit");
  col.remove();
}

// ── Le général trouve : un bouton, rien ne bascule seul ────────────────
{
  const fiche = (projet, nom) => ({ projet, titre: nom, nom: `Assistant ${nom}`, resume: `Résumé de ${nom}.`, adresse: `${projet}-assistant`, assistant: "a_ouvrir" });
  const sortie = JSON.stringify({ fiches: [fiche("a", "Atlas"), fiche("b", "Bati")], total: 2, a_preciser: false });
  verifier(aUneCarte(sortie), "la réponse du répertoire porte une carte");
  const carte = carteDAction(sortie);
  const fil = berceau();
  fil.appendChild(carte);
  const boutons = () => carte.querySelectorAll("button");
  egal(boutons().length, 1, "une seule réponse nette : un seul bouton");
  egal(boutons()[0].getAttribute("aria-label"), "Ouvrir Assistant Atlas", "il dit lequel");
  porte(texte(carte), "Assistant Atlas", "le nom est à côté du bouton");
  const recus = ecouter(fil, "atelier:ouvrir-assistant");
  cliquer(boutons()[0]);
  egal(recus[0]?.detail, { projet: "a" }, "il annonce, il n'ouvre rien lui-même");
  nePorte(texte(carte), "a-assistant", "l'adresse technique ne s'affiche pas");
  const lequel = carteDAction({ fiches: [fiche("a", "Atlas"), fiche("b", "Bati")], total: 2, a_preciser: true });
  egal(lequel.querySelectorAll("button").length, 2, "deux projets se valent : un bouton chacun");
  porte(texte(lequel), "Lequel", "et la question");
  nePorte(texte(carteDAction({ fiches: [{ ...fiche("a", "Atlas"), resume: "sans résumé" }], total: 1, a_preciser: false })), "sans résumé", "un résumé absent ne s'affiche pas");
  verifier(!aUneCarte({ fiches: [], total: 2, a_preciser: false }), "rien trouvé : pas de carte");
  verifier(!aUneCarte({ fiches: [{ projet: "a", titre: "Atlas", assistant: "ouvert" }], total: 1, a_preciser: false }), "la liste de tous les projets n'en est pas une");
}

// ── Il cherche deux fois : un Assistant ne se propose qu'une fois ──────
{
  const fiche = (projet, nom) => ({ projet, titre: nom, nom: `Assistant ${nom}`, resume: "", adresse: `${projet}-assistant`, assistant: "a_ouvrir" });
  const cherche = (id, a_preciser, ...fiches) => ({
    type: "tool", id, name: "mcp__atelier__atelier_assistants", input: {}, status: "done",
    output: JSON.stringify({ fiches, total: 9, a_preciser }),
  });
  const cartes = (...blocks) => {
    const fil = berceau();
    appendMessageBody(fil, { role: "assistant", text: "", blocks: [...blocks, { type: "text", text: "Le voici." }] });
    return fil.querySelectorAll("button").filter((b) => texte(b) === "Ouvrir").map((b) => b.getAttribute("aria-label"));
  };
  const [atlas, bati] = [fiche("a", "Atlas"), fiche("b", "Bati")];
  egal(cartes(cherche("t1", false, atlas), cherche("t2", false, atlas)), ["Ouvrir Assistant Atlas"], "la même réponse deux fois : une carte");
  egal(cartes(cherche("t1", true, atlas, bati), cherche("t2", false, bati)), ["Ouvrir Assistant Atlas", "Ouvrir Assistant Bati"], "déjà parmi les choix : pas de seconde carte");
  egal(cartes(cherche("t1", false, atlas), cherche("t2", false, bati)), ["Ouvrir Assistant Atlas", "Ouvrir Assistant Bati"], "deux Assistants demandés : deux cartes");
  const faite = (id) => ({ type: "tool", id, name: "x", input: {}, status: "done", output: JSON.stringify({ carte: { titre: "Projet créé" } }) });
  const fil = berceau();
  appendMessageBody(fil, { role: "assistant", text: "", blocks: [faite("t1"), faite("t2"), { type: "text", text: "Fini." }] });
  egal(fil.querySelector(".tour-visibles").querySelectorAll(".msg-carte").length, 2, "deux actions pareilles restent deux actions : chacune a sa carte");
}

// ── Qui parle, et par quoi commencer ───────────────────────────────────
{
  egal(nomDeLAuteur({ assistant: true, nom: "Assistant Atlas" }), "Assistant Atlas", "il parle sous son nom");
  egal(nomDeLAuteur({ assistant: true }), "Assistant", "le général garde le sien");
  const remplis = [];
  const depart = construireDepartDeLAssistant({ nom: "Assistant Atlas", remplir: (x) => remplis.push(x) });
  porte(texte(depart), "Assistant Atlas", "l'écran vide dit à qui l'on parle");
  cliquer(depart.querySelector("button"));
  egal(remplis.length, 1, "un départ remplit le champ, il n'envoie rien");

  const appels = [];
  const f = construireFiche({
    projet: { slug: "a", title: "Atlas" },
    mode: null,
    connecteurs: null,
    creations: null,
    actions: { nouvelle: () => {}, services: () => {}, ouvrirAssistant: () => appels.push("assistant") },
  });
  const b = f.querySelectorAll("button").find((x) => texte(x) === "Assistant du projet");
  cliquer(b);
  egal(appels, ["assistant"], "la fiche du projet y mène aussi");
  const rangee = construireFiche({
    projet: { slug: "a", title: "Atlas", archived: true },
    mode: null,
    connecteurs: null,
    creations: null,
    actions: { nouvelle: () => {}, services: () => {}, ouvrirAssistant: () => {} },
  });
  verifier(!rangee.querySelectorAll("button").some((x) => texte(x) === "Assistant du projet"), "sauf pour un projet rangé");
}

bilan("assistant-du-projet");
