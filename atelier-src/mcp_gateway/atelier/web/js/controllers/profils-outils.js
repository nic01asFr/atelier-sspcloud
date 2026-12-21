/**
 * Les profils d'outils : lire, choisir, créer, modifier, activer, supprimer.
 *
 * Les données vivent dans `state.mcpProfiles` (la même lecture sert la création
 * d'un agent) ; l'état de la page (formulaire, erreur, travail en cours) dans
 * `state.profilsOutils`. Chaque geste relit les profils à la fin plutôt que de
 * deviner le résultat : la passerelle fait foi.
 */

import * as S from "../state.js";
import { CLE_NOUVEAU_PROFIL, cleDeProfil } from "../ui/profils-outils.js";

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

  const estActif = (p) => !!p && state.mcpProfiles?.active?.kind === p.kind && state.mcpProfiles?.active?.id === p.id;

  async function relire() {
    state.mcpProfiles = await api.getMcpProfiles(state.token);
    page().indisponible = "";
  }

  async function charger() {
    try {
      await relire();
    } catch (err) {
      if (err.status === 401) return logout("Clé invalide");
      page().indisponible = err.message || String(err);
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
        logout("Clé invalide");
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
    page().edition = { id: null, nom: "", description: "", choisis: new Set() };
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
    };
    page().erreur = "";
    render();
  }

  function changer(champ, valeur) {
    if (page().edition && (champ === "nom" || champ === "description")) page().edition[champ] = valeur;
  }

  function basculer(cle) {
    const c = page().edition?.choisis;
    if (!c) return;
    if (c.has(cle)) c.delete(cle);
    else c.add(cle);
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
    const avant = new Set((state.mcpProfiles?.custom || []).map((p) => p.id));
    const ok = await geste(e.id ? "Enregistrement…" : "Création…", async () => {
      // Modifier ne touche pas à la limite d'outils : elle n'est pas dite, la passerelle la garde.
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

  return { abandonnerLaSaisie, charger, selectionner, nouveau, modifier, changer, basculer, annuler, enregistrer, activer, supprimer, profilSelectionne, estActif };
}
