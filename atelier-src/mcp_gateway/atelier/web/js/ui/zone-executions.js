/**
 * La zone « Exécutions » : le bandeau de ce qui attend la personne, les filtres
 * de la vue d'ensemble, la file du GPU, la liste, et l'état de la veille.
 *
 * La zone se redessine en place, à chaque lecture qui change quelque chose : un
 * redessin de l'écran entier arracherait le focus d'un champ en cours de frappe
 * et ferait perdre sa place à la personne qui lit. Ce module donne donc aussi
 * de quoi mémoriser ce qui a le focus avant, et le rendre après.
 */

import { attendLaPersonne, dureeLisible, renderExecutions, resumeDeLaPause, STATUTS_EXECUTION } from "./executions.js";
import { carteDePause, compteARebours } from "./cartes-de-pause.js";
import { panneauDuGpu } from "./file-du-gpu.js";

export const ID_ZONE = "zone-executions";
export const ID_VEILLE = "veille-executions";

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte !== undefined) n.textContent = texte;
  return n;
}

const deux = (n) => String(n).padStart(2, "0");

/** L'heure d'un instant, dans le fuseau de la personne : « 14:03:12 ». */
export function heureDe(ms) {
  const d = new Date(ms);
  return `${deux(d.getHours())}:${deux(d.getMinutes())}:${deux(d.getSeconds())}`;
}

// ── L'état de la veille ───────────────────────────────────────────────────

/** Ce que la veille dit d'elle-même, en une phrase. */
export function libelleDeLaVeille(veille) {
  if (veille?.erreur && veille.depuis) {
    return `Lecture impossible depuis ${heureDe(veille.depuis)} — nouvel essai dans ${veille.delai_s} s`;
  }
  if (veille?.lue_a) return `À jour à ${heureDe(veille.lue_a)}`;
  return "Lecture des exécutions…";
}

/**
 * Écrit l'état de la veille dans son élément, sans le remplacer : c'est une
 * zone annoncée aux lecteurs d'écran, qu'on ne veut pas recréer.
 *
 * L'heure d'une lecture réussie est cachée aux lecteurs d'écran : elle change
 * à chaque lecture, et l'annoncer toutes les quatre secondes serait un
 * bavardage. Un échec, lui, est dit en entier.
 */
export function ecrireLEtatDeLaVeille(racine, veille) {
  const p = racine.getElementById
    ? racine.getElementById(ID_VEILLE)
    : [...racine.querySelectorAll("p")].find((n) => n.id === ID_VEILLE);
  if (!p) return false;
  const enErreur = !!(veille?.erreur && veille.depuis);
  p.classList.toggle("veille-erreur", enErreur);
  p.textContent = "";
  if (!enErreur && veille?.lue_a) {
    p.append("À jour à ");
    const heure = el("span", "veille-heure", heureDe(veille.lue_a));
    heure.setAttribute("aria-hidden", "true");
    p.appendChild(heure);
  } else {
    p.textContent = libelleDeLaVeille(veille);
  }
  return true;
}

/** Les comptes à rebours affichés, remis à l'heure : une fois par seconde, sans rien redessiner. */
export function majCompteursARebours(racine, maintenant = Date.now()) {
  for (const n of racine.querySelectorAll(".compte-a-rebours")) {
    const texte = compteARebours(n.dataset.echeance, maintenant);
    if (texte && n.textContent !== texte) n.textContent = texte;
  }
  // Le temps écoulé d'une exécution en cours avance de la même façon.
  for (const n of racine.querySelectorAll(".compte-ecoule")) {
    const debut = Date.parse(n.dataset.depuis || "");
    if (Number.isNaN(debut)) continue;
    const texte = dureeLisible(Math.max(0, maintenant - debut));
    if (n.textContent !== texte) n.textContent = texte;
  }
}

// ── Le contenu ────────────────────────────────────────────────────────────

function bandeauARepondre(runs, state, actions) {
  const attente = (runs || []).filter((r) => attendLaPersonne(r) && !state.pauseAcquittees?.[r.id]);
  if (!attente.length) return null;
  const sec = el("section", "exec-a-repondre");
  sec.setAttribute("aria-label", "À vous de répondre");
  sec.appendChild(el("h4", "exec-a-repondre-titre", attente.length > 1 ? `À vous de répondre (${attente.length})` : "À vous de répondre"));
  const ul = el("ul", "agent-queue");
  for (const run of attente) {
    const li = el("li", "agent-queue-item exec-a-repondre-ligne");
    const main = el("div", "agent-queue-main");
    main.appendChild(el("strong", "", run.composition_name || run.composition_id || run.id));
    main.appendChild(el("span", "execution-attente", resumeDeLaPause(run.state?.suspension)));
    li.appendChild(main);
    const b = el("button", "primary btn-sm", "Répondre");
    b.type = "button";
    b.addEventListener("click", () => actions.ouvrirExecution(run.id, { basculer: false }));
    li.appendChild(b);
    ul.appendChild(li);
  }
  sec.appendChild(ul);
  return sec;
}

function champFiltre(libelle, id, options, valeur, quandChange) {
  const bloc = el("div", "field exec-filtre");
  const etiquette = el("label", "", libelle);
  etiquette.setAttribute("for", id);
  const select = el("select", "");
  select.id = id;
  for (const [v, t] of options) {
    const o = el("option", "", t);
    o.value = v;
    select.appendChild(o);
  }
  select.value = valeur || "";
  select.addEventListener("change", () => quandChange(select.value));
  bloc.append(etiquette, select);
  return bloc;
}

