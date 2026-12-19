/**
 * La fabrique d'une composition : le brouillon, ses étapes, son enregistrement.
 *
 * Sorti de `connectors.js`, qui portait aussi les exécutions : les deux
 * familles évoluent à part.
 */

import * as api from "../api.js";
import * as S from "../state.js";
import { etapeVierge } from "../views/composition-builder.js";

/**
 * @param {{state: object, render: Function, logout: Function,
 *          refreshAll: Function, selectComposition: Function}} ctx
 */
export function createBrouillonActions(ctx) {
  const { state, render, logout, refreshAll, selectComposition } = ctx;

  // ---- Fabrique d'une composition ------------------------------------

  function ouvrirBuilder() {
    S.setSelectedCompositionId(state, null);
    S.setSelectedConnectorId(state, null);
    S.setCompositionDraft(state, {
      name: "",
      description: "",
      steps: [etapeVierge()],
      erreur: "",
    });
    S.setConnectorPanel(state, "composer");
    S.setShellMode(state, "connecteurs", "detail");
    render();
  }

  function majBrouillon(champs) {
    const d = state.compositionDraft;
    if (!d) return;
    Object.assign(d, champs, { erreur: "" });
    // Pas de rendu ici : réécrire le formulaire à chaque frappe ferait
    // perdre le curseur. Seul l'état du bouton d'envoi en dépend.
    majBoutonEnvoi();
  }

  /**
   * Schéma d'un outil, retenu le temps de la fabrique.
   *
   * Le formulaire d'une étape en dépend : sans schéma, on ne peut proposer
   * que du JSON brut. On les garde pour ne pas les redemander à chaque
   * frappe, et on redessine quand un schéma arrive.
   */
  async function chargerSchema(nomOutil) {
    if (!nomOutil) return;
    const d = state.compositionDraft;
    if (!d) return;
    d.schemas = d.schemas || {};
    if (d.schemas[nomOutil] !== undefined) return;
    d.schemas[nomOutil] = null;
    try {
      d.schemas[nomOutil] = await api.mcpToolSchema(state.token, nomOutil);
    } catch {
      d.schemas[nomOutil] = null;
    }
    if (state.connectorPanel === "composer") render();
  }

  function majEtape(i, champs, redessiner = false) {
    const d = state.compositionDraft;
    if (!d?.steps?.[i]) return;
    Object.assign(d.steps[i], champs, { erreur: "" });
    // Un choix dans une liste ne fait pas perdre le curseur, et il change ce
    // que les autres étapes peuvent référencer : on redessine alors.
    if (redessiner) {
      if (champs.tool) chargerSchema(champs.tool);
      return render();
    }
    majBoutonEnvoi();
  }

  /** Le seul élément dont l'aspect dépend de la saisie en cours. */
  function majBoutonEnvoi() {
    const d = state.compositionDraft;
    const btn = [...document.querySelectorAll("#connectors-detail-body button")].find(
      (b) => b.textContent === "Enregistrer en brouillon"
    );
    if (!btn || !d) return;
    btn.disabled =
      !String(d.name || "").trim() ||
      !(d.steps || []).some((e) => String(e.tool || "").trim());
  }

  function ajouterEtape(type) {
    state.compositionDraft?.steps.push(etapeVierge(type));
    render();
  }

  /** Repartir d'une composition existante, sans toucher à l'originale. */
  async function dupliquerComposition(comp) {
    await editerComposition(comp);
    const d = state.compositionDraft;
    if (!d) return;
    d.id = null;
    d.name = (d.name || "") + "_copie";
    render();
  }

  /** Reprendre une composition existante pour la corriger. */
  async function editerComposition(comp) {
    let det = state.compositionDetail;
    if (!det || det.id !== comp.id) {
      try {
        det = await api.getComposition(state.token, comp.id);
      } catch (err) {
        return S.setError(state, err.message || String(err));
      }
    }
    const steps = (Array.isArray(det.definition?.steps) ? det.definition.steps : []).map((e) => ({
      type: e.type || "tool",
      tool: e.tool || "",
      label: e.label || e.step_id || "",
      parametersTexte: JSON.stringify(e.parameters || {}, null, 2),
      message: (e.elicit || e.approval || {}).message || "",
      wait_seconds: (e.wait_until || {}).wait_seconds || 60,
    }));
    S.setCompositionDraft(state, {
      id: comp.id,
      name: det.name || comp.name || "",
      description: det.description || "",
      steps: steps.length ? steps : [etapeVierge()],
      erreur: "",
    });
    S.setSelectedCompositionId(state, null);
    S.setConnectorPanel(state, "composer");
    S.setShellMode(state, "connecteurs", "detail");
    render();
    for (const e of steps) chargerSchema(e.tool);
  }

  function retirerEtape(i) {
    const d = state.compositionDraft;
    if (!d || d.steps.length <= 1) return;
    d.steps.splice(i, 1);
    render();
  }

  function deplacerEtape(i, sens) {
    const d = state.compositionDraft;
    const j = i + sens;
    if (!d || j < 0 || j >= d.steps.length) return;
    [d.steps[i], d.steps[j]] = [d.steps[j], d.steps[i]];
    render();
  }

  function annulerComposition() {
    S.setCompositionDraft(state, null);
    S.setConnectorPanel(state, "detail");
    S.setSelectedConnectorId(state, "atelier:compositions");
    render();
  }

  async function enregistrerComposition() {
    const d = state.compositionDraft;
    if (!d) return;
    // Les paramètres sont saisis en JSON : on le dit à l'étape fautive
    // plutôt qu'en bas du formulaire, où l'utilisateur devrait chercher.
    const steps = [];
    let fautive = false;
    d.steps.forEach((e) => {
      const type = e.type || "tool";
      if (type !== "tool") {
        steps.push({
          type,
          label: (e.label || "").trim(),
          message: (e.message || "").trim(),
          wait_seconds: Number(e.wait_seconds) || 0,
        });
        return;
      }
      if (!String(e.tool || "").trim()) return;
      let parametres = {};
      const brut = String(e.parametersTexte ?? "{}").trim() || "{}";
      try {
        parametres = JSON.parse(brut);
        if (parametres === null || typeof parametres !== "object" || Array.isArray(parametres)) {
          throw new Error("attendu un objet");
        }
      } catch (err) {
        e.erreur = "Paramètres illisibles : " + (err.message || err);
        fautive = true;
        return;
      }
      steps.push({
        type: "tool",
        tool: e.tool.trim(),
        label: (e.label || "").trim(),
        parameters: parametres,
      });
    });
    if (fautive) return render();
    if (!steps.length) {
      d.erreur = "Aucune étape utilisable : renseignez au moins un outil.";
      return render();
    }
    try {
      const corps = {
        name: d.name.trim(),
        description: d.description.trim(),
        steps,
      };
      const cree = d.id
        ? await api.updateComposition(state.token, d.id, corps)
        : await api.createComposition(state.token, corps);
      const cible = cree?.id || d.id;
      S.setCompositionDraft(state, null);
      S.setConnectorPanel(state, "detail");
      await refreshAll();
      if (cible) await selectComposition(cible);
    } catch (err) {
      if (err.status === 401) return logout("Clé invalide");
      d.erreur = err.message || String(err);
      render();
    }
  }

  return {
    ouvrirBuilder,
    chargerSchema,
    editerComposition,
    dupliquerComposition,
    majBrouillon,
    majEtape,
    ajouterEtape,
    retirerEtape,
    deplacerEtape,
    annulerComposition,
    enregistrerComposition,
  };
}
