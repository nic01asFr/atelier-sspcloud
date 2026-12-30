/**
 * Les appels : parler à l'Assistant depuis un vrai téléphone.
 *
 * Dans Réglages, sous « Messages par SMS » : relier le téléphone de l'Atelier, ouvrir ou couper, et son numéro. Dans
 * l'en-tête, « Appeler l'Assistant » : le service accepte d'abord de décrocher, pendant deux minutes, puis ce
 * navigateur compose.
 *
 * Le numéro reste dans ce navigateur : aucune requête ne le porte. Le lien de liaison porte une clé : il se montre une
 * fois, et s'oublie dès qu'on le ferme ou qu'on quitte Réglages.
 */

import { ilYA } from "./github.js";

const CLE_NUMERO = "atelier.telephone";
const NUMERO_REFUSE = "Ce numéro ne va pas : 4 à 15 chiffres, avec des espaces, des points ou des tirets, et un + devant si besoin.";
const NUMERO_LOCAL = "Gardé dans ce navigateur, jamais envoyé à l’Atelier : à saisir une fois sur chaque appareil.";
const OU_LAPPEL_ARRIVE = "L’appel s’écrit dans la conversation « Messages du téléphone », quelle que soit celle affichée ici.";

/** Un numéro qu'un téléphone sait composer : ni code de service, ni autre chose qu'un numéro. */
export function numeroValable(saisie) {
  const s = saisie.trim();
  const chiffres = s.replace(/\D/g, "").length;
  return /^\+?[\d\s.-]+$/.test(s) && chiffres >= 4 && chiffres <= 15;
}

const adresseTel = (numero) => `tel:${numero.replace(/[^\d+]/g, "")}`;

/** Sans statut, le service n'a pas répondu : le navigateur ne dit alors que « Failed to fetch ». */
const phraseDe = (err) => (err?.status ? err.message : "L’Atelier ne répond pas. Vérifiez votre connexion, puis réessayez.");

/** Un guillemet ne reste pas seul en bout de ligne : ces phrases se lisent surtout sur un écran étroit. */
function el(balise, classe, texte) {
  const e = document.createElement(balise);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte.replace(/« /g, "«\u00a0").replace(/ »/g, "\u00a0»");
  return e;
}

function bouton(libelle, classe, onClick, { desactive = false } = {}) {
  const b = el("button", classe, libelle);
  b.type = "button";
  b.disabled = desactive;
  b.addEventListener("click", onClick);
  return b;
}

function rangee(...gestes) {
  const r = el("div", "reglages-gestes");
  r.append(...gestes);
  return r;
}

function dernierEnMots({ etat, raison }) {
  if (etat === "termine") return "terminé.";
  if (etat === "echec") return `il n’a pas abouti${raison ? ` (${raison.replace(/\.$/, "")})` : ""}.`;
  return "le téléphone a sonné sans réponse, personne n’avait appuyé ici sur « Appeler l’Assistant ».";
}

/** Ce qui empêche d'ouvrir les appels, et quoi faire. */
function ceQuiManque(ligne) {
  const a = ligne.appels;
  if (!a.possibles) return "Le téléphone ne peut pas encore joindre la voix de l’Atelier : la marche à suivre est dans docs/installer.md.";
  if (!a.lie) return "Reliez d’abord le téléphone : l’Atelier donne un lien à coller dans l’application « Ligne ».";
  if (!ligne.sms) return "Ouvrez d’abord les SMS, ci-dessus : les appels passent par la même ligne.";
  return "";
}

/** Le champ du numéro, dans Réglages et sous le bouton. `s` : `{saisie, erreur}`. */
function formulaireDuNumero(s, libelle, classe, onEnvoi, ...gestes) {
  const form = el("form", "appel-numero");
  form.noValidate = true;
  const label = el("label", "reglages-champ");
  const input = el("input", "memoire-champ");
  input.type = "tel";
  input.name = "telephone";
  input.value = s.saisie;
  input.autocomplete = "off";
  input.addEventListener("input", () => (s.saisie = input.value));
  label.append(el("span", "reglages-etiquette", "Numéro du téléphone de l’Atelier"), input, el("span", "reglages-aide", NUMERO_LOCAL));
  form.appendChild(label);
  if (s.erreur) {
    input.setAttribute("aria-invalid", "true");
    form.appendChild(el("p", "agent-form-error", s.erreur));
  }
  const envoi = el("button", classe, libelle);
  envoi.type = "submit";
  form.appendChild(rangee(envoi, ...gestes));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    onEnvoi();
  });
  return form;
}

