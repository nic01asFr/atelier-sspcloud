/** Vue Connecteurs — shell sidebar (Plateforme / Perso) + fiche service. */

import { $, rendreActivable } from "../core/dom.js";
import { renderCompositionBuilder } from "./composition-builder.js";
import { icone } from "../ui/icones.js";
import { construireSectionBureaux } from "./bureaux-du-connecteur.js";
import { ONGLETS_CONNECTEUR, construireAcces, construireReglages, ongletConnecteur } from "./fiche-connecteur.js";
import { PASTILLE_RESERVE, estReserve } from "../ui/connecteur-reserve.js";
import { sectionDuConnecteur } from "../ui/autorisations.js";
import { outilsDuService } from "../ui/profils-limite.js";
import { construireOngletsDePage } from "../ui/onglets-de-page.js";
import { lireLaDeclaration } from "../ui/declaration-atelier.js";
import { formulaireAjout } from "../ui/ajout-connecteur.js";
import {
  CLE_NOUVEAU_PROFIL,
  cleDeProfil,
  connecteursDisponibles,
  ficheDeProfil,
  formulaireDeProfil,
  ligneDeProfil,
  ligneNouveauProfil,
} from "../ui/profils-outils.js";
import { chromeHealth } from "../api.js";
import { libelleEtape } from "../ui/etapes.js";
import { GENRES, genreDEtape } from "../ui/compositeur/definition.js";
import { construireZoneExecutions } from "../ui/zone-executions.js";
import {
  bandeauObsolete,
  construireFicheVariante,
  motifDuLancement,
  parametresAffiches,
  pastilleObsolete,
} from "../ui/variante-fiche.js";

// Les états que le moteur de compositions écrit, dits dans la langue de
// l'écran. Affichés tels quels, « production » ou « failed » côtoyaient
// « Actives » et « Brouillons » dans la même liste.
//
// Le moteur écrit « validated » pour une composition vérifiée, pas encore ouverte à l'appel
// (`service.py`, `valider`) ; « tested » est l'ancien nom, gardé pour les bases qui l'ont encore.
export const STATUTS_COMPOSITION = {
  production: "active",
  validated: "validée",
  tested: "validée",
  draft: "brouillon",
  temporary: "brouillon",
};
/** L'état d'une composition, en pastille : même famille que les autres badges. */
export function badgeStatutComposition(statut) {
  const b = document.createElement("span");
  const actif = statut === "production";
  const teste = statut === "validated" || statut === "tested";
  b.className = `mcp-badge ${actif ? "mcp-badge-ok" : teste ? "mcp-badge-stdio" : "mcp-badge-warn"}`;
  b.textContent = STATUTS_COMPOSITION[statut] || statut || "brouillon";
  return b;
}

export const ETATS_EXECUTION = {
  completed: "terminée",
  running: "en cours",
  waiting: "en attente",
  suspended: "en attente",
  paused: "en attente",
  failed: "échouée",
  cancelled: "annulée",
  abandoned: "annulée",
  interrupted: "interrompue",
};

export function statutLisible(statut, table = STATUTS_COMPOSITION) {
  return table[statut] || statut || "";
}

function badgeClass(entry, upstreamKey, upstream) {
  if (entry.enabled === false) return "mcp-badge mcp-badge-off";
  const raw = upstream?.[upstreamKey] || "";
  if (raw === "connected" || entry.online) return "mcp-badge mcp-badge-ok";
  if (raw === "stdio-local") return "mcp-badge mcp-badge-stdio";
  if (raw.startsWith("error") || entry.error) return "mcp-badge mcp-badge-err";
  return "mcp-badge mcp-badge-warn";
}

function badgeLabel(entry, upstreamKey, upstream, compte) {
  if (entry.enabled === false) return "désactivé";
  const raw = upstream?.[upstreamKey] || "";
  const n = entry.tools || compte || 0;
  if (raw === "connected" || entry.online) return `connecté · ${n} outils`;
  // Un serveur lancé par le client final ne se compte pas tout seul : son
  // nombre d'outils vient du sondage, comme dans le reste de l'application.
  if (raw === "stdio-local") return n ? `local · ${n} outils` : "local (CLI)";
  if (raw.startsWith("error")) return raw.replace("error: ", "erreur · ");
  if (entry.error) return entry.error;
  return entry.state || "—";
}

function dotClass(entry, upstreamKey, upstream) {
  if (entry.enabled === false) return "status-dot status-dot-off";
  const raw = upstream?.[upstreamKey] || "";
  if (raw === "connected" || entry.online) return "status-dot status-dot-ok";
  if (raw === "stdio-local") return "status-dot status-dot-pending";
  if (raw.startsWith("error") || entry.error) return "status-dot status-dot-err";
  return "status-dot status-dot-warn";
}

/** La pastille d'un connecteur réservé aux Assistants, ou null. */
function pastilleReserve(entry) {
  if (!estReserve(entry)) return null;
  const p = document.createElement("span");
  p.className = "mcp-badge mcp-badge-stdio";
  p.textContent = PASTILLE_RESERVE;
  return p;
}

function upstreamKeyFor(entry, kind) {
  return kind === "registry" || entry.kind === "registry"
    ? `registry:${entry.id}`
    : entry.id;
}

function isCompositionsService(entry) {
  const id = String(entry?.id || "").toLowerCase();
  const name = String(entry?.name || "").toLowerCase();
  return /compos/.test(id) || /compos/.test(name);
}

function renderSidebarItem(entry, { kind, selectedId, upstream, actions, titre, sous, compte }) {
  const li = document.createElement("li");
  const key = upstreamKeyFor(entry, kind);
  const selKey = `${kind}:${entry.id}`;
  li.className =
    "agent-card" + (selectedId === selKey ? " agent-card-selected" : "");
  rendreActivable(li, (e) => {
    // La carte porte ses propres commandes : un clic dessus leur revient.
    if (e.target?.closest?.("input,button")) return;
    actions.select(kind, entry.id);
  });

  const head = document.createElement("div");
  head.className = "agent-card-head";
  const dot = document.createElement("span");
  dot.className = dotClass(entry, key, upstream);
  const name = document.createElement("strong");
  name.className = "agent-card-name";
  name.textContent = titre || entry.name || entry.id;
  const badge = document.createElement("span");
  badge.className = badgeClass(entry, key, upstream);
  // Sur la carte, le mot suffit : le message complet prenait la place du nom.
  const libelle = badgeLabel(entry, key, upstream, compte);
  badge.textContent = badge.className.includes("mcp-badge-err") ? "erreur" : libelle;
  badge.title = libelle;
  const titleRow = document.createElement("div");
  titleRow.className = "agent-card-title-row";
  titleRow.appendChild(dot);
  titleRow.appendChild(name);
  head.appendChild(titleRow);
  head.appendChild(badge);

  const meta = document.createElement("div");
  meta.className = "agent-card-meta";
  if (sous) {
    // Un service du socle se nomme par ce qu'il apporte ; son identité
    // technique reste lisible, mais au second plan.
    meta.textContent = sous;
  } else {
    const kindLabel =
      entry.runtime === "stdio" || entry.config?.command
        ? "stdio"
        : entry.transport || "http";
    meta.textContent = `${kindLabel} · ${entry.prefix || entry.id}`;
  }
  const reserve = pastilleReserve(entry);
  if (reserve) meta.append(" ", reserve);

  li.appendChild(head);
  li.appendChild(meta);
  return li;
}


