/**
 * « Messages par SMS » dans Réglages : écrire au numéro du téléphone de l'Atelier, et recevoir la réponse de l'Assistant.
 *
 * Trois choses à y faire : dire où est le relais du téléphone et coller son jeton, ouvrir ou couper, voir si cela marche.
 * Le jeton part une fois et ne revient jamais : le champ est vidé dès l'envoi. Le numéro admis n'est pas ici : il est inscrit
 * sur le téléphone, et l'écran dit seulement s'il l'est.
 */

import { ilYA } from "./github.js";

const ETATS = {
  coupee: ["mcp-badge", "coupé"],
  ouverture: ["mcp-badge mcp-badge-warn", "ouverture en cours"],
  connectee: ["mcp-badge mcp-badge-ok", "en service"],
  telephone_absent: ["mcp-badge mcp-badge-warn", "téléphone injoignable"],
  injoignable: ["mcp-badge mcp-badge-err", "relais injoignable"],
  acces_refuse: ["mcp-badge mcp-badge-err", "jeton refusé"],
  en_panne: ["mcp-badge mcp-badge-err", "en panne"],
};
const SUITES = {
  telephone_absent: "Le relais répond, mais le téléphone ne s’y est pas annoncé : vérifiez qu’il est allumé et connecté.",
  injoignable: "L’Atelier réessaie tout seul. Vos messages attendent sur le téléphone.",
  acces_refuse: "Le jeton a été retiré, a expiré, ou n’a pas le droit « ligne » : créez-en un autre sur la page des accès du relais.",
  en_panne: "Coupez puis rouvrez les SMS ; si cela revient, le journal de l’Atelier dit pourquoi.",
};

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

/** Ce que l'écran dit du téléphone et des envois, une phrase par ligne. */
export function resumeDeLaLigne(l) {
  const lignes = [];
  if (SUITES[l.connexion]) lignes.push(SUITES[l.connexion]);
  if (l.connexion === "connectee") {
    const t = l.telephone || {};
    if (t.numero_admis === false) lignes.push("Aucun numéro n’est inscrit sur le téléphone : il ignore tous les messages.");
    if (t.sms_ouvert === false) lignes.push("Les SMS sont coupés sur le téléphone lui-même : ouvrez-les aussi dans l’application « Ligne ».");
    if (typeof t.batterie === "number") lignes.push(`Batterie du téléphone : ${t.batterie} %${t.en_charge ? ", en charge" : ""}.`);
    if (t.retenus > 0) {
      lignes.push(`Gardé${t.retenus > 1 ? "s" : ""} sur le téléphone aujourd’hui, car pris pour un code de connexion : ${t.retenus}.`);
    }
  }
  if (l.sms || l.envois_du_jour) lignes.push(`Réponses envoyées aujourd’hui : ${l.envois_du_jour || 0} sur ${l.envois_par_jour}.`);
  if (l.en_attente) lignes.push(`En attente : ${l.en_attente}.`);
  return lignes;
}

function champ(etiquette, { nom, type = "text", valeur, placeholder = "", aide, onInput }) {
  const label = el("label", "reglages-champ");
  label.appendChild(el("span", "reglages-etiquette", etiquette));
  const input = el("input", "memoire-champ");
  input.type = type;
  input.name = nom;
  input.value = valeur || "";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.setAttribute("autocapitalize", "off");
  if (placeholder) input.placeholder = placeholder;
  input.addEventListener("input", () => onInput(input.value));
  label.appendChild(input);
  if (aide) label.appendChild(el("span", "reglages-aide", aide));
  return label;
}

