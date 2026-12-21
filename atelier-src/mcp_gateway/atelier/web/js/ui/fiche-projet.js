/**
 * La fiche d'un projet : tout ce qui s'y rattache, sur une page.
 *
 * Le projet est l'objet central de l'Atelier : ses conversations, ce qu'il
 * emploie (mode, connecteurs), ce qu'il a produit (créations), où il vit.
 * Cette fonction ne fait que dessiner des données déjà lues ; rien n'y est
 * récupéré, rien n'y est caché derrière une action. Un manque de donnée se
 * dit (« Rien pour l'instant »), il ne se tait pas.
 */

import { sessionLabel, sessionMetaLine } from "../state.js";
import { LIBELLES_D_ETAT } from "../views/applications.js";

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

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

function section(doc, titre, id) {
  const s = el(doc, "section", "fiche-section");
  s.setAttribute("aria-labelledby", id);
  const h = el(doc, "h3", "fiche-section-titre", titre);
  h.id = id;
  s.appendChild(h);
  return s;
}

/** Une section de lignes « libellé : valeur » ; `null` = non lu, `[]` = `texteVide`. */
function sectionDeLignes(doc, titre, id, lignes, texteVide) {
  const s = section(doc, titre, id);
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

/** Une section de lignes de liste (titre, précision) ; `null` = non lu. */
function sectionDeListe(doc, titre, id, elements, texteVide, enLigne) {
  const s = section(doc, titre, id);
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

function vide(doc, texte) {
  return el(doc, "p", "fiche-vide", texte);
}

/**
 * @param {object} p
 * @param {{ slug: string, title?: string, path?: string, created_at?: string, updated_at?: string, archived?: boolean, systeme?: boolean }} p.projet
 * @param {object[]} p.conversations — les sessions du projet
 * @param {{ mode?: string, effectif?: string, source?: string } | null} p.mode
 * @param {{ connecteurs: object[], heriteDuPool: boolean } | null} p.connecteurs
 * @param {{ nom: string, titre?: string, etat?: string, mode?: string, ouvrir?: string }[] | null} p.creations
 * @param {{ nouvelle: () => void, ouvrir: (id: string) => void, services: () => void }} p.actions
 * @param {{ depot: [string, string][] | null, structure: [string, string][] | null, bureaux: { titre: string, connecteur: string, marques: string[] }[] | null, liens: { projet: string, mot: string }[] | null, alertes?: number, aValider?: number } | null} [p.details]
 *   ce que la carte, le dépôt et le catalogue disent du projet ; `null` d'une lecture = « Non lu », et sans `details` les sections ne se montrent pas
 * @param {Document} [p.doc]
 */
export function construireFiche({ projet, conversations, mode, connecteurs, creations, actions, details = null, doc = document }) {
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
    chemin.appendChild(el(doc, "code", "", projet.path));
    titres.appendChild(chemin);
  }
  tete.appendChild(titres);
  const nouvelle = el(doc, "button", "primary fiche-nouvelle", "Nouvelle conversation");
  nouvelle.type = "button";
  nouvelle.addEventListener("click", () => actions.nouvelle());
  tete.appendChild(nouvelle);
  racine.appendChild(tete);

  if (details) {
    const attention = [
      details.alertes ? `${details.alertes} alerte${details.alertes > 1 ? "s" : ""}` : "",
      details.aValider ? `${details.aValider} proposition${details.aValider > 1 ? "s" : ""} à valider` : "",
    ].filter(Boolean);
    if (attention.length) racine.appendChild(el(doc, "p", "fiche-attention", `À traiter : ${attention.join(" · ")}`));
  }

  // ── Les conversations ──
  const conv = section(doc, "Conversations", "fiche-conversations");
  if (!conversations.length) {
    conv.appendChild(vide(doc, "Aucune conversation pour l'instant. Écrivez un message pour en ouvrir une."));
  } else {
    const liste = el(doc, "ul", "fiche-liste");
    for (const s of conversations) {
      const li = el(doc, "li", "");
      const b = el(doc, "button", "fiche-ligne");
      b.type = "button";
      b.appendChild(el(doc, "span", "fiche-ligne-titre", sessionLabel(s)));
      b.appendChild(el(doc, "span", "fiche-ligne-meta", sessionMetaLine(s)));
      b.addEventListener("click", () => actions.ouvrir(s.session_id));
      li.appendChild(b);
      liste.appendChild(li);
    }
    conv.appendChild(liste);
  }
  racine.appendChild(conv);

  // ── Ce que le projet emploie ──
  const conf = section(doc, "Configuration", "fiche-configuration");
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
  conf.appendChild(dl);
  const services = el(doc, "button", "ghost fiche-gerer", "Choisir les connecteurs du projet");
  services.type = "button";
  services.addEventListener("click", () => actions.services());
  conf.appendChild(services);
  racine.appendChild(conf);

  if (details) {
    racine.appendChild(sectionDeLignes(doc, "Dépôt", "fiche-depot", details.depot, "Pas de dépôt pour ce projet."));
    racine.appendChild(sectionDeLignes(doc, "Structure et déploiement", "fiche-structure", details.structure, "Rien de lu."));
    racine.appendChild(sectionDeListe(doc, "Bureaux et pages", "fiche-bureaux", details.bureaux, "Aucun bureau ni page : les connecteurs du projet n'en déclarent pas.", (b) => [
      b.titre,
      [b.connecteur, ...(b.marques || [])].filter(Boolean).join(" · "),
    ]));
    racine.appendChild(sectionDeListe(doc, "Projets liés", "fiche-liens", details.liens, "Aucun projet lié pour l'instant.", (l) => [l.projet, l.mot]));
  }

  // ── Ce que le projet a produit ──
  const crea = section(doc, "Créations", "fiche-creations");
  if (!creations) {
    crea.appendChild(vide(doc, "Non lues."));
  } else if (!creations.length) {
    crea.appendChild(vide(doc, "Aucune création : pages, tableaux de bord ou applications que l'agent construit pour ce projet apparaîtront ici."));
  } else {
    const liste = el(doc, "ul", "fiche-liste");
    for (const c of creations) {
      const li = el(doc, "li", "fiche-creation");
      li.appendChild(el(doc, "span", "fiche-ligne-titre", c.titre || c.nom));
      const etat = LIBELLES_D_ETAT[c.etat] || c.etat || "";
      const detail = [c.mode === "serveur" ? "serveur" : "", etat].filter(Boolean).join(" · ");
      if (detail) li.appendChild(el(doc, "span", "fiche-ligne-meta", detail));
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
  }
  racine.appendChild(crea);

  return racine;
}
