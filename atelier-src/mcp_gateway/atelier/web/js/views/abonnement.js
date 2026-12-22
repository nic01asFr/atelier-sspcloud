/**
 * « Compte Claude » dans Réglages : se connecter avec son abonnement, sans terminal.
 *
 * Trois temps : « Se connecter » (l'Atelier demande une adresse à Anthropic), la personne l'ouvre
 * dans son navigateur et accepte, puis colle ici le code que la page affiche. Le code part une fois,
 * le champ est vidé dès l'envoi, et rien ne le garde. Ensuite les modèles `claude-abonnement-*`
 * apparaissent dans le sélecteur de chaque conversation.
 *
 * Les mots : « compte », « abonnement », « code » ; jamais « token » ni « OAuth ».
 */

function el(balise, classe, texte) {
  const e = document.createElement(balise);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
}

function bouton(libelle, classe, onClick, { desactive = false } = {}) {
  const b = el("button", classe, libelle);
  b.type = "button";
  b.disabled = !!desactive;
  b.addEventListener("click", onClick);
  return b;
}

/** Une adresse qu'on peut ouvrir : https, chez Anthropic, rien d'autre. */
export function adresseSure(url) {
  try {
    const u = new URL(String(url || ""));
    return u.protocol === "https:" && /(^|\.)(claude\.ai|anthropic\.com|claude\.com)$/.test(u.hostname) ? u.href : "";
  } catch {
    return "";
  }
}

function formulaireDuCode(a, actions) {
  const form = el("form", "reglages-formulaire reglages-ajout");
  form.setAttribute("aria-label", "Terminer la connexion du compte Claude");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    actions.valider();
  });
  const sure = adresseSure(a.url);
  const ol = el("ol", "reglages-liste-modeles");
  const premiere = el("li");
  if (sure) {
    const lien = el("a", "", "Ouvrir la page d’Anthropic");
    lien.href = sure;
    lien.target = "_blank";
    lien.rel = "noopener noreferrer";
    premiere.appendChild(lien);
    premiere.appendChild(document.createTextNode(", se connecter et accepter."));
  } else {
    premiere.textContent = "L’adresse reçue n’est pas une page d’Anthropic : recommencez.";
  }
  ol.appendChild(premiere);
  ol.appendChild(el("li", "", "Copier le code que la page affiche, puis le coller ici."));
  form.appendChild(ol);

  const label = el("label", "reglages-champ");
  label.appendChild(el("span", "reglages-etiquette", "Code de la page d’Anthropic"));
  const input = el("input");
  input.type = "password";
  input.name = "code";
  input.className = "memoire-champ";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.setAttribute("autocapitalize", "off");
  input.value = a.code || "";
  const envoi = el("button", "primary btn-sm", "Terminer la connexion");
  envoi.type = "submit";
  envoi.disabled = !String(a.code || "").trim() || !!a.travail;
  input.addEventListener("input", () => {
    a.code = input.value;
    envoi.disabled = !input.value.trim();
  });
  label.appendChild(input);
  label.appendChild(el("span", "reglages-aide", "Il ne sert qu’une fois, ne s’affiche plus ensuite et n’est gardé nulle part."));
  form.appendChild(label);
  const gestes = el("div", "reglages-gestes");
  gestes.appendChild(envoi);
  gestes.appendChild(bouton("Annuler", "ghost btn-sm", () => actions.annuler()));
  form.appendChild(gestes);
  return form;
}

/**
 * Le sélecteur de modèle lit le catalogue une fois et le garde : ce qui change les
 * modèles (compte Claude, fournisseurs) le relit. En cas d'échec, le catalogue périmé
 * est oublié et le composeur le redemandera sans attendre.
 */
export async function relireLesModeles(state, api) {
  try {
    state.modelsCatalog = await api.listModels(state.token);
  } catch {
    state.modelsCatalog = null;
    state.modelsCatalogEssai = 0;
  }
}

