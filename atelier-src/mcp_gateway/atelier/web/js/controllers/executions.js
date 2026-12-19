/**
 * Ce que l'on fait d'une exécution de composition : la lire, l'annuler, la
 * relancer, lancer une composition.
 *
 * Sorti de `connectors.js`, qui portait aussi la fabrique d'une composition :
 * les deux familles évoluent à part.
 */

import * as api from "../api.js";
import * as S from "../state.js";
import { openModal } from "../ui/modal.js";

/**
 * @param {{state: object, render: Function, logout: Function}} ctx
 */
export function createExecutionsActions(ctx) {
  const { state, render, logout } = ctx;

  /** Enveloppe commune : une erreur s'affiche, elle n'interrompt pas l'écran. */
  async function withErreur(fn) {
    try {
      S.setError(state, "");
      await fn();
    } catch (err) {
      if (err.status === 401) return logout("Clé invalide");
      S.setError(state, err.message || String(err));
    }
    render();
  }

  /** Les exécutions de la composition ouverte ; la chronologie ouverte se relit avec. */
  async function chargerExecutions(compId) {
    try {
      const j = await api.listCompositionRuns(state.token, { composition_id: compId, limit: 15 });
      if (state.selectedCompositionId !== compId) return;
      S.setCompositionRuns(state, j.runs || []);
    } catch {
      S.setCompositionRuns(state, []);
    }
    const ouvert = state.compositionRunOuvert;
    if (ouvert) {
      try {
        S.setCompositionRunOuvert(state, await api.getCompositionRun(state.token, ouvert.id));
      } catch {
        S.setCompositionRunOuvert(state, null);
      }
    }
    render();
  }

  /** Ouvre la chronologie d'une exécution ; un second clic la referme. */
  async function ouvrirExecution(runId) {
    if (state.compositionRunOuvert && state.compositionRunOuvert.id === runId) {
      S.setCompositionRunOuvert(state, null);
      return render();
    }
    await withErreur(async () => {
      S.setCompositionRunOuvert(state, await api.getCompositionRun(state.token, runId));
    });
  }

  async function annulerExecution(run) {
    if (!confirm("Annuler cette exécution ? Un appel d'outil déjà parti ira à son terme.")) return;
    await withErreur(async () => {
      await api.cancelCompositionRun(state.token, run.id, "Annulée depuis l'écran");
      await chargerExecutions(state.selectedCompositionId);
    });
  }

  /** Relance à l'étape qui a manqué ; une étape incertaine demande d'abord un accord. */
  async function relancerExecution(run) {
    await withErreur(async () => {
      try {
        await api.retryCompositionRun(state.token, run.id, {});
      } catch (err) {
        if (err.status !== 409) throw err;
        if (!confirm(`${err.message}\n\nLa rejouer quand même ?`)) return;
        await api.retryCompositionRun(state.token, run.id, { confirmer: true });
      }
      await chargerExecutions(state.selectedCompositionId);
    });
  }

  async function runComposition(comp) {
    // Une composition qui attend des valeurs ne peut pas être lancée à vide :
    // elle échouait alors sans dire ce qui manquait. On les demande.
    let det = state.compositionDetail;
    if (!det || det.id !== comp.id) {
      try {
        det = await api.getComposition(state.token, comp.id);
      } catch {
        det = null;
      }
    }
    const schema = det?.input_schema || {};
    const attendus = Object.keys(schema.properties || {});
    if (!attendus.length) return lancerAvec(comp, {});

    const requis = new Set(schema.required || []);
    openModal(state, {
      title: `Lancer « ${comp.name} »`,
      lead: "Ce que cette composition demande à l’appel.",
      size: "md",
      submitLabel: "Lancer",
      fields: attendus.map((cle) => ({
        name: cle,
        label: cle + (requis.has(cle) ? " *" : ""),
        hint: (schema.properties[cle] || {}).description || "",
        full: true,
      })),
      onSubmit: async (data) => {
        const inputs = {};
        for (const cle of attendus) {
          const v = String(data[cle] ?? "").trim();
          if (v) inputs[cle] = v;
        }
        const manquant = [...requis].find((c) => !inputs[c]);
        if (manquant) throw new Error(`« ${manquant} » est nécessaire.`);
        await lancerAvec(comp, inputs);
      },
    });
  }

  async function lancerAvec(comp, inputs) {
    await withErreur(async () => {
      const res = await api.actOnComposition(state.token, comp.id, "execute", { inputs });
      // Le résultat s'affiche sous la composition : un mot d'état en bannière
      // ne disait ni ce qui était sorti, ni quelle étape avait cédé.
      S.setCompositionRun(state, { ...res, composition_id: comp.id, inputs });
      render();
      await chargerExecutions(comp.id);
    });
  }

  return {
    chargerExecutions,
    ouvrirExecution,
    annulerExecution,
    relancerExecution,
    runComposition,
  };
}
