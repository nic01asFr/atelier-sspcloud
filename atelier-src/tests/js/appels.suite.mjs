// Les appels : les régler dans Réglages, et appeler l'Assistant depuis l'en-tête.
//
//   - le numéro reste dans ce navigateur : il n'est dans aucune requête ;
//   - sans attente accordée par le service, rien n'est composé ;
//   - le lien de liaison se montre une fois, et s'oublie dès qu'on ferme ou qu'on quitte ;
//   - pas de bouton quand les appels sont coupés ; un double appui n'ouvre qu'une attente.
//
// Le vrai client (`api.js`) sert ici, sur un faux réseau : ce qu'on relit est ce qui partirait.

import { readFileSync } from "node:fs";
import { berceau, EvenementSimule, installerDom, saisir, texte as brut } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const WEB = "../../mcp_gateway/atelier/web/";
const api = await import(`${WEB}js/api.js`);
const { createLigneActions } = await import(`${WEB}js/views/ligne.js`);
const { createAppels, numeroValable, rendreAppels } = await import(`${WEB}js/views/appels.js`);

const NUMERO = "01 99 00 12 34";
const LIEN = "wss://voix.exemple.fr/telephone#cle=cle-fictive-NE-DOIT-JAMAIS-RESTER";
const COUPES = { ouverts: false, possibles: true, lie: true, attente_jusqu_a: null, en_cours: false, dernier: null };
const OUVERTS = { ...COUPES, ouverts: true };
const texte = (n) => brut(n).replace(/\u00a0/g, " "); // les espaces insécables se lisent comme les autres
const souffler = () => new Promise((suite) => setTimeout(suite, 0));

function monter(appels = OUVERTS, { ligne = {}, stockage = { "atelier.telephone": NUMERO }, vue = "code", refus = {} } = {}) {
  const doc = installerDom();
  for (const [id, balise, parent] of [["appel-zone", "div"], ["btn-appel", "button", "appel-zone"], ["appel", "div", "appel-zone"], ["appel-contenu", "div", "appel"]]) {
    const n = doc.createElement(balise);
    n.id = id;
    n.hidden = id === "appel-zone" || id === "appel";
    (parent ? doc.getElementById(parent) : doc.body).appendChild(n);
  }
  const m = {
    serveur: { sms: true, jeton_present: true, connexion: "connectee", telephone: {}, ...ligne, appels: { ...appels } },
    requetes: [],
    composes: [],
    copies: [],
    memoire: new Map(Object.entries(stockage)),
    minuteries: [],
    heure: Date.UTC(2026, 0, 5, 13, 3, 10),
    retenir: null, // une promesse que le réseau attend avant de répondre à l'attente
    refus,
    state: { token: "session", view: vue },
    page: berceau(),
  };
  globalThis.fetch = async (url, { method = "GET", body } = {}) => {
    const route = `${method} ${url}`;
    m.requetes.push(body ? `${route} ${body}` : route);
    if (route === "POST /v1/ligne/attente") await m.retenir;
    const refuse = m.refus[route];
    if (refuse === "reseau") throw new TypeError("Failed to fetch");
    if (refuse) return { ok: false, status: 409, statusText: "", json: async () => ({ detail: refuse }) };
    const a = m.serveur.appels;
    let rendu = m.serveur;
    if (method === "PUT") Object.assign(a, { ouverts: JSON.parse(body).appels });
    if (route === "POST /v1/ligne/liaison") {
      a.lie = true;
      rendu = { lien: LIEN };
    }
    if (route === "POST /v1/ligne/attente") rendu = { jusqu_a: (a.attente_jusqu_a = m.heure / 1000 + 120) };
    if (route === "DELETE /v1/ligne/attente") a.attente_jusqu_a = null;
    return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(rendu)) };
  };
  const render = () => {
    // Comme la coquille : une vue quittée est cachée, sans être redessinée.
    if (m.state.view === "reglages") {
      m.page.innerHTML = "";
      rendreAppels(m.page, m.state, m.appels);
    }
    m.appels?.rendre();
  };
  m.render = render;
  doc.body.appendChild(m.page);
  m.appels = createAppels({
    state: m.state,
    api,
    render,
    ligne: createLigneActions({ state: m.state, api, render }),
    composer: (url) => m.composes.push(url),
    copier: async (t) => m.copies.push(t),
    stockage: { getItem: (k) => m.memoire.get(k) ?? null, setItem: (k, v) => m.memoire.set(k, v), removeItem: (k) => m.memoire.delete(k) },
    maintenant: () => m.heure,
    planifier: (fn, ms) => m.minuteries.push({ fn, ms }),
  });
  m.appels.bind();
  m.zone = doc.getElementById("appel-zone");
  m.fenetre = doc.getElementById("appel");
  m.appuyer = () => doc.getElementById("btn-appel").click();
  m.attentes = () => m.requetes.filter((r) => r === "POST /v1/ligne/attente").length;
  return m;
}
const bouton = (parent, libelle) => parent.querySelectorAll("button").find((b) => texte(b) === libelle);
const lien = (parent) => parent.querySelector("a");
const envoyer = (form) => form.dispatchEvent(new EvenementSimule("submit", { bubbles: true }));

