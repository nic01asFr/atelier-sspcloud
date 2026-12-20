/**
 * L'ajout guidé d'un connecteur : trois façons, la plus courante d'abord.
 *
 *   - une adresse (un service distant) : nom, adresse, jeton d'accès si besoin ;
 *   - un programme local : nom, commande, arguments ;
 *   - une déclaration collée (JSON), pour qui en a une toute faite.
 *
 * Les deux premiers construisent le bloc `mcpServers` à la place de la personne ;
 * ce module ne fait que valider et construire, sans réseau. Le jeton d'accès
 * est un secret : champ masqué, jamais recopié dans un message d'erreur.
 */

import { identifiantDepuisLeNom } from "../views/reglages.js";

export const MODES = Object.freeze({
  adresse: "Une adresse",
  programme: "Un programme local",
  json: "Coller une déclaration",
});

/**
 * Le bloc d'un service distant.
 * @returns {{ bloc: object } | { erreur: string }}
 */
export function blocDepuisAdresse({ nom, url, jeton = "", description = "" }) {
  const n = String(nom || "").trim();
  if (!n) return { erreur: "Donnez un nom au connecteur." };
  const id = identifiantDepuisLeNom(n);
  if (!id) return { erreur: "Ce nom ne donne pas d'identifiant : mettez au moins une lettre ou un chiffre." };
  const u = String(url || "").trim();
  if (!u) return { erreur: "Indiquez l'adresse du service." };
  if (!/^https?:\/\/[^\s/]+/i.test(u)) return { erreur: "L'adresse doit commencer par https:// (ou http://)." };
  const config = { url: u, _metadata: { name: n } };
  const d = String(description || "").trim();
  if (d) config._metadata.description = d;
  const t = String(jeton || "").trim();
  if (t) config.headers = { Authorization: /^bearer\s/i.test(t) ? t : `Bearer ${t}` };
  return { bloc: { [id]: config } };
}

/**
 * Le bloc d'un programme local : une commande et ses arguments, un par ligne.
 * @returns {{ bloc: object } | { erreur: string }}
 */
export function blocDepuisProgramme({ nom, commande, args = "" }) {
  const n = String(nom || "").trim();
  if (!n) return { erreur: "Donnez un nom au connecteur." };
  const id = identifiantDepuisLeNom(n);
  if (!id) return { erreur: "Ce nom ne donne pas d'identifiant : mettez au moins une lettre ou un chiffre." };
  const c = String(commande || "").trim();
  if (!c) return { erreur: "Indiquez la commande à lancer." };
  const liste = String(args || "")
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  const config = { command: c, _metadata: { name: n } };
  if (liste.length) config.args = liste;
  return { bloc: { [id]: config } };
}

function el(doc, balise, classe, texte) {
  const n = doc.createElement(balise);
  if (classe) n.className = classe;
  if (texte != null) n.textContent = texte;
  return n;
}

function champ(doc, id, libelle, controle, aide = "") {
  const ligne = el(doc, "div", "profil-champ");
  const e = el(doc, "label", "", libelle);
  e.setAttribute("for", id);
  controle.id = id;
  ligne.appendChild(e);
  ligne.appendChild(controle);
  if (aide) ligne.appendChild(el(doc, "p", "reglages-aide", aide));
  return ligne;
}

/**
 * @param {object} p
 * @param {"adresse"|"programme"|"json"} p.mode
 * @param {{ nom: string, url: string, jeton: string, description: string, commande: string, args: string }} p.valeurs
 * @param {{ mode: (m: string) => void, changer: (c: string, v: string) => void, ajouter: () => void, annuler: () => void }} p.actions
 */