/**
 * Ce qu'un service propose, outil par outil.
 *
 * La fiche disait combien d'outils, jamais lesquels : pour le savoir il
 * fallait ouvrir la sélection d'un agent. Or c'est la première question
 * qu'on se pose devant un connecteur — ce qu'il sait faire.
 *
 * Un service dont les outils sont rangés en familles les garde repliées :
 * cinquante et un noms d'un bloc ne se lisent pas.
 */
function renderOutilsDuService(state, cle, body) {
  const parts = (state.toolsByService || []).filter(
    (x) => String(x.key).split("#")[0] === cle
  );
  if (!parts.length) return;

  const sec = document.createElement("section");
  sec.className = "agent-section";
  const h3 = document.createElement("h3");
  h3.className = "connectors-sub";
  h3.textContent = "Ce qu’il propose";
  sec.appendChild(h3);

  const liste = (outils) => {
    const ul = document.createElement("ul");
    ul.className = "agent-queue";
    for (const t of outils) {
      const li = document.createElement("li");
      li.className = "agent-queue-item";
      const main = document.createElement("div");
      main.className = "agent-queue-main";
      const nom = document.createElement("strong");
      nom.textContent = t.label || t.short || t.name;
      main.appendChild(nom);
      const sub = document.createElement("span");
      sub.className = "agent-queue-sub";
      sub.textContent = (t.resume || t.description || "").slice(0, 150);
      if (sub.textContent) main.appendChild(sub);
      li.appendChild(main);
      ul.appendChild(li);
    }
    return ul;
  };

  if (parts.length === 1) {
    sec.appendChild(liste(parts[0].tools || []));
  } else {
    for (const famille of parts) {
      const repli = document.createElement("details");
      repli.className = "conn-repli";
      const sum = document.createElement("summary");
      sum.textContent = famille.label + " · " + famille.count;
      repli.appendChild(sum);
      repli.appendChild(liste(famille.tools || []));
      sec.appendChild(repli);
    }
  }
  body.appendChild(sec);
}

/**
 * Ce qu'a donné la dernière exécution lancée depuis cet écran.
 *
 * On lançait sans rien montrer : un mot d'état en bannière, qui disparaît, et
 * aucun moyen de savoir ce qui était sorti ni quelle étape avait cédé. Or
 * c'est précisément ce qu'on veut voir après avoir essayé un enchaînement.
 */
function renderDerniereExecution(state, comp, body, actions) {
  const run = state.compositionRun;
  if (!run || run.composition_id !== comp.id) return;

  const sec = document.createElement("section");
  sec.className = "agent-section composition-run";
  const h3 = document.createElement("h3");
  h3.className = "connectors-sub";
  h3.textContent = "Dernière exécution — " + (statutLisible(run.status, ETATS_EXECUTION) || "?");
  sec.appendChild(h3);

  const entrees = Object.entries(run.inputs || {});
  if (entrees.length) {
    const p = document.createElement("p");
    p.className = "agent-section-hint";
    p.textContent = "Lancée avec " + entrees.map(([k, v]) => `${k} = ${v}`).join(", ") + ".";
    sec.appendChild(p);
  }

  const etapes = run.steps || {};
  if (Object.keys(etapes).length) {
    const ul = document.createElement("ul");
    ul.className = "agent-queue";
    for (const [nom, etat] of Object.entries(etapes)) {
      const li = document.createElement("li");
      li.className = "agent-queue-item";
      const main = document.createElement("div");
      main.className = "agent-queue-main";
      const t = document.createElement("strong");
      t.textContent = nom;
      main.appendChild(t);
      li.appendChild(main);
      const badge = document.createElement("span");
      badge.className =
        "mcp-badge " + (etat === "succeeded" ? "mcp-badge-ok" : "mcp-badge-err");
      badge.textContent = etat === "succeeded" ? "réussie" : etat;
      li.appendChild(badge);
      ul.appendChild(li);
    }
    sec.appendChild(ul);
  }

  if (run.run_id && actions?.ouvrirExecution) {
    // Une exécution en attente se répond depuis sa carte : on y mène, au lieu de laisser chercher.
    const voir = document.createElement("button");
    voir.type = "button";
    voir.className = "ghost btn-sm";
    voir.textContent = "Ouvrir l'exécution";
    voir.addEventListener("click", () => actions.ouvrirExecution(run.run_id, { basculer: false }));
    sec.appendChild(voir);
  }

  const sortie = String(run.error || run.output || "").trim();
  if (sortie) {
    const pre = document.createElement("pre");
    pre.className = "composition-run-sortie";
    // Une sortie d'outil peut être très longue : on en montre assez pour
    // juger, le reste se lit dans l'outil lui-même.
    pre.textContent =
      sortie.length > 1200 ? sortie.slice(0, 1200) + " […]" : sortie;
    sec.appendChild(pre);
  }
  body.appendChild(sec);
}

