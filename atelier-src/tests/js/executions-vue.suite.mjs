// La zone « Exécutions » : bandeau « À vous de répondre », filtres, file du GPU, état de la veille,
// et la façon de se redessiner sans arracher la saisie des mains de la personne.

import { cliquer, installerDom, saisir, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

installerDom();

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const Z = await import("../../mcp_gateway/atelier/web/js/ui/zone-executions.js");

const MAINTENANT = Date.parse("2026-12-19T14:10:00+00:00");

function actionsEspionnes() {
  const appels = [];
  const note = (nom) => (...a) => appels.push([nom, ...a.map((x) => (x && typeof x === "object" && "id" in x ? x.id : x))]);
  return {
    appels,
    ouvrirExecution: note("ouvrir"),
    annulerExecution: note("annuler"),
    relancerExecution: note("relancer"),
    repondre: note("repondre"),
    noterSaisie: note("saisie"),
    continuerAAttendre: note("continuer"),
    libererLeDetenteur: note("liberer"),
    filtrerExecutions: (f) => appels.push(["filtrer", f]),
    ouvrirConversation: note("conversation"),
  };
}

function etat(extra = {}) {
  const state = S.createState();
  state.token = "session";
  state.view = "connecteurs";
  Object.assign(state, extra);
  return state;
}

const boutons = (n) => n.querySelectorAll("button");
const bouton = (n, libelle) => boutons(n).find((b) => b.textContent === libelle);

const APPROBATION = {
  id: "a1", status: "suspended", composition_name: "Veille du port", created_at: "2026-12-19 13:00:00",
  state: { suspension: { reason: "approval", step_id: "ok", message: "Publier la synthèse ?" } },
};
const TERMINEE = { id: "t1", status: "completed", composition_name: "Carte H3", created_at: "2026-12-19 12:00:00" };

// ── La zone et l'état de la veille ─────────────────────────────────────────

{
  const zone = Z.construireZoneExecutions(etat({ compositionRuns: [] , selectedCompositionId: "c1" }), actionsEspionnes(), { maintenant: MAINTENANT });
  egal(zone.id, "zone-executions", "la zone se retrouve par son identifiant");
  verifier(!!zone.querySelector("div") || zone.children.length > 0, "elle a un contenu");
  const veille = zone.querySelectorAll("p").find((p) => p.id === "veille-executions");
  verifier(!!veille, "l'état de la veille est affiché en permanence");
  egal(veille.getAttribute("aria-live"), "polite", "et annoncé poliment");
  egal(veille.getAttribute("role"), "status", "avec son rôle");
  verifier(zone.children.some((c) => c.classList.contains("exec-contenu")), "le contenu est dans un conteneur qu'on peut redessiner seul");
}

{
  const t = (veille, maintenant) => Z.libelleDeLaVeille(veille, maintenant);
  const a = new Date(2026, 11, 19, 14, 3, 12).getTime();
  const b = new Date(2026, 11, 19, 14, 2, 50).getTime();
  egal(t({ lue_a: a, erreur: "", depuis: null, delai_s: 4 }), "À jour à 14:03:12", "une lecture réussie dit l'heure");
  egal(t({ lue_a: a, erreur: "panne", depuis: b, delai_s: 4 }), "Lecture impossible depuis 14:02:50 — nouvel essai dans 4 s", "un échec dit depuis quand et quand il se retente");
  egal(t({ lue_a: null, erreur: "panne", depuis: b, delai_s: 15 }), "Lecture impossible depuis 14:02:50 — nouvel essai dans 15 s", "même sans lecture réussie avant");
  egal(t({ lue_a: null, erreur: "", depuis: null, delai_s: 4 }), "Lecture des exécutions…", "avant toute lecture");
  egal(t(null), "Lecture des exécutions…", "sans état");
}

{
  const zone = Z.construireZoneExecutions(etat({ selectedCompositionId: "c1" }), actionsEspionnes(), { maintenant: MAINTENANT });
  const a = new Date(2026, 11, 19, 14, 3, 12).getTime();
  Z.ecrireLEtatDeLaVeille(zone, { lue_a: a, erreur: "", depuis: null, delai_s: 4 });
  const veille = zone.querySelectorAll("p").find((p) => p.id === "veille-executions");
  porte(texte(veille), "À jour à 14:03:12", "l'état se met à jour en place");
  const apres = zone.querySelectorAll("p").find((p) => p.id === "veille-executions");
  verifier(apres === veille, "sans remplacer l'élément annoncé");
  Z.ecrireLEtatDeLaVeille(zone, { lue_a: a, erreur: "réseau", depuis: a, delai_s: 4 });
  porte(texte(veille), "Lecture impossible depuis", "puis l'échec");
  egal(veille.classList.contains("veille-erreur"), true, "marqué comme erreur");
}

// ── Le bandeau « À vous de répondre » ──────────────────────────────────────

{
  const actions = actionsEspionnes();
  const state = etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [APPROBATION, TERMINEE] });
  const zone = Z.construireZoneExecutions(state, actions, { maintenant: MAINTENANT });
  const bandeau = zone.querySelectorAll("section").find((s) => s.classList.contains("exec-a-repondre"));
  verifier(!!bandeau, "un bandeau en tête quand une pause attend la personne");
  porte(texte(bandeau), "À vous de répondre", "il porte son titre");
  porte(texte(bandeau), "Veille du port", "il nomme la composition");
  porte(texte(bandeau), "Publier la synthèse ?", "il dit ce qui est demandé");
  nePorte(texte(bandeau), "Carte H3", "il ne liste pas ce qui n'attend rien");
  cliquer(bouton(bandeau, "Répondre"));
  egal(actions.appels, [["ouvrir", "a1", { basculer: false }]], "« Répondre » ouvre l'exécution sans la refermer");
  verifier(Array.from(zone.children).find((c) => c.classList.contains("exec-contenu")).children[0] === bandeau, "le bandeau est en tête du contenu");
}