/** La section de Réglages. `actions` : ce que rend `createAppels`. */
export function rendreAppels(corps, state, actions) {
  const ligne = state.reglages?.ligne?.ligne;
  const a = ligne?.appels;
  if (!a) return;
  const x = state.appels;
  const section = el("section", "reglages-section");
  section.setAttribute("aria-labelledby", "reglages-appels-titre");
  const entete = el("div", "reglages-section-tete");
  const h3 = el("h3", "", "Appels");
  h3.id = "reglages-appels-titre";
  const mot = a.en_cours ? "appel en cours" : a.ouverts ? "ouverts" : "coupés";
  entete.append(h3, el("span", a.ouverts ? "mcp-badge mcp-badge-ok" : "mcp-badge", mot));
  section.append(
    entete,
    el(
      "p",
      "reglages-aide",
      "Appelez le téléphone de l’Atelier et parlez à l’Assistant. Il décroche pendant les deux minutes qui suivent votre appui sur « Appeler l’Assistant », le combiné en haut de l’écran ; sinon, il sonne sans réponse."
    )
  );

  const etat = el("div", "reglages-etat");
  etat.setAttribute("aria-live", "polite");
  if (x.travail) etat.appendChild(el("p", "mcp-pool-travail", x.travail));
  if (x.erreur) etat.appendChild(el("p", "agent-form-error", x.erreur));
  if (x.message) etat.appendChild(el("p", "reglages-ok", x.message));
  section.appendChild(etat);

  const manque = a.ouverts ? "" : ceQuiManque(ligne);
  if (manque) section.appendChild(el("p", "reglages-aide", manque));
  if (a.dernier) {
    const quand = ilYA(new Date(a.dernier.quand * 1000).toISOString());
    section.appendChild(el("p", "reglages-aide", `Dernier appel, ${quand} : ${dernierEnMots(a.dernier)}`));
  }

  if (x.lien) {
    const cadre = el("div", "reglages-formulaire");
    cadre.append(
      el("p", "", "Il ne s’affichera plus : collez-le dans l’application « Ligne » du téléphone."),
      el("code", "appel-lien", x.lien),
      rangee(bouton(x.copie ? "Copié" : "Copier", "primary btn-sm", actions.copierLeLien), bouton("Fermer", "ghost btn-sm", actions.fermerLeLien))
    );
    section.appendChild(cadre);
  } else {
    const occupe = !!x.travail;
    const relier = { desactive: occupe || !a.possibles };
    const gestes = rangee();
    if (a.ouverts) gestes.append(bouton("Couper les appels", "ghost btn-sm", () => actions.ouvrir(false), { desactive: occupe }));
    else gestes.append(bouton("Ouvrir les appels", "primary btn-sm", () => actions.ouvrir(true), { desactive: occupe || !!manque }));
    if (!a.lie) gestes.append(bouton("Relier le téléphone", "primary btn-sm", actions.relier, relier));
    else if (!x.confirmerLien) gestes.append(bouton("Relier de nouveau", "ghost btn-sm", () => actions.demanderLeLien(true), relier));
    else {
      gestes.append(
        bouton("Confirmer : remplacer le lien", "ghost btn-sm danger", actions.relier, relier),
        bouton("Garder l’ancien", "ghost btn-sm", () => actions.demanderLeLien(false))
      );
    }
    section.appendChild(gestes);
  }
  section.appendChild(formulaireDuNumero(x.numero, "Enregistrer le numéro", "ghost btn-sm", actions.enregistrerLeNumero));
  corps.appendChild(section);
}

/**
 * Les gestes de la section, et le bouton « Appeler l'Assistant » de l'en-tête.
 * @param {{ state: object, api: object, render: Function, ligne: object }} deps — `ligne` : `createLigneActions`, qui
 *   garde le seul exemplaire de `/v1/ligne`
 */