/** Détail d'une composition : ce qu'elle reçoit, ce qu'elle enchaîne. */
function renderCompositionDetail(comp, state, actions) {
  const body = $("connectors-detail-body");
  if (!body) return;
  body.innerHTML = "";

  const head = document.createElement("header");
  head.className = "agent-detail-head";
  const h = document.createElement("h2");
  h.className = "connectors-title";
  h.textContent = comp.name;
  const lead = document.createElement("p");
  lead.className = "connectors-lead";
  lead.textContent =
    comp.description ||
    (comp.variant
      ? `Variante de ${comp.source_tool}, réglée paramètre par paramètre.`
      : "Enchaînement d'outils enregistré.");
  const titreRang = document.createElement("div");
  titreRang.className = "composition-titre";
  titreRang.append(h, badgeStatutComposition(comp.status));
  // Une variante dont l'outil a changé le dit dès le titre, en toutes lettres.
  const obsolete = pastilleObsolete(comp);
  if (obsolete) titreRang.appendChild(obsolete);
  head.appendChild(titreRang);
  head.appendChild(lead);

  const actionsRow = document.createElement("div");
  actionsRow.className = "agent-head-actions";
  const retour = document.createElement("button");
  retour.type = "button";
  retour.className = "ghost btn-sm";
  const ditRetour = document.createElement("span");
  ditRetour.textContent = "Compositions";
  retour.append(icone("fleche-gauche"), ditRetour);
  retour.title = "Revenir à la liste.";
  retour.addEventListener("click", () => actions.select("atelier", "compositions"));
  actionsRow.appendChild(retour);
  const lancer = document.createElement("button");
  lancer.type = "button";
  lancer.className = "primary btn-sm";
  lancer.textContent = "Lancer";
  // Le serveur refuserait de lancer une variante obsolète (409) : on ferme le
  // bouton et on dit quoi faire, plutôt que d'aller chercher un refus.
  const motifFerme = motifDuLancement(comp);
  if (motifFerme) {
    lancer.disabled = true;
    lancer.title = motifFerme;
  } else {
    lancer.addEventListener("click", () => actions.runComposition(comp));
  }
  const bascule = document.createElement("button");
  bascule.type = "button";
  bascule.className = "ghost btn-sm";
  bascule.textContent = comp.status === "production" ? "Désactiver" : "Activer";
  bascule.addEventListener("click", () => actions.toggleComposition(comp));
  const del = document.createElement("button");
  del.type = "button";
  del.className = "ghost btn-sm agent-profile-del";
  del.textContent = "Supprimer";
  del.addEventListener("click", () => actions.deleteComposition(comp));
  const modifier = document.createElement("button");
  modifier.type = "button";
  modifier.className = "ghost btn-sm";
  modifier.textContent = "Modifier";
  modifier.title = "Corriger les étapes, sans changer son état.";
  modifier.addEventListener("click", () => actions.editerComposition(comp));
  const dupliquer = document.createElement("button");
  dupliquer.type = "button";
  dupliquer.className = "ghost btn-sm";
  dupliquer.textContent = "Dupliquer";
  dupliquer.title = "Repartir de celle-ci sans y toucher.";
  dupliquer.addEventListener("click", () => actions.dupliquerComposition(comp));
  actionsRow.appendChild(lancer);
  actionsRow.appendChild(modifier);
  actionsRow.appendChild(dupliquer);
  actionsRow.appendChild(bascule);
  actionsRow.appendChild(del);
  head.appendChild(actionsRow);
  body.appendChild(head);

  const avertissement = bandeauObsolete(comp, {
    onReconfirmer: (c) => actions.reconfirmerLaSource?.(c),
    reconfirmation: state.reconfirmation,
  });
  if (avertissement) body.appendChild(avertissement);
  const parametres = construireFicheVariante(comp);
  if (parametres) body.appendChild(parametres);

  renderDerniereExecution(state, comp, body, actions);
  body.appendChild(construireZoneExecutions(state, actions));

  const def = comp.definition || comp;
  const entrees = Object.keys(def.input_schema?.properties || {});

  const infos = document.createElement("section");
  infos.className = "agent-section";
  infos.innerHTML = `<h3 class="connectors-sub">Ce qu'elle reçoit</h3>`;
  const ul = document.createElement("ul");
  ul.className = "agent-kv";
  const kv = (k, v) => {
    const li = document.createElement("li");
    const cle = document.createElement("span");
    cle.className = "agent-kv-k";
    cle.textContent = k;
    const valeur = document.createElement("span");
    valeur.className = "agent-kv-v";
    valeur.textContent = v;
    li.append(cle, valeur);
    ul.appendChild(li);
  };
  kv("Entrées", entrees.length ? entrees.join(", ") : "aucune");
  const ETATS = {
    production: "active — vos agents peuvent l’appeler",
    validated: "validée — vérifiée, pas encore ouverte à l’appel",
    tested: "validée — vérifiée, pas encore ouverte à l’appel",
    temporary: "brouillon — à essayer, puis à activer",
    draft: "brouillon — à essayer, puis à activer",
  };
  kv("État", ETATS[comp.status] || comp.status || "—");
  infos.appendChild(ul);
  // Le nom d'outil sous lequel les agents l'appellent : utile au débogage,
  // pas à la lecture.
  const technique = document.createElement("details");
  technique.className = "details-techniques";
  const resumeTech = document.createElement("summary");
  resumeTech.textContent = "Détails techniques";
  const code = document.createElement("p");
  code.className = "agent-section-hint";
  code.textContent = `Appelable comme ${comp.tool_name || "—"}`;
  technique.append(resumeTech, code);
  infos.appendChild(technique);
  body.appendChild(infos);

  const etapes = document.createElement("section");
  etapes.className = "agent-section";
  etapes.innerHTML = `<h3 class="connectors-sub">Étapes</h3>`;
  const liste = document.createElement("ol");
  liste.className = "composition-steps";
  // Dans la liste, `steps` est un compte ; le détail seul porte le tableau.
  const pas = Array.isArray(def.steps) ? def.steps : [];
  for (const st of pas) {
    const li = document.createElement("li");
    const titre = document.createElement("strong");
    titre.textContent = st.label || st.step_id || st.type;
    // Ce que fait l'étape, en clair ; le nom technique reste à côté, discret.
    const quoi = document.createElement("span");
    quoi.className = "composition-step-quoi";
    // Pour une variante, ni la phrase ni la liste ne reprennent ce que la fiche cache.
    const affiches = parametresAffiches(st.parameters, comp.variante);
    // Une étape sans outil (une pause, une boucle, une question) se dit par son genre, en français.
    quoi.textContent = st.tool ? libelleEtape({ name: `mcp__${st.tool}`, input: affiches }) : GENRES[genreDEtape(st)]?.titre || st.type;
    li.appendChild(titre);
    li.appendChild(quoi);
    if (st.tool) {
      const outil = document.createElement("span");
      outil.className = "composition-step-tool";
      outil.textContent = st.tool;
      li.appendChild(outil);
    }
    const params = affiches;
    if (Object.keys(params).length) {
      const pre = document.createElement("pre");
      pre.className = "composition-step-params";
      pre.textContent = Object.entries(params)
        .map(([k, v]) => `${k} = ${typeof v === "string" ? v : JSON.stringify(v)}`)
        .join(String.fromCharCode(10));
      li.appendChild(pre);
    }
    liste.appendChild(li);
  }
  if (!pas.length) {
    const li = document.createElement("li");
    li.className = "mcp-empty";
    li.textContent = Array.isArray(def.steps) ? "Aucune étape." : "Lecture des étapes…";
    liste.appendChild(li);
  }
  etapes.appendChild(liste);
  body.appendChild(etapes);
}

/** La page d'un profil d'outils : sa fiche, ou son formulaire. */
function renderPageProfil(state, actions) {
  const body = $("connectors-detail-body");
  if (!body) return;
  const ctl = actions.profils;
  const page = state.profilsOutils;
  const disponibles = connecteursDisponibles(state.mcpOverview?.catalog);
  const profil = ctl.profilSelectionne();

  // Une page en saisie n'est pas reconstruite par un rendu qui ne change rien :
  // le focus et le curseur du champ resteraient sinon sur un élément disparu.
  const outils = Array.isArray(state.toolsByService) && state.toolsByService.length ? state.toolsByService : null;
  const signature = [state.selectedConnectorId, page.edition ? "edition" : "fiche", page.erreur, page.travail, ctl.estActif(profil) ? 1 : 0, outils ? outils.length : 0].join("|");
  if (page.edition && body.dataset.profilSig === signature && body.querySelector(".profil-form")) return;
  body.dataset.profilSig = signature;
  body.innerHTML = "";

  if (page.edition) {
    body.appendChild(
      formulaireDeProfil({
        nouveau: !page.edition.id,
        valeurs: page.edition,
        disponibles,
        outils,
        erreur: page.erreur,
        travail: page.travail,
        actions: {
          changer: ctl.changer,
          basculer: ctl.basculer,
          basculerOutil: ctl.basculerOutil,
          autoriser: ctl.autoriser,
          reglerService: ctl.reglerService,
          enregistrer: ctl.enregistrer,
          annuler: ctl.annuler,
        },
      }),
    );
    return;
  }
  if (!profil) {
    const p = document.createElement("p");
    p.className = "empty-hint";
    p.textContent = "Ce profil n'existe plus.";
    body.appendChild(p);
    return;
  }
  body.appendChild(
    ficheDeProfil({
      profil,
      actif: ctl.estActif(profil),
      disponibles,
      outils,
      erreur: page.erreur,
      travail: page.travail,
      actions: { activer: ctl.activer, modifier: ctl.modifier, supprimer: ctl.supprimer },
    }),
  );
}

