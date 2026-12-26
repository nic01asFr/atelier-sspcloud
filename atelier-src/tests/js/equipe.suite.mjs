// L'équipe de la conversation, dans l'onglet « En cours » du panneau.
//
// Ce qu'il doit tenir :
//   - il n'apparaît que si la conversation fait travailler d'autres agents ;
//   - il n'ouvre jamais le panneau seul : une demande d'accord met un signal ;
//   - ce qui attend un accord est en tête, avec qui le demande et qui répond ;
//   - une relecture ne recrée rien : un motif en cours de frappe, un détail
//     déplié restent en place ;
//   - l'état se dit en mots, jamais par la seule couleur ;
//   - un agent lancé s'arrête et s'ouvre d'ici ; un sous-agent montre son fil ;
//   - rien ne tourne quand plus personne ne travaille.

import { cliquer, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const { creerEquipe, libelleEtatDuMembre, resumeDeLEquipe, sousTitreDuMembre } = await import(
  "../../mcp_gateway/atelier/web/js/views/equipe.js"
);
const { createPanneauView } = await import("../../mcp_gateway/atelier/web/js/views/panneau.js");

const MAINTENANT = Date.parse("2026-12-24T03:30:00Z");
const relecteur = {
  id: "a028", genre: "sous_agent", nom: "Relire l'étage 3", role: "relecteur", mission: "Relis la photo.",
  modele: "qwen3-8-27b", etat: "fini", debut: "2026-12-24T03:27:10Z", fin: "2026-12-24T03:27:51Z",
  dernier_signe: "2026-12-24T03:27:51Z", etapes: 3, derniere_etape: { name: "Read", input: { file_path: "/f/a.jpg" } },
  reponse: "Cinq **fenêtres**.", erreur: "",
};
const batisseur = {
  id: "lc-1", genre: "lance", nom: "batisseur", role: "agent lancé", mission: "Corrige.", modele: "", etat: "en_cours",
  debut: "2026-12-24T03:20:00Z", fin: "", dernier_signe: "2026-12-24T03:29:50Z", etapes: 0, derniere_etape: null,
  reponse: "", erreur: "", conversation: "c2", projet: "demo",
};
const demande = {
  request_id: "r1", session_id: "c2", outil: "Bash", arguments: { command: "git log" }, suggestions: [],
  genre: "autorisation", de: "lc-1", de_nom: "batisseur", repond: "pilote", pourquoi: "",
};

async function attendre() {
  for (let i = 0; i < 12; i++) await Promise.resolve();
}
const boutons = (n, t) => n.querySelectorAll("button").filter((b) => texte(b).trim() === t);

// ── Les mots ───────────────────────────────────────────────────────────
{
  egal(libelleEtatDuMembre("sans_reponse").texte, "Fini sans réponse", "un silence ne passe pas pour une réussite");
  egal(libelleEtatDuMembre("attend").texte, "Attend un accord", "ce qui attend se dit");
  egal(libelleEtatDuMembre("arrete").texte, "Arrêté", "les états des lancements restent ceux des lancements");
  egal(
    resumeDeLEquipe({ membres: [relecteur, batisseur, { ...relecteur, etat: "echec" }], demandes: [demande] }),
    "1 en cours · 1 fini · 1 à regarder · 1 accord attendu",
    "le résumé compte ce qui compte",
  );
  egal(sousTitreDuMembre(relecteur, MAINTENANT), "relecteur · qwen3-8-27b · 3 étapes · 41 s", "rôle, modèle, travail, durée");
  porte(
    sousTitreDuMembre({ ...batisseur, dernier_signe: "2026-12-24T03:25:00Z" }, MAINTENANT),
    "sans nouvelle depuis 5 min",
    "un agent muet se voit",
  );
  nePorte(sousTitreDuMembre(batisseur, MAINTENANT), "sans nouvelle", "un agent qui vient d'écrire ne l'est pas");
}

function monter(donnees, { api = {}, actions = {} } = {}) {
  const appels = [];
  const zone = document.createElement("div");
  const etat = { donnees, minuteries: [] };
  const equipe = creerEquipe({
    zone,
    api: {
      equipe: async (sid) => (appels.push(["equipe", sid]), etat.donnees),
      filDuSousAgent: async (sid, id) => (
        appels.push(["fil", id]),
        { fil: JSON.stringify({ type: "assistant", message: { id: "m", content: [{ type: "text", text: "Je lis la photo" }] } }) }
      ),
      messagesFromTranscript: () => [{ role: "assistant", text: "Je lis la photo", blocks: [{ type: "text", text: "Je lis la photo" }] }],
      repondreDecision: async (_t, id, corps) => (appels.push(["repondre", id, corps.decision, corps.motif || ""]), {}),
      arreterLancement: async (id) => (appels.push(["arreter", id]), {}),
      ...api,
    },
    actions: { ouvrirConversation: (p, c) => appels.push(["ouvrir", p, c]), ...actions },
    maintenant: () => MAINTENANT,
    planifier: (f, ms) => (etat.minuteries.push({ f, ms }), etat.minuteries.length),
    annuler: (n) => n && (etat.minuteries[n - 1].annulee = true),
  });
  return { zone, appels, etat, equipe };
}
const vives = (etat) => etat.minuteries.filter((m) => !m.annulee && !m.jouee);

// ── L'équipe à l'écran ─────────────────────────────────────────────────
{
  const { zone, appels, etat, equipe } = monter({ membres: [relecteur, batisseur], demandes: [demande], tour_en_cours: true });
  equipe.montrer(true);
  await equipe.charger("c1");
  const t = texte(zone);
  porte(t, "À valider", "les accords ont leur section");
  porte(t, "batisseur", "et disent qui demande");
  porte(t, "L’agent pilote peut répondre", "et qui répond");
  porte(t, "git log", "et quoi");
  verifier(t.indexOf("À valider") < t.indexOf("Équipe"), "ce qui attend passe avant l'équipe");
  const lignes = zone.querySelectorAll(".equipe-membre");
  egal(lignes.map((l) => l.dataset.membre), ["lc-1", "a028"], "qui travaille passe avant qui a fini");
  porte(texte(lignes[1]), "Fini", "l'état est écrit, pas seulement coloré");
  porte(texte(lignes[1]), "Cinq fenêtres.", "la réponse du sous-agent se lit");
  egal(boutons(lignes[1], "Arrêter").length, 0, "un sous-agent ne s'arrête pas d'ici");

  // Relire ne recrée rien : la frappe et le détail ouvert restent.
  const champ = zone.querySelectorAll("input")[0];
  champ.value = "parce que";
  lignes[1].querySelector(".equipe-detail").open = true;
  etat.donnees = { membres: [{ ...relecteur, reponse: "Six fenêtres." }, batisseur], demandes: [demande], tour_en_cours: true };
  await equipe.relire();
  verifier(zone.querySelectorAll("input")[0] === champ, "la carte d'accord reste la même");
  verifier(zone.querySelectorAll(".equipe-membre")[1] === lignes[1], "la ligne aussi");
  verifier(lignes[1].querySelector(".equipe-detail").open, "le détail reste ouvert");
  porte(texte(lignes[1]), "Six fenêtres.", "et dit la nouvelle réponse");

  // Répondre.
  cliquer(boutons(zone, "Refuser")[0]);
  await attendre();
  egal(appels.find((a) => a[0] === "repondre"), ["repondre", "r1", "deny", "parce que"], "le refus part avec son motif");
  etat.donnees = { ...etat.donnees, demandes: [] };
  await equipe.relire();
  egal(zone.querySelectorAll(".equipe-demande").length, 0, "répondue, la demande s'en va");
  verifier(zone.querySelectorAll(".equipe-titre")[0].hidden, "et sa section se replie");

  // Un agent lancé : l'ouvrir, l'arrêter.
  cliquer(boutons(lignes[0], "Ouvrir sa conversation")[0]);
  egal(appels.at(-1), ["ouvrir", "demo", "c2"], "sa conversation s'ouvre");
  cliquer(boutons(lignes[0], "Arrêter")[0]);
  await attendre();
  verifier(appels.some((a) => a[0] === "arreter" && a[1] === "lc-1"), "il s'arrête d'ici");

  // Le fil d'un sous-agent, à la demande.
  verifier(!appels.some((a) => a[0] === "fil"), "le fil n'est lu que si on le demande");
  const pli = lignes[1].querySelector(".equipe-fil");
  pli.open = true;
  pli.dispatchEvent(new Event("toggle"));
  await attendre();
  porte(texte(pli), "Je lis la photo", "le fil du sous-agent se lit à part");
}

// ── Une réponse refusée par le service se dit, et la carte revient ─────
{
  const { zone, equipe } = monter(
    { membres: [batisseur], demandes: [demande], tour_en_cours: false },
    { api: { repondreDecision: async () => { throw new Error("service absent"); } } },
  );
  equipe.montrer(true);
  await equipe.charger("c1");
  cliquer(boutons(zone, "Autoriser")[0]);
  await attendre();
  porte(texte(zone), "service absent", "l'échec est dit");
  egal(boutons(zone, "Autoriser").length, 1, "on peut recommencer");
}

// ── Le rythme : rien ne tourne pour rien ───────────────────────────────
{
  const { etat, equipe, appels } = monter({ membres: [relecteur], demandes: [], tour_en_cours: false });
  equipe.montrer(true);
  await equipe.charger("c1");
  egal(vives(etat).length, 0, "tout est fini : plus de relecture");
  etat.donnees = { membres: [batisseur], demandes: [], tour_en_cours: false };
  equipe.surEvenement({ kind: "outil_debut", tool: "mcp__atelier__atelier_lancer_agent" });
  equipe.surEvenement({ kind: "systeme", cause: "sous_agent" });
  egal(vives(etat).length, 1, "une rafale d'événements ne fait qu'une relecture");
  const m = vives(etat)[0];
  m.jouee = true;
  await m.f();
  egal(appels.filter((a) => a[0] === "equipe").length, 2, "elle relit");
  egal(vives(etat).map((x) => x.ms), [5000], "affichée, elle suit de près");
  equipe.montrer(false);
  egal(vives(etat).map((x) => x.ms), [30000], "masquée, elle ne fait que guetter un accord");
  equipe.surEvenement({ kind: "texte", text: "bla" });
  egal(vives(etat).length, 1, "une parole de l'agent ne la réveille pas");
  await equipe.charger("");
  egal(vives(etat).length, 0, "sans conversation, plus rien");
}

// ── Un agent lancé pendant le tour : sa fiche n'existe qu'après l'appel ──
{
  const { etat, equipe } = monter({ membres: [], demandes: [], tour_en_cours: true });
  await equipe.charger("c1");
  equipe.surEvenement({ kind: "outil_fin", tool_id: "x" });
  egal(vives(etat).length, 0, "un outil ordinaire ne fait rien relire");
  equipe.surEvenement({ kind: "outil_debut", tool: "mcp__atelier__atelier_lancer_agent" });
  const m = vives(etat)[0];
  m.jouee = true;
  await m.f();
  etat.donnees = { membres: [batisseur], demandes: [], tour_en_cours: true };
  equipe.surEvenement({ kind: "outil_fin", tool_id: "y" });
  egal(vives(etat).length, 1, "la fin de l'appel relit l'équipe");
  await vives(etat)[0].f();
  verifier(equipe.existe(), "l'agent lancé apparaît");
}

// ── Une lecture en retard n'écrit pas sur une autre conversation ───────
{
  let rendre;
  const lente = new Promise((r) => { rendre = r; });
  const { zone, equipe } = monter(null, {
    api: { equipe: (sid) => (sid === "c1" ? lente : Promise.resolve({ membres: [], demandes: [], tour_en_cours: false })) },
  });
  const premiere = equipe.charger("c1");
  await equipe.charger("c2");
  rendre({ membres: [relecteur], demandes: [], tour_en_cours: false });
  await premiere;
  nePorte(texte(zone), "Relire l'étage 3", "l'équipe d'avant ne s'invite pas");
  verifier(!equipe.existe(), "et n'ouvre pas d'onglet");
}

// ── Dans le panneau ────────────────────────────────────────────────────
{
  for (const id of ["panneau", "view-code", "session-panneau-button", "panneau-onglets", "panneau-outils",
    "panneau-catalogue", "panneau-corps", "panneau-note", "panneau-ajouter", "panneau-replier"]) {
    const n = document.createElement(id === "panneau" ? "aside" : "div");
    n.id = id;
    document.body.appendChild(n);
  }
  document.getElementById("panneau").hidden = true;
  document.getElementById("panneau-catalogue").hidden = true;
  let donnees = { membres: [], demandes: [], tour_en_cours: false };
  const api = {
    panneauVues: async () => ({ vues: [{ id: "v_1", projet: "demo", nom: "carte", titre: "Carte" }] }),
    ecranEtat: async () => ({ disponible: false }),
    listApps: async () => ({ expose: true, artefacts: [] }),
    artifactsUrl: () => "",
    equipe: async () => donnees,
    messagesFromTranscript: () => [],
  };
  const state = { view: "code", sessionId: "s1", slug: "demo", sessions: [] };
  const panneau = createPanneauView({ state, api, render: () => {} });
  panneau.bind();
  panneau.renderPanneau();
  await attendre();
  await attendre();
  const bascule = document.getElementById("session-panneau-button");
  const onglets = () =>
    document.getElementById("panneau-onglets").querySelectorAll("button").filter((b) => b.getAttribute("role") === "tab");
  egal(texte(bascule), "Panneau (1)", "sans équipe, pas d'onglet");

  donnees = { membres: [batisseur], demandes: [demande], tour_en_cours: false };
  await panneau.relireLEquipe();
  verifier(document.getElementById("panneau").hidden, "une demande n'ouvre pas le panneau");
  porte(texte(bascule), "●", "elle met un signal");
  porte(bascule.title, "Un agent attend un accord", "et le signal dit pourquoi");
  cliquer(bascule);
  egal(onglets().map((b) => texte(b)), ["● En cours", "Carte"], "l'onglet de l'équipe vient en premier");
  cliquer(onglets()[0]);
  const corps = document.getElementById("panneau-corps");
  verifier(!corps.querySelector(".equipe").hidden, "il montre l'équipe");
  porte(texte(corps), "batisseur", "avec ses agents");
  verifier(document.getElementById("panneau-outils").hidden, "recharger et détacher n'y ont pas de sens");
  verifier(corps.querySelectorAll(".panneau-cadre").every((f) => f.hidden), "la création reste masquée derrière");
  egal(
    document.getElementById("panneau-onglets").querySelectorAll("button").filter((b) => (b.getAttribute("aria-label") || "").includes("Fermer l'onglet")).length,
    1,
    "l'onglet « En cours » ne se ferme pas : il suit la conversation",
  );
  cliquer(onglets()[1]);
  verifier(corps.querySelector(".equipe").hidden, "un autre onglet le masque");
}

bilan("equipe");
