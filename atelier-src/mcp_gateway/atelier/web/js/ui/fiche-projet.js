/**
 * La fiche d'un projet : ce qui s'y rattache, sur un écran.
 *
 * Le projet est l'objet central de l'Atelier : ce qu'il a produit (créations,
 * en tête), ce qu'il emploie (mode, connecteurs), où il vit (dépôt, structure).
 * Les conversations ne sont pas ici : le panneau de gauche les liste déjà. Les
 * agents déclarés y sont, avec de quoi leur parler ou reprendre leur dernier fil.
 * La page tient sur un écran de bureau : des cartes courtes, dans un ordre qui
 * suit la structure du projet (une application montre d'abord son déploiement,
 * un projet de données son dépôt). Cette fonction ne fait que dessiner des
 * données déjà lues ; un manque de donnée se dit, il ne se tait pas.
 */

import { LIBELLES_D_ETAT } from "../views/applications.js";
import { resumeDeLAgent } from "./agents-du-projet.js";
import { NOM_DE_LA_LIGNE } from "./assistant-du-projet.js";
import { icone } from "./icones.js";

/** Les modes de permission, comme le compositeur les nomme. */
export const MODES = Object.freeze({
  default: "Demande · chaque geste",
  acceptEdits: "Édite · demande le reste",
  plan: "Plan · ne modifie rien",
  bypassPermissions: "Sans garde-fou",
});

export function libelleDuMode(mode) {
  return MODES[mode] || "Défaut de l'Atelier";
}

/** « 20 décembre 2026 », ou « » si la date manque ou ne se lit pas. */
export function dateLisible(iso) {
  const d = new Date(iso || "");
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
}

/**
 * L'ordre des cartes selon la structure du projet : ce qui compte d'abord pour
 * ce genre de projet. Une structure inconnue ou absente prend l'ordre par défaut.
 */
export const ORDRE_DES_CARTES = Object.freeze({
  application: ["agents", "structure", "bureaux", "configuration", "depot", "liens"],
  "service-mcp": ["agents", "structure", "configuration", "depot", "bureaux", "liens"],
  donnees: ["agents", "depot", "configuration", "structure", "bureaux", "liens"],
  document: ["agents", "depot", "configuration", "structure", "bureaux", "liens"],
  defaut: ["agents", "configuration", "depot", "structure", "bureaux", "liens"],
});

export function ordreDesCartes(gabarit) {
  return ORDRE_DES_CARTES[gabarit] || ORDRE_DES_CARTES.defaut;
}

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

function vide(doc, texte) {
  return el(doc, "p", "fiche-vide", texte);
}

/** Une carte : un titre court et son contenu. */
function carte(doc, titre, id) {
  const s = el(doc, "section", "fiche-section fiche-carte");
  s.setAttribute("aria-labelledby", id);
  const h = el(doc, "h3", "fiche-section-titre", titre);
  h.id = id;
  s.appendChild(h);
  return s;
}

/** Une carte de lignes « libellé : valeur » ; `null` = non lu, `[]` = `texteVide`. */
function carteDeLignes(doc, titre, id, lignes, texteVide) {
  const s = carte(doc, titre, id);
  if (!lignes) {
    s.appendChild(vide(doc, "Non lu."));
  } else if (!lignes.length) {
    s.appendChild(vide(doc, texteVide));
  } else {
    const dl = el(doc, "dl", "fiche-valeurs");
    for (const [libelle, valeur] of lignes) {
      dl.appendChild(el(doc, "dt", "", libelle));
      dl.appendChild(el(doc, "dd", "", valeur));
    }
    s.appendChild(dl);
  }
  return s;
}

/** Une carte de lignes de liste (titre, précision) ; `null` = non lu. */
function carteDeListe(doc, titre, id, elements, texteVide, enLigne) {
  const s = carte(doc, titre, id);
  if (!elements) {
    s.appendChild(vide(doc, "Non lu."));
  } else if (!elements.length) {
    s.appendChild(vide(doc, texteVide));
  } else {
    const liste = el(doc, "ul", "fiche-liste");
    for (const e of elements) {
      const [principal, precision] = enLigne(e);
      const li = el(doc, "li", "fiche-creation");
      li.appendChild(el(doc, "span", "fiche-ligne-titre", principal));
      if (precision) li.appendChild(el(doc, "span", "fiche-ligne-meta", precision));
      liste.appendChild(li);
    }
    s.appendChild(liste);
  }
  return s;
}

