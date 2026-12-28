/**
 * L'Assistant d'un projet, dessiné : sa ligne dans une liste, son écran vide, la carte qui y mène.
 *
 * Il se nomme « Assistant » suivi du titre du projet ; son adresse wikichat est technique et ne
 * s'affiche jamais. Tout ce qui vient d'ailleurs (titre, résumé) est posé en `textContent`.
 */

import { sessionMetaLine } from "../state.js";
import { icone } from "./icones.js";

/** Le nom de sa ligne, en tête d'un projet. */
export const NOM_DE_LA_LIGNE = "Assistant du projet";
export const A_OUVRIR = "à ouvrir";

/** Par quoi commencer avec lui ; courts, à compléter. Rien ne part tout seul. */
export const DEPARTS_DE_L_ASSISTANT = Object.freeze([
  "Où en est le projet ?",
  "Qu’est-ce qui attend ma réponse ?",
  "Prépare un agent pour ",
]);

function el(balise, classe, texte) {
  const n = document.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = String(texte);
  return n;
}

/**
 * Une ligne de liste, du même dessin qu'une conversation.
 *
 * @param {object} p
 * @param {string} p.nom
 * @param {string} [p.nomEntier] — s'il diffère de ce qui s'affiche : dit au survol et au lecteur d'écran
 * @param {string} p.precision — son état, ou « à ouvrir »
 * @param {[string, string] | null} [p.ton] — la pastille (`ok`, `busy`…) et son mot ; sans elle, l'icône
 * @param {string} [p.sessionId] — sa conversation, s'il est ouvert
 * @param {string} [p.resume]
 * @param {boolean} [p.active]
 * @param {() => void} p.ouvrir
 * @param {{ libelle: string, montrer: (x: number, y: number) => void }} [p.menu]
 */
export function ligneDAssistant({ nom, nomEntier = "", precision, ton = null, sessionId = "", resume = "", active = false, ouvrir, menu }) {
  const li = el("li", "session-row ligne-assistant");
  const btn = el("button", "session-btn");
  btn.type = "button";
  if (sessionId) btn.dataset.session = sessionId;
  btn.classList.toggle("active", active);
  if (active) btn.setAttribute("aria-current", "true");
  const titre = el("span", "session-title-row");
  titre.append(icone("bulle", "ligne-assistant-icone"), el("span", "session-title", nom));
  if (ton) {
    const point = el("span", `status-dot status-dot-${ton[0]}`);
    point.title = ton[1];
    titre.appendChild(point);
  }
  btn.append(titre, el("span", "meta", precision));
  if (resume) btn.appendChild(el("span", "ligne-assistant-resume", resume));
  btn.title = [nomEntier || nom, precision, resume].filter(Boolean).join("\n");
  if (nomEntier) btn.setAttribute("aria-label", [nomEntier, precision, resume].filter(Boolean).join(", "));
  btn.addEventListener("click", ouvrir);
  li.appendChild(btn);
  if (menu) {
    const plus = el("button", "ghost session-menu-btn icon-btn");
    plus.type = "button";
    plus.appendChild(icone("points"));
    plus.title = menu.libelle;
    plus.setAttribute("aria-label", menu.libelle);
    plus.setAttribute("aria-haspopup", "menu");
    plus.addEventListener("click", (e) => {
      e.stopPropagation?.();
      const r = plus.getBoundingClientRect();
      menu.montrer(r.right, r.bottom);
    });
    btn.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      menu.montrer(e.clientX, e.clientY);
    });
    li.appendChild(plus);
  }
  return li;
}

/** Son fil avant le premier message : à qui l'on parle, et par quoi commencer. */
export function construireDepartDeLAssistant({ nom, remplir }) {
  const racine = el("section", "accueil");
  racine.setAttribute("aria-label", nom);
  racine.appendChild(el("h2", "accueil-titre", nom));
  racine.appendChild(
    el(
      "p",
      "accueil-aide",
      "Il suit ce projet et ses agents. Pour faire avancer le travail, il prépare un agent ; rien ne part sans votre « Oui ».",
    ),
  );
  const liste = el("div", "accueil-departs");
  liste.setAttribute("role", "group");
  liste.setAttribute("aria-label", "Départs possibles");
  for (const texte of DEPARTS_DE_L_ASSISTANT) {
    const b = el("button", "accueil-depart", texte.replace(/ $/, "…"));
    b.type = "button";
    b.addEventListener("click", () => remplir(texte));
    liste.appendChild(b);
  }
  racine.appendChild(liste);
  return racine;
}

/** Ce qu'il fait, sous son nom. Ouvert sans qu'on lui ait écrit, « jamais lancée » ne voudrait rien dire. */
export function precisionDeLAssistant(session) {
  if (!session) return A_OUVRIR;
  return session.state === "created" && !session.turns ? "aucun message" : sessionMetaLine(session);
}

/** Le résumé du projet, ou rien : « sans résumé » n'apprend rien à qui lit la ligne. */
export function resumeAMontrer(fiche) {
  const resume = String(fiche?.resume || "");
  return resume === "sans résumé" ? "" : resume;
}

/** Les fiches à proposer quand un Assistant a cherché dans le répertoire ; vide si la sortie n'en est pas une. */
export function fichesAProposer(donnees) {
  if (!donnees || typeof donnees !== "object" || !Array.isArray(donnees.fiches) || typeof donnees.a_preciser !== "boolean") return [];
  // Sans recherche, le répertoire rend tous les projets en bref : une liste, pas une réponse.
  const fiches = donnees.fiches.filter((f) => f && typeof f.projet === "string" && f.projet && typeof f.nom === "string" && f.nom);
  return donnees.a_preciser ? fiches : fiches.slice(0, 1);
}

/** La carte du fil : un bouton par Assistant trouvé. Il annonce (`atelier:ouvrir-assistant`) ; la page ouvre. */
export function carteDuRepertoire(donnees) {
  const fiches = fichesAProposer(donnees);
  if (!fiches.length) return null;
  const boite = el("div", "msg-carte carte-assistants");
  if (fiches.length > 1) boite.appendChild(el("p", "carte-assistants-question", "Lequel voulez-vous ?"));
  for (const f of fiches) {
    const ligne = el("div", "carte-assistant");
    const texte = el("div", "carte-assistant-texte");
    texte.appendChild(el("strong", "", f.nom));
    const resume = resumeAMontrer(f);
    if (resume) texte.appendChild(el("p", "", resume));
    const b = el("button", "ghost btn-sm", "Ouvrir");
    b.type = "button";
    b.setAttribute("aria-label", `Ouvrir ${f.nom}`);
    b.addEventListener("click", () =>
      b.dispatchEvent(new CustomEvent("atelier:ouvrir-assistant", { bubbles: true, detail: { projet: f.projet } })),
    );
    ligne.append(texte, b);
    boite.appendChild(ligne);
  }
  return boite;
}
