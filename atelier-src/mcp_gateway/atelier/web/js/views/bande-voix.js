/**
 * La bande de voix : elle prend la place de la zone de saisie pendant qu'on parle à un Assistant.
 *
 * Elle dit où en est l'échange, montre la phrase que la personne est en train de dire, et porte les
 * gestes. La réponse de l'agent s'écrit dans le fil, jamais ici. Ce module ne fait que montrer :
 * `controllers/voix.js` décide.
 */

import { icone } from "../ui/icones.js";

/** Tenir plus longtemps que cela, c'est parler ; plus court, c'est appuyer. */
const APPUI_BREF_MS = 300;
const DOUBLE_CLIC_MS = 400;

/** Par code de fin (`voix/liaison.js`) : ce qui s'est passé, ce qu'on peut faire, le geste. */
const FINS = {
  refuse: ["Le micro est bloqué.", "Autorisez-le dans votre navigateur, à côté de l’adresse du site.", "Réessayer"],
  sans_micro: ["Le micro ne répond pas.", "Vérifiez qu’il est branché et qu’aucune autre application ne s’en sert.", "Réessayer"],
  occupee: ["La voix est déjà utilisée ailleurs.", "Terminez l’autre conversation, puis réessayez.", "Réessayer"],
  remplacee: ["La voix est ouverte ailleurs.", "Réessayez pour la reprendre ici.", "Réessayer"],
  indisponible: ["La voix est indisponible.", "La conversation continue par écrit.", "Réessayer"],
  coupee: ["La voix est coupée.", "La conversation continue par écrit.", "Reprendre la voix"],
};

const accordAMontrer = ({ outil }) =>
  outil === "AskUserQuestion"
    ? ["Votre réponse se donne à l’écran", "Répondez à la question juste au-dessus."]
    : ["Votre accord se donne à l’écran", "Touchez « Autoriser » ou « Refuser » juste au-dessus."];

/**
 * Ce que dit la bande. La phrase vient en trois morceaux : celui du milieu ne vaut que là où il y a
 * un clavier, et se cache sur téléphone.
 *
 * @param {{ etat: string, etape: string, accord: { outil: string } | null, dit: string, coupe: boolean }} vue
 * @returns {{ genre: string, icone: string, titre: string, phrase: string[] }}
 */
export function ceQueDitLaBande({ etat, etape, accord, dit, coupe }) {
  const entendu = dit ? [`« ${dit.replace(/[.…]+$/, "")}… »`] : null;
  if (etat === "prepare") {
    return {
      genre: "attend",
      icone: "points",
      titre: "La voix se prépare",
      phrase: ["Quelques secondes. Vous pourrez parler juste après."],
    };
  }
  if (accord) {
    const [titre, phrase] = accordAMontrer(accord);
    return { genre: "accord", icone: "bouclier", titre, phrase: [phrase] };
  }
  if (etat === "reflechit") {
    return { genre: "attend", icone: "points", titre: "Je réfléchis", phrase: entendu || [etape || "La réponse arrive."] };
  }
  if (etat === "parle") {
    return {
      genre: "parle",
      icone: "onde",
      titre: "Je parle",
      phrase: entendu || ["Parlez pour m’interrompre", ", ou touchez Échap", "."],
    };
  }
  if (coupe) {
    return {
      genre: "attend",
      icone: "micro-coupe",
      titre: "Le micro est coupé",
      phrase: ["Maintenez ", "la barre d’espace ou ", "le bouton du micro pour parler."],
    };
  }
  return { genre: "ecoute", icone: "micro", titre: "Je vous écoute", phrase: entendu || ["Parlez quand vous voulez."] };
}

function el(balise, classe, ...contenu) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  n.append(...contenu);
  return n;
}

function bouton(nomIcone, libelle, agir, classe = "") {
  const b = el("button", `bouton-voix ${classe}`.trim(), ...(nomIcone ? [icone(nomIcone)] : []), el("span", "", libelle));
  b.type = "button";
  if (agir) b.addEventListener("click", agir);
  return b;
}

/** Écrit seulement ce qui change : un lecteur d'écran redirait tout le reste. */
function ecrire(noeud, texte) {
  if (noeud.textContent !== texte) noeud.textContent = texte;
}

/**
 * @param {HTMLElement} racine la section vide de la page
 * @param {{ micro: (actif: boolean) => void, tenir: (actif: boolean) => void, taire: () => void,
 *   arreter: () => void, terminer: () => void, volume: (v: number) => void }} actions
 */