/** Le profil d'outils par défaut : les conversations et les agents du projet le reçoivent. */
function choixDuProfil(doc, { disponibles = [], choisis = [], nonLu = false }, choisir) {
  const dd = el(doc, "dd", "");
  if (nonLu) {
    dd.textContent = "Non lu";
    return dd;
  }
  const actuel = choisis[0] || "";
  if (!disponibles.length && !actuel) {
    dd.textContent = "Aucun profil créé (Connecteurs, « Profils d'outils »)";
    return dd;
  }
  const select = el(doc, "select", "fiche-profil");
  select.setAttribute("aria-label", "Profil d'outils du projet");
  const proposes = [{ id: "", label: "Aucun : tous les connecteurs ci-dessus" }, ...disponibles];
  if (actuel && !disponibles.some((p) => p.id === actuel)) {
    proposes.push({ id: actuel, label: "Profil supprimé : aucun connecteur" });
  }
  for (const p of proposes) {
    const option = el(doc, "option", "", p.label || p.id);
    option.value = p.id;
    option.selected = p.id === actuel;
    select.appendChild(option);
  }
  select.value = actuel;
  select.addEventListener("change", () => choisir?.(select.value));
  dd.appendChild(select);
  return dd;
}

/** La carte de ce que le projet emploie : le mode, les connecteurs et le profil. */
function carteDeConfiguration(doc, { mode, connecteurs, profils, actions }) {
  const conf = carte(doc, "Configuration", "fiche-configuration");
  const dl = el(doc, "dl", "fiche-valeurs");
  dl.appendChild(el(doc, "dt", "", "Mode de travail"));
  dl.appendChild(
    el(
      doc,
      "dd",
      "",
      mode ? `${libelleDuMode(mode.effectif || mode.mode)}${mode.source === "projet" ? " (réglé pour ce projet)" : ""}` : "Non lu",
    ),
  );
  dl.appendChild(el(doc, "dt", "", "Connecteurs"));
  const dd = el(doc, "dd", "");
  if (!connecteurs) {
    dd.textContent = "Non lus";
  } else {
    const actifs = connecteurs.connecteurs.filter((c) => c.active);
    const noms = actifs.map((c) => c.name || c.id);
    dd.textContent = noms.length ? noms.join(", ") : "Aucun";
    if (connecteurs.heriteDuPool) dd.textContent += noms.length ? " : tout ce qui est branché" : "";
  }
  dl.appendChild(dd);
  if (profils) {
    dl.appendChild(el(doc, "dt", "", "Profil d'outils"));
    dl.appendChild(choixDuProfil(doc, profils, actions.choisirProfil));
  }
  conf.appendChild(dl);
  if (profils?.erreur) conf.appendChild(el(doc, "p", "fiche-vide", `Profil non enregistré : ${profils.erreur}`));
  const services = el(doc, "button", "ghost fiche-gerer", "Choisir les connecteurs du projet");
  services.type = "button";
  services.addEventListener("click", () => actions.services());
  conf.appendChild(services);
  return conf;
}

