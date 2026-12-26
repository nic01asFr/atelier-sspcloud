/**
 * Ce que l'on fait d'une exécution de composition : la lire, y répondre quand
 * elle attend, l'annuler, la relancer, lancer une composition, confirmer ce
 * qu'elle engage, libérer le GPU qu'elle attend.
 *
 * Sorti de `connectors.js`, qui portait aussi la fabrique d'une composition :
 * les deux familles évoluent à part.
 *
 * L'écran des exécutions se redessine en place (`rafraichirLaZone`) : un
 * redessin complet de la fiche arracherait le focus d'un champ en cours de
 * frappe, et ramènerait la page en haut.
 */

import { empreinteDeLecture } from "../ui/empreinte-lecture.js";
import * as apiReel from "../api.js";
import * as S from "../state.js";
import { openModal as ouvrirLaFenetre } from "../ui/modal.js";
import { estConfirmationRequise, fenetreDesEngagements } from "../ui/engagements.js";
import {
  construireContenuDesExecutions,
  ecrireLEtatDeLaVeille,
  majCompteursARebours,
  memoriserLeFocus,
  remplacerLeContenu,
  rendreLeFocus,
  ID_ZONE,
} from "../ui/zone-executions.js";

const LIMITE_COMPOSITION = 15;
const LIMITE_VUE_D_ENSEMBLE = 30;
const EN_COURS = new Set(["running", "suspended"]);

const attendLeGpu = (run) => run?.state?.suspension?.reason === "ressource" && run.state.suspension.genre === "gpu";

/**
 * @param {{state: object, render: Function, logout: Function, api?: object, openModal?: Function,
 *          confirm?: Function, apresLaFenetre?: Function, ouvrirConversation?: Function}} ctx
 */