{
  const zone = Z.construireZoneExecutions(etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [TERMINEE] }), actionsEspionnes(), { maintenant: MAINTENANT });
  nePorte(texte(zone), "À vous de répondre", "sans demande, pas de bandeau");
}

{
  // Une attente que la personne a décidé de laisser courir sort du bandeau.
  const gpu = { id: "g1", status: "suspended", composition_name: "Vidéo", state: { suspension: { reason: "ressource", genre: "gpu", step_id: "v", alerte_envoyee: true, detenteur: "autre" } } };
  const state = etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [gpu], pauseAcquittees: { g1: true } });
  nePorte(texte(Z.construireZoneExecutions(state, actionsEspionnes(), { maintenant: MAINTENANT })), "À vous de répondre", "continuer d'attendre fait sortir du bandeau");
  const sans = etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [gpu] });
  porte(texte(Z.construireZoneExecutions(sans, actionsEspionnes(), { maintenant: MAINTENANT })), "À vous de répondre", "mais pas tant qu'elle ne l'a pas décidé");
}

// ── La vue d'ensemble : filtres, GPU, états vides ──────────────────────────

{
  const actions = actionsEspionnes();
  const state = etat({
    selectedConnectorId: "atelier:compositions",
    compositions: [{ id: "c1", name: "Veille du port" }, { id: "c2", name: "Carte H3" }],
    executionsGlobales: [TERMINEE],
    executionsFiltre: { status: "completed", composition_id: "c2" },
    fileDuGpu: { file: [], ressources: [] },
  });
  const zone = Z.construireZoneExecutions(state, actions, { maintenant: MAINTENANT });
  const selects = zone.querySelectorAll("select");
  egal(selects.length, 2, "deux filtres : le statut et la composition");
  const [statut, composition] = selects;
  egal(statut.querySelectorAll("option").map((o) => o.textContent), ["Tous les statuts", "en cours", "en attente", "terminée", "échouée", "annulée", "interrompue"], "tous les statuts, dans les mots de l'Atelier");
  egal(statut.querySelectorAll("option").map((o) => o.value), ["", "running", "suspended", "completed", "failed", "abandoned", "interrupted"], "avec les valeurs du serveur");
  egal(composition.querySelectorAll("option").map((o) => o.textContent), ["Toutes les compositions", "Veille du port", "Carte H3"], "toutes les compositions");
  egal(statut.value, "completed", "le filtre courant est affiché");
  egal(composition.value, "c2", "pour la composition aussi");
  const etiquettes = zone.querySelectorAll("label").map((l) => l.textContent);
  verifier(etiquettes.includes("Statut") && etiquettes.includes("Composition"), "chaque filtre a son libellé");
  statut.value = "failed";
  statut.dispatchEvent(new Event("change", { bubbles: true }));
  composition.value = "";
  composition.dispatchEvent(new Event("change", { bubbles: true }));
  egal(actions.appels, [["filtrer", { status: "failed" }], ["filtrer", { composition_id: "" }]], "un changement de filtre l'annonce");
  porte(texte(zone), "Le GPU est libre.", "la file du GPU est montrée dans la fiche");
}

