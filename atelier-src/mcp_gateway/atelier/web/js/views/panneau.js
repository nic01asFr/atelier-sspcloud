/**
 * Le panneau : la colonne à droite du fil, où s'affichent les créations.
 *
 * Il vit hors du fil, et c'est tout son principe : le fil est reconstruit à
 * chaque image (`thread.replaceChildren`), et une iframe détachée puis
 * rattachée se recharge. Ici, chaque onglet garde son iframe tant qu'il est
 * ouvert ; changer d'onglet ne fait que la masquer.
 *
 * Une vue du panneau ouvre une création par l'Atelier
 * (`/v1/apps/<projet>/<nom>/ouvrir`), qui la confie à l'hôte des applications
 * avec un code de passage. Seul l'Atelier peut encadrer cet hôte
 * (`frame-ancestors`). L'iframe porte `allow-same-origin` : une application a
 * besoin de son cookie sur son propre hôte, qui n'est jamais celui de
 * l'Atelier ; les fichiers d'une création, eux, sont servis en bac à sable
 * par leur propre CSP, quoi que dise l'iframe.
 *
 * Où vivent les onglets (décision J-e) : avec la conversation par défaut ;
 * « Épingler au projet » les montre dans toutes les conversations du projet.
 * « Montrer » (outil de l'agent) ouvre le panneau seul (J-f).
 *
 * Tout ce qui vient d'une création (titre, nom) est posé en `textContent`.
 *
 * Les services du namespace (bureau de Blender ou de QGIS, éditeur n8n)
 * s'ouvrent depuis l'onglet « Bureaux » du catalogue, par l'Atelier
 * (`/v1/bureaux/<connecteur>/<vue>/ouvrir`), et sont relayés par l'hôte des
 * applications, le jeton du service posé côté serveur. Un bureau est un flux
 * vivant : il ne s'ouvre que sur un geste de la personne, jamais sur un
 * événement (J-f), n'est pas épinglé, et son cadre n'existe que tant que son
 * onglet est affiché (masqué, le flux s'arrête).
 *
 * Le navigateur de l'agent (J-f2). Dès qu'un outil qui ouvre ou change sa page
 * (`new_page`, `navigate_page`, `select_page`) passe dans le flux du tour,
 * l'onglet « Navigateur de l'agent » apparaît : il montre la page de l'agent
 * en direct (l'écran de l'hôte des applications, ouvert par
 * `/v1/ecran/<conversation>/ouvrir`), son adresse, et « Prendre la main ». Le
 * panneau fermé s'ouvre sur lui ; un autre onglet regardé n'est pas quitté :
 * l'onglet du navigateur porte un signal. Si la personne replie le panneau
 * alors que le navigateur y est, les pages suivantes ne le rouvrent plus : le
 * signal passe sur le bouton du panneau. C'est un flux vivant : pas épinglé,
 * et son cadre (donc le screencast) n'existe que tant qu'il est affiché.
 *
 * L'onglet « Partage » (`views/partage.js`) : les applications du projet
 * ouvertes hors de l'Atelier. Il vient avec la première version proposée.
 *
 * L'onglet « En cours » (`views/tour.js` et `views/equipe.js`) : l'agent de la
 * conversation et son équipe, en premier, dès le premier tour. Il n'ouvre
 * jamais le panneau : le bouton dit que l'agent travaille, et un accord attendu
 * met un signal.
 */

import { icone } from "../ui/icones.js";
import { enregistrerSurLePoste } from "../ui/telechargement.js";
import * as S from "../state.js";
import { boutonDeFiche, rendrePanneauApplications } from "./applications.js";
import { creerEquipe } from "./equipe.js";
import { creerPartage } from "./partage.js";
import { creerTour } from "./tour.js";

const BAC_A_SABLE =
  "allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads allow-modals allow-same-origin";

// Sous 720 px (règle CSS), le panneau devient une feuille plein écran.

/** Une vue d'un service du namespace (bureau, éditeur), et non une création. */
export function estUnService(vue) {
  return !!(vue && vue.connecteur);
}

/** L'onglet du navigateur de l'agent de la conversation. */
export function estLeNavigateur(vue) {
  return !!(vue && vue.genre === "navigateur");
}

/** L'onglet « En cours » : l'agent de la conversation et son équipe, dessinés ici, sans cadre. */
export function estLEquipe(vue) {
  return !!(vue && vue.genre === "equipe");
}

const VUE_DE_L_EQUIPE = { id: "equipe", genre: "equipe", titre: "En cours", par: "agent" };

/** L'onglet « Partage » : les applications du projet ouvertes hors de l'Atelier. */
export function estLePartage(vue) {
  return !!(vue && vue.genre === "partage");
}

const VUE_DU_PARTAGE = { id: "partage", genre: "partage", titre: "Partage", par: "agent" };

/** Dessiné ici, sans cadre ; il vient et part tout seul, il n'y a rien à fermer. */
const estDessineIci = (vue) => estLEquipe(vue) || estLePartage(vue);

/** Un flux vivant : ne tourne que s'il est affiché. */
export function estUnFluxVivant(vue) {
  return estLeNavigateur(vue) || (estUnService(vue) && vue.genre === "bureau");
}

// Les outils du navigateur (chrome-devtools-mcp, serveur `chrome-devtools-mcp`
// du lanceur de l'Atelier) qui ouvrent ou changent la page de l'agent.
const OUTILS_DE_NAVIGATION = new Set(["new_page", "navigate_page", "select_page"]);

/** Un outil qui ouvre ou change la page du navigateur de l'agent (J-f2). */
export function estUnOutilDeNavigation(nom) {
  const m = /^mcp__chrome-devtools-mcp__([a-z_]+)$/.exec(String(nom || ""));
  return !!m && OUTILS_DE_NAVIGATION.has(m[1]);
}