export function creerBandeVoix(racine, actions) {
  const pastille = el("span", "bande-voix-pastille");
  const titre = el("div", "bande-voix-etat");
  titre.setAttribute("role", "status");
  const phrase = el("div", "bande-voix-phrase");
  const micro = boutonDuMicro(actions);
  const taire = bouton("muet", "Le faire taire", actions.taire, "bouton-voix-taire");
  const curseur = el("input");
  Object.assign(curseur, { type: "range", min: "0", max: "100", step: "5" });
  curseur.setAttribute("aria-label", "Volume de la voix");
  curseur.addEventListener("input", () => actions.volume(Number(curseur.value) / 100));
  const arreter = bouton("", "Arrêter le travail", actions.arreter, "bouton-voix-arreter");
  const terminer = bouton("croix", "Terminer", actions.terminer, "bouton-voix-principal");

  racine.replaceChildren(
    el("div", "bande-voix-haut", pastille, el("div", "", titre, phrase)),
    el(
      "div",
      "bande-voix-bas",
      micro.noeud,
      taire,
      el("label", "bande-voix-volume", icone("son"), el("span", "cache-tel", "Volume"), curseur),
      el("div", "bande-voix-fin", arreter, terminer),
    ),
  );

  const cacher = (b, oui) => {
    if (oui && document.activeElement === b) micro.focaliser();
    b.hidden = oui;
  };

  let montre = "";
  return {
    /** @param {object} vue celle de `ceQueDitLaBande`, plus `arret` (« », « possible » ou « demande ») et `volume` */
    montrer(vue) {
      const dite = ceQueDitLaBande(vue);
      if (pastille.dataset.genre !== dite.genre || pastille.dataset.icone !== dite.icone) {
        Object.assign(pastille.dataset, { genre: dite.genre, icone: dite.icone });
        pastille.replaceChildren(icone(dite.icone));
      }
      ecrire(titre, dite.titre);
      const cle = dite.phrase.join("|");
      if (cle !== montre) {
        montre = cle;
        phrase.replaceChildren(...dite.phrase.map((morceau, n) => el("span", n === 1 ? "cache-tel" : "", morceau)));
      }
      micro.montrer(vue.coupe);
      cacher(taire, vue.etat !== "parle");
      cacher(arreter, !vue.arret);
      ecrire(arreter.querySelector("span"), vue.arret === "demande" ? "Arrêt…" : "Arrêter le travail");
      curseur.value = String(Math.round(vue.volume * 100));
    },
    /** La bande vient de s'ouvrir. */
    accueillir() {
      laisserPasserLeDoubleClic(racine, "bande-voix-arrive");
      micro.oublierLAppui();
      micro.focaliser();
    },
  };
}

/** « Couper le micro » ; coupé, un appui bref le rouvre, et le tenir fait parler le temps qu'on le tient. */
function boutonDuMicro(actions) {
  const noeud = bouton("micro", "");
  noeud.classList.add("bouton-voix-micro");
  let coupe = null;
  let appui = 0; // quand on a commencé à le tenir
  let clicVu = false; // l'appui a déjà eu son effet : le clic qui le suit n'en a plus

  const appuyer = () => {
    clicVu = coupe;
    if (!coupe || appui) return;
    appui = Date.now();
    actions.tenir(true);
  };
  const relacher = () => {
    if (!appui) return;
    const bref = Date.now() - appui < APPUI_BREF_MS;
    appui = 0;
    if (bref) actions.micro(true);
    else actions.tenir(false);
  };
  noeud.addEventListener("pointerdown", (e) => {
    if (e.button) return;
    noeud.setPointerCapture?.(e.pointerId);
    appuyer();
  });
  noeud.addEventListener("pointerup", relacher);
  noeud.addEventListener("pointercancel", relacher);
  noeud.addEventListener("keydown", (e) => {
    if (e.key !== " " || (!coupe && !appui)) return;
    e.preventDefault();
    appuyer();
  });
  noeud.addEventListener("keyup", (e) => {
    if (e.key !== " " || !appui) return;
    e.preventDefault();
    relacher();
  });
  noeud.addEventListener("click", (e) => {
    const deja = clicVu && e.detail !== 0; // zéro : le clavier
    clicVu = false;
    if (!deja) actions.micro(coupe);
  });

  return {
    noeud,
    focaliser: () => noeud.focus({ preventScroll: true }),
    /** L'échange d'avant a pu se fermer pendant qu'on tenait le bouton. */
    oublierLAppui() {
      appui = 0;
      clicVu = false;
    },
    montrer(estCoupe) {
      if (estCoupe === coupe) return;
      coupe = estCoupe;
      if (coupe) appui = 0; // relâché d'ailleurs : la fenêtre a perdu la main
      noeud.classList.toggle("bouton-voix-actif", coupe);
      noeud.setAttribute("aria-label", coupe ? "Micro coupé : le rouvrir" : "Couper le micro");
      const mots = coupe ? [el("span", "", "Micro coupé")] : [el("span", "cache-tel", "Couper le "), el("span", "mot-micro", "micro")];
      noeud.replaceChildren(icone(coupe ? "micro-coupe" : "micro"), el("span", "", ...mots));
    },
  };
}

/**
 * Des boutons viennent de prendre la place d'autres : le second clic d'un double clic y tomberait. La classe les
 * rend sourds au pointeur le temps qu'il passe (`css/voix.css`) ; le clavier reste libre.
 */
export function laisserPasserLeDoubleClic(racine, classe) {
  racine.classList.add(classe);
  setTimeout(() => racine.classList.remove(classe), DOUBLE_CLIC_MS);
}

/** Pourquoi la voix s'est arrêtée, au-dessus de la zone de saisie. `fin` nulle : plus rien à dire. */
export function montrerLaFin(racine, fin, reprendre) {
  if (!fin) {
    racine.replaceChildren();
    return;
  }
  const [titre, suite, geste] = FINS[fin.code] || FINS.coupee;
  racine.replaceChildren(
    el(
      "div",
      "alerte-voix",
      el("span", "", el("b", "", titre), ` ${fin.phrase || suite}`),
      bouton("", geste, reprendre),
    ),
  );
}
