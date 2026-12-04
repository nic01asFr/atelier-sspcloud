// Le suivi de l'Atelier, sous son projet dans la vue Code (docs/vision/espace-code-atelier.md).
//
// Lecture seule : la commande `atelier_suivi_atelier` dit où en est l'Atelier ; chaque geste ouvre une
// conversation dans le projet avec la mission déjà écrite. La personne la relit et l'envoie : c'est son
// accord. Rien n'est lancé d'ici.
import { executerCommande } from "../api.js";

const GRAVITES = { C: "critique", G: "grave", M: "moyen", m: "mineur" };

function el(tag, classe, texte) {
  const n = document.createElement(tag);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

export function creerSuivi({ actions, rerender }) {
  const ouverts = new Set();
  const donnees = new Map();
  const erreurs = new Map();
  const enCours = new Set();

  async function charger(slug) {
    if (enCours.has(slug)) return;
    enCours.add(slug);
    erreurs.delete(slug);
    try {
      const reponse = await executerCommande("atelier_suivi_atelier", { projet: slug });
      donnees.set(slug, reponse?.resultat || reponse?.charge || reponse);
    } catch (err) {
      erreurs.set(slug, err.message || String(err));
    } finally {
      enCours.delete(slug);
      rerender();
    }
  }

  function ligneDeDefaut(slug, d) {
    const li = el("li", "suivi-defaut");
    li.append(el("span", `suivi-gravite suivi-gravite-${d.gravite}`, GRAVITES[d.gravite] || d.gravite));
    li.append(el("span", "suivi-titre", `${d.id} · ${d.titre}`));
    const geste = (d.gestes || [])[0];
    if (geste) {
      const bouton = el("button", "ghost suivi-geste", geste.geste === "rouvrir" ? "Vérifier" : "Corriger");
      bouton.type = "button";
      bouton.title = geste.libelle;
      bouton.addEventListener("click", () => actions.newSessionWithDraft(slug, geste.arguments.message));
      li.append(bouton);
    }
    return li;
  }

  function contenu(slug) {
    const corps = el("div", "suivi-corps");
    if (erreurs.has(slug)) {
      corps.append(el("p", "suivi-erreur", `Le suivi n'a pas pu être lu : ${erreurs.get(slug)}`));
      return corps;
    }
    const d = donnees.get(slug);
    if (!d) {
      corps.append(el("p", "suivi-vide", "Lecture du suivi…"));
      return corps;
    }
    const attente = (d.a_valider || []).length;
    const branches = (d.branches_a_proposer || []).length;
    const etats = Object.entries(d.lancements?.par_etat || {}).map(([k, v]) => `${v} ${k}`).join(", ");
    const synthese = el("ul", "suivi-synthese");
    synthese.append(
      el("li", null, attente ? `${attente} à valider` : "Rien à valider"),
      el("li", null, branches ? `${branches} ${branches > 1 ? "branches prêtes" : "branche prête"} à proposer` : "Aucune branche en attente"),
      el("li", null, etats ? `Agents lancés : ${etats}` : "Aucun agent lancé"),
    );
    const m = d.mesures || {};
    if (m.lancements_avec_fin) {
      const fins = Object.entries(m.par_fin || {}).map(([k, v]) => `${v} ${k}`).join(", ");
      const duree = m.duree_moyenne_s != null ? `, ${m.duree_moyenne_s} s en moyenne` : "";
      synthese.append(el("li", null, `Fins enregistrées : ${m.lancements_avec_fin} sur ${m.sur} (${fins}${duree})`));
    }
    corps.append(synthese);
    const liste = (d.defauts?.liste || []).slice(0, 8);
    if (liste.length) {
      corps.append(el("p", "suivi-sous-titre", `Défauts du registre (${d.defauts.sans_correction_annoncee} sans correction annoncée)`));
      const ul = el("ul", "suivi-defauts");
      for (const defaut of liste) ul.append(ligneDeDefaut(slug, defaut));
      corps.append(ul);
      corps.append(el("p", "suivi-note", "Lecture indicative : « corrigé » est déduit d'un mot du registre. Un geste ouvre une conversation avec la mission écrite ; vous l'envoyez si elle vous convient."));
    }
    return corps;
  }

  return {
    /** Le bloc à poser sous le titre d'un projet de l'Atelier. */
    bloc(project) {
      const slug = project.slug;
      const racine = el("div", "suivi-atelier");
      const entete = el("button", "ghost suivi-entete", ouverts.has(slug) ? "Suivi de l'Atelier (replier)" : "Suivi de l'Atelier");
      entete.type = "button";
      entete.setAttribute("aria-expanded", ouverts.has(slug) ? "true" : "false");
      entete.addEventListener("click", () => {
        if (ouverts.has(slug)) ouverts.delete(slug);
        else {
          ouverts.add(slug);
          charger(slug);
        }
        rerender();
      });
      racine.append(entete);
      if (ouverts.has(slug)) racine.append(contenu(slug));
      return racine;
    },
  };
}
