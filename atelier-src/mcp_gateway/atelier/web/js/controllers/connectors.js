/** Connecteurs MCP — sélection, toggle, import, suppression. */

import * as api from "../api.js";
import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { refreshMcpOverview } from "../services/catalog.js";
import { openModal } from "../ui/modal.js";
import { etapeVierge } from "../views/composition-builder.js";

/**
 * @param {object} ctx
 */
export function createConnectorActions(ctx) {
  const { state, render, renderMcp, logout } = ctx;

  async function refreshAll() {
    await refreshMcpOverview(state);
    await chargerCompositions();
    await chargerClientsDistants();
    S.syncShellModeFromSelection(state);
    render();
  }

  /** Qui s'est branché sur cet Atelier depuis l'extérieur. */
  async function chargerClientsDistants() {
    try {
      const j = await api.listerClientsDistants(state.token);
      S.setClientsDistants(state, j.clients || []);
    } catch {
      S.setClientsDistants(state, []);
    }
  }

  /** Débrancher un client : son accord, ses jetons et lui-même. */
  async function revoquerClientDistant(client) {
    const nom = client.nom || client.client_id;
    if (!window.confirm(`Débrancher « ${nom} » ? Il devra être réautorisé.`)) return;
    await withErreur(async () => {
      await api.revoquerClientDistant(state.token, client.client_id);
      await chargerClientsDistants();
    });
  }

  async function chargerCompositions() {
    try {
      const j = await api.listCompositions(state.token);
      S.setCompositions(state, j.compositions || []);
    } catch {
      S.setCompositions(state, []);
    }
    // Le classement des services vient de la même source que la sélection
    // d'outils d'un agent : une seule taxonomie pour toute l'application.
    try {
      const t = await api.mcpTools(state.token);
      S.setToolsByService(state, t.services || []);
    } catch {
      S.setToolsByService(state, []);
    }
  }

  async function selectComposition(id) {
    S.setSelectedCompositionId(state, id);
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "detail");
    S.setShellMode(state, "connecteurs", "detail");
    state.compositionDetail = null;
    S.setCompositionRuns(state, null);
    S.setCompositionRunOuvert(state, null);
    render();
    try {
      state.compositionDetail = await api.getComposition(state.token, id);
    } catch (err) {
      S.setError(state, err.message || String(err));
    }
    render();
    await chargerExecutions(id);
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

  /** Activer une composition la rend appelable ; la désactiver la retire. */
  async function toggleComposition(comp) {
    await withErreur(async () => {
      if (comp.status === "production") {
        await api.actOnComposition(state.token, comp.id, "demote");
      } else {
        const verdict = await api.actOnComposition(state.token, comp.id, "validate");
        if (verdict && verdict.ok === false) {
          throw new Error(
            "validation échouée : " + (verdict.errors || []).join(", ")
          );
        }
        await api.actOnComposition(state.token, comp.id, "promote");
      }
      await chargerCompositions();
      if (state.selectedCompositionId === comp.id) {
        state.compositionDetail = await api.getComposition(state.token, comp.id);
      }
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

  async function deleteComposition(comp) {
    if (!confirm(`Supprimer la composition « ${comp.name} » ?`)) return;
    await withErreur(async () => {
      await api.deleteComposition(state.token, comp.id);
      if (state.selectedCompositionId === comp.id) {
        S.setSelectedCompositionId(state, null);
        state.compositionDetail = null;
        S.setConnectorPanel(state, "home");
      }
      await chargerCompositions();
    });
  }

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

  function select(kind, id) {
    S.setSelectedCompositionId(state, null);
    S.setSelectedConnectorId(state, `${kind}:${id}`);
    S.setConnectorPanel(state, "detail");
    S.setShellMode(state, "connecteurs", "detail");
    render();
  }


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

  function clearSelection() {
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "home");
    S.setShellMode(state, "connecteurs", "list");
    render();
  }

  function showHome() {
    S.setSelectedCompositionId(state, null);
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "home");
    S.setShellMode(state, "connecteurs", "detail");
    render();
  }

  function openNew() {
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "new");
    S.setShellMode(state, "connecteurs", "detail");
    S.setError(state, "");
    render();
  }

  function cancelNew() {
    S.setConnectorPanel(state, "home");
    S.setError(state, "");
    render();
  }

  async function toggleMcp(name, enabled) {
    try {
      await api.setMcpEnabled(state.token, name, enabled);
      await refreshAll();
    } catch (err) {
      if (err.status === 401) return logout("Clé invalide");
      S.setError(state, err.message || String(err));
      render();
    }
  }

  async function deleteMcp(name) {
    try {
      await api.deleteMcpServer(state.token, name);
      S.setSelectedConnectorId(state, null);
      S.setShellMode(state, "connecteurs", "list");
      await refreshAll();
    } catch (err) {
      if (err.status === 401) return logout("Clé invalide");
      S.setError(state, err.message || String(err));
      render();
    }
  }

  async function importMcp() {
    const raw = $("mcp-import")?.value.trim();
    if (!raw) return;
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch {
      S.setError(state, "JSON invalide");
      render();
      return;
    }
    const block = parsed.mcpServers || parsed;
    if (!block || typeof block !== "object" || Array.isArray(block)) {
      S.setError(state, "Attendu { mcpServers: { … } }");
      render();
      return;
    }
    try {
      // Enregistrer ne suffit pas : tant qu'on ne l'a pas joint, on ignore ce
      // qu'il apporte et s'il répond. On enchaîne donc le sondage, et on dit
      // où l'on en est — l'écran restait muet pendant tout ce temps.
      S.setMcpTravail(state, "Enregistrement du service…");
      S.setError(state, "");
      render();
      await api.importMcpServers(state.token, block);
      S.setMcpTravail(state, "Analyse : on demande ses outils…");
      render();
      try {
        await api.reprobeMcpPool(state.token);
      } catch {
        // Un sondage qui échoue n'annule pas l'ajout : le service est
        // enregistré, son état se lira dans la liste.
      }
      S.setMcpTravail(state, "");
      S.setConnectorPanel(state, "home");
      await refreshAll();
    } catch (err) {
      S.setMcpTravail(state, "");
      if (err.status === 401) return logout("Clé invalide");
      S.setError(state, err.message || String(err));
      render();
    }
  }

  async function reprobePool() {
    try {
      S.setMcpTravail(state, "Analyse des services…");
      render();
      await api.reprobeMcpPool(state.token);
      S.setMcpTravail(state, "");
      await refreshAll();
    } catch (err) {
      S.setMcpTravail(state, "");
      if (err.status === 401) return logout("Clé invalide");
      S.setError(state, err.message || String(err));
      render();
    }
  }

  return {
    select,
    chargerCompositions,
    chargerClientsDistants,
    revoquerClientDistant,
    selectComposition,
    ouvrirExecution,
    annulerExecution,
    relancerExecution,
    toggleComposition,
    runComposition,
    deleteComposition,
    clearSelection,
    showHome,
    openNew,
    cancelNew,
    toggleMcp,
    deleteMcp,
    importMcp,
    reprobePool,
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