{
  const zone = Z.construireZoneExecutions(etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [], executionsFiltre: { status: "failed", composition_id: "" } }), actionsEspionnes(), { maintenant: MAINTENANT });
  porte(texte(zone), "Aucune exécution ne correspond à ces filtres.", "un filtre sans résultat le dit");
  const sans = Z.construireZoneExecutions(etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [] }), actionsEspionnes(), { maintenant: MAINTENANT });
  porte(texte(sans), "Aucune exécution pour l'instant.", "sans filtre, la liste vide le dit");
  const charge = Z.construireZoneExecutions(etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: null }), actionsEspionnes(), { maintenant: MAINTENANT });
  porte(texte(charge), "Lecture des exécutions…", "avant la réponse");
}

{
  // Dans la fiche d'une composition : pas de filtres, la liste de la composition.
  const state = etat({ selectedCompositionId: "c1", compositionRuns: [TERMINEE] });
  const zone = Z.construireZoneExecutions(state, actionsEspionnes(), { maintenant: MAINTENANT });
  egal(zone.querySelectorAll("select").length, 0, "pas de filtres dans la fiche d'une composition");
  nePorte(texte(zone), "File du GPU", "ni de file du GPU tant que rien ne l'attend");
  nePorte(texte(zone), "Carte H3 ·", "le nom de la composition n'est pas répété");
}

// ── L'exécution ouverte : sa carte, ses saisies ────────────────────────────

{
  const actions = actionsEspionnes();
  const ouvert = { ...APPROBATION, events: [], progression: { etape_courante: "ok", etapes_faites: 1, etapes_total: 2, ecoule_s: 10 } };
  const state = etat({
    selectedConnectorId: "atelier:compositions",
    executionsGlobales: [APPROBATION],
    compositionRunOuvert: ouvert,
    pauseSaisies: { a1: { motif: "trop tôt" } },
    pauseErreurs: { a1: "Réponse approval doit contenir approved (bool)" },
  });
  const zone = Z.construireZoneExecutions(state, actions, { maintenant: MAINTENANT });
  const motif = zone.querySelectorAll("textarea").find((t) => t.name === "motif");
  egal(motif.value, "trop tôt", "la saisie non envoyée est restituée dans la carte");
  porte(texte(zone), "Réponse approval doit contenir approved (bool)", "le refus du serveur est montré dans la carte");
  cliquer(bouton(zone, "Accepter"));
  egal(actions.appels.find((a) => a[0] === "repondre").slice(1), ["a1", { approved: true }], "la carte répond par les actions de l'écran");
}

{
  const gpu = { id: "g1", status: "suspended", composition_name: "Vidéo", events: [], state: { suspension: { reason: "ressource", genre: "gpu", step_id: "v", reference: "h3video", detenteur: "autre", position: 1, en_file_depuis: "2026-12-19T14:00:00+00:00" } } };
  const state = etat({ selectedCompositionId: "c1", compositionRuns: [gpu], compositionRunOuvert: gpu, fileDuGpu: { file: [{ run_id: "g1", step_id: "v", projet: "h3video", position: 1, depuis: "2026-12-19T14:00:00+00:00", detenteur: "autre", externe: false }], ressources: [] } });
  const zone = Z.construireZoneExecutions(state, actionsEspionnes(), { maintenant: MAINTENANT });
  porte(texte(zone), "File du GPU", "la carte d'une exécution qui attend le GPU montre la file");
  porte(texte(zone), "depuis 10 min", "avec l'attente");
}