/** L'onglet « Navigateur de l'agent » d'une conversation. */
export function vueDuNavigateur(sessionId) {
  return { id: "navigateur", genre: "navigateur", conversation: sessionId, titre: "Navigateur de l'agent", par: "agent" };
}

/**
 * Ce que fait le panneau quand l'agent ouvre ou change de page (J-f2) :
 * `ouvrir` (panneau fermé), `rien` (on regarde déjà sa page), `signaler`
 * (un autre onglet est regardé, ou la personne a replié le panneau pendant
 * que le navigateur y était : on ne vole pas l'attention).
 */
export function decisionDuNavigateur({ ouvert, actif, catalogue, replie }) {
  if (!ouvert) return replie ? "signaler" : "ouvrir";
  if (actif === "navigateur" && !catalogue) return "rien";
  return "signaler";
}

/**
 * L'onglet d'un service, tiré de sa fiche du catalogue. Un service qui
 * travaille par projet (`par_projet`) s'ouvre sur le projet de la conversation
 * affichée : un onglet par projet. Un bureau commun qui suit le projet
 * (`suit_le_projet` : le service ouvre la scène du projet avant de s'afficher)
 * aussi.
 */
export function vueDeService(fiche, projet = "") {
  const projetDuBureau = (fiche.par_projet || fiche.suit_le_projet) && projet ? projet : "";
  return {
    id: `s_${fiche.connecteur}_${fiche.nom}${projetDuBureau ? `_p_${projetDuBureau}` : ""}`,
    genre: fiche.genre,
    connecteur: fiche.connecteur,
    nom: fiche.nom,
    titre: fiche.titre || `${fiche.connecteur} : ${fiche.nom}`,
    par: "personne",
    ...(projetDuBureau ? { projetDuBureau } : {}),
  };
}

/** L'adresse, sur l'Atelier, qui ouvre la vue par le passage. */
export function adresseDeLaVue(vue) {
  if (estLeNavigateur(vue)) {
    return vue.conversation ? `/v1/ecran/${encodeURIComponent(vue.conversation)}/ouvrir` : "";
  }
  if (estUnService(vue)) {
    if (!vue.nom) return "";
    const base = `/v1/bureaux/${encodeURIComponent(vue.connecteur)}/${encodeURIComponent(vue.nom)}/ouvrir`;
    return vue.projetDuBureau ? `${base}?projet=${encodeURIComponent(vue.projetDuBureau)}` : base;
  }
  if (!vue || !vue.projet || !vue.nom) return "";
  const base = `/v1/apps/${encodeURIComponent(vue.projet)}/${encodeURIComponent(vue.nom)}/ouvrir`;
  return vue.chemin ? `${base}?chemin=${encodeURIComponent(vue.chemin)}` : base;
}

/**
 * Une création se télécharge si ce sont des fichiers. L'Atelier dit `serveur`
 * sur chaque vue ; s'il s'est trompé entre-temps, la route refuse et dit pourquoi.
 */
export function seTelecharge(vue) {
  return !!vue && !estUnService(vue) && !estLeNavigateur(vue) && !estLEquipe(vue) && !vue.serveur;
}

/** La liste des onglets après qu'une vue arrive : même objet, même onglet. */
export function fusionnerVues(vues, vue) {
  const reste = (vues || []).filter((v) => v.id !== vue.id);
  return [...reste, vue];
}

/** Ce qu'affiche le bouton d'épingle d'une vue, et ce qu'il fera. */
export function libelleEpingle(vue) {
  return vue?.epingle === "projet"
    ? { texte: "Épinglée au projet", titre: "Ne garder que dans cette conversation", suivante: "conversation" }
    : { texte: "Épingler au projet", titre: "Montrer dans toutes les conversations du projet", suivante: "projet" };
}

/**
 * Le titre d'un onglet. L'Assistant n'a pas de projet à lui : il montre les
 * créations de n'importe lequel, et deux projets peuvent avoir une création du
 * même nom. Une création d'un autre projet que celui de la conversation dit
 * donc son projet.
 */
export function titreDeLOnglet(vue, projetDeLaConversation) {
  const base = vue?.titre || vue?.nom || "";
  if (!vue?.projet || estUnService(vue) || estLeNavigateur(vue)) return base;
  if (!projetDeLaConversation || vue.projet === projetDeLaConversation) return base;
  return `${vue.projet} · ${base}`;
}

/**
 * Une création ne s'épingle au projet que dans le projet de sa conversation :
 * celle d'un autre projet (montrée par l'Assistant) reste à la conversation.
 */
export function sEpingleAuProjet(vue, projetDeLaConversation) {
  if (!vue || estUnService(vue) || estLeNavigateur(vue) || estLEquipe(vue)) return false;
  return !vue.projet || !projetDeLaConversation || vue.projet === projetDeLaConversation;
}

/** Une page qu'on peut faire changer par l'agent : une création, pas un service ni son navigateur. */
export function seChange(vue) {
  return !!(vue && vue.nom) && !estUnService(vue) && !estLeNavigateur(vue) && !estLEquipe(vue);
}

/** Le début d'un message sur la page affichée : la personne écrit la suite. */
export function debutDeDemande(vue, projetDeLaConversation) {
  const ailleurs = vue.projet && projetDeLaConversation && vue.projet !== projetDeLaConversation;
  const lieu = `artifacts/${vue.nom}/${vue.chemin || ""}${ailleurs ? `, projet ${vue.projet}` : ""}`;
  return `Dans la création « ${vue.titre || vue.nom} » (${lieu}) : `;
}