export function formulaireAjout({ mode, valeurs, erreur = "", travail = "", actions, doc = document }) {
  const racine = el(doc, "form", "profil-form ajout-connecteur");
  racine.addEventListener("submit", (e) => {
    e.preventDefault();
    actions.ajouter();
  });
  const tete = el(doc, "header", "agent-detail-head");
  tete.appendChild(el(doc, "h2", "connectors-title", "Nouveau connecteur"));
  tete.appendChild(
    el(doc, "p", "connectors-lead", "Ses outils deviendront disponibles pour vos conversations et vos agents."),
  );
  racine.appendChild(tete);

  const choix = el(doc, "fieldset", "profil-choix ajout-modes");
  choix.appendChild(el(doc, "legend", "connectors-sub", "Comment le brancher"));
  for (const [cle, libelle] of Object.entries(MODES)) {
    const ligne = el(doc, "label", "profil-case");
    const r = el(doc, "input");
    r.type = "radio";
    r.name = "ajout-mode";
    r.value = cle;
    r.checked = mode === cle;
    r.addEventListener("change", () => actions.mode(cle));
    ligne.appendChild(r);
    ligne.appendChild(el(doc, "span", "", libelle));
    choix.appendChild(ligne);
  }
  racine.appendChild(choix);

  const zone = el(doc, "div", "reglages-etat");
  zone.setAttribute("aria-live", "polite");
  if (travail) zone.appendChild(el(doc, "p", "mcp-pool-travail", travail));
  if (erreur) zone.appendChild(el(doc, "p", "agent-form-error", erreur));
  racine.appendChild(zone);

  const texte = (id, cle, { type = "text", placeholder = "", secret = false } = {}) => {
    const i = el(doc, "input");
    i.type = type;
    i.value = valeurs[cle] || "";
    if (placeholder) i.placeholder = placeholder;
    if (secret) i.setAttribute("autocomplete", "off");
    i.addEventListener("input", () => actions.changer(cle, i.value));
    return i;
  };

  if (mode === "adresse") {
    racine.appendChild(champ(doc, "ajout-nom", "Nom", texte("ajout-nom", "nom", { placeholder: "Par exemple : Météo" })));
    racine.appendChild(
      champ(doc, "ajout-url", "Adresse du service", texte("ajout-url", "url", { type: "url", placeholder: "https://…/mcp" }), "Celle que donne le fournisseur du service."),
    );
    racine.appendChild(
      champ(doc, "ajout-jeton", "Jeton d'accès (si le service en demande un)", texte("ajout-jeton", "jeton", { type: "password", secret: true }), "Gardé à part, il ne s'affiche plus ensuite."),
    );
    racine.appendChild(champ(doc, "ajout-description", "À quoi il sert (facultatif)", texte("ajout-description", "description")));
  } else if (mode === "programme") {
    racine.appendChild(champ(doc, "ajout-nom", "Nom", texte("ajout-nom", "nom")));
    racine.appendChild(champ(doc, "ajout-commande", "Commande", texte("ajout-commande", "commande", { placeholder: "npx" })));
    const ta = el(doc, "textarea");
    ta.rows = 3;
    ta.value = valeurs.args || "";
    ta.spellcheck = false;
    ta.addEventListener("input", () => actions.changer("args", ta.value));
    racine.appendChild(champ(doc, "ajout-args", "Arguments (un par ligne)", ta));
  } else {
    const ta = el(doc, "textarea");
    ta.id = "mcp-import";
    ta.rows = 8;
    ta.placeholder = '{"mcpServers":{"nom":{"url":"https://…"}}}';
    ta.spellcheck = false;
    ta.value = valeurs.json || "";
    ta.addEventListener("input", () => actions.changer("json", ta.value));
    racine.appendChild(champ(doc, "mcp-import", "Déclaration (JSON)", ta, "Le format des clients MCP : { \"mcpServers\": { … } }."));
  }

  const gestes = el(doc, "div", "profil-gestes");
  const ok = el(doc, "button", "primary", travail ? "Analyse en cours…" : "Ajouter");
  ok.type = "submit";
  ok.id = "btn-mcp-import";
  ok.disabled = !!travail;
  gestes.appendChild(ok);
  const non = el(doc, "button", "ghost", "Annuler");
  non.type = "button";
  non.addEventListener("click", () => actions.annuler());
  gestes.appendChild(non);
  racine.appendChild(gestes);
  return racine;
}