/** La section « Compte Claude ». `actions` : `charger`, `demarrer`, `valider`, `annuler`, `deconnecter`, `demanderDeconnexion`. */
export function rendreAbonnement(corps, state, actions) {
  const a = state.reglages?.abonnement || {};
  const section = el("section", "reglages-section");
  section.setAttribute("aria-labelledby", "reglages-abonnement-titre");
  const entete = el("div", "reglages-section-tete");
  const h3 = el("h3", "", "Compte Claude");
  h3.id = "reglages-abonnement-titre";
  entete.appendChild(h3);
  section.appendChild(entete);
  section.appendChild(
    el(
      "p",
      "reglages-aide",
      "Utiliser votre abonnement Claude au lieu de SSPCloud ou d’Albert, conversation par conversation. La connexion reste dans un dossier réservé du pod : ni le relais ni les agents n’y touchent."
    )
  );
  const etat = el("div", "reglages-etat");
  etat.setAttribute("aria-live", "polite");
  if (a.travail) etat.appendChild(el("p", "mcp-pool-travail", a.travail));
  if (a.erreur) etat.appendChild(el("p", "agent-form-error", a.erreur));
  if (a.message) etat.appendChild(el("p", "reglages-ok", a.message));
  section.appendChild(etat);

  if (!a.charge) {
    if (!a.erreur) section.appendChild(el("p", "empty-hint", "Lecture de l’état du compte…"));
  } else if (a.url) {
    section.appendChild(formulaireDuCode(a, actions));
  } else if (a.etat?.connecte) {
    const ligne = el("div", "reglages-carte-tete");
    ligne.appendChild(el("span", "mcp-badge mcp-badge-ok", "connecté"));
    if (a.etat.compte) ligne.appendChild(el("span", "reglages-aide", a.etat.compte));
    section.appendChild(ligne);
    section.appendChild(
      el("p", "reglages-aide", "Les modèles « Compte Claude » sont dans le sélecteur de modèle de chaque conversation. Ce mode n’applique pas les réglages globaux de ~/.claude (crochets de wikichat notamment).")
    );
    const gestes = el("div", "reglages-gestes");
    if (a.aDeconnecter) {
      gestes.appendChild(bouton("Confirmer : déconnecter", "danger btn-sm", () => actions.deconnecter(), { desactive: !!a.travail }));
      gestes.appendChild(bouton("Garder", "ghost btn-sm", () => actions.demanderDeconnexion(false)));
    } else {
      gestes.appendChild(bouton("Déconnecter", "ghost btn-sm", () => actions.demanderDeconnexion(true)));
    }
    section.appendChild(gestes);
  } else {
    section.appendChild(el("span", "mcp-badge mcp-badge-off", "non connecté"));
    const gestes = el("div", "reglages-gestes");
    gestes.appendChild(bouton("Se connecter", "primary btn-sm", () => actions.demarrer(), { desactive: !!a.travail }));
    section.appendChild(gestes);
  }
  corps.appendChild(section);
}

export function createAbonnementActions({ state, api, render }) {
  const a = () => {
    const r = state.reglages;
    if (!r.abonnement) r.abonnement = { charge: false, etat: null, url: "", code: "", travail: "", erreur: "", message: "", aDeconnecter: false };
    return r.abonnement;
  };
  const message = (err) => err?.message || String(err);

  async function lire() {
    const e = a();
    try {
      e.etat = await api.lireAbonnement();
      e.erreur = "";
    } catch (err) {
      e.erreur = message(err);
    }
    e.charge = true;
    render();
  }

  return {
    charger: lire,
    async demarrer() {
      const e = a();
      Object.assign(e, { travail: "Demande d’une adresse de connexion à Anthropic…", erreur: "", message: "" });
      render();
      try {
        e.url = (await api.demarrerAbonnement()).url || "";
      } catch (err) {
        e.erreur = message(err);
      }
      e.travail = "";
      render();
    },
    async valider() {
      const e = a();
      const code = e.code;
      e.code = ""; // le code ne reste pas en mémoire de l'écran
      Object.assign(e, { travail: "Vérification du code…", erreur: "", message: "" });
      render();
      try {
        e.etat = await api.validerCodeAbonnement(code);
        e.url = "";
        await relireLesModeles(state, api);
        e.message = "Compte connecté : ses modèles sont dans le sélecteur.";
      } catch (err) {
        e.erreur = message(err);
        e.url = ""; // le code est à usage unique : on repart d'une nouvelle adresse
      }
      e.travail = "";
      render();
    },
    annuler() {
      const e = a();
      Object.assign(e, { url: "", code: "", erreur: "", message: "" });
      render();
    },
    demanderDeconnexion(oui) {
      a().aDeconnecter = !!oui;
      render();
    },
    async deconnecter() {
      const e = a();
      Object.assign(e, { aDeconnecter: false, travail: "Déconnexion…", erreur: "", message: "" });
      render();
      try {
        e.etat = await api.deconnecterAbonnement();
        await relireLesModeles(state, api);
        e.message = "Compte déconnecté.";
      } catch (err) {
        e.erreur = message(err);
      }
      e.travail = "";
      render();
    },
  };
}