// ── Le bouton : là seulement quand les appels sont ouverts ──────────────
{
  const m = monter(COUPES);
  m.render();
  verifier(m.zone.hidden, "avant lecture, pas de bouton");
  await m.appels.relire();
  verifier(m.zone.hidden, "appels coupés : pas de bouton");
  m.serveur.appels.ouverts = true;
  await m.appels.relire();
  verifier(!m.zone.hidden, "ouverts : le bouton est là");
  m.state.token = "";
  m.render();
  verifier(m.zone.hidden, "déconnecté : plus de bouton");
}

// ── Appeler : l'attente d'abord, le numéro ensuite, et jamais en route ──
{
  const m = monter();
  await m.appels.relire();
  m.appuyer();
  porte(texte(m.fenetre), "se prépare", "l'attente du service se dit");
  egal(m.composes, [], "rien n'est composé avant que le service ait accepté");
  await souffler();
  egal(m.composes, ["tel:0199001234"], "accepté : le téléphone compose le numéro");
  egal(lien(m.fenetre).href, "tel:0199001234", "et un vrai lien reste, si le navigateur a refusé");
  egal(texte(lien(m.fenetre)), "Composer le numéro", "le lien dit ce qu'il fait");
  porte(texte(m.fenetre), "05", "l'échéance se lit");
  porte(texte(m.fenetre), "« Messages du téléphone »", "la conversation où l'appel arrive est nommée");
  nePorte(m.requetes.join("\n").replace(/[ .-]/g, ""), "0199001234", "le numéro n'est dans aucune requête");
  nePorte(m.requetes.join("\n"), NUMERO, "tel que saisi non plus");
  bouton(m.fenetre, "Annuler").click();
  await souffler();
  egal(m.requetes.at(-1), "DELETE /v1/ligne/attente", "annuler retire l'attente");
  verifier(m.fenetre.hidden, "et referme");
}

// ── Un double appui, une seule attente ──────────────────────────────────
{
  const m = monter();
  await m.appels.relire();
  m.appuyer();
  m.appuyer();
  await souffler();
  m.appuyer();
  await souffler();
  egal(m.attentes(), 1, "trois appuis, une seule attente");
  egal(m.composes.length, 1, "et un seul numéro composé");
  verifier(!m.fenetre.hidden, "la fenêtre reste ouverte");
}

// ── Refus, réseau absent : la phrase, et rien d'autre ───────────────────
for (const [refus, phrase] of [["Le téléphone de l’Atelier est injoignable.", "est injoignable"], ["reseau", "ne répond pas"]]) {
  const m = monter(OUVERTS, { refus: { "POST /v1/ligne/attente": refus } });
  await m.appels.relire();
  m.appuyer();
  await souffler();
  porte(texte(m.fenetre), phrase, "le refus se lit");
  egal(m.composes, [], "rien n'est composé");
  verifier(!lien(m.fenetre), "et aucun lien « tel: » n'est offert");
  m.refus = {};
  bouton(m.fenetre, "Réessayer").click();
  await souffler();
  egal(m.composes.length, 1, "réessayer appelle pour de bon");
}