/**
 * L'onglet où mène une touche de déplacement (← → Début Fin, en boucle), ou
 * null si la touche ne déplace pas.
 */
export function ongletVoisin(vues, idCourant, touche) {
  const n = (vues || []).length;
  const i = (vues || []).findIndex((v) => v.id === idCourant);
  if (n < 2 || i < 0) return null;
  if (touche === "ArrowRight") return vues[(i + 1) % n];
  if (touche === "ArrowLeft") return vues[(i - 1 + n) % n];
  if (touche === "Home") return vues[0];
  if (touche === "End") return vues[n - 1];
  return null;
}

/** Ce qu'un service dit de sa portée : un bureau par projet, un bureau commun qui suit le projet, ou un seul pour tous. */
export function porteeDuService(fiche) {
  if (fiche.par_projet) return "un par projet";
  if (fiche.suit_le_projet) return "commun, ouvre la scène du projet";
  return "commun à tous les projets";
}

/** L'état de l'écran d'une conversation (repli si `api` ne le porte pas). */
async function lireEcran(sessionId) {
  const res = await fetch(`/v1/ecran/${encodeURIComponent(sessionId)}`, {
    headers: { "X-Atelier-Interface": "1", Accept: "application/json" },
  });
  if (!res.ok) throw new Error(`écran illisible (${res.status})`);
  return res.json();
}

/** Les services du catalogue, lus sur l'Atelier (repli si `api` ne les porte pas). */
async function lireBureaux() {
  const res = await fetch("/v1/bureaux", { headers: { "X-Atelier-Interface": "1", Accept: "application/json" } });
  if (!res.ok) throw new Error(`services illisibles (${res.status})`);
  return res.json();
}

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

function bouton(texte, titre, action, classe = "ghost panneau-btn", nomIcone = "") {
  const b = el("button", classe);
  b.type = "button";
  if (nomIcone) b.appendChild(icone(nomIcone));
  b.appendChild(el("span", "panneau-btn-texte", texte));
  if (titre) {
    b.title = titre;
    b.setAttribute("aria-label", titre);
  }
  b.addEventListener("click", action);
  return b;
}

/**
 * @param {object} ctx
 * @param {object} ctx.state   l'état de l'application
 * @param {object} ctx.api     le module `api.js`
 * @param {() => void} ctx.render
 */
