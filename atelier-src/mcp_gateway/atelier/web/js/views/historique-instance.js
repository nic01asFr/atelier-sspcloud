// L'historique de la configuration de la personne (Réglages) : ce qui a changé, et un retour possible.
//
// Lecture par `atelier_instance_historique`. « Revenir à cet état » montre d'abord la différence
// (aperçu de la commande engageante) ; rien ne change avant le « Oui ». L'état actuel est gardé avant,
// donc revenir peut se défaire.
import { apercuDeCommande, confirmerCommande, executerCommande } from "../api.js";

function el(tag, classe, texte) {
  const n = document.createElement(tag);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

const NOMS = {
  "reglages/ui.json": "affichage",
  "projets/index.json": "projets",
  "connecteurs/pool.json": "connecteurs",
  "fournisseurs/fournisseurs.json": "fournisseurs",
};

function quand(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

export function creerHistorique({ rerender }) {
  const etat = { charge: false, commits: [], actif: true, erreur: "", apercu: null, message: "", travail: false };

  async function charger() {
    try {
      const r = await executerCommande("atelier_instance_historique", { limite: 30 });
      const c = r?.resultat || r?.charge || {};
      etat.commits = Array.isArray(c.commits) ? c.commits : [];
      etat.actif = c.actif !== false;
      etat.erreur = "";
    } catch (err) {
      etat.erreur = err?.message || String(err);
    }
    etat.charge = true;
    rerender();
  }

  async function demander(commit) {
    etat.message = "";
    try {
      etat.apercu = { commit, ...(await apercuDeCommande("atelier_instance_restaurer", { commit })) };
    } catch (err) {
      etat.erreur = err?.message || String(err);
    }
    rerender();
  }

  async function confirmer() {
    const jeton = etat.apercu?.confirmation;
    if (!jeton || etat.travail) return;
    etat.travail = true;
    rerender();
    try {
      await confirmerCommande(jeton);
      etat.message = "Configuration remise. L'état d'avant est gardé : vous pouvez y revenir.";
      etat.erreur = "";
    } catch (err) {
      etat.erreur = err?.message || String(err);
    }
    etat.apercu = null;
    etat.travail = false;
    await charger();
  }

  function section() {
    const s = el("section", "reglages-section historique-instance");
    s.setAttribute("aria-labelledby", "historique-titre");
    const h = el("h3", "", "Historique de ma configuration");
    h.id = "historique-titre";
    s.append(h);
    s.append(el("p", "connectors-lead",
      "Chaque changement de votre Atelier (affichage, projets, connecteurs, fournisseurs) est gardé, sans aucune clé ni conversation. On peut remettre l'affichage et l'état des projets comme à une date ; les connecteurs et les fournisseurs se relisent ici et se remettent par leurs réglages."));
    if (!etat.charge) { s.append(el("p", "suivi-vide", "Lecture de l'historique…")); return s; }
    if (etat.erreur) s.append(el("p", "suivi-erreur", etat.erreur));
    if (etat.message) s.append(el("p", "suivi-note", etat.message));
    if (!etat.actif) s.append(el("p", "suivi-note", "L'historique est désactivé sur cette installation."));
    if (!etat.commits.length) s.append(el("p", "suivi-vide", "Aucun état enregistré pour l'instant."));

    if (etat.apercu) {
      const boite = el("div", "historique-apercu");
      boite.append(el("p", null, "Revenir à cet état change ceci :"));
      const diff = el("pre", "historique-diff", etat.apercu.apercu?.difference || "aucune différence");
      boite.append(diff);
      boite.append(el("p", "suivi-note", etat.apercu.apercu?.ne_remet_pas || ""));
      const oui = el("button", "primary", etat.travail ? "En cours…" : "Oui, revenir à cet état");
      oui.type = "button"; oui.disabled = etat.travail;
      oui.addEventListener("click", confirmer);
      const non = el("button", "ghost", "Annuler");
      non.type = "button";
      non.addEventListener("click", () => { etat.apercu = null; rerender(); });
      boite.append(oui, non);
      s.append(boite);
    }

    const ul = el("ul", "historique-liste");
    for (const c of etat.commits) {
      const li = el("li", "historique-ligne");
      const fichiers = [...new Set((c.fichiers || []).map((f) => NOMS[f] || f))].join(", ");
      li.append(el("span", "historique-date", quand(c.date)));
      li.append(el("span", "historique-motif", c.motif + (fichiers ? ` · ${fichiers}` : "")));
      const b = el("button", "ghost historique-retour", "Revenir à cet état");
      b.type = "button";
      b.addEventListener("click", () => demander(c.commit));
      li.append(b);
      ul.append(li);
    }
    s.append(ul);
    return s;
  }

  return { section, charger };
}