export function createExecutionsActions(ctx) {
  const { state, render, logout } = ctx;
  const api = ctx.api || apiReel;
  const ouvrirFenetre = ctx.openModal || ouvrirLaFenetre;
  const confirmer = ctx.confirm || ((texte) => globalThis.confirm(texte));
  // Une fenêtre ouverte depuis une fenêtre serait refermée avec elle : on attend que la première ait fini.
  const apresLaFenetre = ctx.apresLaFenetre || ((fn) => setTimeout(fn, 0));

  // Ce que la dernière lecture a rendu : si rien n'a changé, on ne redessine rien.
  let signature = "";
  const self = {};

  // ── Redessiner ──────────────────────────────────────────────────────

  /** Redessine la zone des exécutions sur place ; faux si elle n'est pas à l'écran. */
  function rafraichirLaZone() {
    const zone = document.getElementById(ID_ZONE);
    if (!zone) return false;
    const memo = memoriserLeFocus(zone);
    const contenu = construireContenuDesExecutions(state, self, { maintenant: Date.now() });
    if (!remplacerLeContenu(zone, contenu)) return false;
    rendreLeFocus(zone, memo);
    ecrireLEtatDeLaVeille(zone, state.veilleExecutions);
    return true;
  }

  function uneListeEstAuFocus() {
    const zone = document.getElementById(ID_ZONE);
    const actif = document.activeElement || document.actif;
    return !!(zone && actif && String(actif.tagName).toLowerCase() === "select" && zone.contains(actif));
  }

  /** La zone sur place si elle est là, l'écran entier sinon. */
  function redessiner() {
    if (!rafraichirLaZone()) render();
  }

  /** L'état de la veille, écrit là où il est affiché. */
  function majVeille() {
    ecrireLEtatDeLaVeille(document, state.veilleExecutions);
  }

  function majCompteurs() {
    majCompteursARebours(document, Date.now());
  }

  /** Enveloppe commune : une erreur s'affiche en bannière, elle n'interrompt pas l'écran. */
  async function withErreur(fn) {
    const avait = !!state.error;
    try {
      S.setError(state, "");
      await fn();
    } catch (err) {
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
      // Le message du serveur est déjà une phrase pour la personne : on ne le reformule pas.
      state.error = err.message || String(err);
    }
    if (state.error || avait) render();
    else redessiner();
  }

  // ── Lire ────────────────────────────────────────────────────────────

  /** Ce que l'écran montre : une composition, ou la vue d'ensemble. `null` hors de ces écrans. */
  function porteeDesExecutions() {
    if (state.view !== "connecteurs") return null;
    if (state.selectedCompositionId) return { type: "composition", id: state.selectedCompositionId };
    if (state.selectedConnectorId === "atelier:compositions" && state.connectorPanel !== "composer") return { type: "toutes" };
    return null;
  }

  function criteres() {
    const f = state.executionsFiltre || {};
    const c = {};
    if (f.status) c.status = f.status;
    if (f.composition_id) c.composition_id = f.composition_id;
    return c;
  }

  /**
   * Relit la liste affichée, l'exécution ouverte et, si elle compte, la file du GPU.
   * Rejette si la lecture échoue : c'est la veille qui le dit, sans toucher à ce qui est affiché.
   */
  async function lireLesExecutions() {
    const portee = porteeDesExecutions();
    if (!portee) return { rapide: false };
    const jeton = state.token;
    const toujours = () => {
      const p = porteeDesExecutions();
      return state.token === jeton && !!p && p.type === portee.type && p.id === portee.id;
    };
    const demande =
      portee.type === "composition"
        ? { composition_id: portee.id, limit: LIMITE_COMPOSITION }
        : { ...criteres(), limit: LIMITE_VUE_D_ENSEMBLE };
    const lue = await api.listCompositionRuns(jeton, demande);
    const runs = Array.isArray(lue?.runs) ? lue.runs : [];

    const ouvert = state.compositionRunOuvert;
    let ouvertLu = ouvert;
    if (ouvert) {
      try {
        ouvertLu = await api.getCompositionRun(jeton, ouvert.id);
      } catch (err) {
        if (err.status !== 404) throw err;
        ouvertLu = null;
      }
    }
    let gpu = state.fileDuGpu;
    if (portee.type === "toutes" || attendLeGpu(ouvertLu)) gpu = await api.fileDuGpu(jeton);

    // La personne est passée ailleurs pendant la lecture : ce qui revient n'a plus d'écran.
    if (!toujours()) return { rapide: false, perime: true };
    if (portee.type === "composition") S.setCompositionRuns(state, runs);
    else S.setExecutionsGlobales(state, runs);
    // Une exécution ouverte à la main pendant la lecture n'est pas celle qu'on a relue.
    if ((state.compositionRunOuvert?.id || null) === (ouvert?.id || null)) S.setCompositionRunOuvert(state, ouvertLu);
    S.setFileDuGpu(state, gpu);

    const rapide = runs.some((r) => EN_COURS.has(r.status)) || EN_COURS.has(ouvertLu?.status);
    const nouvelle = empreinteDeLecture([portee, runs, state.compositionRunOuvert, gpu, state.executionsFiltre]);
    // Une liste déroulante qu'on est en train de choisir se refermerait sous les doigts : on attend la lecture suivante.
    if (nouvelle !== signature && !uneListeEstAuFocus()) {
      signature = nouvelle;
      redessiner();
    }
    return { rapide };
  }

  /** Relit après un geste : redessine toujours, une erreur de lecture est celle de la veille. */
  async function relire() {
    try {
      signature = "";
      await lireLesExecutions();
    } catch {
      /* la veille dit « lecture impossible » et retente */
    }
    redessiner();
  }

  /** Les exécutions de la composition ouverte ; la chronologie ouverte se relit avec. */
  async function chargerExecutions(compId) {
    if (state.selectedCompositionId !== compId) return;
    await relire();
  }

  /** La vue d'ensemble, à l'arrivée sur la fiche du service Compositions. */
  async function chargerVueDEnsemble() {
    S.setExecutionsGlobales(state, null);
    S.setFileDuGpu(state, null);
    S.setCompositionRunOuvert(state, null);
    await relire();
  }

  /** Change un filtre de la vue d'ensemble et relit la liste. */
  async function filtrerExecutions(filtre) {
    S.setExecutionsFiltre(state, { ...(state.executionsFiltre || {}), ...(filtre || {}) });
    await relire();
  }

  // ── Ouvrir ──────────────────────────────────────────────────────────

  /**
   * Ouvre la chronologie d'une exécution ; un second appel la referme, sauf `basculer: false`
   * (« Répondre », « Ouvrir l'exécution fille » : on veut la voir, pas la fermer).
   */
  async function ouvrirExecution(runId, { basculer = true } = {}) {
    const ouverte = state.compositionRunOuvert && state.compositionRunOuvert.id === runId;
    if (ouverte && basculer) {
      S.setCompositionRunOuvert(state, null);
      return redessiner();
    }
    if (ouverte) return;
    await withErreur(async () => {
      const run = await api.getCompositionRun(state.token, runId);
      S.setCompositionRunOuvert(state, run);
      if (attendLeGpu(run)) S.setFileDuGpu(state, await api.fileDuGpu(state.token));
    });
    // Venu du bandeau, on arrive sur la carte : le clavier et le lecteur d'écran la trouvent d'emblée.
    if (!basculer) document.getElementById(`pause-titre-${runId}`)?.focus();
  }

  // ── Répondre à une pause ────────────────────────────────────────────

  /** Retient ce qui se tape dans une carte de pause, sans rien redessiner. */
  function noterSaisie(runId, champ, valeur) {
    S.setPauseSaisie(state, runId, champ, valeur);
  }

  /** « Continuer d'attendre » : la personne a vu l'attente et la laisse courir. */
  function continuerAAttendre(run) {
    S.acquitterPause(state, run.id);
    redessiner();
  }

  /**
   * Envoie la réponse d'une pause. Un refus du serveur (400 : réponse mal formée ; 409 : l'exécution n'attend
   * plus) reste dans la carte, qui ne se ferme pas ; une réponse reçue relit l'exécution.
   */
  async function repondre(run, valeurs) {
    if (state.pauseEnvoi[run.id]) return;
    S.setPauseEnvoi(state, run.id, true);
    S.setPauseErreur(state, run.id, "");
    redessiner();
    try {
      await api.reprendreExecution(state.token, run.id, valeurs);
    } catch (err) {
      S.setPauseEnvoi(state, run.id, false);
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
      S.setPauseErreur(state, run.id, err.message || String(err));
      return redessiner();
    }
    S.viderPauseSaisies(state, run.id);
    S.setPauseEnvoi(state, run.id, false);
    await relire();
  }

  // ── Annuler, relancer ───────────────────────────────────────────────

  async function annulerExecution(run) {
    if (!confirmer("Annuler cette exécution ? Un appel d'outil déjà parti ira à son terme.")) return;
    await withErreur(async () => {
      await api.cancelCompositionRun(state.token, run.id, "Annulée depuis l'écran");
      await relire();
    });
  }

  /**
   * Relance à l'étape qui a manqué ; une étape incertaine demande d'abord un accord, et une relance qui
   * engage le quota la confirmation de ses engagements.
   */
  async function relancerExecution(run) {
    await withErreur(async () => {
      let options = {};
      let reponse;
      try {
        reponse = await api.retryCompositionRun(state.token, run.id, options);
      } catch (err) {
        if (err.status !== 409) throw err;
        if (!confirmer(`${err.message}\n\nLa rejouer quand même ?`)) return;
        options = { confirmer: true };
        reponse = await api.retryCompositionRun(state.token, run.id, options);
      }
      if (estConfirmationRequise(reponse)) {
        confirmerLesEngagements(reponse, {
          rappeler: (jeton) => api.retryCompositionRun(state.token, run.id, { ...options, confirmation: jeton }),
          apres: relire,
        });
        return;
      }
      await relire();
    });
  }

  // ── Les engagements ─────────────────────────────────────────────────

  /**
   * Montre ce que l'action engage ; « Confirmer » la rappelle avec le jeton, « Annuler » n'appelle rien.
   * Une erreur du rappel (la limite de runs, un jeton refusé) reste dans la fenêtre, telle que le serveur la dit.
   *
   * @param {object} reponse  la réponse `confirmation_requise`
   * @param {{rappeler: (jeton: string) => Promise<any>, apres?: Function}} o
   */
  function confirmerLesEngagements(reponse, { rappeler, apres }) {
    apresLaFenetre(() =>
      ouvrirFenetre(
        state,
        fenetreDesEngagements(reponse, {
          onSubmit: async () => {
            const suite = await rappeler(reponse.jeton);
            if (estConfirmationRequise(suite)) {
              throw new Error("Le serveur demande encore une confirmation : fermez cette fenêtre et recommencez.");
            }
            if (apres) await apres(suite);
          },
        })
      )
    );
  }

  /** Libérer le détenteur du GPU : il le perd, c'est la décision de la personne seule. */
  async function libererLeDetenteur(run, detenteur, options = {}) {
    const nom = detenteur ?? run?.state?.suspension?.detenteur ?? "";
    const service = Boolean(options?.service ?? run?.state?.suspension?.service);
    ouvrirFenetre(state, {
      title: service ? "Suspendre le service" : "Libérer le détenteur du GPU",
      lead: service
        ? `Le service « ${nom} » est suspendu : sa session s'arrête, son volume est conservé, et il se rallume sur demande. ` +
          "C'est votre décision, jamais celle d'un agent. L'exécution en file prendra la place à son tour."
        : (nom ? `Le projet « ${nom} » perd le GPU : ce qu'il y calcule s'arrête. ` : "Le détenteur actuel perd le GPU : ce qu'il y calcule s'arrête. ") +
          "C'est votre décision, jamais celle d'un agent. L'exécution en file prendra la place à son tour.",
      size: "md",
      submitLabel: service ? "Suspendre le service" : "Libérer le détenteur",
      fields: [],
      onSubmit: async () => {
        try {
          await api.libererLeDetenteur(state.token, run.id);
        } catch (err) {
          if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
          throw err;
        }
        await relire();
      },
    });
  }

  // ── Lancer ──────────────────────────────────────────────────────────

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
    ouvrirFenetre(state, {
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

  /** Ce que donne un lancement : le résultat s'affiche sous la composition, et la liste se relit. */
  async function apresLeLancement(comp, inputs, res) {
    // Un mot d'état en bannière ne disait ni ce qui était sorti, ni quelle étape avait cédé.
    S.setCompositionRun(state, { ...res, composition_id: comp.id, inputs });
    render();
    await chargerExecutions(comp.id);
  }

  async function lancerAvec(comp, inputs) {
    await withErreur(async () => {
      const res = await api.actOnComposition(state.token, comp.id, "execute", { inputs });
      if (estConfirmationRequise(res)) {
        confirmerLesEngagements(res, {
          rappeler: (jeton) => api.actOnComposition(state.token, comp.id, "execute", { inputs, confirmation: jeton }),
          apres: (suite) => apresLeLancement(comp, inputs, suite),
        });
        return;
      }
      await apresLeLancement(comp, inputs, res);
    });
  }

  Object.assign(self, {
    chargerExecutions,
    chargerVueDEnsemble,
    filtrerExecutions,
    lireLesExecutions,
    porteeDesExecutions,
    ouvrirExecution,
    annulerExecution,
    relancerExecution,
    repondre,
    noterSaisie,
    continuerAAttendre,
    libererLeDetenteur,
    confirmerLesEngagements,
    runComposition,
    rafraichirLaZone,
    majVeille,
    majCompteursARebours: majCompteurs,
    ouvrirConversation: (id) => ctx.ouvrirConversation?.(id),
  });
  return self;
}
