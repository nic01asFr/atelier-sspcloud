/**
 * Le geste « Lancer un agent » de la vue Agents : une fenêtre pour la mission, une seconde pour l'aperçu.
 *
 * L'Atelier répond à la première par ce que ferait le lancement (`atelier_lancer_agent`, classe
 * engageante) sans rien faire ; la seconde fenêtre le dit en phrases et porte « Lancer l'agent », qui
 * confirme avec le jeton de l'aperçu. Un refus du service (projet rangé, plafond atteint, branche déjà
 * prise) se lit dans la fenêtre où l'on est, sans la fermer.
 */

import * as S from "../state.js";
import { openModal } from "../ui/modal.js";
import {
  champsDeConfirmation,
  champsDuLancement,
  demandeDepuis,
  resumeDeLApercu,
} from "../ui/lancer-un-agent.js";

const COMMANDE = "atelier_lancer_agent";

/**
 * @param {object} ctx
 * @param {object} ctx.state
 * @param {object} ctx.api — `apercuDeCommande`, `confirmerCommande`
 * @param {() => void} ctx.render
 * @param {() => Promise<void>} [ctx.relire] — relit les lancements après le départ
 * @param {(state: object, fenetre: object) => void} [ctx.ouvrirFenetre] — défaut : `openModal`
 * @param {(f: () => void) => void} [ctx.apres] — planifie l'ouverture de la seconde fenêtre (défaut : setTimeout 0)
 */
export function createLancerAgentActions(ctx) {
  const { state, api, render } = ctx;
  const ouvrirFenetre = ctx.ouvrirFenetre || openModal;
  const apres = ctx.apres || ((f) => setTimeout(f, 0));
  const relire = ctx.relire || (async () => {});

  function confirmation(args, apercu) {
    const resume = resumeDeLApercu(apercu);
    const jeton = apercu?.confirmation;
    ouvrirFenetre(state, {
      title: "Lancer cet agent ?",
      lead: "Voici ce qui va se passer. Rien ne part avant votre accord.",
      size: "md",
      submitLabel: "Lancer l'agent",
      fields: champsDeConfirmation(resume),
      onSubmit: async () => {
        if (!jeton) throw new Error("L'aperçu n'a pas de jeton : recommencez.");
        await api.confirmerCommande(jeton);
        S.setError(state, "");
        state.agentAccueilOnglet = "en-cours";
        await relire();
        render();
      },
    });
  }

  /** Ouvre la fenêtre de la mission ; `projetCourant` est proposé d'abord. */
  function lancer(projetCourant = "") {
    const projets = S.codeProjects(state).map((p) => ({ slug: p.slug, title: p.title }));
    S.setError(state, "");
    if (!projets.length) {
      S.setError(state, "Créez d'abord un projet : un agent lancé travaille dans un projet.");
      render();
      return;
    }
    ouvrirFenetre(state, {
      title: "Lancer un agent",
      lead: "Un agent de code travaille seul dans le projet, comme une conversation que vous n'écrivez pas. Il laisse sa trace dans « En cours et récents ».",
      size: "md",
      submitLabel: "Voir ce qui va se passer",
      fields: champsDuLancement(projets, projetCourant || state.slug),
      onSubmit: async (data) => {
        const demande = demandeDepuis(data);
        if (demande.refus) throw new Error(demande.refus);
        const apercu = await api.apercuDeCommande(COMMANDE, demande.args);
        const resume = resumeDeLApercu(apercu);
        if (resume.refus) throw new Error(resume.refus);
        // La fenêtre se ferme après cet envoi : la seconde s'ouvre juste après.
        apres(() => confirmation(demande.args, apercu));
      },
    });
  }

  return { lancer };
}