// ── Refermer pendant que le service répond, c'est renoncer ──────────────
{
  const m = monter();
  await m.appels.relire();
  let repondre;
  m.retenir = new Promise((suite) => (repondre = suite));
  m.appuyer();
  bouton(m.fenetre, "Annuler").click();
  verifier(m.fenetre.hidden, "la fenêtre se referme tout de suite");
  repondre();
  await souffler();
  egal(m.composes, [], "l'attente arrivée trop tard ne compose rien");
  egal(m.requetes.at(-1), "DELETE /v1/ligne/attente", "et elle est rendue");
}

// ── Sans numéro : on le demande, puis on appelle ────────────────────────
{
  const m = monter(OUVERTS, { stockage: {} });
  await m.appels.relire();
  m.appuyer();
  egal(m.attentes(), 0, "sans numéro, aucune attente");
  porte(texte(m.fenetre), "jamais envoyé", "on dit où il reste");
  const champ = m.fenetre.querySelector("input");
  verifier(document.actif === champ, "le champ a le focus");
  saisir(champ, "12");
  envoyer(m.fenetre.querySelector("form"));
  porte(texte(m.fenetre), "4 à 15 chiffres", "un numéro impossible se dit");
  egal(m.attentes(), 0, "et n'appelle pas");
  saisir(m.fenetre.querySelector("input"), ` ${NUMERO} `);
  envoyer(m.fenetre.querySelector("form"));
  await souffler();
  egal(m.memoire.get("atelier.telephone"), NUMERO, "le numéro est gardé dans ce navigateur");
  egal(m.composes, ["tel:0199001234"], "et l'appel suit");
}
for (const [saisie, bon] of [["+33 1 99 00 12 34", true], ["01.99-00", true], ["1234", true], ["123", false], ["1".repeat(16), false], ["01 99 #31#", false], ["01+99", false], ["", false], ["tel:0199", false]]) {
  egal(numeroValable(saisie), bon, `« ${saisie} » ${bon ? "est" : "n'est pas"} un numéro`);
}

// ── L'échéance passe, ou l'appel a eu lieu ──────────────────────────────
{
  const m = monter();
  await m.appels.relire();
  m.appuyer();
  await souffler();
  m.heure += 121_000;
  m.minuteries.at(-1).fn();
  verifier(!lien(m.fenetre), "échéance passée : plus de numéro à composer, il sonnerait dans le vide");
  verifier(!!bouton(m.fenetre, "Appeler de nouveau"), "on peut recommencer");
}
{
  const m = monter();
  await m.appels.relire();
  m.appuyer();
  await souffler();
  Object.assign(m.serveur.appels, { attente_jusqu_a: null, dernier: { quand: m.heure / 1000 + 20, etat: "echec", raison: "la voix est prise" } });
  await m.appels.relire();
  porte(texte(m.fenetre), "la voix est prise", "au retour dans l'Atelier, la raison de l'échec se lit");
}
{
  const m = monter();
  await m.appels.relire();
  const lecture = m.appels.relire(); // partie avant l'attente, elle n'en sait rien
  m.appuyer();
  await lecture;
  await souffler();
  verifier(!!lien(m.fenetre), "une lecture en retard n'efface pas l'attente");
}

