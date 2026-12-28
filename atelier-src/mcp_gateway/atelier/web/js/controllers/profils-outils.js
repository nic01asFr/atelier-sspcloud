/**
 * Les profils d'outils : lire, choisir, créer, modifier, activer, supprimer.
 *
 * Les données vivent dans `state.mcpProfiles` (la même lecture sert la création
 * d'un agent) ; l'état de la page (formulaire, erreur, travail en cours) dans
 * `state.profilsOutils`. Chaque geste relit les profils à la fin plutôt que de
 * deviner le résultat : la passerelle fait foi.
 */

import * as S from "../state.js";
import { CLE_NOUVEAU_PROFIL, cleDeProfil, connecteursDisponibles } from "../ui/profils-outils.js";
import {
  allowlistPourEnvoi,
  apresChoixDeService,
  basculerUnOutil,
  limiteDuProfil,
  nomsConserves,
  nomsDuService,
  reglerDesOutils,
  universDuProfil,
} from "../ui/profils-limite.js";

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {() => void} ctx.render
 * @param {(msg: string) => void} ctx.logout
 * @param {object} ctx.api
 * @param {(msg: string) => boolean} [ctx.confirmer]
 */
export function createProfilsOutils(ctx) {
  const { state, render, logout, api } = ctx;
  const confirmer = ctx.confirmer || ((msg) => globalThis.confirm?.(msg) ?? true);
  state.profilsOutils = state.profilsOutils || { edition: null, erreur: "", travail: "", indisponible: "" };
  const page = () => state.profilsOutils;

  function profilsTous() {
    const p = state.mcpProfiles;
    return [...(p?.org || []), ...(p?.custom || [])];
  }

  /** Le profil désigné par la sélection de la page, ou null. */
  function profilSelectionne() {
    const m = /^profil:(org|custom):(.+)$/.exec(state.selectedConnectorId || "");
    if (!m) return null;
    return profilsTous().find((p) => p.kind === m[1] && p.id === m[2]) || null;
  }

  /** Les outils par service, tels que la page Connecteurs les a lus ; `null` tant qu'ils ne le sont pas. */
  const outilsLus = () => (Array.isArray(state.toolsByService) && state.toolsByService.length ? state.toolsByService : null);
  const connecteurs = () => connecteursDisponibles(state.mcpOverview?.catalog);

  const estActif = (p) => !!p && state.mcpProfiles?.active?.kind === p.kind && state.mcpProfiles?.active?.id === p.id;

  async function relire() {
    state.mcpProfiles = await api.getMcpProfiles(state.token);
    page().indisponible = "";
  }

  async function charger() {
    try {
      await relire();
    } catch (err) {
      if (err.status === 401) return logout("Session expirée : saisissez à nouveau la clé.");
      page().indisponible = err.message || String(err);
    }
    // La table par defaut se lit avec les profils : meme page, memes outils.
    try {
      if (api.getAutorisations) state.autorisations = await api.getAutorisations(state.token);
    } catch {
      /* sans la table, la fiche ne montre que le defaut */
    }
  }

  /** Un geste qui parle à la passerelle : travail dit, erreur dite, jamais silencieux. */
  async function geste(libelle, faire) {
    page().erreur = "";
    page().travail = libelle;
    render();
    try {
      await faire();
      page().travail = "";
      return true;
    } catch (err) {
      page().travail = "";
      if (err.status === 401) {
        logout("Session expirée : saisissez à nouveau la clé.");
        return false;
      }
      page().erreur = err.message || String(err);
      return false;
    } finally {
      render();
    }
  }

  function ouvrirPage(cle) {
    S.setSelectedCompositionId(state, null);
    S.setSelectedConnectorId(state, cle);
    S.setConnectorPanel(state, "detail");
    S.setShellMode(state, "connecteurs", "detail");
    page().erreur = "";
    page().travail = "";
  }

  function selectionner(profil) {
    page().edition = null;
    ouvrirPage(cleDeProfil(profil.kind, profil.id));
    render();
  }

  function nouveau() {
    page().edition = { id: null, nom: "", description: "", choisis: new Set(), outils: null, liste: [], autorisations: {} };
    ouvrirPage(CLE_NOUVEAU_PROFIL);
    render();
  }

  function modifier() {
    const p = profilSelectionne();
    if (!p || p.kind !== "custom") return;
    page().edition = {
      id: p.id,
      nom: p.label || "",
      description: p.description || "",
      choisis: new Set([...(p.org_servers || []).map((i) => `org:${i}`), ...(p.registry_servers || []).map((i) => `registry:${i}`)]),
      // La limite d'outils : `null` = aucune ; `liste` garde la liste d'origine pour ne rien perdre de ce que l'écran ne montre pas.
      outils: limiteDuProfil(p),
      autorisations: { ...(p.autorisations || {}) },
      avaitDesAutorisations: Object.keys(p.autorisations || {}).length > 0,
      liste: [...(p.tool_allowlist || [])],
    };
    page().erreur = "";
    render();
  }

  function changer(champ, valeur) {
    if (page().edition && (champ === "nom" || champ === "description")) page().edition[champ] = valeur;
  }

  function basculer(cle) {
    const e = page().edition;
    const c = e?.choisis;
    if (!c) return;
    const ajoute = !c.has(cle);
    if (ajoute) c.add(cle);
    else c.delete(cle);
    // Sous limite, le service qu'on ajoute est proposé en entier, celui qu'on retire emporte ses outils.
    const services = outilsLus();
    const d = connecteurs().find((x) => `${x.portee}:${x.id}` === cle);
    if (e.outils && services && d) {
      e.outils = apresChoixDeService(e.outils, nomsDuService(d, services), ajoute, universDuProfil(c, connecteurs(), services));
    }
  }

  /** Cocher ou décocher un outil, ou une composition : la limite naît au premier décochage et disparaît quand tout est recoché. */
  function basculerOutil(nom) {
    const e = page().edition;
    const services = outilsLus();
    if (!e || !services) return;
    e.outils = basculerUnOutil(e.outils, nom, universDuProfil(e.choisis, connecteurs(), services));
  }

  /** Cocher ou décocher d'un geste tous les outils d'un service (ou toutes les compositions). */
  function reglerService(noms, coche) {
    const e = page().edition;
    const services = outilsLus();
    if (!e || !services) return;
    e.outils = reglerDesOutils(e.outils, noms, coche, universDuProfil(e.choisis, connecteurs(), services));
  }

  /** Demander ou executer : une valeur vide revient au defaut. */
  function autoriser(cle, valeur) {
    const e = page().edition;
    if (!e) return;
    if (valeur) e.autorisations[cle] = valeur;
    else delete e.autorisations[cle];
  }

  function annuler() {
    const edition = page().edition;
    page().edition = null;
    page().erreur = "";
    if (edition?.id) {
      ouvrirPage(cleDeProfil("custom", edition.id));
      render();
    } else {
      S.setSelectedConnectorId(state, null);
      S.setConnectorPanel(state, "home");
      S.setShellMode(state, "connecteurs", "list");
      render();
    }
  }

  async function enregistrer() {
    const e = page().edition;
    if (!e) return;
    const nom = e.nom.trim();
    if (!nom) {
      page().erreur = "Donnez un nom au profil.";
      render();
      return;
    }
    const choix = (portee) => [...e.choisis].filter((c) => c.startsWith(`${portee}:`)).map((c) => c.slice(portee.length + 1));
    const corps = { name: nom, description: e.description.trim(), org_servers: choix("org"), registry_servers: choix("registry") };
    // Ne dire les autorisations que s'il y en a, ou s'il faut effacer celles d'avant.
    if (e.avaitDesAutorisations || Object.keys(e.autorisations || {}).length) corps.autorisations = e.autorisations;
    // La limite d'outils ne se dit que si l'écran a lu les outils : sinon la passerelle garde celle qu'elle a.
    const services = outilsLus();
    if (services) {
      const universe = universDuProfil(e.choisis, connecteurs(), services);
      corps.tool_allowlist = allowlistPourEnvoi({
        outils: e.outils ?? null,
        universe,
        conserves: nomsConserves({ tool_allowlist: e.liste || [] }, connecteurs(), services),
      });
    }
    const avant = new Set((state.mcpProfiles?.custom || []).map((p) => p.id));
    const ok = await geste(e.id ? "Enregistrement…" : "Création…", async () => {
      state.mcpProfiles = e.id
        ? await api.updateMcpProfile(state.token, e.id, corps)
        : await api.createMcpProfile(state.token, corps);
    });
    if (!ok) return;
    const cree = e.id ? { id: e.id } : (state.mcpProfiles?.custom || []).find((p) => !avant.has(p.id));
    page().edition = null;
    if (cree) ouvrirPage(cleDeProfil("custom", cree.id));
    render();
  }

  async function activer() {
    const p = profilSelectionne();
    if (!p) return;
    await geste("Activation…", async () => {
      await api.activateMcpProfile(state.token, { kind: p.kind, id: p.id });
      await relire();
    });
  }

  async function supprimer() {
    const p = profilSelectionne();
    if (!p || p.kind !== "custom") return;
    const dit = estActif(p) ? " Il est actif : la passerelle reprendra son profil par défaut." : "";
    if (!confirmer(`Supprimer le profil « ${p.label || p.id} » ?${dit}`)) return;
    const ok = await geste("Suppression…", async () => {
      state.mcpProfiles = await api.deleteMcpProfile(state.token, p.id);
    });
    if (!ok) return;
    S.setSelectedConnectorId(state, null);
    S.setConnectorPanel(state, "home");
    S.setShellMode(state, "connecteurs", "list");
    render();
  }

  /** Quitter la page d'un profil pour autre chose : la saisie en cours ne reste pas. */
  function abandonnerLaSaisie() {
    page().edition = null;
  }

  return { abandonnerLaSaisie, charger, selectionner, nouveau, modifier, changer, basculer, basculerOutil, reglerService, autoriser, annuler, enregistrer, activer, supprimer, profilSelectionne, estActif };
}
