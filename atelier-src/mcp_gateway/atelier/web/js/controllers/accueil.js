/**
 * Ce que fait l'accueil « Par où commencer ? » : partir d'une structure, partir d'un dépôt GitHub.
 *
 * Partir d'une structure : une fenêtre demande le nom, `atelier_projet_creer` fait le projet (la
 * même commande que celle de l'Assistant : même journal, « Annuler » le range), puis le projet
 * s'ouvre avec son premier message prêt dans le champ. Rien ne part sans que la personne l'ait lu.
 * Un connecteur que la structure suppose et que le catalogue n'a pas n'empêche pas la création :
 * le projet se crée sans, et l'accueil le dit.
 *
 * Partir d'un dépôt : la lecture des dépôts est celle de Réglages › GitHub (même état, même
 * commande `atelier_projet_depuis_github`).
 */

import * as S from "../state.js";
import { refreshProjects } from "../services/catalog.js";
import { openModal } from "../ui/modal.js";
import { nettoyerLeNom, verifierLeNom, LONGUEUR_MAX } from "../ui/nouveau-projet.js";
import { remplirLeChamp } from "../ui/accueil.js";
import {
  STRUCTURES,
  argumentsDeCreation,
  noteDesConnecteurs,
  refusPourConnecteur,
  sansLesConnecteurs,
} from "../ui/structures-de-depart.js";

/** Le slug d'un projet que la commande vient de créer. */
export function slugCree(rep) {
  const r = rep?.resultat || rep?.charge || {};
  return r.projet || r.charge?.projet || "";
}

/**
 * @param {object} ctx
 * @param {object} ctx.state
 * @param {() => void} ctx.render
 * @param {() => void} ctx.writeQuery
 * @param {object} ctx.api
 * @param {{ charger: () => Promise<void>, ouvrir: (nom: string) => Promise<void> }} ctx.github
 * @param {() => void} ctx.ouvrirReglages
 * @param {(state: object, fenetre: object) => void} [ctx.ouvrirFenetre] — défaut : la fenêtre de l'Atelier (`openModal`)
 * @param {() => Promise<void>} [ctx.relire] — relit les projets (défaut : `refreshProjects`)
 * @param {(f: () => void) => void} [ctx.apres] — planifie la mise du texte dans le champ (défaut : setTimeout 0)
 */
export function createAccueilActions(ctx) {
  const { state, render, writeQuery, api, github, ouvrirReglages } = ctx;
  const ouvrirFenetre = ctx.ouvrirFenetre || openModal;
  const relire = ctx.relire || (() => refreshProjects(state));
  const apres = ctx.apres || ((f) => setTimeout(f, 0));
  const local = { recherche: "", note: "", erreur: "", lance: "", amorcee: false };

  function etatGithub() {
    const g = state.reglages?.github;
    if (!g) return null;
    return {
      charge: !!g.charge,
      enCours: !g.charge,
      connecte: !!g.etat?.connecte,
      depots: g.depots || [],
      ouverture: g.ouverture || "",
      erreur: g.erreur || "",
      recherche: local.recherche,
    };
  }

  /** Lit le compte GitHub une fois par connexion : l'accueil ne relit pas à chaque rendu. */
  function chargerGithub() {
    if (!state.token || local.lance === state.token) return;
    local.lance = state.token;
    Promise.resolve(github.charger()).catch(() => {});
  }

  /** Ce que l'accueil montre, à chaque rendu. */
  function donnees() {
    chargerGithub();
    return {
      structures: STRUCTURES,
      serveurs: state.mcpServers,
      github: etatGithub(),
      note: local.note,
      erreur: local.erreur,
      sansDeparts: local.amorcee,
    };
  }

  async function creer(structure, titre) {
    let args = argumentsDeCreation(structure, titre, state.mcpServers);
    let note = noteDesConnecteurs(structure, state.mcpServers);
    let rep;
    try {
      rep = await api.executerCommande("atelier_projet_creer", args);
    } catch (err) {
      if (!args.connecteurs || !refusPourConnecteur(err)) throw err;
      args = sansLesConnecteurs(args);
      note = `Connecteur ${structure.connecteurs.join(", ")} absent du catalogue : le projet est créé sans.`;
      rep = await api.executerCommande("atelier_projet_creer", args);
    }
    await relire();
    let slug = slugCree(rep);
    if (!slug) slug = (state.projects || []).find((p) => (p.title || p.slug) === titre)?.slug || "";
    return { slug, note };
  }

  function partirDe(structure) {
    S.setError(state, "");
    local.erreur = "";
    ouvrirFenetre(state, {
      title: structure.titre,
      lead: `${structure.aide} Donnez un nom au projet : vous écrirez à l'agent juste après.`,
      size: "md",
      submitLabel: "Créer le projet",
      fields: [
        {
          name: "nom",
          label: "Nom du projet",
          placeholder: "Par exemple : Atlas des écoles",
          required: true,
          full: true,
          maxlength: LONGUEUR_MAX,
        },
      ],
      onSubmit: async (data) => {
        const titre = nettoyerLeNom(data.nom);
        const erreur = verifierLeNom(titre, state.projects);
        if (erreur) throw new Error(erreur);
        const { slug, note } = await creer(structure, titre);
        local.note = note;
        local.amorcee = true;
        if (!slug) {
          local.erreur = "Le projet est créé, mais je ne l'ai pas retrouvé dans la liste : ouvrez-le depuis la barre latérale.";
          render();
          return;
        }
        S.setView(state, "code");
        S.ensureExpanded(state, slug);
        S.setSlug(state, slug);
        S.setSessionId(state, null);
        S.setMessages(state, []);
        S.setSessionMcp(state, null);
        S.setPendingProjectSlug(state, slug);
        writeQuery();
        render();
        // Le premier message est prêt, pas envoyé : la personne le complète.
        apres(() => remplirLeChamp(structure.amorce));
      },
    });
  }

  return {
    donnees,
    partirDe,
    chercherDepot(texte) {
      local.recherche = String(texte || "");
    },
    ouvrirDepot: (nom) => github.ouvrir(nom),
    ouvrirReglages,
    /** La note de la dernière création, et le premier message prêt, s'effacent quand on change de projet. */
    oublier() {
      local.note = "";
      local.erreur = "";
      local.amorcee = false;
    },
  };
}
