/**
 * L'agent de la conversation, dans l'onglet « En cours » du panneau.
 *
 * Deux blocs, que `views/equipe.js` place autour de ce qui attend un accord :
 * `tete` (l'étape, la durée, « Arrêter ») et `suite` (le plan, les fichiers
 * écrits, les messages en attente). Tout vient de l'état de la page
 * (`ui/lecture-du-tour.js`) : rien n'est demandé au service.
 */

import { etapeEnCours } from "../ui/etapes.js";
import { tourDeLaConversation } from "../ui/etat-du-tour.js";
import { dernierTour, fichiersEcrits, planDuFil } from "../ui/lecture-du-tour.js";
import { planDeTravail } from "../ui/message-render.js";
import { reconcilier } from "../ui/reconcilier.js";
import { dureeHumaine } from "./lancements.js";

const RYTHME_MS = 1000;
const FICHIERS_EN_VUE = 8;

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

function ecrire(noeud, texte) {
  if (noeud.textContent !== texte) noeud.textContent = texte;
}

/** Un bouton qui attend la fin de son geste : un double clic n'agit qu'une fois. */
function bouton(texte, titre, action) {
  const b = el("button", "ghost panneau-btn", texte);
  b.type = "button";
  b.title = titre;
  b.setAttribute("aria-label", titre);
  b.addEventListener("click", async () => {
    if (b.disabled) return;
    b.disabled = true;
    try {
      await action();
    } finally {
      b.disabled = false;
    }
  });
  return b;
}

/** Un titre et son contenu ; absents quand il n'y a rien à dire. */
function section(contenu) {
  const bloc = el("section", "tour-section");
  const titre = el("h3", "equipe-titre");
  bloc.append(titre, contenu);
  return {
    bloc,
    dire(texte) {
      bloc.hidden = !texte;
      ecrire(titre, texte);
    },
  };
}

/** Une liste dont chaque ligne se construit une fois : le focus y survit. */
function liste(classe, cle, construire) {
  const noeud = el("ul", classe);
  const lignes = new Map();
  return {
    noeud,
    dire(elements) {
      const cles = elements.map(cle);
      for (const k of [...lignes.keys()]) if (!cles.includes(k)) lignes.delete(k);
      elements.forEach((e, i) => lignes.has(cles[i]) || lignes.set(cles[i], construire(e)));
      reconcilier(noeud, cles.map((k) => lignes.get(k)));
    },
  };
}

/**
 * @param {object} ctx
 * @param {object} ctx.state     l'état de l'application
 * @param {() => string} [ctx.projet]  le projet de la conversation
 * @param {{arreter: Function, retirer: Function, montrer: Function}} ctx.actions
 */