/** La carte des agents déclarés : `null` = non lus. */
function carteDesAgents(doc, agents, actions) {
  const s = carte(doc, "Agents", "fiche-agents");
  if (!agents) {
    s.appendChild(vide(doc, "Non lus."));
    return s;
  }
  if (!agents.length) {
    s.appendChild(vide(doc, "Aucun agent : un agent se crée dans « Agents », en choisissant ce projet."));
    return s;
  }
  const liste = el(doc, "ul", "fiche-liste");
  for (const a of agents) {
    const li = el(doc, "li", "fiche-agent");
    const nom = el(doc, "span", "fiche-ligne-titre fiche-agent-nom");
    nom.append(icone("agent"), el(doc, "span", "", a.nom));
    li.appendChild(nom);
    if (a.description) li.appendChild(el(doc, "p", "fiche-agent-role", a.description));
    li.appendChild(el(doc, "span", "fiche-ligne-meta", resumeDeLAgent(a)));
    const gestes = el(doc, "div", "fiche-agent-gestes");
    const geste = (texte, but, agir) => {
      const b = el(doc, "button", "ghost", texte);
      b.type = "button";
      b.setAttribute("aria-label", `${texte} : ${but}`);
      b.addEventListener("click", agir);
      gestes.appendChild(b);
    };
    if (a.declare) geste("Nouvelle conversation", `avec ${a.nom}`, () => actions.solliciterAgent(a));
    if (a.sessions.length) geste("Reprendre la dernière", `conversation de ${a.nom}`, () => actions.ouvrirConversation(a.sessions[0].session_id));
    if (a.declare) geste("Réglages", `de ${a.nom}`, () => actions.ouvrirAgent(a.id));
    li.appendChild(gestes);
    liste.appendChild(li);
  }
  s.appendChild(liste);
  return s;
}

/** La rangée des créations : ce que le projet a produit, chacune avec son « Ouvrir ». */
function sectionDesCreations(doc, creations) {
  const crea = el(doc, "section", "fiche-creations");
  crea.setAttribute("aria-labelledby", "fiche-creations");
  const h = el(doc, "h3", "fiche-section-titre", "Créations");
  h.id = "fiche-creations";
  crea.appendChild(h);
  if (!creations) {
    crea.appendChild(vide(doc, "Non lues."));
    return crea;
  }
  if (!creations.length) {
    crea.appendChild(vide(doc, "Aucune création : pages, tableaux de bord ou applications que l'agent construit pour ce projet apparaîtront ici."));
    return crea;
  }
  const liste = el(doc, "ul", "fiche-creations-liste");
  for (const c of creations) {
    const li = el(doc, "li", "fiche-creation-carte");
    const texte = el(doc, "div", "fiche-creation-texte");
    texte.appendChild(el(doc, "span", "fiche-ligne-titre", c.titre || c.nom));
    const etat = LIBELLES_D_ETAT[c.etat] || c.etat || "";
    const detail = [c.mode === "serveur" ? "serveur" : "", etat].filter(Boolean).join(" · ");
    if (detail) texte.appendChild(el(doc, "span", "fiche-ligne-meta", detail));
    li.appendChild(texte);
    if (c.ouvrir && c.etat !== "invalide") {
      const lien = el(doc, "a", "fiche-ouvrir", "Ouvrir");
      lien.setAttribute("href", c.ouvrir);
      lien.setAttribute("target", "_blank");
      lien.setAttribute("rel", "noopener");
      lien.setAttribute("aria-label", `Ouvrir ${c.titre || c.nom}`);
      li.appendChild(lien);
    }
    liste.appendChild(li);
  }
  crea.appendChild(liste);
  return crea;
}

/**
 * @param {object} p
 * @param {{ slug: string, title?: string, path?: string, created_at?: string, updated_at?: string, archived?: boolean, systeme?: boolean }} p.projet
 * @param {{ mode?: string, effectif?: string, source?: string } | null} p.mode
 * @param {{ connecteurs: object[], heriteDuPool: boolean } | null} p.connecteurs
 * @param {{ nom: string, titre?: string, etat?: string, mode?: string, ouvrir?: string }[] | null} p.creations
 * @param {{ nouvelle: () => void, ouvrirAssistant?: () => void, services: () => void, choisirProfil?: (id: string) => void }} p.actions
 * @param {{ disponibles: { id: string, label?: string }[], choisis: string[], erreur?: string } | null} [p.profils]
 * @param {{ gabarit?: string, depot: [string, string][] | null, structure: [string, string][] | null, bureaux: { titre: string, connecteur: string, marques: string[] }[] | null, liens: { projet: string, mot: string }[] | null, alertes?: number, aValider?: number } | null} [p.details]
 *   ce que la carte, le dépôt et le catalogue disent du projet ; `null` d'une lecture = « Non lu », et sans `details` seules la configuration et les créations se montrent
 * @param {object[] | null} [p.agents] ceux de `rangerParAgent` ; `null` = non lus, absent = pas de carte
 * @param {Document} [p.doc]
 */
