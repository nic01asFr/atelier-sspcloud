/**
 * « Ma mémoire » : ce que l'Atelier retient de vous, et de quoi le corriger (A-7).
 *
 * Quatre parties, lues par la commande `atelier_memoire` (wikichat tient la
 * mémoire, l'Atelier en est la porte) :
 *   - qui vous êtes, vos préférences, ce que l'Assistant a compris : rien n'y
 *     entre sans votre accord, donné dans « À valider » ;
 *   - les faits retenus d'office : extraits de vos conversations par le code
 *     (un projet créé, une création, un agent lancé, une décision), jamais
 *     par un modèle.
 * Chaque ligne dit d'où elle vient, et porte « Corriger » et « Oublier »
 * (commandes réservées à la personne : `atelier_memoire_corriger`,
 * `atelier_memoire_oublier`). Un fait oublié n'est plus réenregistré.
 *
 * Les mots suivent le lexique (decisions.md S2).
 */

import { dateHumaine } from "./gardiens.js";

export const PARTIES = [
  { type: "profil", titre: "Qui vous êtes", vide: "Rien encore. Ce que vous validez dans « À valider » apparaît ici." },
  { type: "preference", titre: "Vos préférences", vide: "Aucune préférence retenue." },
  { type: "interpretation", titre: "Ce que l’Assistant a compris", vide: "Rien de retenu." },
  { type: "fait", titre: "Faits retenus d’office", vide: "Aucun fait pour l’instant : ils arrivent quand une conversation se termine." },
];

/** D'où vient une ligne, en mots. */
export function origineLisible(el, maintenant) {
  const source = el?.source && typeof el.source === "object" ? el.source : {};
  const morceaux = [];
  if (el?.type === "fait" || el?.par === "code") morceaux.push("extrait par le code");
  else morceaux.push("validé par vous");
  if (source.projet) morceaux.push(`projet « ${source.projet} »`);
  if (source.conversation) morceaux.push(`conversation ${String(source.conversation).slice(0, 8)}`);
  const quand = el?.modifie_le || el?.cree_le;
  if (quand) morceaux.push(dateHumaine(quand, maintenant));
  if (Array.isArray(el?.historique) && el.historique.length) morceaux.push("corrigé");
  return morceaux.join(" · ");
}

/** Les parties où la personne peut écrire elle-même ce qu'elle veut qu'on retienne. */
export const PARTIES_A_ECRIRE = ["profil", "preference"];
export const LONGUEUR_MAX = 300;

/**
 * Une erreur de la mémoire, en mots : ni « wikichat » (le nom du service qui la tient),
 * ni un code brut seul.
 */
export function messageDeLaMemoire(brut) {
  const t = String(brut || "").trim();
  if (!t) return "";
  const code = /HTTP\s*(\d{3})/i.exec(t)?.[1];
  if (/wikichat/i.test(t) && code) {
    return `La mémoire ne répond pas pour l’instant (erreur ${code}). Réessayez dans un moment.`;
  }
  return t.replace(/wikichat/gi, "la mémoire");
}

function bouton(libelle, classe, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = classe;
  b.textContent = libelle;
  b.addEventListener("click", onClick);
  return b;
}

function ligne(el, m, actions, maintenant) {
  const li = document.createElement("li");
  li.className = "memoire-ligne";
  li.dataset.id = String(el.id || "");
  if (m.enEdition === el.id) {
    const champ = document.createElement("input");
    champ.type = "text";
    champ.className = "memoire-champ";
    champ.value = m.brouillon ?? String(el.texte || "");
    champ.setAttribute("aria-label", "Nouveau texte");
    champ.addEventListener("input", () => {
      m.brouillon = champ.value;
    });
    li.appendChild(champ);
    li.appendChild(bouton("Enregistrer", "btn-sm", () => actions.corriger(el.id, m.brouillon ?? champ.value)));
    li.appendChild(bouton("Annuler", "ghost btn-sm", () => actions.editer(null)));
    return li;
  }
  const texte = document.createElement("span");
  texte.className = "memoire-texte";
  texte.textContent = String(el.texte || "");
  const origine = document.createElement("span");
  origine.className = "memoire-origine";
  origine.textContent = origineLisible(el, maintenant);
  li.appendChild(texte);
  li.appendChild(origine);
  const gestes = document.createElement("span");
  gestes.className = "memoire-gestes";
  if (m.aOublier === el.id) {
    gestes.appendChild(bouton("Confirmer l’oubli", "danger btn-sm", () => actions.oublier(el.id)));
    gestes.appendChild(bouton("Garder", "ghost btn-sm", () => actions.demanderOubli(null)));
  } else {
    gestes.appendChild(bouton("Corriger", "ghost btn-sm", () => actions.editer(el.id)));
    gestes.appendChild(bouton("Oublier", "ghost btn-sm", () => actions.demanderOubli(el.id)));
  }
  li.appendChild(gestes);
  return li;
}