function renderHome(state, actions) {
  const body = $("connectors-detail-body");
  if (!body) return;
  body.innerHTML = "";

  const head = document.createElement("header");
  head.className = "agent-detail-head";
  const h = document.createElement("h2");
  h.className = "connectors-title";
  h.textContent = "Vue d’ensemble";
  const lead = document.createElement("p");
  lead.className = "connectors-lead";
  lead.textContent =
    "Les connecteurs branchés à ce pod fournissent leurs outils aux sessions Code et aux agents. Choisissez un connecteur dans la liste pour voir son détail.";
  const acts = document.createElement("div");
  acts.className = "agent-head-actions";
  const add = document.createElement("button");
  add.type = "button";
  add.className = "primary btn-sm";
  add.textContent = "+ Ajouter un connecteur";
  add.addEventListener("click", () => actions.openNew());
  acts.appendChild(add);
  head.appendChild(h);
  head.appendChild(lead);
  head.appendChild(acts);
  body.appendChild(head);

  // Vue transverse : ce qui demande une action, pas un doublon de la liste.
  const upstream = state.mcpOverview?.upstream || {};
  const cat = state.mcpOverview?.catalog;
  const tous = [
    ...(cat?.org || []).map((e) => ({ entry: e, kind: "org" })),
    ...(cat?.personal || []).map((e) => ({ entry: e, kind: "registry" })),
  ];
  const asurveiller = tous.filter(({ entry, kind }) => {
    const cls = dotClass(entry, upstreamKeyFor(entry, kind), upstream);
    return cls.includes("status-dot-err") || cls.includes("status-dot-off");
  });

  const sec = document.createElement("section");
  sec.className = "agent-section";
  sec.innerHTML = `<h3 class="connectors-sub">À surveiller</h3>`;
  const ul = document.createElement("ul");
  ul.className = "agent-queue";
  if (!tous.length) {
    const li = document.createElement("li");
    li.className = "mcp-empty";
    li.textContent = "Aucun connecteur branché — utilisez + pour en ajouter un.";
    ul.appendChild(li);
  } else if (!asurveiller.length) {
    const li = document.createElement("li");
    li.className = "mcp-empty";
    const n = tous.length;
    li.textContent = `Tout va bien — ${n} service${n > 1 ? "s" : ""} branché${n > 1 ? "s" : ""}, aucun en erreur.`;
    ul.appendChild(li);
  } else {
    for (const { entry, kind } of asurveiller) {
      const key = upstreamKeyFor(entry, kind);
      const li = document.createElement("li");
      li.className = "agent-queue-item";
      rendreActivable(li, () => actions.select(kind, entry.id));
      const main = document.createElement("div");
      main.className = "agent-queue-main";
      const titre = document.createElement("strong");
      titre.textContent = entry.name || entry.id;
      const sub = document.createElement("span");
      sub.className = "agent-queue-sub";
      sub.textContent = badgeLabel(entry, key, upstream);
      main.appendChild(titre);
      main.appendChild(sub);
      const dot = document.createElement("span");
      dot.className = dotClass(entry, key, upstream);
      li.appendChild(dot);
      li.appendChild(main);
      ul.appendChild(li);
    }
  }
  sec.appendChild(ul);
  body.appendChild(sec);

  renderClientsDistants(state, actions, body);
}

/**
 * Qui est branché sur cet Atelier depuis l'extérieur.
 *
 * S'enregistrer ne prouve rien et n'ouvre rien : c'est le consentement, sous
 * la clé, qui accorde. Mais sans cette liste rien ne montrait ce qui était
 * branché, et la seule sortie était de renouveler la clé — qui coupe tout le
 * reste avec.
 */
/**
 * Le délégué décide à la place de la personne : il se désigne en deux temps,
 * la conséquence dite, et se retire d'un geste.
 */
function ajouterLaDelegation(li, main, c, state, actions) {
  const bouton = (libelle, agir) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn-sm";
    b.textContent = libelle;
    b.addEventListener("click", agir);
    li.appendChild(b);
  };
  if (c.delegue) {
    bouton("Retirer la délégation", () => actions.deleguerClientDistant(c, false));
    return;
  }
  if (state.delegationAConfirmer !== c.client_id) {
    bouton("Laisser décider à ma place", () => actions.demanderDelegation(c.client_id));
    return;
  }
  const avis = document.createElement("p");
  avis.className = "agent-queue-sub";
  avis.textContent =
    "Ce client pourra répondre à toute demande à ma place et tout accorder, envois et lecture de secrets compris.";
  main.appendChild(avis);
  bouton("Confirmer la délégation", () => actions.deleguerClientDistant(c, true));
  bouton("Annuler", () => actions.demanderDelegation(""));
}

export function renderClientsDistants(state, actions, body) {
  const clients = state.clientsDistants || [];
  const sec = document.createElement("section");
  sec.className = "agent-section";
  sec.innerHTML = `<h3 class="connectors-sub">Clients distants</h3>`;

  const ul = document.createElement("ul");
  ul.className = "agent-queue";
  if (!clients.length) {
    const li = document.createElement("li");
    li.className = "mcp-empty";
    li.textContent =
      "Aucun client branché. Collez l’adresse de cet Atelier comme connecteur MCP : la page qui s’ouvre demande votre clé.";
    ul.appendChild(li);
  }
  for (const c of clients) {
    const li = document.createElement("li");
    li.className = "agent-queue-item";
    const main = document.createElement("div");
    main.className = "agent-queue-main";
    const titre = document.createElement("strong");
    titre.textContent = c.nom || c.client_id;
    const sub = document.createElement("span");
    sub.className = "agent-queue-sub";
    // L'accord et les jetons se disent séparément : un client accordé sans
    // jeton vivant n'est plus branché, il est seulement déjà connu.
    const etat = c.accorde ? "autorisé" : "enregistré, jamais autorisé";
    const jetons = c.jetons
      ? `${c.jetons} jeton${c.jetons > 1 ? "s" : ""} en cours`
      : "aucun jeton en cours";
    const delegation = c.delegue ? " · décide à ma place" : "";
    sub.textContent = `${etat} · ${jetons} · depuis le ${c.enregistre_le || "?"}${delegation}`;
    main.appendChild(titre);
    main.appendChild(sub);
    const dot = document.createElement("span");
    dot.className = c.jetons ? "status-dot status-dot-ok" : "status-dot status-dot-off";
    const couper = document.createElement("button");
    couper.type = "button";
    couper.className = "btn-sm";
    couper.textContent = "Débrancher";
    couper.addEventListener("click", () => actions.revoquerClientDistant(c));
    li.appendChild(dot);
    li.appendChild(main);
    li.appendChild(couper);
    ajouterLaDelegation(li, main, c, state, actions);
    ul.appendChild(li);
  }
  sec.appendChild(ul);
  body.appendChild(sec);
}

