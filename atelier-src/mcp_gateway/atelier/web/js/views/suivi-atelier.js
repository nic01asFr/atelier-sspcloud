// Le suivi de l'Atelier, sous son projet dans la vue Code (docs/vision/espace-code-atelier.md).
//
// Lecture seule : la commande `atelier_suivi_atelier` dit où en est l'Atelier ; chaque geste ouvre une
// conversation dans le projet avec la mission déjà écrite. La personne la relit et l'envoie : c'est son
// accord. Rien n'est lancé d'ici. Deux gestes écrivent, sur les signalements seulement : en ajouter un,
// en écarter un (réversible, avec un motif que l'auteur recevra).
import { executerCommande } from "../api.js";
import { champsDuMotif, champsDuSignalement, signalementDepuis } from "../ui/signaler.js";

const GENRES = { bug: "défaut", evolution: "évolution" };
const GRAVITES = { C: "critique", G: "grave", M: "moyen", m: "mineur" };

function el(tag, classe, texte) {
  const n = document.createElement(tag);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

export function creerSuivi({ actions, rerender, ouvrirFenetre }) {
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

  function signaler(slug) {
    ouvrirFenetre({
      title: "Signaler un problème",
      lead: "Un défaut de l'Atelier, ou ce qui lui manque. Les agents signalent au même endroit.",
      submitLabel: "Signaler",
      fields: champsDuSignalement(),
      onSubmit: async (data) => {
        const demande = signalementDepuis(data);
        if (demande.refus) throw new Error(demande.refus);
        await executerCommande("atelier_signaler", demande.args);
        charger(slug);
      },
    });
  }

  function ecarter(slug, s) {
    ouvrirFenetre({
      title: "Écarter ce signalement ?",
      lead: s.resume,
      submitLabel: "Écarter",
      fields: champsDuMotif(),
      onSubmit: async (data) => {
        await executerCommande("atelier_signalement_ecarter", { id: s.id, motif: String(data?.motif || "").trim() });
        charger(slug);
      },
    });
  }

  function ligneDeSignalement(slug, s) {
    const li = el("li", "suivi-defaut");
    li.append(el("span", "suivi-gravite", `${GENRES[s.genre] || s.genre}${s.bloquant ? " bloquant" : ""}`));
    const details = [s.outil, s.total > 1 ? `vu ${s.total} fois` : ""].filter(Boolean).join(", ");
    li.append(el("span", "suivi-titre", details ? `${s.resume} (${details})` : s.resume));
    const bouton = el("button", "ghost suivi-geste", "Écarter");
    bouton.type = "button";
    bouton.setAttribute("aria-label", `Écarter : ${s.resume}`);
    bouton.addEventListener("click", () => ecarter(slug, s));
    li.append(bouton);
    return li;
  }

  /** Les signalements nouveaux, et le bouton pour en ajouter un : présent même si le suivi n'a pas pu être lu. */
  function blocDesSignalements(slug, signalements) {
    const bloc = el("div", "suivi-signalements");
    if (signalements) {
      const n = signalements.nouvelles || 0;
      const liste = signalements.liste || [];
      bloc.append(el("p", "suivi-sous-titre", n ? `Signalements (${n})` : "Aucun signalement à examiner"));
      if (liste.length) {
        const ul = el("ul", "suivi-defauts");
        for (const s of liste) ul.append(ligneDeSignalement(slug, s));
        bloc.append(ul);
      }
      if (n > liste.length) bloc.append(el("p", "suivi-note", `Et ${n - liste.length} de plus, une fois ceux-ci examinés.`));
    }
    const bouton = el("button", "ghost btn-sm", "Signaler un problème");
    bouton.type = "button";
    bouton.addEventListener("click", () => signaler(slug));
    bloc.append(bouton);
    return bloc;
  }

  function contenu(slug) {
    const corps = el("div", "suivi-corps");
    if (erreurs.has(slug)) {
      corps.append(el("p", "suivi-erreur", `Le suivi n'a pas pu être lu : ${erreurs.get(slug)}`));
      corps.append(blocDesSignalements(slug, null));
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
    corps.append(blocDesSignalements(slug, d.signalements || { nouvelles: 0, liste: [] }));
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
