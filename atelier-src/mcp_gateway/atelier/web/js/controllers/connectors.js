/** Connecteurs MCP — sélection, toggle, import, suppression. */

import * as apiReel from "../api.js";
import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { refreshMcpOverview } from "../services/catalog.js";
import { openModal } from "../ui/modal.js";
import { estConfirmationRequise } from "../ui/engagements.js";
import { createExecutionsActions } from "./executions.js";
import { createBrouillonActions } from "./composition-brouillon.js";
import { createProfilsOutils } from "./profils-outils.js";
import { blocDepuisAdresse, blocDepuisProgramme } from "../ui/ajout-connecteur.js";

/**
 * @param {object} ctx
 */
export function createConnectorActions(ctx) {
  const { state, render, renderMcp, logout } = ctx;
  // L'API et les fenêtres sont injectables : une épreuve les remplace sans réseau ni page.
  const api = ctx.api || apiReel;

  // Deux familles d'actions ont leur fichier : ce que l'on fait d'une exécution,
  // et la fabrique d'une composition. Elles rappellent ce fichier-ci pour
  // relire la liste ou rouvrir une composition.
  const executions = createExecutionsActions({
    state,
    render,
    logout,
    api,
    openModal: ctx.openModal,
    confirm: ctx.confirm,
    apresLaFenetre: ctx.apresLaFenetre,
    ouvrirConversation: ctx.ouvrirConversation,
  });
  const brouillon = createBrouillonActions({
    state,
    render,
    logout,
    refreshAll: () => refreshAll(),
    selectComposition: (id) => selectComposition(id),
  });

  const profils = createProfilsOutils({ state, render, logout, api, confirmer: ctx.confirmerProfil });

  async function refreshAll() {
    await refreshMcpOverview(state);
    await profils.charger();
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

  /** La personne regle « demander ou executer » sur la fiche d'un connecteur. */
  async function reglerAutorisation(service, outil, valeur) {
    await withErreur(async () => {
      state.autorisations = await api.reglerAutorisation(service, outil, valeur);
    });
  }

  async function rendreLibresLesLectures(service) {
    await withErreur(async () => {
      state.autorisations = await api.rendreLibresLesLectures(service);
    });
  }

  function demanderDelegation(clientId) {
    state.delegationAConfirmer = clientId;
    render();
  }

  /** Désigner (ou retirer) le client qui décide à la place de la personne. */
  async function deleguerClientDistant(client, oui) {
    state.delegationAConfirmer = "";
    await withErreur(async () => {
      await api.deleguerClientDistant(client.client_id, oui);
      await chargerClientsDistants();
    });
  }

  /**
   * Ce que la page Connecteurs lit en arrivant, quel que soit le chemin (onglet
   * ou adresse). `apres` redessine à chaque arrivée : la plus lente ne retient pas les autres.
   */
  async function chargerLaPage(apres = () => {}) {
    await Promise.all(
      [chargerCompositions(), profils.charger(), chargerClientsDistants()].map((lecture) => lecture.then(apres)),
    );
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
    S.setReconfirmation(state, null);
    S.setCompositionRuns(state, null);
    S.setCompositionRunOuvert(state, null);
    render();
    try {
      state.compositionDetail = await api.getComposition(state.token, id);
    } catch (err) {
      S.setError(state, err.message || String(err));
    }
    render();
    await executions.chargerExecutions(id);
  }

  /**
   * Activer une composition la rend appelable ; la désactiver la retire.
   * Activer une composition qui engage le quota demande d'abord l'accord de la personne : le serveur ne
   * promeut rien tant qu'elle n'a pas confirmé, et le dit au lieu d'échouer.
   */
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
        const reponse = await api.actOnComposition(state.token, comp.id, "promote");
        if (estConfirmationRequise(reponse)) {
          executions.confirmerLesEngagements(reponse, {
            rappeler: (jeton) => api.actOnComposition(state.token, comp.id, "promote", { confirmation: jeton }),
            apres: async () => {
              await apresActivation(comp);
              render();
            },
          });
          return;
        }
      }
      await apresActivation(comp);
    });
  }

  async function apresActivation(comp) {
    await chargerCompositions();
    if (state.selectedCompositionId === comp.id) {
      state.compositionDetail = await api.getComposition(state.token, comp.id);
    }
  }

  /**
   * Remet une variante obsolète à jour de son outil. Le serveur refuse (409) si
   * elle ne s'y accorde plus : rien n'est écrit, et la fiche montre le message
   * et ce qui cloche, au lieu d'une bannière qui disparaîtrait.
   */
  async function reconfirmerLaSource(comp) {
    S.setReconfirmation(state, null);
    S.setError(state, "");
    try {
      await api.reconfirmerLaSource(state.token, comp.id);
    } catch (err) {
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
      if (err.status === 409) {
        S.setReconfirmation(state, {
          id: comp.id,
          message: err.detail?.message || err.message,
          problemes: Array.isArray(err.detail?.problemes) ? err.detail.problemes : [],
        });
      } else {
        S.setError(state, err);
      }
      render();
      return;
    }
    await withErreur(() => apresActivation(comp));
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
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
      S.setError(state, err.message || String(err));
    }
    render();
  }

  function select(kind, id) {
    profils.abandonnerLaSaisie();
    S.setSelectedCompositionId(state, null);
    S.setSelectedConnectorId(state, `${kind}:${id}`);
    S.setConnectorPanel(state, "detail");
    S.setShellMode(state, "connecteurs", "detail");
    render();
    // La fiche du service Compositions montre les exécutions de toutes les compositions.
    if (kind === "atelier" && id === "compositions") executions.chargerVueDEnsemble();
  }


  function clearSelection() {
    profils.abandonnerLaSaisie();
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "home");
    S.setShellMode(state, "connecteurs", "list");
    render();
  }

  function showHome() {
    profils.abandonnerLaSaisie();
    S.setSelectedCompositionId(state, null);
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "home");
    S.setShellMode(state, "connecteurs", "detail");
    render();
  }

  function openNew() {
    profils.abandonnerLaSaisie();
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "new");
    S.setShellMode(state, "connecteurs", "detail");
    S.setError(state, "");
    render();
  }

  function cancelNew() {
    // Quitter le formulaire efface la saisie, jeton compris.
    ajout().erreur = "";
    ajout().valeurs = { nom: "", url: "", jeton: "", description: "", commande: "", args: "", json: "" };
    S.setConnectorPanel(state, "home");
    S.setError(state, "");
    render();
  }

  async function toggleMcp(name, enabled) {
    try {
      await api.setMcpEnabled(state.token, name, enabled);
      await refreshAll();
    } catch (err) {
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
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
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
      S.setError(state, err.message || String(err));
      render();
    }
  }

  const ajout = () => state.ajoutConnecteur;

  function ajoutMode(mode) {
    ajout().mode = mode;
    ajout().erreur = "";
    render();
  }

  function ajoutChanger(champ, valeur) {
    if (champ in ajout().valeurs) ajout().valeurs[champ] = valeur;
  }

  /** « Ajouter » : construit le bloc selon la façon choisie, puis l'enregistre comme une déclaration collée. */
  async function ajouterGuide() {
    const { mode, valeurs } = ajout();
    if (mode === "json") return importMcp();
    const r = mode === "programme" ? blocDepuisProgramme(valeurs) : blocDepuisAdresse(valeurs);
    if (r.erreur) {
      ajout().erreur = r.erreur;
      render();
      return;
    }
    ajout().erreur = "";
    const ok = await importerBloc(r.bloc);
    // Le jeton ne reste pas en mémoire de la page une fois envoyé.
    if (ok) ajout().valeurs = { nom: "", url: "", jeton: "", description: "", commande: "", args: "", json: "" };
  }

  async function importMcp() {
    const raw = (ajout().valeurs.json || $("mcp-import")?.value || "").trim();
    if (!raw) {
      ajout().erreur = "Collez une déclaration.";
      render();
      return;
    }
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch {
      ajout().erreur = "JSON invalide";
      render();
      return;
    }
    const block = parsed.mcpServers || parsed;
    if (!block || typeof block !== "object" || Array.isArray(block)) {
      ajout().erreur = "Attendu { mcpServers: { … } }";
      render();
      return;
    }
    ajout().erreur = "";
    await importerBloc(block);
  }

  /** @returns {Promise<boolean>} vrai si le connecteur est enregistré. */
  async function importerBloc(block) {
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
      return true;
    } catch (err) {
      S.setMcpTravail(state, "");
      if (err.status === 401) {
        logout("Session expirée : saisissez à nouveau la clé.");
        return false;
      }
      // Le refus se dit dans le formulaire, à côté de ce qui l'a causé.
      ajout().erreur = err.message || String(err);
      render();
      return false;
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
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
      S.setError(state, err.message || String(err));
      render();
    }
  }

  return {
    ...executions,
    ...brouillon,
    profils,
    select,
    chargerLaPage,
    chargerCompositions,
    chargerClientsDistants,
    revoquerClientDistant,
    demanderDelegation,
    deleguerClientDistant,
    reglerAutorisation,
    rendreLibresLesLectures,
    selectComposition,
    toggleComposition,
    reconfirmerLaSource,
    deleteComposition,
    clearSelection,
    showHome,
    openNew,
    cancelNew,
    toggleMcp,
    deleteMcp,
    importMcp,
    ajouterGuide,
    ajoutMode,
    ajoutChanger,
    reprobePool,
  };
}