// ── Les compteurs à rebours se rafraîchissent en place ─────────────────────

{
  const zone = Z.construireZoneExecutions(
    etat({ selectedCompositionId: "c1", compositionRuns: [], compositionRunOuvert: { id: "p", status: "suspended", events: [], state: { suspension: { reason: "poll", step_id: "a", next_poll_at: "2026-12-19T14:10:12+00:00", polls: 1, every_seconds: 30, max_seconds: 600 } }, progression: { ecoule_s: 5 } } }),
    actionsEspionnes(),
    { maintenant: MAINTENANT }
  );
  document.body.appendChild(zone);
  porte(texte(zone), "dans 12 s", "le compte à rebours à l'instant de la lecture");
  Z.majCompteursARebours(document, MAINTENANT + 5000);
  porte(texte(zone), "dans 7 s", "cinq secondes plus tard");
  Z.majCompteursARebours(document, MAINTENANT + 20000);
  porte(texte(zone), "imminente", "l'échéance passée");
  zone.remove();
}

// ── Redessiner sans arracher la saisie ─────────────────────────────────────

{
  const actions = actionsEspionnes();
  const ouvert = { ...APPROBATION, events: [] };
  const state = etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [APPROBATION], compositionRunOuvert: ouvert });
  const zone = Z.construireZoneExecutions(state, actions, { maintenant: MAINTENANT });
  document.body.appendChild(zone);
  const motif = () => zone.querySelectorAll("textarea").find((t) => t.name === "motif");
  const ancien = motif();
  saisir(ancien, "à moitié écrit");
  S.setPauseSaisie(state, "a1", "motif", "à moitié écrit");
  ancien.focus();
  ancien.selectionStart = 3;
  ancien.selectionEnd = 6;

  const memo = Z.memoriserLeFocus(zone);
  Z.remplacerLeContenu(zone, Z.construireContenuDesExecutions(state, actions, { maintenant: MAINTENANT }));
  const neuf = motif();
  verifier(neuf !== ancien, "la carte a bien été reconstruite");
  egal(neuf.value, "à moitié écrit", "la saisie est restituée");
  Z.rendreLeFocus(zone, memo);
  verifier(document.actif === neuf, "le focus revient sur le même champ");
  egal([neuf.selectionStart, neuf.selectionEnd], [3, 6], "avec sa sélection");
  zone.remove();
}

{
  // Un bouton qui a le focus (clavier) le garde aussi.
  const actions = actionsEspionnes();
  const state = etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [APPROBATION, TERMINEE] });
  const zone = Z.construireZoneExecutions(state, actions, { maintenant: MAINTENANT });
  document.body.appendChild(zone);
  const chrono = () => boutons(zone).filter((b) => b.textContent === "Chronologie")[1];
  chrono().focus();
  const memo = Z.memoriserLeFocus(zone);
  Z.remplacerLeContenu(zone, Z.construireContenuDesExecutions(state, actions, { maintenant: MAINTENANT }));
  Z.rendreLeFocus(zone, memo);
  verifier(document.actif === chrono(), "le focus clavier d'un bouton survit au redessin");
  zone.remove();
}

{
  // Le focus hors de la zone n'est pas touché.
  const actions = actionsEspionnes();
  const state = etat({ selectedConnectorId: "atelier:compositions", executionsGlobales: [TERMINEE] });
  const zone = Z.construireZoneExecutions(state, actions, { maintenant: MAINTENANT });
  document.body.appendChild(zone);
  const ailleurs = document.createElement("input");
  document.body.appendChild(ailleurs);
  ailleurs.focus();
  egal(Z.memoriserLeFocus(zone), null, "rien à mémoriser quand le focus est ailleurs");
  Z.rendreLeFocus(zone, null);
  verifier(document.actif === ailleurs, "et rien n'est déplacé");
  zone.remove();
  ailleurs.remove();
}

bilan("executions-vue");