export function createAppels({
  state,
  api,
  render,
  ligne,
  composer = (url) => (location.href = url),
  copier = (t) => navigator.clipboard.writeText(t),
  stockage = globalThis.localStorage,
  maintenant = () => Date.now(),
  planifier = (fn, ms) => setTimeout(fn, ms),
}) {
  const $ = (id) => document.getElementById(id);
  const lireLeNumero = () => {
    try {
      return stockage.getItem(CLE_NUMERO) || "";
    } catch {
      return "";
    }
  };
  let numero = lireLeNumero();
  const x = (state.appels = {
    travail: "", erreur: "", message: "", lien: "", copie: false, confirmerLien: false,
    numero: { saisie: numero, erreur: "" },
  });
  // La fenêtre sous le bouton. `demande` : il manque le numéro ; `envoi` : l'attente est demandée au service.
  const f = { ouverte: false, demande: false, envoi: false, erreur: "", depuis: 0 };
  let dessinee = "";
  let gestes = 0; // une lecture partie avant un geste n'en sait rien : on ne la garde pas

  const etat = () => state.reglages?.ligne?.ligne?.appels;
  const echeance = () => (etat()?.attente_jusqu_a || 0) * 1000;

  async function relire() {
    const avant = gestes;
    const lue = await api.lireLigne().catch(() => null);
    if (!lue || avant !== gestes || !state.token) return;
    ligne.recevoir(lue);
    render();
  }

  // -- Réglages ---------------------------------------------------------------

  async function agir(travail, fn, message = "") {
    gestes++;
    Object.assign(x, { travail, erreur: "", message: "", confirmerLien: false });
    render();
    try {
      await fn();
      x.message = message;
    } catch (err) {
      x.erreur = phraseDe(err);
    }
    x.travail = "";
    render();
  }

  const ouvrir = (oui) =>
    agir(oui ? "Ouverture…" : "Fermeture…", async () => ligne.recevoir(await api.reglerLigne({ appels: oui })), oui ? "" : "Appels coupés.");

  const relier = () =>
    agir("Préparation du lien…", async () => {
      const { lien } = await api.relierLeTelephone();
      if (aLEcran()) x.lien = lien;
      await relire();
    });

  const aLEcran = () => !!state.token && state.view === "reglages";

  /** De la page aussi : une vue quittée est cachée, sans être redessinée. */
  function oublierLeLien() {
    document.querySelector(".appel-lien")?.remove();
    x.lien = "";
    x.copie = false;
  }

  async function copierLeLien() {
    try {
      await copier(x.lien);
      x.copie = true;
    } catch {
      x.erreur = "La copie a été refusée : sélectionnez le lien et copiez-le à la main.";
    }
    render();
  }

  /** Vrai si le numéro saisi est gardé ; vidé, il est oublié. */
  function garderLeNumero() {
    const saisi = x.numero.saisie.trim();
    x.numero.erreur = saisi && !numeroValable(saisi) ? NUMERO_REFUSE : "";
    if (x.numero.erreur) return false;
    numero = x.numero.saisie = saisi;
    try {
      if (numero) stockage.setItem(CLE_NUMERO, numero);
      else stockage.removeItem(CLE_NUMERO);
    } catch {
      /* stockage refusé : le numéro vaut pour cette page */
    }
    return true;
  }

  function enregistrerLeNumero() {
    x.message = "";
    if (garderLeNumero()) x.message = numero ? "Numéro enregistré dans ce navigateur." : "Numéro oublié.";
    render();
  }

  // -- « Appeler l'Assistant » ------------------------------------------------

  function noterLAttente(jusquA) {
    gestes++;
    const l = state.reglages.ligne.ligne;
    ligne.recevoir({ ...l, appels: { ...l.appels, attente_jusqu_a: jusquA } });
  }

  /** Déjà ouverte, la fenêtre répond : le second d'un double appui ne redemande rien. */
  function appuyer() {
    if (f.ouverte) return;
    x.numero.erreur = "";
    appeler();
  }

  async function appeler() {
    const dejaDemandee = f.envoi;
    Object.assign(f, { ouverte: true, demande: !numero, envoi: !!numero, erreur: "", depuis: maintenant() });
    dessiner();
    if (dejaDemandee || !numero) return;
    let jusquA = null;
    try {
      jusquA = (await api.attendreUnAppel()).jusqu_a;
    } catch (err) {
      f.erreur = phraseDe(err);
    }
    f.envoi = false;
    if (!f.ouverte) {
      // Refermée entre-temps : la personne a renoncé.
      if (jusquA) api.annulerLAttente().catch(() => {});
      return;
    }
    if (jusquA) noterLAttente(jusquA);
    dessiner();
    if (jusquA) composer(adresseTel(numero));
  }

  function appelerAvecCeNumero() {
    if (garderLeNumero() && numero) {
      appeler();
      return;
    }
    x.numero.erreur = NUMERO_REFUSE;
    dessiner();
  }

  async function annuler() {
    try {
      await api.annulerLAttente();
      noterLAttente(null);
      fermer({ rendreLeFocus: true });
    } catch {
      f.erreur = "L’attente n’a pas pu être annulée : elle prendra fin toute seule.";
      dessiner();
    }
  }

  function fermer({ rendreLeFocus = false } = {}) {
    if (!f.ouverte) return;
    f.ouverte = false;
    dessiner();
    if (rendreLeFocus) $("btn-appel").focus();
  }

  const renoncer = () => fermer({ rendreLeFocus: true });

  /** Ce que dit la fenêtre, puis ce qu'on peut y faire ; le premier geste reçoit le focus. */
  function contenu(attend) {
    const p = (t) => el("p", "popover-note", t);
    const erreur = f.erreur ? [el("p", "agent-form-error", f.erreur)] : [];
    if (f.demande) return [formulaireDuNumero(x.numero, "Appeler", "primary btn-sm", appelerAvecCeNumero, bouton("Annuler", "ghost btn-sm", renoncer))];
    if (f.envoi) return [p("Le téléphone de l’Atelier se prépare à décrocher…"), rangee(bouton("Annuler", "ghost btn-sm", renoncer))];
    if (attend) {
      const heure = new Date(echeance()).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }).replace(":", "\u00a0h\u00a0");
      const lien = el("a", "primary btn-sm", "Composer le numéro");
      lien.href = adresseTel(numero);
      return [
        ...erreur,
        p(`L’Assistant décroche si vous appelez le ${numero.replace(/\s/g, "\u00a0")} avant ${heure}.`),
        p(OU_LAPPEL_ARRIVE),
        rangee(lien, bouton("Annuler", "ghost btn-sm", annuler)),
      ];
    }
    const fin = bouton("Fermer", "ghost btn-sm", renoncer);
    if (f.erreur) return [...erreur, rangee(bouton("Réessayer", "primary btn-sm", appeler), fin)];
    const { en_cours: enCours, dernier } = etat();
    if (enCours) return [p("Un appel est en cours."), p(OU_LAPPEL_ARRIVE), rangee(fin)];
    const dit = dernier && dernier.quand * 1000 >= f.depuis ? `Votre appel : ${dernierEnMots(dernier)}` : "L’attente est finie : le téléphone sonnerait sans réponse.";
    return [p(dit), rangee(bouton("Appeler de nouveau", "primary btn-sm", appeler), fin)];
  }

  /** Redessine la fenêtre si ce qu'elle dit a changé : l'écran se redessine souvent, et elle garde le focus. */
  function dessiner() {
    const attend = echeance() > maintenant();
    const a = etat();
    const voulue = f.ouverte ? JSON.stringify([f, x.numero.erreur, attend, a.attente_jusqu_a, a.en_cours, a.dernier]) : "";
    if (voulue === dessinee) return;
    dessinee = voulue;
    $("appel").hidden = !f.ouverte;
    $("btn-appel").setAttribute("aria-expanded", String(f.ouverte));
    $("appel-contenu").replaceChildren(...(f.ouverte ? contenu(attend) : []));
    if (!f.ouverte) return;
    if (attend) planifier(rendre, echeance() - maintenant() + 500);
    const zone = $("appel-contenu");
    (zone.querySelector("input") || zone.querySelector("a") || zone.querySelector("button")).focus();
  }

  /** À chaque rendu de l'écran. */
  function rendre() {
    if (!aLEcran()) oublierLeLien();
    const la = !!state.token && !!etat()?.ouverts;
    $("appel-zone").hidden = !la;
    if (la) dessiner();
    else fermer();
  }

  function bind() {
    $("btn-appel").addEventListener("click", appuyer);
    $("appel").addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      renoncer();
    });
    // Avant le geste lui-même : redessinée par lui, la fenêtre ne contiendrait déjà plus ce qu'on y a touché.
    document.addEventListener("click", (e) => !$("appel-zone").contains(e.target) && fermer(), true);
    // On revient de l'application Téléphone, ou les appels ont été ouverts depuis un autre appareil.
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible" && state.token) relire();
    });
    globalThis.addEventListener?.("pagehide", () => {
      oublierLeLien();
      render();
    });
  }

  return {
    bind,
    rendre,
    relire,
    fermer,
    ouvrir,
    relier,
    copierLeLien,
    enregistrerLeNumero,
    fermerLeLien() {
      oublierLeLien();
      render();
    },
    demanderLeLien(oui) {
      x.confirmerLien = oui;
      render();
    },
  };
}