export function construireFiche({ projet, mode, connecteurs, creations, actions, details = null, profils = null, agents, doc = document }) {
  const racine = el(doc, "article", "fiche");
  racine.setAttribute("aria-label", `Projet ${projet.title || projet.slug}`);

  // ── L'en-tête ──
  const tete = el(doc, "header", "fiche-tete");
  const titres = el(doc, "div", "fiche-titres");
  titres.appendChild(el(doc, "h2", "fiche-titre", projet.title || projet.slug));
  const marques = [];
  if (projet.systeme) marques.push("Projet de l'Atelier");
  if (projet.archived) marques.push("Rangé");
  const cree = dateLisible(projet.created_at);
  const maj = dateLisible(projet.updated_at);
  if (cree) marques.push(`Créé le ${cree}`);
  if (maj && maj !== cree) marques.push(`modifié le ${maj}`);
  if (marques.length) titres.appendChild(el(doc, "p", "fiche-meta", marques.join(" · ")));
  if (projet.path) {
    const chemin = el(doc, "p", "fiche-chemin");
    chemin.appendChild(el(doc, "span", "fiche-chemin-libelle", "Dossier :"));
    const code = el(doc, "code", "", projet.path);
    code.setAttribute("title", projet.path);
    chemin.appendChild(code);
    titres.appendChild(chemin);
  }
  tete.appendChild(titres);
  // Ce qui demande l'attention se lit à côté du geste principal, sans prendre une ligne de plus.
  if (details) {
    const attention = [
      details.alertes ? `${details.alertes} alerte${details.alertes > 1 ? "s" : ""}` : "",
      details.aValider ? `${details.aValider} proposition${details.aValider > 1 ? "s" : ""} à valider` : "",
    ].filter(Boolean);
    if (attention.length) tete.appendChild(el(doc, "p", "fiche-attention", `À traiter : ${attention.join(" · ")}`));
  }
  const nouvelle = el(doc, "button", "primary fiche-nouvelle", "Nouvelle conversation");
  nouvelle.type = "button";
  nouvelle.addEventListener("click", () => actions.nouvelle());
  const gestes = el(doc, "div", "fiche-gestes");
  if (actions.ouvrirAssistant && !projet.archived) {
    const assistant = el(doc, "button", "ghost fiche-assistant", NOM_DE_LA_LIGNE);
    assistant.type = "button";
    assistant.addEventListener("click", () => actions.ouvrirAssistant());
    gestes.appendChild(assistant);
  }
  gestes.appendChild(nouvelle);
  tete.appendChild(gestes);
  racine.appendChild(tete);

  // ── Ce que le projet a produit, en tête ──
  racine.appendChild(sectionDesCreations(doc, creations));

  // ── Les cartes, dans l'ordre que la structure du projet commande ──
  const fabriques = {
    agents: () => carteDesAgents(doc, agents, actions),
    configuration: () => carteDeConfiguration(doc, { mode, connecteurs, profils, actions }),
    depot: () => carteDeLignes(doc, "Dépôt", "fiche-depot", details.depot, "Pas de dépôt pour ce projet."),
    structure: () => carteDeLignes(doc, "Structure et déploiement", "fiche-structure", details.structure, "Rien de lu."),
    bureaux: () =>
      carteDeListe(doc, "Bureaux et pages", "fiche-bureaux", details.bureaux, "Aucun bureau ni page : les connecteurs du projet n'en déclarent pas.", (b) => [
        b.titre,
        [b.connecteur, ...(b.marques || [])].filter(Boolean).join(" · "),
      ]),
    liens: () => carteDeListe(doc, "Projets liés", "fiche-liens", details.liens, "Aucun projet lié pour l'instant.", (l) => [l.projet, l.mot]),
  };
  const grille = el(doc, "div", "fiche-grille");
  for (const nom of ordreDesCartes(details?.gabarit)) {
    if (nom === "agents" ? agents === undefined : !details && nom !== "configuration") continue;
    grille.appendChild(fabriques[nom]());
  }
  racine.appendChild(grille);

  return racine;
}
