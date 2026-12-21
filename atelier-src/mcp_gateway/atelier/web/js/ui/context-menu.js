/**
 * Menu contextuel flottant.
 *
 * Ouvert par un clic droit ou par un bouton « … », il se manie aussi au
 * clavier : le focus va au premier geste, flèches haut et bas, Début et Fin se
 * déplacent en boucle, Échap referme et rend le focus à ce qui l'avait ouvert,
 * Tab referme. Les gestes portent le rôle `menuitem`.
 */

import { $ } from "../core/dom.js";
import { indiceSuivant } from "./menu-deroulant.js";

export function hideContextMenu(state, { rendreLeFocus = false } = {}) {
  const el = $("context-menu");
  const ouvreur = el?._ouvreur || null;
  if (el) {
    el.hidden = true;
    el._ouvreur = null;
  }
  if (state) state.contextMenu = null;
  if (rendreLeFocus && ouvreur && ouvreur.isConnected !== false) ouvreur.focus?.();
}

// Le focus courant ; `actif` est celui du document simulé des tests.
const focusCourant = () => document.activeElement || document.actif || null;

function gestes(el) {
  return [...el.querySelectorAll("button")].filter((b) => !b.disabled);
}

export function showContextMenu(state, x, y, items) {
  const el = $("context-menu");
  // Ce qui avait le focus à l'ouverture : c'est là que le focus revient à la fermeture.
  const actuel = focusCourant();
  el._ouvreur = actuel && actuel !== document.body ? actuel : null;
  el.innerHTML = "";
  for (const item of items) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = item.danger ? "ctx-danger" : "";
    btn.setAttribute("role", "menuitem");
    btn.textContent = item.label;
    btn.disabled = item.disabled || false;
    btn.addEventListener("click", () => {
      hideContextMenu(state);
      item.action?.();
    });
    el.appendChild(btn);
  }
  el.hidden = false;
  const rect = el.getBoundingClientRect();
  const maxX = window.innerWidth - rect.width - 8;
  const maxY = window.innerHeight - rect.height - 8;
  el.style.left = `${Math.min(x, maxX)}px`;
  el.style.top = `${Math.min(y, maxY)}px`;
  // Ouvert au clavier ou au toucher, le menu prend le focus ; au clic droit aussi, sans gêne.
  gestes(el)[0]?.focus?.();
}

export function bindContextMenu(state) {
  document.addEventListener("click", (e) => {
    const menu = $("context-menu");
    if (!menu || menu.hidden) return;
    // Le clic qui vient d'ouvrir le menu (sur son bouton « … ») ne doit pas le refermer aussitôt.
    const ouvreur = menu._ouvreur;
    if (menu.contains(e.target) || (ouvreur && ouvreur.contains?.(e.target))) return;
    hideContextMenu(state);
  });
  document.addEventListener("keydown", (e) => {
    const menu = $("context-menu");
    if (!menu || menu.hidden) return;
    if (e.key === "Escape") {
      hideContextMenu(state, { rendreLeFocus: true });
      return;
    }
    if (e.key === "Tab") {
      hideContextMenu(state);
      return;
    }
    const liste = gestes(menu);
    const courant = liste.indexOf(focusCourant());
    const suivant = indiceSuivant(e.key, courant, liste.length);
    if (suivant >= 0) {
      e.preventDefault();
      liste[suivant].focus();
    }
  });
}
