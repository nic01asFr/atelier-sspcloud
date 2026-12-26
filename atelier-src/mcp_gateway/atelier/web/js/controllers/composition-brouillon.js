/**
 * La fabrique d'une composition : le brouillon, ses étapes, son enregistrement.
 *
 * Sorti de `connectors.js`, qui portait aussi les exécutions : les deux
 * familles évoluent à part.
 *
 * Le brouillon (`state.compositionDraft`) garde pour chaque étape l'objet que
 * le moteur lit ; `poser` n'écrit que la clé visée. Une saisie ne redessine
 * pas l'écran (le curseur se perdrait) : elle met l'état à jour, relance la
 * vérification en direct et retouche en place ce qui en dépend. Seuls les
 * changements de structure appellent `render()`.
 */

import * as apiReelle from "../api.js";
import * as S from "../state.js";
import {
  brouillonDepuis,
  brouillonVide,
  corpsPourServeur,
  dupliquerEtape as copierEtape,
  entreesAffichees,
  entreesCitees,
  etapeVierge,
  identifiantUnique,
  renommerEntree as reecrireCitations,
} from "../ui/compositeur/definition.js";
import { entreesTypees, lancerEssai } from "../ui/compositeur/essai.js";
import { essaiDe } from "../ui/compositeur/panneau-essai.js";
import { creerVerificateur } from "../ui/compositeur/verification.js";
import { majBoutonEnvoi, majVerdict, rafraichirEntrees, rafraichirEssai, rafraichirResume } from "../views/composition-builder.js";

/** Écrit `valeur` à `chemin` dans `objet` ; `undefined` retire la clé. Crée les objets intermédiaires. */
export function fixer(objet, chemin, valeur) {
  let courant = objet;
  for (let k = 0; k < chemin.length - 1; k += 1) {
    const cle = chemin[k];
    if (courant[cle] === null || typeof courant[cle] !== "object" || Array.isArray(courant[cle])) {
      if (valeur === undefined) return;
      courant[cle] = {};
    }
    courant = courant[cle];
  }
  const derniere = chemin[chemin.length - 1];
  if (valeur === undefined) delete courant[derniere];
  else courant[derniere] = valeur;
}

/** Les outils qu'une étape appelle : le sien, celui d'une boucle, celui d'une interrogation. */
function outilsDeLEtape(etape) {
  const noms = [etape.tool, (etape.foreach && etape.foreach.do && etape.foreach.do.tool) || "", (etape.wait_until && etape.wait_until.poll && etape.wait_until.poll.tool) || ""];
  return noms.filter((n) => typeof n === "string" && n.trim() && !n.includes("${"));
}

/**
 * @param {{state: object, render: Function, logout: Function,
 *          refreshAll: Function, selectComposition: Function,
 *          api?: object, minuterie?: object, delaiMs?: number}} ctx
 *   `api`, `minuterie` et `delaiMs` ne servent qu'aux tests.
 */