/** Panel « nouveau » — pleine page, meme archetype que la creation d'agent. */
function renderNew(state, actions) {
  const body = $("connectors-detail-body");
  if (!body) return;
  const a = state.ajoutConnecteur;
  // Un rendu qui ne change rien ne reconstruit pas le formulaire : le focus et le curseur
  // du champ en cours de saisie resteraient sinon sur un élément disparu.
  const signature = ["ajout", a.mode, a.erreur, state.mcpTravail || ""].join("|");
  if (body.dataset.ajoutSig === signature && body.querySelector(".ajout-connecteur")) return;
  body.dataset.ajoutSig = signature;
  body.innerHTML = "";
  body.appendChild(
    formulaireAjout({
      mode: a.mode,
      valeurs: a.valeurs,
      erreur: a.erreur,
      travail: state.mcpTravail || "",
      actions: {
        mode: (m) => actions.ajoutMode(m),
        changer: (c, v) => actions.ajoutChanger(c, v),
        ajouter: () => actions.ajouterGuide(),
        annuler: () => actions.cancelNew(),
      },
    }),
  );
}

/**
 * Fiche du service Compositions.
 *
 * Les autres services se contentent de dire ce qu'ils apportent : celui-ci
 * se gère. C'est ici qu'on voit ce qu'on a fabriqué, ce qui est réellement
 * appelable, et ce qui n'est encore qu'un brouillon.
 */
/**
 * Fiche « Accès aux outils ».
 *
 * Deux outils suffisent à se servir de tous les autres : c'est ce qui permet
 * de ne pas annoncer soixante-dix outils à un agent pour qu'il en emploie
 * deux. La fiche dit d'où vient ce qu'il trouvera.
 */
function renderFicheAcces(state) {
  const body = $("connectors-detail-body");
  if (!body) return;
  body.innerHTML = "";

  const meta = (state.toolsByService || []).find((x) => x.key === "meta:acces");
  const head = document.createElement("header");
  head.className = "agent-detail-head";
  const h = document.createElement("h2");
  h.className = "connectors-title";
  h.textContent = "Accès aux outils";
  const lead = document.createElement("p");
  lead.className = "connectors-lead";
  lead.textContent =
    "Chercher un outil parmi tous ceux du pod, puis l’appeler. Un agent qui dispose de ces deux outils atteint tout le reste sans qu’on lui annonce chaque outil un par un.";
  head.appendChild(h);
  head.appendChild(lead);
  body.appendChild(head);

  const sec = document.createElement("section");
  sec.className = "agent-section";
  const h3 = document.createElement("h3");
  h3.className = "connectors-sub";
  h3.textContent = "Les deux outils";
  sec.appendChild(h3);
  const ul = document.createElement("ul");
  ul.className = "agent-queue";
  for (const t of meta?.tools || []) {
    const li = document.createElement("li");
    li.className = "agent-queue-item";
    const main = document.createElement("div");
    main.className = "agent-queue-main";
    const nom = document.createElement("strong");
    nom.textContent = t.label || t.short || t.name;
    const sub = document.createElement("span");
    sub.className = "agent-queue-sub";
    sub.textContent = t.resume || t.description || "";
    main.appendChild(nom);
    if (sub.textContent) main.appendChild(sub);
    li.appendChild(main);
    ul.appendChild(li);
  }
  sec.appendChild(ul);
  body.appendChild(sec);

  const portee = document.createElement("section");
  portee.className = "agent-section";
  const h4 = document.createElement("h3");
  h4.className = "connectors-sub";
  h4.textContent = "Ce qu’ils atteignent";
  const p = document.createElement("p");
  p.className = "agent-section-hint";
  const total = (state.toolsByService || [])
    .filter((x) => String(x.key).startsWith("registry:"))
    .reduce((n, x) => n + (x.count || 0), 0);
  p.textContent = `Tous les connecteurs branchés à ce pod — ${total} outils aujourd’hui — sans avoir à les annoncer.`;
  portee.appendChild(h4);
  portee.appendChild(p);
  body.appendChild(portee);
}

function renderCompositionsService(state, actions) {
  const body = $("connectors-detail-body");
  if (!body) return;
  body.innerHTML = "";

  const liste = state.compositions || [];
  const head = document.createElement("header");
  head.className = "agent-detail-head";
  const h = document.createElement("h2");
  h.className = "connectors-title";
  h.textContent = "Compositions";
  const lead = document.createElement("p");
  lead.className = "connectors-lead";
  // Dire ce que c'est et quand s'en servir, sans jargon : le nom d'outil et
  // le reste vivent dans la fiche, sous « Détails techniques ».
  lead.textContent =
    "Une composition est un outil que vous fabriquez à partir de ceux de vos connecteurs : elle enchaîne plusieurs "
    + "actions, le résultat de l’une nourrissant la suivante, et vos agents l’appellent d’un seul geste. "
    + "Créez-en une quand vous refaites souvent la même suite d’actions.";
  head.appendChild(h);
  head.appendChild(lead);

  const actionsBar = document.createElement("div");
  actionsBar.className = "agent-head-actions";
  // Pas de « figer un outil » ici : spécialiser un outil se fait en
  // choisissant les outils d'un agent, là où l'on sait pour qui on le
  // spécialise. Le résultat vient s'ajouter à cette liste, mais l'endroit
  // où on le fabrique n'est pas celui-ci.
  const neuf = document.createElement("button");
  neuf.type = "button";
  neuf.className = "primary btn-sm";
  neuf.textContent = "Nouvelle composition";
  neuf.title = "Un enchaînement d’appels, où une étape nourrit la suivante.";
  neuf.addEventListener("click", () => actions.ouvrirBuilder?.());
  actionsBar.appendChild(neuf);
  head.appendChild(actionsBar);
  body.appendChild(head);

  const rangs = [
    ["production", "Actives", "Appelables comme un outil."],
    ["validated", "Validées", "Vérifiées, pas encore ouvertes à l’appel."],
    ["brouillon", "Brouillons", "Écrites, pas encore ouvertes à l’appel."],
  ];
  // Le moteur nomme « temporary » ce qu'un utilisateur appelle un brouillon.
  // Ne ranger que « draft » les rendait invisibles : elles existaient sans
  // apparaître nulle part.
  const rang = (c) =>
    c.status === "production" ? "production" : c.status === "validated" || c.status === "tested" ? "validated" : "brouillon";
  let vide = true;
  for (const [statut, titre, sous] of rangs) {
    const dedans = liste.filter((c) => rang(c) === statut);
    if (!dedans.length) continue;
    vide = false;
    const sec = document.createElement("section");
    sec.className = "agent-section";
    const h3 = document.createElement("h3");
    h3.className = "connectors-sub";
    h3.textContent = titre;
    const p = document.createElement("p");
    p.className = "agent-section-hint";
    p.textContent = sous;
    sec.appendChild(h3);
    sec.appendChild(p);
    const ul = document.createElement("ul");
    ul.className = "agent-queue";
    for (const c of dedans) {
      const li = document.createElement("li");
      li.className = "agent-queue-item composition-ligne";
      // Au clavier autant qu'à la souris : la ligne était sourde à Tab.
      rendreActivable(li, () => actions.selectComposition(c.id));
      const main = document.createElement("div");
      main.className = "agent-queue-main";
      const nom = document.createElement("strong");
      nom.textContent = c.name || c.id;
      const sub = document.createElement("span");
      sub.className = "agent-queue-sub";
      const n = c.steps ?? 0;
      sub.textContent =
        c.description ||
        (c.variant
          ? `variante de ${String(c.source_tool || "").split("__").pop()}`
          : `${n} étape${n > 1 ? "s" : ""}`);
      main.appendChild(nom);
      main.appendChild(sub);
      li.appendChild(main);
      li.appendChild(badgeStatutComposition(c.status));
      const peine = pastilleObsolete(c);
      if (peine) li.appendChild(peine);
      ul.appendChild(li);
    }
    sec.appendChild(ul);
    body.appendChild(sec);
  }

  if (vide) {
    const p = document.createElement("p");
    p.className = "connectors-lead";
    p.textContent =
      "Aucune composition. Figez les paramètres d’un outil pour en créer une, ou enchaînez plusieurs appels.";
    body.appendChild(p);
  }

  // Les exécutions de toutes les compositions : ce qui attend la personne, la file du GPU, l'historique filtrable.
  body.appendChild(construireZoneExecutions(state, actions));
}