export function creerTour({
  state,
  projet = () => state.slug || "",
  actions,
  maintenant = () => Date.now(),
  planifier = (f, ms) => setTimeout(f, ms),
  annuler = (n) => clearTimeout(n),
}) {
  let visible = false;
  let minuterie = null;
  // Un message envoyé d'ici n'a pas encore d'heure : on compte depuis qu'on le voit.
  let vu = { cle: "", heure: "" };
  let lu = { messages: null };

  const tete = el("section", "tour-tete");
  const point = el("span", "status-dot");
  point.setAttribute("aria-hidden", "true");
  const etape = el("strong", "tour-etape");
  const sous = el("span", "tour-sous");
  const dit = el("div", "tour-dit");
  dit.append(etape, sous);
  const stop = bouton("Arrêter", "Arrêter l’agent", () => actions.arreter());
  tete.append(point, dit, stop);

  const corpsDuPlan = el("div", "tour-plan");
  const plan = section(corpsDuPlan);
  let planDessine = "";

  const ligneDeFichier = (f) => {
    const li = el("li", "tour-fichier");
    li.title = f.chemin;
    const noms = el("div", "tour-dit");
    noms.append(el("span", "tour-nom", f.nom), el("span", "tour-sous", f.dossier));
    li.append(noms);
    if (f.creation) li.append(bouton("Montrer", `Montrer ${f.creation}`, () => actions.montrer(f.creation)));
    return li;
  };
  const cleDuFichier = (f) => `${f.chemin}|${f.creation}`;
  const enVue = liste("tour-liste", cleDuFichier, ligneDeFichier);
  const autres = liste("tour-liste", cleDuFichier, ligneDeFichier);
  const reste = el("details", "tour-reste");
  const teteDuReste = el("summary", "tour-reste-tete");
  reste.append(teteDuReste, autres.noeud);
  const corpsDesFichiers = el("div");
  corpsDesFichiers.append(enVue.noeud, reste);
  const fichiers = section(corpsDesFichiers);

  const file = liste("tour-liste", (m) => m.id || m.texte, (m) => {
    const li = el("li", "tour-fichier");
    li.append(el("span", "tour-dit tour-message", m.texte));
    if (m.id) li.append(bouton("Retirer", "Retirer ce message", () => actions.retirer(m.id)));
    return li;
  });
  const attente = section(file.noeud);

  const suite = el("div", "tour-suite");
  suite.append(plan.bloc, fichiers.bloc, attente.bloc);

  // Pendant qu'un fil se charge, celui d'avant ne parle pas pour lui.
  const messages = () => (state.chargementFil ? [] : state.messages || []);
  const enCours = () => !!state.sessionId && tourDeLaConversation(state).enCours;
  const existe = () => !!state.sessionId && (enCours() || messages().some((m) => m.role !== "user"));

  /** Le fil est remplacé à chaque changement : le même tableau se lit une fois. */
  function lire() {
    const courants = messages();
    if (lu.messages !== courants || lu.projet !== projet()) {
      const tour = dernierTour(courants);
      lu = { messages: courants, projet: projet(), tour, plan: planDuFil(courants), fichiers: fichiersEcrits(tour.blocs, projet()) };
    }
    return lu;
  }

  function sousTitre(tour, travaille) {
    const outils = tour.blocs.filter((b) => b.type === "tool").length;
    const etapes = outils && `${outils} étape${outils > 1 ? "s" : ""}`;
    if (!travaille) {
      const duree = tour.commence && tour.fini && dureeHumaine(tour.commence, tour.fini);
      const bilan = [duree, etapes].filter(Boolean).join(" · ");
      return bilan && `Dernier tour : ${bilan}`;
    }
    const cle = `${state.sessionId}:${tour.debut}`;
    if (vu.cle !== cle) vu = { cle, heure: new Date(maintenant()).toISOString() };
    const duree = tour.debut >= 0 && `${dureeHumaine(tour.commence || vu.heure, "", maintenant())} depuis votre message`;
    return [duree, etapes].filter(Boolean).join(" · ");
  }

  function rendre() {
    const { tour, plan: taches, fichiers: ecrits } = lire();
    const travaille = enCours();
    const attend = travaille && tour.phase === "decision";
    point.className = `status-dot status-dot-${attend ? "warn" : travaille ? "busy" : tour.erreur ? "warn" : "off"}`;
    ecrire(etape, travaille ? etapeEnCours(tour.blocs, tour.phase) || "L’agent travaille…" : tour.erreur || "Au repos");
    ecrire(sous, sousTitre(tour, travaille));
    stop.hidden = !travaille;

    const faites = taches.filter((t) => t.status === "completed").length;
    plan.dire(taches.length ? `Plan · ${faites} sur ${taches.length}` : "");
    const cleDuPlan = JSON.stringify(taches);
    if (cleDuPlan !== planDessine) {
      planDessine = cleDuPlan;
      const dessin = planDeTravail({ todos: taches });
      corpsDuPlan.replaceChildren(...(dessin ? [dessin] : []));
    }

    fichiers.dire(ecrits.length ? "Fichiers écrits" : "");
    enVue.dire(ecrits.slice(0, FICHIERS_EN_VUE));
    const caches = ecrits.slice(FICHIERS_EN_VUE);
    autres.dire(caches);
    reste.hidden = !caches.length;
    ecrire(teteDuReste, caches.length > 1 ? `Voir les ${caches.length} autres` : caches.length ? "Voir l’autre fichier" : "");

    const enFile = state.enFile || [];
    attente.dire(enFile.length ? "En attente" : "");
    file.dire(enFile);
    rythmer();
  }

  /** Le temps n'avance à l'écran que si l'agent travaille et qu'on le regarde. */
  function rythmer() {
    if (minuterie !== null) annuler(minuterie);
    minuterie = null;
    if (visible && enCours()) {
      minuterie = planifier(() => {
        minuterie = null;
        rendre();
      }, RYTHME_MS);
    }
  }

  function montrer(oui) {
    visible = !!oui;
    if (visible) rendre();
    else rythmer();
  }

  /** Le fil a changé : ce qu'on regarde le dit du même pas, le reste attendra d'être vu. */
  function suivre() {
    if (visible) rendre();
  }

  rendre();
  return { tete, suite, rendre, montrer, suivre, existe, enCours };
}