function filtres(state, actions) {
  const barre = el("div", "exec-filtres");
  barre.setAttribute("role", "group");
  barre.setAttribute("aria-label", "Filtrer les exécutions");
  const filtre = state.executionsFiltre || {};
  barre.appendChild(
    champFiltre(
      "Statut",
      "exec-filtre-statut",
      [["", "Tous les statuts"], ...Object.entries(STATUTS_EXECUTION)],
      filtre.status,
      (v) => actions.filtrerExecutions({ status: v })
    )
  );
  barre.appendChild(
    champFiltre(
      "Composition",
      "exec-filtre-composition",
      [["", "Toutes les compositions"], ...(state.compositions || []).map((c) => [c.id, c.name || c.id])],
      filtre.composition_id,
      (v) => actions.filtrerExecutions({ composition_id: v })
    )
  );
  return barre;
}

/** Le contenu de la zone, reconstruit tel que l'état le décrit. */
export function construireContenuDesExecutions(state, actions, options = {}) {
  const maintenant = options.maintenant ?? Date.now();
  const global = !state.selectedCompositionId;
  const runs = global ? state.executionsGlobales : state.compositionRuns;
  const contenu = el("div", "exec-contenu");

  const bandeau = bandeauARepondre(runs, state, actions);
  if (bandeau) contenu.appendChild(bandeau);

  if (global) {
    contenu.appendChild(filtres(state, actions));
    contenu.appendChild(panneauDuGpu(state.fileDuGpu || null, actions, { maintenant }));
  }

  const f = state.executionsFiltre || {};
  const filtree = global && (f.status || f.composition_id);
  contenu.appendChild(
    renderExecutions(
      {
        runs,
        ouvert: state.compositionRunOuvert,
        global,
        sansTitre: true,
        vide: filtree ? "Aucune exécution ne correspond à ces filtres." : undefined,
        carte: (run) =>
          carteDePause(run, {
            actions,
            saisies: state.pauseSaisies?.[run.id] || {},
            erreur: state.pauseErreurs?.[run.id] || "",
            envoi: !!state.pauseEnvoi?.[run.id],
            acquittee: !!state.pauseAcquittees?.[run.id],
            fileDuGpu: state.fileDuGpu || null,
            maintenant,
          }),
      },
      actions
    )
  );
  return contenu;
}

/** La zone entière : son titre, l'état de la veille, son contenu. */
export function construireZoneExecutions(state, actions, options = {}) {
  const zone = el("section", "agent-section composition-executions exec-zone");
  zone.id = ID_ZONE;
  zone.appendChild(el("h3", "connectors-sub", "Exécutions"));
  const veille = el("p", "agent-section-hint veille-executions");
  veille.id = ID_VEILLE;
  veille.setAttribute("role", "status");
  veille.setAttribute("aria-live", "polite");
  zone.appendChild(veille);
  ecrireLEtatDeLaVeille(zone, state.veilleExecutions);
  zone.appendChild(construireContenuDesExecutions(state, actions, options));
  return zone;
}

/** Remplace le contenu d'une zone par un contenu neuf, sans toucher au titre ni à l'état de la veille. */
export function remplacerLeContenu(zone, neuf) {
  const cible = Array.from(zone.children).find((c) => c.classList.contains("exec-contenu"));
  if (!cible) return false;
  cible.replaceChildren(...Array.from(neuf.children));
  return true;
}

// ── Le focus ──────────────────────────────────────────────────────────────

function elementActif() {
  return document.activeElement || document.actif || null;
}

function cheminDe(racine, noeud) {
  const chemin = [];
  for (let n = noeud; n && n !== racine; n = n.parentNode) {
    if (!n.parentNode) return null;
    chemin.unshift(Array.from(n.parentNode.children).indexOf(n));
  }
  return chemin;
}

/**
 * Ce qui a le focus dans la zone, avant un redessin : un champ de carte se
 * retrouve par sa clé, le reste (un bouton, un filtre) par sa place.
 */
export function memoriserLeFocus(zone) {
  const actif = elementActif();
  if (!actif || actif === zone || !zone.contains(actif)) return null;
  return {
    cle: actif.dataset?.cle || "",
    chemin: cheminDe(zone, actif),
    balise: actif.tagName,
    debut: actif.selectionStart,
    fin: actif.selectionEnd,
  };
}

/** Rend le focus (et la sélection) à l'élément qui l'avait, dans la zone redessinée. */
export function rendreLeFocus(zone, memo) {
  if (!memo) return false;
  let cible = null;
  if (memo.cle) {
    cible = [...zone.querySelectorAll(".pause-champ-saisie")].find((n) => n.dataset?.cle === memo.cle) || null;
  }
  if (!cible && memo.chemin) {
    let n = zone;
    for (const i of memo.chemin) {
      n = n && Array.from(n.children)[i];
      if (!n) break;
    }
    if (n && n !== zone && String(n.tagName).toLowerCase() === String(memo.balise).toLowerCase()) cible = n;
  }
  if (!cible) return false;
  cible.focus();
  if (Number.isFinite(memo.debut) && Number.isFinite(memo.fin)) {
    try {
      cible.selectionStart = memo.debut;
      cible.selectionEnd = memo.fin;
    } catch {
      /* un champ numérique n'a pas de sélection : le focus suffit */
    }
  }
  return true;
}