/** Écrire soi-même ce qu'on veut qu'on retienne : une ligne, 300 signes au plus. */
function formulaireAjout(m, actions, partie) {
  const form = document.createElement("form");
  form.className = "memoire-ajout";
  const etiquette = document.createElement("label");
  etiquette.setAttribute("for", "memoire-ajout-texte");
  etiquette.textContent = partie.type === "profil" ? "Ce qu'il faut savoir de vous" : "Une préférence à retenir";
  const champ = document.createElement("input");
  champ.type = "text";
  champ.id = "memoire-ajout-texte";
  champ.className = "memoire-champ";
  champ.maxLength = LONGUEUR_MAX;
  champ.value = m.ajout?.texte || "";
  champ.addEventListener("input", () => {
    m.ajout.texte = champ.value;
  });
  form.appendChild(etiquette);
  form.appendChild(champ);
  // Ouvert par un geste, le formulaire prend le focus une fois ; un rendu de plus ne le reprend pas.
  if (m.ajout?.focus) {
    m.ajout.focus = false;
    queueMicrotask(() => champ.focus());
  }
  const ok = document.createElement("button");
  ok.type = "submit";
  ok.className = "primary btn-sm";
  ok.textContent = "Retenir";
  form.appendChild(ok);
  form.appendChild(bouton("Annuler", "ghost btn-sm", () => actions.fermerAjout()));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    actions.ajouter(partie.type, m.ajout?.texte ?? champ.value);
  });
  return form;
}

/**
 * L'écran « Ma mémoire ». `actions` : `charger()`, `editer(id|null)`,
 * `corriger(id, texte)`, `demanderOubli(id|null)`, `oublier(id)`, `voirAValider()`.
 */
export function rendreMemoire(corps, state, actions, { maintenant } = {}) {
  const m = state.memoire || {};
  corps.innerHTML = "";

  const tete = document.createElement("header");
  tete.className = "agent-detail-head";
  const h = document.createElement("h2");
  h.className = "connectors-title";
  h.textContent = "Ma mémoire";
  const lead = document.createElement("p");
  lead.className = "connectors-lead";
  lead.textContent =
    "Ce que l’Atelier retient de vous. Rien n’y entre sans votre accord, sauf les faits tirés de vos conversations par le code. Vous pouvez tout corriger ou oublier.";
  tete.appendChild(h);
  tete.appendChild(lead);
  corps.appendChild(tete);

  if (m.erreur) {
    const p = document.createElement("p");
    p.className = "agent-form-error";
    p.setAttribute("role", "alert");
    p.textContent = messageDeLaMemoire(m.erreur);
    corps.appendChild(p);
    p.appendChild(document.createTextNode(" "));
    p.appendChild(bouton("Réessayer", "ghost btn-sm", () => actions.charger()));
  }
  if (!m.charge) {
    const p = document.createElement("p");
    p.className = "empty-hint";
    p.textContent = m.erreur ? "" : "Lecture de la mémoire…";
    if (p.textContent) corps.appendChild(p);
    return corps;
  }

  const donnees = m.donnees || {};
  const attente = Array.isArray(donnees.propositions_en_attente) ? donnees.propositions_en_attente : [];
  if (attente.length) {
    const encart = document.createElement("p");
    encart.className = "memoire-attente";
    encart.textContent = `${attente.length} proposition${attente.length > 1 ? "s" : ""} attend${attente.length > 1 ? "ent" : ""} votre accord. `;
    encart.appendChild(bouton("Voir dans « À valider »", "ghost btn-sm", () => actions.voirAValider()));
    corps.appendChild(encart);
  }

  const elements = Array.isArray(donnees.elements) ? donnees.elements : [];
  for (const partie of PARTIES) {
    const section = document.createElement("section");
    section.className = "memoire-partie";
    section.dataset.type = partie.type;
    const entete = document.createElement("div");
    entete.className = "memoire-partie-tete";
    const h3 = document.createElement("h3");
    h3.textContent = partie.titre;
    entete.appendChild(h3);
    if (actions.ajouter && PARTIES_A_ECRIRE.includes(partie.type) && m.ajout?.type !== partie.type) {
      entete.appendChild(bouton("Ajouter", "ghost btn-sm", () => actions.ouvrirAjout(partie.type)));
    }
    section.appendChild(entete);
    if (m.ajout?.type === partie.type) section.appendChild(formulaireAjout(m, actions, partie));
    const siens = elements.filter((e) => e.type === partie.type);
    if (!siens.length) {
      const p = document.createElement("p");
      p.className = "empty-hint";
      p.textContent = partie.vide;
      section.appendChild(p);
    } else {
      const ul = document.createElement("ul");
      ul.className = "memoire-liste";
      for (const el of siens) ul.appendChild(ligne(el, m, actions, maintenant));
      section.appendChild(ul);
    }
    corps.appendChild(section);
  }

  const pied = document.createElement("p");
  pied.className = "empty-hint";
  const fiches = donnees.fiches ?? null;
  pied.textContent =
    (fiches !== null ? `${fiches} conversation${fiches > 1 ? "s" : ""} fichée${fiches > 1 ? "s" : ""}. ` : "") +
    "Les conversations se retrouvent par leur fiche ; leur texte n’est jamais recopié ici.";
  corps.appendChild(pied);
  return corps;
}