export function createBrouillonActions(ctx) {
  const { state, render, logout, refreshAll, selectComposition } = ctx;
  const api = ctx.api || apiReelle;

  const verificateur = creerVerificateur({
    // Sans nom, le serveur refuserait la requête avant de la lire : on lui donne celui qu'il se donnerait lui-même.
    lire: () => {
      const d = state.compositionDraft;
      if (!d) return null;
      const corps = corpsPourServeur(d);
      return corps.name ? corps : { ...corps, name: "brouillon" };
    },
    verifier: (corps) => api.verifierComposition(state.token, corps),
    poser: (verdict) => S.setCompositionVerification(state, verdict),
    surMaj: () => majVerdict(state),
    surNonAutorise: () => logout("Session expirée : saisissez à nouveau la clé."),
    minuterie: ctx.minuterie,
    delaiMs: ctx.delaiMs,
  });

  // Les entrées citées, telles qu'on les a montrées : la section ne se redessine que si elles changent.
  let citeesMontrees = "";

  function ouvrirLeBrouillon(brouillon) {
    S.setSelectedCompositionId(state, null);
    S.setSelectedConnectorId(state, null);
    S.setCompositionDraft(state, brouillon);
    S.setCompositionVerification(state, null);
    S.setCompositionEchantillons(state, {});
    S.setConnectorPanel(state, "composer");
    S.setShellMode(state, "connecteurs", "detail");
    citeesMontrees = entreesCitees(brouillon.steps).join(",");
    render();
  }

  // ---- Fabrique d'une composition ------------------------------------

  function ouvrirBuilder() {
    verificateur.annuler();
    ouvrirLeBrouillon(brouillonVide());
  }

  /** Après une saisie : ce qui en dépend, retouché en place. */
  function apresSaisie(etape = null) {
    const d = state.compositionDraft;
    if (!d) return;
    majBoutonEnvoi(d);
    if (etape) {
      rafraichirResume(etape);
      const citees = entreesCitees(d.steps).join(",");
      if (citees !== citeesMontrees) {
        citeesMontrees = citees;
        rafraichirEntrees();
      }
    }
    verificateur.demander();
  }

  function majBrouillon(champs) {
    const d = state.compositionDraft;
    if (!d) return;
    Object.assign(d, champs, { erreur: "" });
    apresSaisie();
  }

  /**
   * Schéma d'un outil, retenu le temps de la fabrique.
   *
   * Le formulaire d'une étape en dépend : sans schéma, on ne peut proposer
   * que des lignes « nom — valeur ». On les garde pour ne pas les redemander à
   * chaque frappe, et on redessine quand un schéma arrive.
   */
  async function chargerSchema(nomOutil) {
    if (!nomOutil) return;
    const d = state.compositionDraft;
    if (!d) return;
    if (d.schemas[nomOutil] !== undefined) return;
    d.schemas[nomOutil] = null;
    try {
      d.schemas[nomOutil] = await api.mcpToolSchema(state.token, nomOutil);
    } catch {
      d.schemas[nomOutil] = null;
    }
    if (state.connectorPanel === "composer" && state.compositionDraft === d) render();
  }

  /**
   * Écrit une clé de l'étape n° i : `poser(0, ["parameters", "query"], "x")`.
   * `undefined` retire la clé. Rien d'autre ne bouge.
   */
  function poser(i, chemin, valeur, redessiner = false, options = {}) {
    const d = state.compositionDraft;
    const etape = d && d.steps[i];
    if (!etape) return;
    fixer(etape, chemin, valeur);
    d.erreur = "";
    if (options.chargerSchema) chargerSchema(options.chargerSchema);
    if (redessiner) {
      apresSaisie(etape);
      return render();
    }
    apresSaisie(etape);
  }

  /** Modifie plusieurs clés de premier niveau d'un coup. */
  function majEtape(i, champs, redessiner = false) {
    const d = state.compositionDraft;
    const etape = d && d.steps[i];
    if (!etape) return;
    for (const [cle, valeur] of Object.entries(champs)) fixer(etape, [cle], valeur);
    d.erreur = "";
    if (champs.tool) chargerSchema(champs.tool);
    apresSaisie(etape);
    if (redessiner) render();
  }

  /** Renomme une clé d'un objet de l'étape, sans changer l'ordre des autres. */
  function renommerCle(i, chemin, ancien, nouveau) {
    const d = state.compositionDraft;
    const etape = d && d.steps[i];
    if (!etape) return;
    let objet = etape;
    for (const c of chemin) objet = objet && objet[c];
    if (!objet || typeof objet !== "object" || !(ancien in objet) || ancien === nouveau) return;
    const entrees = Object.entries(objet).map(([k, v]) => [k === ancien ? nouveau : k, v]);
    for (const k of Object.keys(objet)) delete objet[k];
    for (const [k, v] of entrees) objet[k] = v;
    apresSaisie(etape);
  }

  function redessiner() {
    render();
  }

  function ajouterEtape(genre) {
    const d = state.compositionDraft;
    if (!d) return;
    const neuve = etapeVierge(genre, d.steps.map((e) => e.step_id));
    d.steps.push(neuve);
    d.ui.ouvertes[neuve.step_id] = true;
    d.ui.focus = neuve.step_id;
    apresSaisie();
    render();
  }

  function dupliquerEtape(i) {
    const d = state.compositionDraft;
    if (!d || !d.steps[i]) return;
    const copie = copierEtape(d.steps[i], d.steps.map((e) => e.step_id));
    d.steps.splice(i + 1, 0, copie);
    d.ui.ouvertes[copie.step_id] = true;
    d.ui.focus = copie.step_id;
    apresSaisie();
    render();
  }

  function retirerEtape(i) {
    const d = state.compositionDraft;
    if (!d || d.steps.length <= 1) return;
    const [retiree] = d.steps.splice(i, 1);
    delete d.ui.ouvertes[retiree.step_id];
    delete d.ui.essais[retiree.step_id];
    apresSaisie();
    render();
  }

  function deplacerEtape(i, sens) {
    const d = state.compositionDraft;
    const j = i + sens;
    if (!d || j < 0 || j >= d.steps.length) return;
    [d.steps[i], d.steps[j]] = [d.steps[j], d.steps[i]];
    apresSaisie();
    render();
  }

  // ---- Entrées déclarées -------------------------------------------------

  function schemaDuBrouillon(d) {
    if (!d.input_schema || typeof d.input_schema !== "object") d.input_schema = { type: "object", properties: {}, required: [] };
    d.input_schema.properties ||= {};
    if (!Array.isArray(d.input_schema.required)) d.input_schema.required = [];
    return d.input_schema;
  }

  /** Modifie une entrée ; une entrée seulement citée se déclare par là. */
  function majEntree(nom, champs) {
    const d = state.compositionDraft;
    if (!d) return;
    const schema = schemaDuBrouillon(d);
    const declaree = schema.properties[nom];
    const propriete = declaree || { type: "string", title: nom };
    schema.properties[nom] = propriete;
    if ("type" in champs) propriete.type = champs.type;
    if ("description" in champs) {
      if (champs.description) propriete.description = champs.description;
      else delete propriete.description;
    }
    if ("requis" in champs) {
      const autres = schema.required.filter((r) => r !== nom);
      schema.required = champs.requis ? [...autres, nom] : autres;
    } else if (!declaree && !schema.required.includes(nom)) {
      // Une entrée citée est obligatoire tant qu'on ne dit pas le contraire, comme le fait le serveur.
      schema.required.push(nom);
    }
    verificateur.demander();
  }

  function ajouterEntree() {
    const d = state.compositionDraft;
    if (!d) return;
    const schema = schemaDuBrouillon(d);
    const nom = identifiantUnique("entree", entreesAffichees(d).map((e) => e.nom));
    schema.properties[nom] = { type: "string", title: nom };
    rafraichirEntrees();
    verificateur.demander();
  }

  function retirerEntree(nom) {
    const d = state.compositionDraft;
    if (!d) return;
    const schema = schemaDuBrouillon(d);
    delete schema.properties[nom];
    schema.required = schema.required.filter((r) => r !== nom);
    rafraichirEntrees();
    verificateur.demander();
  }

  /** Renomme une entrée et ses citations. `true`, ou le texte de ce qui l'empêche. */
  function renommerEntree(ancien, nouveau) {
    const d = state.compositionDraft;
    if (!d) return "Aucun brouillon.";
    if (!nouveau || ancien === nouveau) return nouveau ? true : "Une entrée a besoin d’un nom.";
    if (!/^[A-Za-z_][\w-]*$/.test(nouveau)) return "Un nom s’écrit avec des lettres, des chiffres et des soulignés, sans espace.";
    if (entreesAffichees(d).some((e) => e.nom === nouveau)) return `« ${nouveau} » existe déjà.`;
    const schema = schemaDuBrouillon(d);
    if (ancien in schema.properties) {
      schema.properties = Object.fromEntries(Object.entries(schema.properties).map(([k, v]) => [k === ancien ? nouveau : k, k === ancien && v && v.title === ancien ? { ...v, title: nouveau } : v]));
      schema.required = schema.required.map((r) => (r === ancien ? nouveau : r));
    }
    reecrireCitations(d.steps, ancien, nouveau);
    citeesMontrees = entreesCitees(d.steps).join(",");
    verificateur.demander();
    render();
    return true;
  }

  // ---- Essai d'une étape --------------------------------------------------

  async function essayerEtape(i, confirmer = false) {
    const d = state.compositionDraft;
    const etape = d && d.steps[i];
    if (!etape) return;
    const essai = essaiDe(d, etape.step_id);
    essai.etat = "en_cours";
    rafraichirEssai(etape.step_id);
    const sortie = await lancerEssai({
      api,
      token: state.token,
      etape,
      entrees: entreesTypees(essai.entrees, d.input_schema),
      echantillons: state.compositionEchantillons || {},
      confirmer,
    });
    if (state.compositionDraft !== d) return;
    if (sortie.etat === "non_autorise") {
      essai.etat = "repos";
      return logout("Session expirée : saisissez à nouveau la clé.");
    }
    Object.assign(essai, { resultat: undefined, chemins: undefined, erreur: "", raison: "", suite: "", duree_ms: undefined }, sortie);
    if (sortie.etat === "ok") {
      // Les champs réellement rendus deviennent proposables aux étapes suivantes : l'écran se redessine.
      S.setCompositionEchantillons(state, { ...(state.compositionEchantillons || {}), [etape.step_id]: sortie.resultat });
      return render();
    }
    rafraichirEssai(etape.step_id);
  }

  // ---- Ouvrir, copier, enregistrer, quitter ---------------------------------

  /** Repartir d'une composition existante, sans toucher à l'originale. */
  async function dupliquerComposition(comp) {
    return editerComposition(comp, { copie: true });
  }

  /** Reprendre une composition existante pour la corriger. */
  async function editerComposition(comp, { copie = false } = {}) {
    let det = state.compositionDetail;
    if (!det || det.id !== comp.id) {
      try {
        det = await api.getComposition(state.token, comp.id);
      } catch (err) {
        return S.setError(state, err.message || String(err));
      }
    }
    verificateur.annuler();
    const brouillon = brouillonDepuis(det, { copie });
    ouvrirLeBrouillon(brouillon);
    for (const etape of brouillon.steps) for (const outil of outilsDeLEtape(etape)) chargerSchema(outil);
    verificateur.maintenant();
  }

  function annulerComposition() {
    verificateur.annuler();
    S.setCompositionDraft(state, null);
    S.setCompositionVerification(state, null);
    S.setConnectorPanel(state, "detail");
    S.setSelectedConnectorId(state, "atelier:compositions");
    render();
  }

  /**
   * Enregistre le brouillon : les étapes telles que le moteur les lit, et le
   * schéma d'entrée. Rend la composition enregistrée, ou `null` si le serveur
   * l'a refusée (son message est alors sous le formulaire).
   */
  async function enregistrerComposition() {
    const d = state.compositionDraft;
    if (!d) return null;
    if (!String(d.name || "").trim()) {
      d.erreur = "Donnez un nom à la composition.";
      render();
      return null;
    }
    try {
      const corps = corpsPourServeur(d);
      const cree = d.id ? await api.updateComposition(state.token, d.id, corps) : await api.createComposition(state.token, corps);
      const cible = (cree && cree.id) || d.id;
      verificateur.annuler();
      S.setCompositionDraft(state, null);
      S.setCompositionVerification(state, null);
      S.setConnectorPanel(state, "detail");
      await refreshAll();
      if (cible) await selectComposition(cible);
      return cree || { id: cible, name: corps.name };
    } catch (err) {
      if (err.status === 401) {
        logout("Session expirée : saisissez à nouveau la clé.");
        return null;
      }
      d.erreur = err.message || String(err);
      render();
      return null;
    }
  }

  return {
    ouvrirBuilder,
    chargerSchema,
    editerComposition,
    dupliquerComposition,
    majBrouillon,
    majEtape,
    poser,
    renommerCle,
    redessiner,
    ajouterEtape,
    dupliquerEtape,
    retirerEtape,
    deplacerEtape,
    majEntree,
    ajouterEntree,
    retirerEntree,
    renommerEntree,
    essayerEtape,
    annulerComposition,
    enregistrerComposition,
    verifierMaintenant: () => verificateur.maintenant(),
  };
}
