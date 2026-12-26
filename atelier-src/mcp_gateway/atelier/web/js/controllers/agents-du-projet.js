/**
 * Les agents déclarés d'un projet : les lire, et ouvrir une conversation avec l'un d'eux.
 *
 * Le lancement est celui de l'outil `atelier_agent_lancer` : budget, modèle et paramètres y sont tenus.
 * Deux temps, comme « Lancer un agent » : la demande, puis l'aperçu ; rien ne part avant le second « Oui ».
 */

import * as S from "../state.js";
import { openModal } from "../ui/modal.js";
import { champsDeLaDemande, lignesDeLApercu, saisiesDesParametres } from "../ui/agents-du-projet.js";
import { entreesTypees } from "../ui/compositeur/essai.js";

const COMMANDE = "atelier_agent_lancer";

/**
 * @param {object} ctx
 * @param {object} ctx.state
 * @param {object} ctx.api `agentsDeclares`, `apercuDeCommande`, `confirmerCommande`
 * @param {() => void} ctx.render
 * @param {(id: string) => Promise<void> | void} ctx.ouvrirConversation
 * @param {(state: object, fenetre: object) => void} [ctx.ouvrirFenetre]
 * @param {(f: () => void) => void} [ctx.apres] ouvre la seconde fenêtre une fois la première fermée
 */
export function createAgentsDuProjet(ctx) {
  const { state, api, render, ouvrirConversation } = ctx;
  const ouvrirFenetre = ctx.ouvrirFenetre || openModal;
  const apres = ctx.apres || ((f) => setTimeout(f, 0));

  /** Relit les agents ; wikichat muet, on garde ce qu'on savait. */
  async function rafraichir() {
    try {
      S.setAgentsDeclares(state, (await api.agentsDeclares()).agents);
    } catch {
      return;
    }
    if (state.view === "code") render();
  }

  function confirmation(agent, apercu) {
    ouvrirFenetre(state, {
      title: `Commencer avec ${agent.nom}\u00a0?`,
      lead: "Voici ce qui va se passer. Rien ne part avant votre accord.",
      size: "md",
      submitLabel: "Commencer",
      fields: lignesDeLApercu(apercu, agent.projet).map((label) => ({ type: "note", label })),
      onSubmit: async () => {
        if (!apercu?.confirmation) throw new Error("L'aperçu n'a pas de jeton : recommencez.");
        const fait = await api.confirmerCommande(apercu.confirmation);
        const id = (fait?.resultat || fait?.charge || {}).lancement?.conversation;
        if (id) await ouvrirConversation(id);
      },
    });
  }

  function solliciter(agent) {
    S.setError(state, "");
    ouvrirFenetre(state, {
      title: `Nouvelle conversation avec ${agent.nom}`,
      lead: agent.description || "",
      size: "md",
      submitLabel: "Voir ce qui va se passer",
      fields: champsDeLaDemande(agent),
      onSubmit: async (donnees) => {
        const args = {
          agent: agent.id,
          valeurs: entreesTypees(saisiesDesParametres(donnees), agent.parametres),
          supervise: true,
        };
        if (donnees.demande) args.demande = donnees.demande;
        const apercu = await api.apercuDeCommande(COMMANDE, args);
        const refus = apercu?.refus || apercu?.apercu?.refus;
        if (refus) throw new Error(refus);
        apres(() => confirmation(agent, { confirmation: apercu?.confirmation, ...(apercu?.apercu || apercu) }));
      },
    });
  }

  return { rafraichir, solliciter };
}