function formulaire(x, actions) {
  const f = x.formulaire;
  const form = el("form", "reglages-formulaire");
  form.setAttribute("aria-label", "Relier le téléphone de l’Atelier");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    actions.enregistrer();
  });
  const pret = () => !!f.adresse.trim() && !!f.jeton.trim() && !x.travail;
  const envoi = el("button", "primary btn-sm", "Enregistrer");
  envoi.type = "submit";
  envoi.disabled = !pret();
  const changer = (cle) => (valeur) => {
    f[cle] = valeur;
    envoi.disabled = !pret();
  };
  form.appendChild(
    champ("Adresse du relais", { nom: "adresse", type: "url", valeur: f.adresse, placeholder: "https://exemple.fr", aide: "Le service auquel le téléphone est relié.", onInput: changer("adresse") })
  );
  form.appendChild(
    champ("Jeton « ligne »", { nom: "jeton", type: "password", valeur: f.jeton, aide: "À créer sur la page des accès du relais. Il part une fois et ne s’affiche plus ensuite.", onInput: changer("jeton") })
  );
  const gestes = el("div", "reglages-gestes");
  gestes.appendChild(envoi);
  if (x.ligne.jeton_present) gestes.appendChild(bouton("Annuler", "ghost btn-sm", () => actions.fermer()));
  form.appendChild(gestes);
  return form;
}

/** L'écran. `actions` : `charger()`, `relier()`, `fermer()`, `enregistrer()`, `ouvrir(oui)`, `demanderRetrait(oui)`, `retirer()`, `voir(id)`. */
export function rendreLigne(corps, state, actions) {
  const x = state.reglages?.ligne || {};
  const section = el("section", "reglages-section");
  section.setAttribute("aria-labelledby", "reglages-ligne-titre");
  const entete = el("div", "reglages-section-tete");
  const h3 = el("h3", "", "Messages par SMS");
  h3.id = "reglages-ligne-titre";
  entete.appendChild(h3);
  const l = x.ligne;
  if (l) {
    const [classe, libelle] = ETATS[l.connexion] || ETATS.coupee;
    entete.appendChild(el("span", classe, libelle));
  }
  section.appendChild(entete);
  section.appendChild(
    el(
      "p",
      "reglages-aide",
      "Écrivez au numéro du téléphone de l’Atelier : l’Assistant vous répond par SMS. Il ne répond qu’à votre numéro, inscrit sur le téléphone. Un SMS ne vaut jamais accord : ce qui demande un « Oui » se confirme ici."
    )
  );

  const etat = el("div", "reglages-etat");
  etat.setAttribute("aria-live", "polite");
  if (x.travail) etat.appendChild(el("p", "mcp-pool-travail", x.travail));
  if (x.erreur) etat.appendChild(el("p", "agent-form-error", x.erreur));
  if (x.message) etat.appendChild(el("p", "reglages-ok", x.message));
  section.appendChild(etat);
  corps.appendChild(section);

  if (!l) {
    if (!x.erreur) section.appendChild(el("p", "empty-hint", "Lecture du réglage…"));
    return section;
  }

  for (const phrase of resumeDeLaLigne(l)) section.appendChild(el("p", "reglages-aide", phrase));
  if (l.dernier_echec) {
    const quand = ilYA(new Date(l.dernier_echec.quand * 1000).toISOString());
    section.appendChild(el("p", "reglages-aide", `Dernière réponse non envoyée${quand ? ` (${quand})` : ""} : ${l.dernier_echec.raison}.`));
  }

  if (x.formulaire) {
    section.appendChild(formulaire(x, actions));
    return section;
  }
  const occupe = { desactive: !!x.travail };
  const gestes = el("div", "reglages-gestes");
  if (l.sms) gestes.appendChild(bouton("Couper les SMS", "ghost btn-sm", () => actions.ouvrir(false), occupe));
  else gestes.appendChild(bouton("Ouvrir les SMS", "primary btn-sm", () => actions.ouvrir(true), occupe));
  if (l.conversation && actions.voir) gestes.appendChild(bouton("Voir la conversation", "ghost btn-sm", () => actions.voir(l.conversation)));
  gestes.appendChild(bouton("Changer le relais ou le jeton", "ghost btn-sm", () => actions.relier(), occupe));
  if (x.confirmerRetrait) {
    gestes.appendChild(bouton("Confirmer : couper et retirer le jeton", "danger btn-sm", () => actions.retirer(), occupe));
    gestes.appendChild(bouton("Garder", "ghost btn-sm", () => actions.demanderRetrait(false)));
  } else {
    gestes.appendChild(bouton("Retirer le jeton", "ghost btn-sm", () => actions.demanderRetrait(true), occupe));
  }
  section.appendChild(gestes);
  return section;
}