function renderDetail(entry, kind, state, actions, choisirOnglet) {
  const body = $("connectors-detail-body");
  if (!body) return;
  body.innerHTML = "";

  const upstream = state.mcpOverview?.upstream || {};
  const key = upstreamKeyFor(entry, kind);

  const head = document.createElement("header");
  head.className = "agent-detail-head";
  const h = document.createElement("h2");
  h.className = "connectors-title";
  const famille = (state.toolsByService || []).find(
    (x) => String(x.key).split("#")[0] === key
  )?.group;
  const socle =
    famille === "Coordination et mémoire" ||
    famille === "Accès aux fichiers" ||
    famille === "Navigateur web";
  h.textContent = socle ? famille : entry.name || entry.id;
  const lead = document.createElement("p");
  lead.className = "connectors-lead";
  const decrit = (state.toolsByService || []).find(
    (x) => String(x.key).split("#")[0] === key
  );
  lead.textContent = socle
    ? famille === "Accès aux fichiers"
      ? "Ce que l’Atelier peut lire et écrire hors du dossier d’un projet."
      : famille === "Navigateur web"
        ? "Le navigateur de l’Atelier : un Chrome sans écran que chaque agent lance pour lui seul — lire une page, remplir un formulaire, suivre le réseau, prendre une capture."
        : "Ce qui relie les agents entre eux : messages, mémoire, suivi de projet."
    : decrit?.resume ||
      entry.description ||
      `${kind === "org" ? "Service plateforme" : "Connecteur personnel"}`;
  head.appendChild(h);
  head.appendChild(lead);

  const compteOutils =
    entry.tools ||
    (state.toolsByService || [])
      .filter((x) => String(x.key).split("#")[0] === key)
      .reduce((n, x) => n + (x.count || 0), 0);
  const badge = document.createElement("span");
  badge.className = badgeClass(entry, key, upstream);
  badge.textContent = badgeLabel(entry, key, upstream, compteOutils);
  head.appendChild(badge);
  const reserve = pastilleReserve(entry);
  if (reserve) head.appendChild(reserve);

  // Un connecteur du registre : l'essentiel en tête (activer ou non), le reste rangé en onglets.
  const registre = (kind === "registry" || entry.kind === "registry") && !socle;
  if (registre) {
    const toolbar = document.createElement("div");
    toolbar.className = "agent-head-actions";
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "ghost btn-sm";
    toggle.textContent = entry.enabled === false ? "Activer" : "Désactiver";
    toggle.addEventListener("click", () => actions.toggleMcp(entry.id, entry.enabled === false));
    toolbar.appendChild(toggle);
    head.appendChild(toolbar);
  }
  body.appendChild(head);

  const apercu = document.createDocumentFragment();
  const kvSec = document.createElement("section");
  kvSec.className = "agent-section";
  kvSec.innerHTML = `<h3 class="connectors-sub">Infos</h3>`;
  const ul = document.createElement("ul");
  ul.className = "agent-kv";
  const addKv = (k, v) => {
    const li = document.createElement("li");
    const cle = document.createElement("span");
    cle.className = "agent-kv-k";
    cle.textContent = k;
    const val = document.createElement("span");
    val.className = "agent-kv-v";
    val.textContent = v;
    li.append(cle, val);
    ul.appendChild(li);
  };
  addKv("Identifiant", entry.id || "—");
  addKv(
    "Transport",
    entry.runtime === "stdio" || entry.config?.command
      ? "stdio"
      : entry.transport || "—"
  );
  // Un serveur lancé par le client ne se compte pas tout seul : le nombre
  // vient alors du sondage, comme partout ailleurs dans l'application.
  const compte =
    entry.tools ||
    (state.toolsByService || [])
      .filter((x) => String(x.key).split("#")[0] === key)
      .reduce((n, x) => n + (x.count || 0), 0);
  addKv("Outils", String(compte || 0));
  if (famille === "Navigateur web") {
    // Tel que l'agent le reçoit : la même déclaration dans l'Atelier, VS Code,
    // le terminal et wikichat, un processus (et un Chrome) par conversation.
    addKv("Lancement", `${entry.config?.command || "atelier-chrome"} — un Chrome par conversation`);
    const li = document.createElement("li");
    const cleSurPod = document.createElement("span");
    cleSurPod.className = "agent-kv-k";
    cleSurPod.textContent = "Sur ce pod";
    const v = document.createElement("span");
    v.className = "agent-kv-v";
    v.textContent = "…";
    li.append(cleSurPod, v);
    ul.appendChild(li);
    chromeHealth().then((etat) => {
      if (!etat || etat.pret !== true) {
        v.textContent = `indisponible${etat?.raison ? ` : ${etat.raison}` : ""}`;
      } else {
        v.textContent = `prêt — ${etat.navigateurs ?? 0} Chrome ouvert(s) sur ${etat.maxNavigateurs ?? "?"} permis`;
      }
    });
  }
  kvSec.appendChild(ul);
  apercu.appendChild(kvSec);

  renderOutilsDuService(state, key, apercu);

  const comps = state.mcpOverview?.compositions || [];
  const showComps = isCompositionsService(entry) && comps.length;
  if (showComps) {
    const toolsSec = document.createElement("section");
    toolsSec.className = "agent-section";
    toolsSec.innerHTML = `<h3 class="connectors-sub">Compositions</h3>`;
    const tUl = document.createElement("ul");
    tUl.className = "agent-queue";
    for (const c of comps) {
      const li = document.createElement("li");
      li.className = "agent-queue-item";
      const main = document.createElement("div");
      main.className = "agent-queue-main";
      const title = document.createElement("strong");
      title.textContent = c.name || c.id;
      const sub = document.createElement("span");
      sub.className = "agent-queue-sub";
      sub.textContent = c.description || statutLisible(c.status);
      main.appendChild(title);
      if (sub.textContent) main.appendChild(sub);
      li.appendChild(main);
      const st = document.createElement("span");
      st.className = "mcp-badge mcp-badge-muted";
      st.textContent = statutLisible(c.status) || "composition";
      li.appendChild(st);
      tUl.appendChild(li);
    }
    toolsSec.appendChild(tUl);
    apercu.appendChild(toolsSec);
  }

  if (!registre) {
    body.appendChild(apercu);
    return;
  }
  const onglet = ongletConnecteur(state, entry.id);
  body.appendChild(
    construireOngletsDePage({
      etiquette: `Fiche de ${entry.name || entry.id}`,
      prefixe: "connecteur",
      actif: onglet,
      onglets: ONGLETS_CONNECTEUR.map((o) => ({
        ...o,
        compte: o.id === "panneau" ? lireLaDeclaration(entry?.config?.atelier).vues.length : 0,
      })),
      choisir: (id) => choisirOnglet?.(entry.id, id),
    }),
  );
  const gestes = {
    ...actions,
    supprimerConnecteur: (e) => {
      if (confirm(`Supprimer le connecteur « ${e.name || e.id} » ?`)) actions.deleteMcp(e.id);
    },
  };
  const corps = document.createElement("div");
  corps.id = "panneau-connecteur";
  corps.setAttribute("role", "tabpanel");
  corps.setAttribute("aria-labelledby", `onglet-connecteur-${onglet}`);
  if (onglet === "apercu") corps.appendChild(apercu);
  else if (onglet === "acces") corps.appendChild(construireAcces({ entry, actions: gestes }));
  else if (onglet === "reglages") {
    const autorisations = sectionDuConnecteur({
      service: entry.id,
      outils: outilsDuService({ id: entry.id, portee: kind === "org" ? "org" : "registry" }, state.toolsByService),
      reglages: state.autorisations?.reglages?.[entry.id] || {},
      lectures: state.autorisations?.lectures?.[entry.id] || [],
      regler: (outil, valeur) => actions.reglerAutorisation?.(entry.id, outil, valeur),
      rendreLibres: () => actions.rendreLibresLesLectures?.(entry.id),
    });
    corps.appendChild(construireReglages({ entry, actions: gestes, avantSupprimer: autorisations }));
  }
  else {
    corps.appendChild(
      construireSectionBureaux({
        entry,
        actions: {
          ajouterVue: (e) => actions.ajouterVue?.(e),
          modifierVue: (e, nom) => actions.modifierVue?.(e, nom),
          retirerVue: (e, nom) => actions.retirerVue?.(e, nom),
          declarerLEchange: (e) => actions.declarerLEchange?.(e),
          retirerLEchange: (e) => actions.retirerLEchange?.(e),
          avance: (e) => actions.modifierConnecteur?.(e),
        },
      }),
    );
  }
  body.appendChild(corps);
}

