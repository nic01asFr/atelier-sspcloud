/**
 * Les gestes sur la déclaration de l'Atelier d'un connecteur : ajouter, modifier, retirer une vue ; déclarer
 * ou retirer l'échange de fichiers par projet.
 *
 * Chaque geste écrit la clé `atelier` entière par `atelier_connecteur_modifier`, la commande que « Modifier »
 * emploie déjà : le service la valide (adresse interne, jeton désigné et jamais écrit) et le refus se lit
 * dans la fenêtre. La clé reste un geste de la personne : un modèle ne l'écrit pas.
 */

import * as S from "../state.js";
import { MODIFIER_CONNECTEUR } from "./accords.js";
import {
  avecLEchange,
  avecLaVue,
  champsDeLEchange,
  champsDeVue,
  echangeDepuisFormulaire,
  lireLaDeclaration,
  sansLaVue,
  vueDepuisFormulaire,
} from "../ui/declaration-atelier.js";

/**
 * @param {object} ctx
 * @param {object} ctx.state
 * @param {object} ctx.api — `executerCommande`
 * @param {() => void} ctx.render
 * @param {(state: object, fenetre: object) => void} ctx.openModal
 * @param {() => Promise<void>} [ctx.apresConnecteur] — relit les connecteurs
 * @param {(texte: string) => boolean} [ctx.confirmer]
 */
export function createBureauxConnecteurActions(ctx) {
  const { state, api, render } = ctx;
  const confirmer = ctx.confirmer || ((t) => globalThis.confirm?.(t) ?? true);
  const nomDe = (entry) => entry.id || entry.name;

  async function ecrire(entry, atelier) {
    const rendu = await api.executerCommande(MODIFIER_CONNECTEUR, { nom: nomDe(entry), atelier });
    await ctx.apresConnecteur?.();
    S.setError(state, "");
    render();
    const sonde = rendu?.resultat?.sonde || rendu?.charge?.sonde;
    if (sonde && sonde.online === false && sonde.error) {
      S.setError(state, `Enregistré, mais le connecteur ne répond pas encore : ${sonde.error}`);
      render();
    }
  }

  function fenetreDeVue(entry, ancienne) {
    const connecteur = nomDe(entry);
    ctx.openModal(state, {
      title: ancienne ? `Modifier la vue « ${ancienne.titre || ancienne.nom} »` : "Ajouter un bureau ou une page",
      lead:
        "Ce que le panneau montre à côté de la conversation. L'Atelier relaie le service : son adresse et son jeton ne quittent jamais le serveur.",
      size: "md",
      submitLabel: ancienne ? "Enregistrer" : "Ajouter",
      fields: champsDeVue(connecteur, ancienne),
      onSubmit: async (data) => {
        const vue = vueDepuisFormulaire(data, connecteur, ancienne);
        await ecrire(entry, avecLaVue(entry?.config?.atelier, vue, ancienne ? ancienne.nom : ""));
      },
    });
  }

  function fenetreDeLEchange(entry) {
    const connecteur = nomDe(entry);
    const ancien = lireLaDeclaration(entry?.config?.atelier).projets;
    ctx.openModal(state, {
      title: "Échange de fichiers par projet",
      lead:
        "Pour un bureau qui travaille par projet : l'Atelier lui envoie et lui reprend les fichiers du projet à l'adresse indiquée.",
      size: "md",
      submitLabel: ancien ? "Enregistrer" : "Déclarer",
      fields: champsDeLEchange(connecteur, ancien),
      onSubmit: async (data) => {
        await ecrire(entry, avecLEchange(entry?.config?.atelier, echangeDepuisFormulaire(data, connecteur, ancien)));
      },
    });
  }

  async function retirer(entry, nom) {
    const vue = lireLaDeclaration(entry?.config?.atelier).vues.find((v) => v.nom === nom);
    if (!vue) return;
    if (!confirmer(`Retirer « ${vue.titre || vue.nom} » du panneau ? Le service n'est pas touché.`)) return;
    try {
      await ecrire(entry, sansLaVue(entry?.config?.atelier, nom));
    } catch (err) {
      S.setError(state, err?.message || String(err));
      render();
    }
  }

  async function retirerLEchange(entry) {
    if (!confirmer("Retirer l'échange de fichiers par projet ? Le service n'est pas touché.")) return;
    try {
      await ecrire(entry, avecLEchange(entry?.config?.atelier, null));
    } catch (err) {
      S.setError(state, err?.message || String(err));
      render();
    }
  }

  return {
    ajouterVue: (entry) => fenetreDeVue(entry, null),
    modifierVue: (entry, nom) => {
      const vue = lireLaDeclaration(entry?.config?.atelier).vues.find((v) => v.nom === nom);
      if (vue) fenetreDeVue(entry, vue);
    },
    retirerVue: retirer,
    declarerLEchange: fenetreDeLEchange,
    retirerLEchange,
  };
}