export function createPanneauView(ctx) {
  const { state, api, render } = ctx;
  const iframes = new Map();
  let sessionChargee = null;
  let chargement = null;
  const local = {
    vues: [],
    actif: null,
    ouvert: false,
    // Pleine largeur : le panneau couvre le fil, qui garde sa place dessous.
    agrandi: false,
    catalogue: false,
    erreur: "",
    rayon: "creations",
    // J-f2 : l'onglet du navigateur attend d'être regardé ; la personne a
    // replié le panneau pendant qu'il y était (il ne se rouvre plus seul).
    signal: false,
    replie: false,
    // Les pages de la conversation arrivent : rien à conclure de leur absence.
    enLecture: false,
    // Le catalogue s'est montré faute d'onglet, dans une conversation lue.
    fauteDeMieux: false,
    // L'onglet qu'on regardait en quittant cette conversation.
    aRetrouver: null,
  };
  const quittes = new Map();
  // Les appels d'outils de navigation du tour, reconnus à leur fin (`outil_fin`
  // ne porte que l'identifiant de l'appel).
  const appelsDeNavigation = new Set();
  // Les vues dont les fichiers se préparent : leur bouton attend.
  const enPreparation = new Set();

  // Le projet de la conversation ouverte, par sa fiche d'abord (le projet
  // sélectionné dans l'arbre peut être un autre).
  const projetDeLaConversation = () =>
    state.sessions?.find((s) => s.session_id === state.sessionId)?.slug || state.slug || "";

  const zoneEquipe = el("div", "equipe");
  zoneEquipe.hidden = true;
  const tour = creerTour({
    state,
    projet: () => projetDeLaConversation(),
    actions: {
      arreter: () => ctx.arreterLeTour?.(),
      retirer: (id) => ctx.retirerDeLaFile?.(id),
      montrer: (nom) => enregistrer({ projet: projetDeLaConversation(), nom, titre: nom, epingle: "conversation" }),
    },
  });
  const equipe = creerEquipe({
    zone: zoneEquipe,
    api,
    state,
    tour,
    actions: { ouvrirConversation: (projet, id) => ctx.ouvrirConversation?.(projet, id) },
    apres: () => rendre(),
  });

  const zonePartage = el("div", "equipe partage");
  zonePartage.hidden = true;
  const partage = creerPartage({ zone: zonePartage, api, apres: () => rendre() });
  const attendUnAccord = (v) => (estLEquipe(v) && equipe.attendUnAccord()) || (estLePartage(v) && partage.attendUnAccord());

  const motifDeLAccord = () => (equipe.attendUnAccord() ? "Un agent attend un accord" : "Une application attend votre accord");

  /** « En cours » vient avec le premier tour, ou l'équipe ; « Partage » avec une application proposée. Ils restent les premiers. */
  function tenirLesOngletsDIci() {
    const autres = local.vues.filter((v) => !estDessineIci(v));
    const ici = [
      ...(tour.existe() || equipe.existe() ? [VUE_DE_L_EQUIPE] : []),
      ...(partage.existe() ? [VUE_DU_PARTAGE] : []),
    ];
    const voulues = [...ici, ...autres];
    if (voulues.length !== local.vues.length || voulues.some((v, i) => v !== local.vues[i])) {
      // Le catalogue était sous les yeux faute de mieux : il y reste.
      if (ici.length && local.ouvert && local.fauteDeMieux) local.catalogue = true;
      local.vues = voulues;
    }
    local.fauteDeMieux = !local.vues.length && !local.enLecture && !state.chargementFil;
    if (local.aRetrouver && local.vues.some((v) => v.id === local.aRetrouver)) {
      local.actif = local.aRetrouver;
      local.aRetrouver = null;
    }
    if (!local.vues.some((v) => v.id === local.actif)) local.actif = local.vues.at(-1)?.id || null;
  }

  /** Un onglet choisi, par la personne ou par l'agent, prime sur celui qu'on allait retrouver. */
  function choisir(id) {
    local.actif = id;
    local.aRetrouver = null;
  }

  const racine = () => document.getElementById("panneau");
  const vueCode = () => document.getElementById("view-code");
  // Le général montre les créations de tous ; l'Assistant d'un projet, celles du sien, d'où qu'on l'ait ouvert.
  const dansLAssistant = () => S.estAssistant(state) && !S.assistantDeProjetOuvert(state);

  function ouvrir(oui) {
    local.ouvert = !!oui;
    if (!local.ouvert) local.agrandi = false;
    if (!local.ouvert && local.vues.some(estLeNavigateur)) local.replie = true;
    if (local.ouvert && local.actif === "navigateur") local.signal = false;
    rendre();
  }

  /** Le message s'ouvre avec la page déjà citée ; le fil revient sous les yeux. */
  function demanderUnChangement(vue) {
    // Au téléphone, le panneau couvre tout : il se replie, la page reste en onglet.
    if (globalThis.matchMedia?.("(max-width: 720px)")?.matches) ouvrir(false);
    else {
      local.agrandi = false;
      rendre();
    }
    ctx.preparerLeMessage?.(debutDeDemande(vue, projetDeLaConversation()));
  }

  /** Le panneau couvre le fil et les conversations : ils ne se parcourent plus au clavier. */
  function tenirLaPleineLargeur(visible) {
    const agrandi = visible && local.agrandi;
    const code = vueCode();
    code.classList.toggle("panneau-agrandi", agrandi);
    for (const n of code.children || []) {
      if (n === racine()) continue;
      if (agrandi) n.setAttribute("inert", "");
      else n.removeAttribute("inert");
    }
    const b = document.getElementById("panneau-agrandir");
    if (!b || b.dataset.agrandi === String(agrandi)) return;
    b.dataset.agrandi = String(agrandi);
    const libelle = agrandi ? "Revenir à côté du fil" : "Afficher le panneau en pleine largeur";
    b.title = libelle;
    b.setAttribute("aria-label", libelle);
    b.replaceChildren(icone(agrandi ? "reduire" : "agrandir"));
  }

  async function charger(sessionId) {
    if (sessionChargee && local.actif) quittes.set(sessionChargee, local.actif);
    sessionChargee = sessionId;
    local.aRetrouver = quittes.get(sessionId) || null;
    local.enLecture = !!sessionId;
    local.fauteDeMieux = false;
    for (const f of iframes.values()) f.remove();
    iframes.clear();
    local.vues = [];
    local.actif = null;
    local.catalogue = false;
    local.erreur = "";
    local.signal = false;
    local.replie = false;
    local.agrandi = false;
    appelsDeNavigation.clear();
    // Le catalogue dessiné pour une conversation n'est pas celui de la suivante
    // (autre projet, ou l'Assistant) : il se redessine à l'ouverture.
    const cat = document.getElementById("panneau-catalogue");
    if (cat) {
      cat.replaceChildren();
      cat.hidden = true;
    }
    const lEquipe = equipe.charger(sessionId);
    // Le général suit tous les projets : le partage se lit dans une conversation de l'un d'eux.
    partage.charger(sessionId && !dansLAssistant() ? projetDeLaConversation() : "");
    if (!sessionId) {
      local.ouvert = false;
      rendre();
      return;
    }
    const demande = api.panneauVues(sessionId);
    chargement = demande;
    try {
      const rendu = await demande;
      if (chargement !== demande || sessionChargee !== sessionId) return;
      local.vues = rendu.vues || [];
      local.actif = local.vues.length ? local.vues[local.vues.length - 1].id : null;
    } catch (err) {
      if (chargement !== demande || sessionChargee !== sessionId) return;
      local.erreur = err.message || String(err);
    }
    local.enLecture = false;
    rendre();
    lEquipe.then(() => sessionChargee === sessionId && rendre());
    // Une conversation dont l'agent a déjà un navigateur ouvert retrouve son
    // onglet, sans ouvrir le panneau.
    try {
      const ecran = await (api.ecranEtat || lireEcran)(sessionId);
      if (sessionChargee !== sessionId || !ecran?.disponible) return;
      if (!local.vues.some(estLeNavigateur)) local.vues = [...local.vues, vueDuNavigateur(sessionId)];
      if (!local.actif) local.actif = "navigateur";
      rendre();
    } catch {
      /* pas d'écran : rien à retrouver */
    }
  }

  /** L'agent ouvre ou change de page (J-f2) : l'onglet apparaît, sans voler l'attention. */
  function agentNavigue() {
    if (state.view !== "code" || !state.sessionId) return;
    if (!local.vues.some(estLeNavigateur)) local.vues = [...local.vues, vueDuNavigateur(state.sessionId)];
    const decision = decisionDuNavigateur(local);
    if (decision === "ouvrir") {
      local.ouvert = true;
      choisir("navigateur");
      local.catalogue = false;
      local.signal = false;
    } else if (decision === "signaler") {
      local.signal = true;
    }
    rendre();
  }

  /** Une vue arrive (Montrer, ou le catalogue) : son onglet s'active, le panneau s'ouvre. */
  function montrer(vue, { recharger = true } = {}) {
    if (!vue?.id) return;
    const deja = local.vues.some((v) => v.id === vue.id);
    local.vues = fusionnerVues(local.vues, vue);
    choisir(vue.id);
    local.ouvert = true;
    local.catalogue = false;
    local.erreur = "";
    // Montrée à nouveau après une modification : on la recharge.
    const cadre = iframes.get(vue.id);
    if (deja && recharger && cadre) {
      cadre.dataset.charge = "1";
      cadre.src = adresseDeLaVue(vue);
    }
    local.defiler = true;
    rendre();
  }

  /**
   * Un événement du flux en direct de la conversation. Rend vrai s'il est
   * consommé ici (`panneau_montrer`) ; un outil du navigateur est seulement
   * observé : le fil l'affiche comme les autres.
   */
  function surEvenement(ev) {
    if (!ev?.session_id || ev.session_id === state.sessionId) {
      equipe.surEvenement(ev);
      partage.surEvenement(ev);
    }
    if (ev?.kind === "outil_debut" || ev?.kind === "outil_fin") {
      if (ev.session_id && ev.session_id !== state.sessionId) return false;
      let navigation = false;
      if (ev.kind === "outil_debut" && estUnOutilDeNavigation(ev.tool)) {
        navigation = true;
        if (ev.tool_id) appelsDeNavigation.add(ev.tool_id);
      } else if (ev.kind === "outil_fin" && ev.tool_id && appelsDeNavigation.has(ev.tool_id)) {
        navigation = true;
        appelsDeNavigation.delete(ev.tool_id);
      }
      if (navigation) agentNavigue();
      return false;
    }
    if (ev?.cause !== "panneau_montrer" || !ev.text) return false;
    if (ev.session_id && ev.session_id !== state.sessionId) return true;
    try {
      const vue = JSON.parse(ev.text);
      // Un service (bureau, éditeur) ne s'ouvre que sur un geste (J-f).
      if (estUnService(vue)) return true;
      montrer(vue);
    } catch {
      /* un descripteur illisible ne s'affiche pas */
    }
    return true;
  }

  async function enregistrer(vue) {
    try {
      const propre = await api.panneauEnregistrer(state.sessionId, vue);
      montrer(propre, { recharger: false });
    } catch (err) {
      local.erreur = err.message || String(err);
      rendre();
    }
  }

  async function fermerOnglet(vue) {
    local.erreur = "";
    local.vues = local.vues.filter((v) => v.id !== vue.id);
    iframes.get(vue.id)?.remove();
    iframes.delete(vue.id);
    if (local.actif === vue.id) local.actif = local.vues.length ? local.vues[local.vues.length - 1].id : null;
    if (!local.vues.length) local.ouvert = false;
    if (estLeNavigateur(vue)) local.signal = false;
    rendre();
    // Un service ou le navigateur ne sont pas enregistrés : rien à retirer côté Atelier.
    if (estUnService(vue) || estLeNavigateur(vue)) return;
    try {
      await api.panneauRetirer(state.sessionId, vue.id);
    } catch (err) {
      local.erreur = err.message || String(err);
      rendre();
    }
  }

  async function donner(slug, nom) {
    enregistrerSurLePoste(await api.telechargerApp(slug, nom));
  }

  /** « Télécharger », depuis l'onglet : la page affichée n'est pas touchée. */
  async function telecharger(vue) {
    const conversation = sessionChargee;
    local.erreur = "";
    enPreparation.add(vue.id);
    rendre();
    let erreur = "";
    try {
      await donner(vue.projet, vue.nom);
    } catch (err) {
      erreur = `Téléchargement impossible : ${err.message || err}`;
    }
    enPreparation.delete(vue.id);
    // L'échec ne se dit que dans la conversation où le geste a été fait.
    if (erreur && sessionChargee === conversation) local.erreur = erreur;
    rendre();
  }

  function detacher(vue) {
    window.open(adresseDeLaVue(vue), "_blank", "noopener");
  }

  function iframePour(vue) {
    let f = iframes.get(vue.id);
    if (!f) {
      f = document.createElement("iframe");
      f.className = "panneau-cadre";
      f.setAttribute("sandbox", BAC_A_SABLE);
      f.setAttribute("referrerpolicy", "no-referrer");
      f.setAttribute("allow", "clipboard-write; fullscreen");
      f.title = vue.titre || vue.nom;
      // « Ouverture… » se dit tant que la page n'est pas là : le cadre est vide et opaque.
      f.dataset.charge = "1";
      f.addEventListener("load", () => {
        delete f.dataset.charge;
        rendre();
      });
      f.src = adresseDeLaVue(vue);
      iframes.set(vue.id, f);
    }
    return f;
  }

  /** Le catalogue : deux rayons, les créations du projet et les bureaux des connecteurs. */
  function rendreCatalogue(zone, options = {}) {
    const rayons = el("div", "panneau-onglets");
    rayons.setAttribute("role", "tablist");
    rayons.setAttribute("aria-label", "Catalogue du panneau");
    const contenu = el("div", "panneau-rayon");
    for (const [cle, libelle] of [["creations", "Créations"], ["bureaux", "Bureaux"]]) {
      const b = el("button", "panneau-onglet", libelle);
      b.type = "button";
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", local.rayon === cle ? "true" : "false");
      b.addEventListener("click", () => {
        if (local.rayon === cle) return;
        local.rayon = cle;
        rendreCatalogue(zone);
      });
      rayons.appendChild(b);
    }
    const entete = [];
    const courant = local.vues.find((v) => v.id === local.actif);
    if (courant) {
      // Le catalogue prend la place de la page : on dit d'où l'on vient, et on y retourne.
      const retour = bouton(
        `Retour à ${titreDeLOnglet(courant, projetDeLaConversation())}`,
        "Revenir à la page montrée",
        () => {
          local.catalogue = false;
          rendre();
        },
        "ghost panneau-btn panneau-catalogue-retour",
        "fleche-gauche",
      );
      entete.push(retour);
    }
    zone.replaceChildren(...entete, rayons, contenu);
    if (local.rayon === "bureaux") rendreBureaux(contenu);
    else rendreCreations(contenu, options);
  }

  /** Le rayon « Bureaux » : les services que déclarent les connecteurs actifs. */
  function rendreBureaux(zone) {
    zone.replaceChildren(el("p", "apps-note", "Chargement des bureaux…"));
    const lire = api.listBureaux || lireBureaux;
    Promise.resolve()
      .then(() => lire())
      .then((etat) => {
        const liste = el("div", "apps-liste");
        liste.appendChild(el("div", "apps-titre", "Bureaux et éditeurs des connecteurs"));
        const fiches = etat?.vues || [];
        if (!etat?.expose) {
          liste.appendChild(
            el("p", "apps-note", "Pas d'hôte des applications sur cette installation : les bureaux ne s'ouvrent pas."),
          );
        } else if (!fiches.length) {
          liste.appendChild(el("p", "apps-note", "Aucun connecteur actif ne propose de bureau."));
        }
        for (const f of fiches) {
          // La même fiche que dans « Créations » : nom, ce qu'on en sait, gestes dessous.
          const ligne = el("div", "apps-ligne");
          ligne.dataset.service = `${f.connecteur}/${f.nom}`;
          ligne.appendChild(el("span", "apps-nom", f.titre || f.nom));
          const meta = el("span", "apps-meta");
          meta.appendChild(el("span", "apps-mode", f.genre === "bureau" ? "bureau" : "éditeur"));
          meta.appendChild(el("span", "apps-auteur", porteeDuService(f)));
          ligne.appendChild(meta);
          const gestes = el("span", "apps-gestes");
          gestes.appendChild(
            boutonDeFiche(
              "Montrer",
              () => montrer(vueDeService(f, dansLAssistant() ? "" : projetDeLaConversation()), { recharger: false }),
              { desactive: !etat.expose, titre: "Afficher dans le panneau, à côté du fil" },
            ),
          );
          ligne.appendChild(gestes);
          liste.appendChild(ligne);
        }
        zone.replaceChildren(liste);
      })
      .catch((err) => zone.replaceChildren(el("p", "apps-note", `Bureaux illisibles : ${err.message}`)));
  }

  function rendreCreations(zone, { relecture = false } = {}) {
    if (dansLAssistant()) return rendreCreationsDeTous(zone, { relecture });
    const slug = state.slug || state.sessions?.find((s) => s.session_id === state.sessionId)?.slug || "";
    // Une relecture (après un geste, ou pendant qu'une création démarre) garde
    // la liste affichée : la remplacer par « Chargement… » chaque seconde
    // ferait clignoter le panneau.
    if (!relecture) zone.replaceChildren(el("p", "apps-note", "Chargement des créations…"));
    const recharger = () => rendreCreations(zone, { relecture: true });
    api
      .listApps(slug)
      .then((etat) =>
        rendrePanneauApplications(
          zone,
          { slug, expose: etat.expose, artefacts: etat.artefacts, artefactsUrl: api.artifactsUrl(slug) },
          {
            demarrer: (nom) => api.startApp(slug, nom),
            arreter: (nom) => api.stopApp(slug, nom),
            journal: (nom) => api.appJournal(slug, nom, 200),
            telecharger: (nom) => donner(slug, nom),
            copier: (texte) => (navigator.clipboard ? navigator.clipboard.writeText(texte) : Promise.resolve()),
            montrer: (f) =>
              enregistrer({ projet: slug, nom: f.nom, titre: f.titre || f.nom, epingle: "conversation" }),
            recharger,
          },
        ),
      )
      .catch((err) => zone.replaceChildren(el("p", "apps-note", `Créations illisibles : ${err.message}`)));
  }

  /**
   * Le catalogue de l'Assistant : il n'a pas de projet à lui, la personne
   * choisit parmi les créations de tous, rangées par projet.
   */
  function rendreCreationsDeTous(zone, { relecture = false } = {}) {
    if (!relecture) zone.replaceChildren(el("p", "apps-note", "Chargement des créations…"));
    const recharger = () => rendreCreationsDeTous(zone, { relecture: true });
    api
      .listApps("")
      .then((etat) => {
        const parProjet = new Map();
        for (const f of etat.artefacts || []) {
          const projet = f.slug || "";
          if (!parProjet.has(projet)) parProjet.set(projet, []);
          parProjet.get(projet).push(f);
        }
        if (!parProjet.size) {
          zone.replaceChildren(
            el("p", "apps-note", "Aucune création dans vos projets pour l'instant. Confiez une page à un agent, puis montrez-la ici."),
          );
          return;
        }
        const blocs = [...parProjet].map(([slug, artefacts]) => {
          const bloc = el("div", "panneau-projet");
          bloc.dataset.projet = slug;
          rendrePanneauApplications(
            bloc,
            { slug, expose: etat.expose, artefacts, artefactsUrl: api.artifactsUrl(slug), titre: `Créations · ${slug}` },
            {
              demarrer: (nom) => api.startApp(slug, nom),
              arreter: (nom) => api.stopApp(slug, nom),
              journal: (nom) => api.appJournal(slug, nom, 200),
              telecharger: (nom) => donner(slug, nom),
              copier: (texte) => (navigator.clipboard ? navigator.clipboard.writeText(texte) : Promise.resolve()),
              montrer: (f) => enregistrer({ projet: slug, nom: f.nom, titre: f.titre || f.nom, epingle: "conversation" }),
              recharger,
            },
          );
          return bloc;
        });
        zone.replaceChildren(...blocs);
      })
      .catch((err) => zone.replaceChildren(el("p", "apps-note", `Créations illisibles : ${err.message}`)));
  }

  /** Dessine le panneau sans jamais recréer une iframe ouverte. */
  function rendre() {
    const aside = racine();
    const code = vueCode();
    if (!aside || !code) return;
    tenirLesOngletsDIci();
    const visible = state.view === "code" && !!state.sessionId && local.ouvert;
    aside.hidden = !visible;
    code.classList.toggle("panneau-ouvert", visible);
    tenirLaPleineLargeur(visible);
    const enVue = visible && local.actif === VUE_DE_L_EQUIPE.id && !local.catalogue;
    equipe.montrer(enVue);
    tour.montrer(enVue);
    if (!visible) {
      // Panneau replié : aucun bureau ne tourne pour rien.
      for (const v of local.vues) {
        if (!estUnFluxVivant(v)) continue;
        iframes.get(v.id)?.remove();
        iframes.delete(v.id);
      }
    }
    const bascule = document.getElementById("session-panneau-button");
    if (bascule) {
      bascule.hidden = !(state.view === "code" && state.sessionId);
      bascule.setAttribute("aria-expanded", visible ? "true" : "false");
      const accord = local.vues.some(attendUnAccord);
      const signal = (local.signal || accord) && !visible ? " ●" : "";
      const pages = local.vues.filter((v) => !estDessineIci(v)).length;
      const travail = tour.enCours() ? " · en cours" : "";
      bascule.textContent = (pages ? `Panneau (${pages})` : "Panneau") + travail + signal;
      if (signal) bascule.title = accord ? motifDeLAccord() : "Le navigateur de l'agent a changé de page";
      else bascule.removeAttribute("title");
    }
    if (!visible) return;

    const onglets = document.getElementById("panneau-onglets");
    onglets.replaceChildren(
      ...local.vues.map((v) => {
        const signal =
          (estLeNavigateur(v) ? local.signal : attendUnAccord(v)) &&
          !(v.id === local.actif && !local.catalogue);
        const titreOnglet = titreDeLOnglet(v, projetDeLaConversation());
        const groupe = el("div", "panneau-onglet-groupe");
        groupe.setAttribute("role", "presentation");
        const actif = v.id === local.actif;
        if (actif) groupe.dataset.actif = "1";
        const b = el("button", "panneau-onglet", signal ? `● ${titreOnglet}` : titreOnglet);
        b.type = "button";
        b.setAttribute("role", "tab");
        b.setAttribute("aria-selected", actif ? "true" : "false");
        b.title = v.epingle === "projet" ? `${titreOnglet} — épinglée au projet` : titreOnglet;
        if (signal) {
          b.dataset.signal = "1";
          b.title = estDessineIci(v) ? motifDeLAccord() : "L'agent a changé de page";
        }
        if (v.epingle === "projet") b.classList.add("panneau-onglet-projet");
        if (v.par === "agent") b.classList.add("panneau-onglet-agent");
        b.dataset.vue = v.id;
        // Une seule tabulation pour l'ensemble des onglets ; ← → Début Fin les parcourent.
        b.setAttribute("tabindex", actif ? "0" : "-1");
        b.addEventListener("click", () => {
          choisir(v.id);
          local.catalogue = false;
          local.erreur = "";
          local.defiler = true;
          if (estLeNavigateur(v)) local.signal = false;
          rendre();
        });
        b.addEventListener("keydown", (ev) => {
          const cible = ongletVoisin(local.vues, v.id, ev.key);
          if (!cible) return;
          ev.preventDefault();
          choisir(cible.id);
          local.catalogue = false;
          local.erreur = "";
          local.defiler = true;
          local.focusOnglet = cible.id;
          if (estLeNavigateur(cible)) local.signal = false;
          rendre();
        });
        groupe.append(b);
        // « En cours » et « Partage » suivent la conversation : il n'y a rien à fermer.
        if (estDessineIci(v)) return groupe;
        // Fermer se fait sur l'onglet lui-même, comme partout.
        const fermer = el("button", "panneau-onglet-fermer");
        fermer.type = "button";
        fermer.title = `Fermer l'onglet ${titreOnglet}`;
        fermer.setAttribute("aria-label", `Fermer l'onglet ${titreOnglet}`);
        fermer.appendChild(icone("croix"));
        fermer.addEventListener("click", () => fermerOnglet(v));
        groupe.append(fermer);
        return groupe;
      }),
    );

    const ongletActif = [...onglets.querySelectorAll("button")].find((b) => b.getAttribute("aria-selected") === "true");
    if (local.defiler && ongletActif?.scrollIntoView) ongletActif.scrollIntoView({ inline: "nearest", block: "nearest" });
    local.defiler = false;
    if (local.focusOnglet) {
      const voulu = [...onglets.querySelectorAll("button")].find((b) => b.dataset?.vue === local.focusOnglet);
      voulu?.focus();
      local.focusOnglet = null;
    }

    const active = local.vues.find((v) => v.id === local.actif) || null;
    const outils = document.getElementById("panneau-outils");
    if (active && !estDessineIci(active)) {
      const epingle = libelleEpingle(active);
      const gestes = [];
      if (seChange(active)) {
        const demande = bouton("Demander un changement", "Demander un changement sur cette page",
          () => demanderUnChangement(active), "ghost panneau-btn panneau-demande", "crayon");
        gestes.push(demande);
      }
      // Un service ou le navigateur ne s'épinglent pas : ils ne reviennent pas seuls (J-f).
      // Ni la création d'un autre projet que celui de la conversation (l'Assistant).
      if (sEpingleAuProjet(active, projetDeLaConversation())) {
        gestes.push(
          bouton(epingle.texte, epingle.titre, () => enregistrer({ ...active, epingle: epingle.suivante }),
            `ghost panneau-btn${active.epingle === "projet" ? " panneau-btn-actif" : ""}`, "epingle"),
        );
      }
      gestes.push(
        bouton("Recharger", estUnService(active) || estLeNavigateur(active) ? "Recharger cet onglet" : "Recharger cette création", () => {
          const f = iframes.get(active.id);
          if (f) {
            f.dataset.charge = "1";
            f.src = adresseDeLaVue(active);
            rendre();
          }
        }, "ghost panneau-btn", "relancer"),
      );
      if (seTelecharge(active)) {
        const attend = enPreparation.has(active.id);
        const b = bouton(
          attend ? "Préparation…" : "Télécharger",
          attend ? "Préparation du fichier…" : "Télécharger les fichiers de cette création",
          () => telecharger(active), "ghost panneau-btn", "telecharger",
        );
        b.disabled = attend;
        gestes.push(b);
      }
      gestes.push(
        bouton("Détacher", "Ouvrir dans un onglet du navigateur", () => detacher(active), "ghost panneau-btn", "detacher"),
      );
      outils.replaceChildren(...gestes);
      // Dans le catalogue, la page n'est plus sous les yeux : ces gestes
      // agiraient sur ce qu'on ne voit pas.
      outils.hidden = local.catalogue;
    } else {
      outils.replaceChildren();
      outils.hidden = true;
    }

    const ajouter = document.getElementById("panneau-ajouter");
    if (ajouter) {
      const libelle = dansLAssistant() ? "Montrer une création d'un projet" : "Montrer une création du projet";
      ajouter.title = libelle;
      ajouter.setAttribute("aria-label", libelle);
      ajouter.setAttribute("aria-expanded", local.catalogue || !local.vues.length ? "true" : "false");
    }
    const catalogue = document.getElementById("panneau-catalogue");
    const montrerCatalogue = local.catalogue || !local.vues.length;
    if (montrerCatalogue && catalogue.hidden) rendreCatalogue(catalogue);
    catalogue.hidden = !montrerCatalogue;

    const corps = document.getElementById("panneau-corps");
    if (zoneEquipe.parentNode !== corps) corps.appendChild(zoneEquipe);
    zoneEquipe.hidden = montrerCatalogue || !estLEquipe(active);
    if (zonePartage.parentNode !== corps) corps.appendChild(zonePartage);
    zonePartage.hidden = montrerCatalogue || !estLePartage(active);
    for (const v of local.vues) {
      if (estDessineIci(v)) continue;
      const masquee = montrerCatalogue || v.id !== local.actif;
      if (masquee && estUnFluxVivant(v)) {
        // Un bureau masqué ne tourne pas : son cadre part, le flux s'arrête.
        iframes.get(v.id)?.remove();
        iframes.delete(v.id);
        continue;
      }
      const f = iframePour(v);
      if (f.parentNode !== corps) corps.appendChild(f);
      f.hidden = masquee;
    }
    for (const [id, f] of iframes) {
      if (!local.vues.some((v) => v.id === id)) {
        f.remove();
        iframes.delete(id);
      }
    }
    // « Ouverture… » sous les yeux tant que la page de l'onglet affiché charge.
    const affiche = !montrerCatalogue && iframes.get(local.actif);
    const attente = corps.querySelector(".panneau-chargement");
    if (affiche && affiche.dataset.charge === "1") {
      const vueActive = local.vues.find((v) => v.id === local.actif);
      const texteAttente = `Ouverture de « ${titreDeLOnglet(vueActive, projetDeLaConversation())} »…`;
      if (attente) attente.textContent = texteAttente;
      else {
        const p = el("p", "panneau-chargement", texteAttente);
        p.setAttribute("role", "status");
        corps.appendChild(p);
      }
    } else if (attente) {
      attente.remove();
    }
    const note = document.getElementById("panneau-note");
    note.textContent = local.erreur;
    note.hidden = !local.erreur;
  }

  function bind() {
    // Les deux boutons de l'en-tête portent une icône, pas un mot isolé ou un glyphe nu.
    const replier = document.getElementById("panneau-replier");
    if (replier && !replier.querySelector(".icone")) {
      replier.replaceChildren(icone("chevron-droite"), el("span", "panneau-btn-texte", "Replier"));
    }
    const plus = document.getElementById("panneau-ajouter");
    if (plus && !plus.querySelector(".icone")) plus.replaceChildren(icone("plus"));
    document.getElementById("session-panneau-button")?.addEventListener("click", () => ouvrir(!local.ouvert));
    document.getElementById("panneau-ajouter")?.addEventListener("click", () => {
      local.catalogue = !local.catalogue;
      rendre();
    });
    document.getElementById("panneau-replier")?.addEventListener("click", () => ouvrir(false));
    document.getElementById("panneau-agrandir")?.addEventListener("click", () => {
      local.agrandi = !local.agrandi;
      rendre();
    });
  }

  /** Appelé à chaque rendu : charge le panneau de la conversation qui s'ouvre. */
  function renderPanneau() {
    // Changer d'onglet de navigation ne ferme pas le panneau : seul un
    // changement de conversation le recharge.
    const sid = state.sessionId || null;
    if (sid !== sessionChargee) {
      charger(sid);
      return;
    }
    rendre();
  }

  return { bind, renderPanneau, montrer, surEvenement, ouvrir, agentNavigue, suivreLeFil: tour.suivre, relireLEquipe: equipe.relire, relireLePartage: partage.relire };
}