// ── Réglages : ouvrir, couper, et ce qui manque ─────────────────────────
{
  const m = monter(COUPES, { vue: "reglages" });
  await m.appels.relire();
  porte(texte(m.page), "coupés", "l'état se lit");
  bouton(m.page, "Ouvrir les appels").click();
  await souffler();
  egal(m.requetes.at(-1), 'PUT /v1/ligne {"appels":true}', "ouvrir n'envoie que cela");
  verifier(!m.zone.hidden, "le bouton d'appel paraît aussitôt");
  bouton(m.page, "Couper les appels").click();
  await souffler();
  egal(m.requetes.at(-1), 'PUT /v1/ligne {"appels":false}', "couper aussi");
  verifier(m.zone.hidden, "et le bouton d'appel disparaît");
}
for (const [appels, ligne, phrase] of [
  [{ ...COUPES, possibles: false }, {}, "docs/installer.md"],
  [COUPES, { sms: false }, "Ouvrez d’abord les SMS"],
  [{ ...COUPES, lie: false }, {}, "Reliez d’abord"],
]) {
  const m = monter(appels, { ligne, vue: "reglages" });
  await m.appels.relire();
  porte(texte(m.page), phrase, "ce qui manque se dit");
  verifier(bouton(m.page, "Ouvrir les appels").disabled, "et l'on n'ouvre pas avant");
}
{
  const m = monter(COUPES, { vue: "reglages", refus: { "PUT /v1/ligne": "Reliez le téléphone avant d’ouvrir les appels." } });
  await m.appels.relire();
  await m.appels.ouvrir(true);
  porte(texte(m.page), "Reliez le téléphone avant", "le refus du service se lit");
}
for (const [dernier, mots] of [
  [{ etat: "termine", raison: "" }, "terminé"],
  [{ etat: "echec", raison: "la voix est prise" }, "la voix est prise"],
  [{ etat: "manque", raison: "" }, "sans réponse"],
]) {
  const m = monter({ ...COUPES, dernier: { quand: Date.now() / 1000, ...dernier } }, { vue: "reglages" });
  await m.appels.relire();
  porte(texte(m.page), mots, `le dernier appel se lit : ${dernier.etat}`);
}

// ── Le lien : montré, copié, oublié ─────────────────────────────────────
for (const [comment, quitter] of [
  ["on ferme", (m) => bouton(m.page, "Fermer").click()],
  ["on change de vue", (m) => { m.state.view = "code"; m.render(); }],
  ["on se déconnecte", (m) => { m.state.token = ""; m.render(); }],
]) {
  const m = monter({ ...COUPES, lie: false }, { vue: "reglages" });
  await m.appels.relire();
  bouton(m.page, "Relier le téléphone").click();
  await souffler();
  porte(texte(m.page), LIEN, "le lien se montre");
  porte(texte(m.page), "Il ne s’affichera plus", "et l'on dit que c'est la seule fois");
  bouton(m.page, "Copier").click();
  await souffler();
  egal(m.copies, [LIEN], "il se copie");
  verifier(!!bouton(m.page, "Copié"), "et cela se voit");
  quitter(m);
  nePorte(texte(m.page), LIEN, `plus dans la page dès que ${comment}`);
  m.state.view = "reglages";
  m.state.token = "session";
  m.render();
  nePorte(texte(m.page) + JSON.stringify(m.state), LIEN, `oublié dès que ${comment}`);
}
{
  const m = monter(COUPES, { vue: "reglages" });
  await m.appels.relire();
  bouton(m.page, "Relier de nouveau").click();
  verifier(!m.requetes.includes("POST /v1/ligne/liaison"), "refaire le lien coupe l'ancien : un premier geste ne fait rien");
  bouton(m.page, "Confirmer : remplacer le lien").click();
  m.state.view = "code"; // parti avant la réponse
  await souffler();
  nePorte(JSON.stringify(m.state), LIEN, "un lien arrivé après le départ n'est pas gardé");
}

// ── Le numéro dans Réglages ─────────────────────────────────────────────
{
  const m = monter(COUPES, { vue: "reglages", stockage: {} });
  await m.appels.relire();
  const avant = m.requetes.length;
  saisir(m.page.querySelector("input"), NUMERO);
  envoyer(m.page.querySelector("form"));
  egal(m.memoire.get("atelier.telephone"), NUMERO, "enregistré ici");
  saisir(m.page.querySelector("input"), "");
  envoyer(m.page.querySelector("form"));
  verifier(!m.memoire.has("atelier.telephone"), "vidé, il est oublié");
  egal(m.requetes.length, avant, "sans une seule requête");
}

// ── La page : le bouton a un nom, la fenêtre aussi ──────────────────────
{
  const index = readFileSync(new URL(`${WEB}index.html`, import.meta.url), "utf8");
  verifier(/id="appel-zone"[^>]*\shidden/.test(index), "le bouton est caché tant qu'on ne sait pas");
  verifier(/id="btn-appel"[^>]*aria-label="Appeler l’Assistant"/.test(index), "le bouton dit ce qu'il fait");
  verifier(/id="appel"[^>]*role="dialog"[^>]*aria-labelledby="appel-titre"/.test(index), "la fenêtre a un titre");
}

bilan("appels");
