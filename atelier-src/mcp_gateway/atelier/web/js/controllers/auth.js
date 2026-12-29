/** Auth — login, logout, entrée hub. */

import * as api from "../api.js";
import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { readQuery } from "../core/router.js";
import { closeModal } from "../ui/modal.js";
import {
  refreshMcp,
  refreshProjects,
  refreshSessions,
  refreshMcpOverview,
  refreshPiloteOverview,
  veillerLesSessions,
} from "../services/catalog.js";

/**
 * @param {object} ctx
 */
export function createAuthController(ctx) {
  const { state, render, writeQuery, sessionActions, connectorActions } = ctx;

  /** Le message de l'écran de connexion ; vide, il s'efface. `faux` : c'est la clé qui est en cause. */
  function direAuSeuil(texte, faux = false) {
    $("login-error").textContent = texte;
    $("login-message").hidden = !texte;
    if (faux) $("owner-key").setAttribute("aria-invalid", "true");
    else $("owner-key").removeAttribute("aria-invalid");
  }

  function logout(msg) {
    // La session de navigation vit côté serveur : l'oublier ici ne
    // l'invaliderait pas. On la ferme sans attendre — se déconnecter ne doit
    // pas dépendre du réseau.
    api.clearAuthCookie();
    S.setToken(state, "");
    S.setSessionId(state, null);
    S.setProjects(state, []);
    S.setSessions(state, []);
    S.setMcpServers(state, {});
    S.setMessages(state, []);
    S.setBusy(state, false);
    S.setView(state, "code");
    S.setError(state, msg || "");
    closeModal(state);
    history.replaceState(null, "", "/");
    direAuSeuil(msg || "");
    render();
  }

  // La fiche lue par `reprendre`, que `enterHub` réutilise : elle était lue
  // deux fois de suite au démarrage.
  let metaDeReprise = null;

  async function enterHub() {
    const q = readQuery();
    S.setView(state, q.view);
    if (q.slug) S.setSlug(state, q.slug);
    try {
      // La reprise vient de lire la fiche : on ne la redemande pas.
      const meta = metaDeReprise || (await api.getMeta(state.token));
      metaDeReprise = null;
      S.setMeta(state, meta);
      ctx.apresMeta?.(meta);
      // « Ouvrir l'Atelier sur l'Assistant » : l'accueil, quand l'adresse ne dit rien.
      S.setView(state, S.vueDArrivee(location.search, meta));
      await Promise.all([refreshProjects(state), refreshSessions(state)]);
      veillerLesSessions(state, render);
      // Ce qui se lit partout : le badge « À valider », et la vue d'arrivée.
      ctx.apresEntree?.();
      if (state.view === "connecteurs") {
        await refreshMcp(state);
        await refreshMcpOverview(state);
        // Compositions, profils et clients distants : un échec se dit dans son bloc.
        try {
          await connectorActions?.chargerLaPage?.();
        } catch {
          /* la liste restera vide */
        }
      }
      // Arriver directement sur ?view=agent doit charger la liste, comme un
      // clic sur l'onglet le ferait.
      if (state.view === "agent") {
        try {
          await refreshPiloteOverview(state);
        } catch {
          /* pilote indisponible : l'écran le signalera */
        }
      }
      if (q.slug && state.view === "code") S.ensureExpanded(state, q.slug);
      if (q.session && state.view === "code") {
        await sessionActions.selectSession(q.session);
      } else {
        render();
      }
    } catch (err) {
      if (err.status === 401) {
        logout("Session expirée : saisissez à nouveau la clé.");
        return;
      }
      S.setError(state, err.message || String(err));
      render();
    }
  }

  async function onLogin(ev) {
    ev.preventDefault();
    const champ = $("owner-key");
    const key = champ.value.trim();
    // La clé ne sert qu'à ouvrir la session : on la retire du champ tout de
    // suite, et on ne la garde nulle part — ni état, ni stockage.
    champ.value = "";
    if (!key) {
      direAuSeuil("Saisissez la clé du propriétaire.", true);
      champ.focus();
      return;
    }
    direAuSeuil("");
    const bouton = $("login-entrer");
    bouton.disabled = true;
    try {
      await api.ouvrirSession(key);
      S.setToken(state, S.SESSION_OUVERTE);
      await enterHub();
    } catch (err) {
      S.setToken(state, "");
      if (err.status === 401) direAuSeuil("Cette clé n’est pas la bonne.", true);
      else if (!err.status || err.status >= 500) direAuSeuil("L’Atelier ne répond pas. Réessayez dans un instant.");
      else direAuSeuil(err.message || String(err));
      render();
      champ.focus();
    } finally {
      bouton.disabled = false;
    }
  }

  /**
   * Au démarrage : une session déjà ouverte se reprend par son cookie.
   *
   * Une clé laissée dans `localStorage` par une version précédente est
   * d'abord échangée contre ce cookie, puis effacée. Rend vrai si l'interface
   * est connectée.
   */
  async function reprendre() {
    await api.migrerAncienneCle(S.lireAncienneCle, S.oublierAncienneCle);
    try {
      metaDeReprise = await api.getMeta("");
    } catch {
      S.setToken(state, "");
      return false;
    }
    S.setToken(state, S.SESSION_OUVERTE);
    return true;
  }

  return { logout, enterHub, onLogin, reprendre };
}