/**
 * Les gestes : `/v1/ligne` (écrire demande la session de l'interface).
 * @param {{ state: object, api: object, render: Function, voir?: (id: string) => void, attendre?: (ms: number) => Promise<void> }} deps
 */
export function createLigneActions({ state, api, render, voir, attendre = (ms) => new Promise((suite) => setTimeout(suite, ms)) }) {
  const g = () => {
    if (!state.reglages) state.reglages = {};
    if (!state.reglages.ligne) {
      state.reglages.ligne = { ligne: null, erreur: "", message: "", travail: "", formulaire: null, confirmerRetrait: false };
    }
    return state.reglages.ligne;
  };
  const vierge = (adresse = "") => ({ adresse, jeton: "" });

  function recevoir(ligne) {
    const x = g();
    x.ligne = ligne;
    if (!ligne.jeton_present && !x.formulaire) x.formulaire = vierge(ligne.adresse);
  }

  async function agir(travail, fn, message) {
    const x = g();
    Object.assign(x, { travail, erreur: "", message: "", confirmerRetrait: false });
    render();
    let fait = false;
    try {
      recevoir(await fn());
      x.message = message;
      fait = true;
    } catch (err) {
      x.erreur = err?.message || String(err);
    }
    x.travail = "";
    render();
    return fait;
  }

  return {
    voir,
    recevoir,
    async charger() {
      const x = g();
      try {
        recevoir(await api.lireLigne());
        x.erreur = "";
      } catch (err) {
        x.erreur = err?.message || String(err);
      }
      render();
    },
    relier() {
      const x = g();
      x.formulaire = vierge(x.ligne?.adresse);
      x.message = "";
      render();
    },
    fermer() {
      g().formulaire = null;
      render();
    },
    async enregistrer() {
      const x = g();
      const { adresse, jeton } = x.formulaire;
      x.formulaire = null; // le jeton ne reste pas en mémoire de l'écran
      const fait = await agir(
        "Enregistrement…",
        () => api.reglerLigne({ adresse: adresse.trim(), jeton: jeton.trim() }),
        "Téléphone relié. Les SMS s’ouvrent avec le bouton ci-dessous."
      );
      if (fait && x.ligne.sms) x.message = "Téléphone relié.";
      if (!fait) x.formulaire = vierge(adresse);
      render();
    },
    async ouvrir(oui) {
      const fait = await agir(oui ? "Ouverture…" : "Fermeture…", () => api.reglerLigne({ sms: oui }), oui ? "" : "SMS coupés.");
      const x = g();
      // La première réponse du relais prend jusqu'à une demi-minute quand aucun message n'attend.
      for (let i = 0; fait && i < 20 && x.ligne.connexion === "ouverture"; i++) {
        await attendre(2000);
        try {
          recevoir(await api.lireLigne());
        } catch {
          return; // l'état affiché reste ; le prochain passage sur Réglages le relira
        }
        if (x.ligne.connexion !== "ouverture") render();
      }
    },
    demanderRetrait(oui) {
      g().confirmerRetrait = !!oui;
      render();
    },
    retirer: () =>
      agir("Retrait…", () => api.oublierJetonLigne(), "SMS coupés et jeton retiré d’ici. Révoquez-le aussi sur la page des accès du relais."),
  };
}