/**
 * Les gestes de l'écran, par les commandes du catalogue (la session de
 * l'interface vaut « la personne »).
 * @param {{ state: object, api: { executerCommande: Function }, render: Function, naviguer?: Function }} deps
 */
export function createMemoireActions({ state, api, render, naviguer }) {
  const m = () => {
    if (!state.memoire) state.memoire = { charge: false, erreur: "", donnees: null, enEdition: null, brouillon: null, aOublier: null };
    return state.memoire;
  };

  async function charger() {
    const etat = m();
    try {
      const r = await api.executerCommande("atelier_memoire", {});
      etat.donnees = r?.resultat || {};
      etat.erreur = "";
    } catch (err) {
      etat.erreur = err?.message || String(err);
    }
    etat.charge = true;
    render();
  }

  async function geste(nom, args) {
    const etat = m();
    let refus = "";
    try {
      await api.executerCommande(nom, args);
      etat.erreur = "";
    } catch (err) {
      refus = err?.message || String(err);
    }
    etat.enEdition = null;
    etat.brouillon = null;
    etat.aOublier = null;
    await charger();
    // La relecture efface les erreurs : le refus du geste, lui, doit rester lisible.
    if (refus) {
      etat.erreur = refus;
      render();
    }
  }

  return {
    charger,
    editer(id) {
      const etat = m();
      etat.enEdition = id;
      etat.brouillon = null;
      etat.aOublier = null;
      render();
    },
    corriger(id, texte) {
      const propre = String(texte || "").trim();
      if (!propre) {
        m().erreur = "Le texte ne peut pas être vide : pour l’effacer, utilisez « Oublier ».";
        render();
        return Promise.resolve();
      }
      return geste("atelier_memoire_corriger", { id, texte: propre });
    },
    demanderOubli(id) {
      const etat = m();
      etat.aOublier = id;
      etat.enEdition = null;
      render();
    },
    oublier(id) {
      return geste("atelier_memoire_oublier", { id });
    },
    ouvrirAjout(type) {
      const etat = m();
      etat.ajout = { type, texte: "", focus: true };
      etat.enEdition = null;
      etat.aOublier = null;
      render();
    },
    fermerAjout() {
      m().ajout = null;
      render();
    },
    ajouter(type, texte) {
      const propre = String(texte || "").trim();
      if (!propre) {
        m().erreur = "Écrivez ce qu’il faut retenir.";
        render();
        return Promise.resolve();
      }
      m().ajout = null;
      return geste("atelier_memoire_retenir", { type, texte: propre });
    },
    voirAValider() {
      if (naviguer) naviguer("a-valider");
    },
  };
}