/**
 * @param {object} ctx
 */
export function createConnectorsView(ctx) {
  const { state, actions } = ctx;

  function renderPoolSummary() {
    const el = $("mcp-pool-summary");
    if (!el) return;
    // Joindre un service et lui demander ses outils prend du temps. Sans le
    // dire, on ne savait pas s'il était analysé ou simplement ignoré : on
    // l'annonce ici, où la zone est déjà lue à voix haute.
    const relance = $("btn-mcp-reprobe");
    const ajouter = $("btn-mcp-import");
    if (relance) relance.disabled = !!state.mcpTravail;
    if (ajouter) ajouter.disabled = !!state.mcpTravail;
    if (state.mcpTravail) {
      el.innerHTML = "";
      const p = document.createElement("p");
      p.className = "mcp-pool-travail";
      p.textContent = state.mcpTravail;
      el.appendChild(p);
      return;
    }
    const ov = state.mcpOverview;
    if (!ov?.pool_summary) {
      el.textContent = "";
      return;
    }
    const s = ov.pool_summary;
    el.innerHTML = "";
    const parts = [
      ["connecté", "connectés", s.connected, "ok"],
      ["stdio", "stdio", s.stdio_local, "stdio"],
      ["erreur", "erreurs", s.error, "err"],
      ["désactivé", "désactivés", s.disabled, "off"],
    ];
    for (const [un, plusieurs, n, cls] of parts) {
      if (!n) continue;
      const span = document.createElement("span");
      span.className = `pool-chip pool-chip-${cls}`;
      span.textContent = `${n} ${n > 1 ? plusieurs : un}`;
      el.appendChild(span);
    }
  }

  /**
   * Groupes de la liste latérale, dans la même taxonomie que la sélection
   * d'outils d'un agent : un service ne change pas de nature selon l'écran
   * où on le regarde.
   */
  const FAMILLES_SOCLE = [
    "Coordination et mémoire",
    "Accès aux fichiers",
    "Navigateur web",
  ];

  /** Nombre d'outils d'un service, toutes familles confondues. */
  function compteDe(cle) {
    return (state.toolsByService || [])
      .filter((x) => String(x.key).split("#")[0] === cle)
      .reduce((n, x) => n + (x.count || 0), 0);
  }

  /** Groupe d'un service, tel que l'agrégation des outils le classe. */
  function groupeDe(cle, defaut) {
    const trouve = (state.toolsByService || []).find(
      (s) => String(s.key).split("#")[0] === cle
    );
    return trouve?.group || defaut;
  }

  /** Ce qu'un service du socle apporte, dit en clair sous son nom. */
  function sousTitreSysteme(groupe, entry) {
    if (groupe === "Accès aux fichiers") {
      const chemins = (entry.config?.args || []).filter(
        (a) => typeof a === "string" && a.startsWith("/") && !a.endsWith(".js")
      );
      return chemins.length ? `ouvre ${chemins[0]}` : "accès aux dossiers";
    }
    if (groupe === "Navigateur web") {
      return "pages, formulaires, réseau, captures";
    }
    return "coordination, mémoire, agents";
  }

  /**
   * Compositions : un service au même rang que les autres.
   *
   * Ses outils ne viennent d'aucun serveur branché — ils sont fabriqués ici.
   * C'est ce qui lui vaut sa place dans la liste plutôt qu'un tiroir à part.
   */
  function renderServiceCompositions() {
    const li = document.createElement("li");
    const sel = state.selectedConnectorId === "atelier:compositions";
    li.className = "agent-card" + (sel ? " agent-card-selected" : "");
    rendreActivable(li, () => actions.select("atelier", "compositions"));

    const liste = state.compositions || [];
    const actives = liste.filter((c) => c.status === "production").length;

    const head = document.createElement("div");
    head.className = "agent-card-head";
    const titleRow = document.createElement("div");
    titleRow.className = "agent-card-title-row";
    const dot = document.createElement("span");
    dot.className = "status-dot " + (actives ? "status-dot-ok" : "status-dot-off");
    const name = document.createElement("strong");
    name.className = "agent-card-name";
    name.textContent = "Compositions";
    titleRow.appendChild(dot);
    titleRow.appendChild(name);
    const badge = document.createElement("span");
    badge.className = actives ? "mcp-badge mcp-badge-ok" : "mcp-badge mcp-badge-warn";
    badge.textContent = actives
      ? `${actives} outil${actives > 1 ? "s" : ""} actif${actives > 1 ? "s" : ""}`
      : "aucun outil actif";
    head.appendChild(titleRow);
    head.appendChild(badge);

    const meta = document.createElement("div");
    meta.className = "agent-card-meta";
    meta.textContent = liste.length
      ? `${liste.length} fabriquée${liste.length > 1 ? "s" : ""} ici`
      : "outils fabriqués ici";

    li.appendChild(head);
    li.appendChild(meta);
    return li;
  }

  /**
   * La passerelle de l'Atelier, vue depuis la liste.
   *
   * Elle porte la recherche d'outils et l'appel — ce par quoi un agent
   * atteint tout le reste sans qu'on lui annonce chaque outil. Elle n'est pas
   * dans le pool : elle ne se branche pas, elle est la maison.
   */
  function renderServiceAcces() {
    const li = document.createElement("li");
    const sel = state.selectedConnectorId === "atelier:acces";
    li.className = "agent-card" + (sel ? " agent-card-selected" : "");
    rendreActivable(li, () => actions.select("atelier", "acces"));

    const meta = (state.toolsByService || []).find((x) => x.key === "meta:acces");
    const head = document.createElement("div");
    head.className = "agent-card-head";
    const titleRow = document.createElement("div");
    titleRow.className = "agent-card-title-row";
    const dot = document.createElement("span");
    dot.className = "status-dot status-dot-ok";
    const name = document.createElement("strong");
    name.className = "agent-card-name";
    name.textContent = "Accès aux outils";
    titleRow.appendChild(dot);
    titleRow.appendChild(name);
    const badge = document.createElement("span");
    badge.className = "mcp-badge mcp-badge-ok";
    badge.textContent = `${meta?.count ?? 2} outils`;
    head.appendChild(titleRow);
    head.appendChild(badge);

    const sous = document.createElement("div");
    sous.className = "agent-card-meta";
    sous.textContent = "chercher un outil, l’appeler";

    li.appendChild(head);
    li.appendChild(sous);
    return li;
  }

  function renderGroupes() {
    const racine = $("connectors-groups");
    if (!racine) return;
    racine.innerHTML = "";

    const cat = state.mcpOverview?.catalog;
    const entrees = [
      ...(cat?.personal || []).map((e) => ({
        e,
        kind: "registry",
        groupe: groupeDe("registry:" + e.id, "Mes connecteurs"),
      })),
      ...(cat?.org || []).map((e) => ({
        e,
        kind: "org",
        groupe: groupeDe(e.id, "Plateforme"),
      })),
    ];

    const upstream = state.mcpOverview?.upstream || {};
    const bloc = (titre, remplir, { ouvert = true, surBascule } = {}) => {
      const d = document.createElement("details");
      d.className = "conn-group";
      d.open = ouvert;
      if (surBascule) d.addEventListener("toggle", () => surBascule(d.open));
      const sum = document.createElement("summary");
      sum.className = "connectors-sub";
      sum.textContent = titre;
      d.appendChild(sum);
      const ul = document.createElement("ul");
      ul.className = "mcp-list agent-list";
      remplir(ul);
      d.appendChild(ul);
      racine.appendChild(d);
    };

    // Ce que la personne a branché d'abord : c'est ce qu'elle vient régler. Le socle de l'Atelier, qui ne demande
    // presque jamais d'attention, passe en dernier et se replie.
    for (const groupe of ["Mes connecteurs", "Plateforme"]) {
      const dedans = entrees.filter((x) => x.groupe === groupe);
      if (!dedans.length) {
        if (groupe !== "Mes connecteurs") continue;
        bloc(groupe, (ul) => {
          const li = document.createElement("li");
          li.className = "mcp-empty";
          li.textContent = "Aucun — branchez un connecteur pour l’ajouter.";
          ul.appendChild(li);
        });
        continue;
      }
      bloc(groupe, (ul) => {
        for (const { e, kind } of dedans) {
          ul.appendChild(
            renderSidebarItem(e, {
              kind,
              selectedId: state.selectedConnectorId,
              upstream,
              actions,
              compte: compteDe(kind === "registry" ? "registry:" + e.id : e.id),
            })
          );
        }
      });
    }

    // Les outils qu'on fabrique soi-même, par opposition à ceux qu'un
    // service fournit. La liste s'en tient aux services : les compositions
    // se lisent dans la page du service, où elles sont rangées par état.
    bloc("Créer ses outils", (ul) => {
      ul.appendChild(renderServiceCompositions());
    });

    // Les profils d'outils : ce que la passerelle propose à ses clients.
    bloc("Profils d’outils", (ul) => {
      const p = state.mcpProfiles;
      if (!p) {
        const li = document.createElement("li");
        li.className = "mcp-empty";
        li.textContent = state.profilsOutils?.indisponible || "Lecture des profils…";
        ul.appendChild(li);
        return;
      }
      for (const profil of [...(p.org || []), ...(p.custom || [])]) {
        ul.appendChild(
          ligneDeProfil({
            profil,
            actif: actions.profils.estActif(profil),
            selectionne: state.selectedConnectorId === cleDeProfil(profil.kind, profil.id),
            onSelect: () => actions.profils.selectionner(profil),
          }),
        );
      }
      ul.appendChild(
        ligneNouveauProfil({
          selectionne: state.selectedConnectorId === CLE_NOUVEAU_PROFIL,
          onSelect: () => actions.profils.nouveau(),
        }),
      );
    });


    // Le socle : coordination, fichiers, navigateur. On les
    // nomme par leur fonction — « wikichat » ne dit rien de ce qu'on y
    // trouve, et l'identité technique se lit dans la fiche.
    const systeme = entrees.filter((x) => FAMILLES_SOCLE.includes(x.groupe));
    const socleChoisi =
      state.selectedConnectorId === "atelier:acces" ||
      systeme.some(({ e, kind }) => state.selectedConnectorId === `${kind}:${e.id}`);
    bloc("Connecteurs de l’Atelier", (ul) => {
      for (const groupe of FAMILLES_SOCLE) {
        for (const { e, kind } of systeme.filter((x) => x.groupe === groupe)) {
          ul.appendChild(
            renderSidebarItem(e, {
              kind,
              selectedId: state.selectedConnectorId,
              upstream,
              actions,
              titre: groupe,
              sous: sousTitreSysteme(groupe, e),
              compte: compteDe(kind === "registry" ? "registry:" + e.id : e.id),
            })
          );
        }
      }
      ul.appendChild(renderServiceAcces());
    }, {
      // Le socle se replie : il ne demande presque jamais d'attention. Il reste ouvert si on y est, ou si on l'a ouvert.
      ouvert: socleChoisi || state.socleOuvert === true,
      surBascule: (ouvert) => {
        state.socleOuvert = ouvert;
      },
    });
  }

  function findSelected() {
    const raw = state.selectedConnectorId || "";
    const [kind, ...rest] = raw.split(":");
    const id = rest.join(":");
    if (!kind || !id) return null;
    const cat = state.mcpOverview?.catalog;
    const list = kind === "org" ? cat?.org : cat?.personal;
    const entry = (list || []).find((e) => e.id === id);
    return entry ? { entry, kind } : null;
  }

  function renderMcp() {
    renderPoolSummary();
    renderGroupes();

    // Une composition sélectionnée prend le panneau : c'est aussi un objet
    // du pool, avec son détail et ses actions.
    if (state.selectedCompositionId) {
      const comp = (state.compositions || []).find(
        (c) => c.id === state.selectedCompositionId
      );
      if (comp) {
        renderCompositionDetail(state.compositionDetail || comp, state, actions);
        return;
      }
    }

    if (state.connectorPanel === "composer") {
      renderCompositionBuilder(state, actions);
      return;
    }

    if (String(state.selectedConnectorId || "").startsWith("profil:")) {
      renderPageProfil(state, actions);
      return;
    }

    if (state.selectedConnectorId === "atelier:acces") {
      renderFicheAcces(state);
      return;
    }

    if (state.selectedConnectorId === "atelier:compositions") {
      renderCompositionsService(state, actions);
      return;
    }

    const sel = findSelected();
    if (state.connectorPanel === "new") {
      renderNew(state, actions);
    } else if (!sel) {
      renderHome(state, actions);
    } else {
      renderDetail(sel.entry, sel.kind, state, actions, (id, onglet) => {
        state.connecteurOnglet = { de: id, onglet };
        renderMcp();
      });
    }
  }

  return { renderMcp };
}
