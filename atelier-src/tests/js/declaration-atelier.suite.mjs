// La déclaration de l'Atelier d'un connecteur, sans JSON : vues, jeton en cas courants, échange par projet, gestes.

import { cliquer, installerDom, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

const stockage = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};
globalThis.localStorage = stockage();
globalThis.sessionStorage = stockage();

const doc = installerDom();
const D = await import("../../mcp_gateway/atelier/web/js/ui/declaration-atelier.js");
const { createBureauxConnecteurActions } = await import("../../mcp_gateway/atelier/web/js/controllers/bureaux-connecteur.js");
const { construireSectionBureaux } = await import("../../mcp_gateway/atelier/web/js/views/bureaux-du-connecteur.js");
const S = await import("../../mcp_gateway/atelier/web/js/state.js");

const BLENDER = {
  vues: [
    { nom: "bureau", genre: "bureau", amont: "http://blender-remote-mcp:6080", vnc: "/websockify", titre: "Bureau Blender", par_projet: true },
    { nom: "canvas", genre: "application", amont: "http://blender-remote-mcp:8100", accueil: "/canvas", jeton: { depuis: "entete:Authorization", pose: "cookie:blender_token" } },
  ],
  projets: { amont: "http://blender-remote-mcp:8100", echange: "/v1/projets/{slug}/fichiers", lourds_au_dela_mo: 50, jeton: { depuis: "entete:Authorization", pose: "entete:Authorization" } },
};

// ── Lire et recomposer ───────────────────────────────────────────────────
{
  const d = D.lireLaDeclaration(BLENDER);
  egal(d.vues.length, 2, "deux vues lues");
  egal(d.projets.echange, "/v1/projets/{slug}/fichiers", "l'échange lu");
  egal(D.lireLaDeclaration(null), { vues: [], projets: null, autres: {} }, "rien de déclaré");
  egal(D.lireLaDeclaration([]).vues, [], "un tableau n'est pas une déclaration");
  egal(D.composerLaDeclaration({}), null, "plus rien : la déclaration est retirée");
  egal(D.composerLaDeclaration({ vues: [{ nom: "a" }] }), { vues: [{ nom: "a" }] }, "une vue seule");
  egal(D.composerLaDeclaration(D.lireLaDeclaration({ vues: [], projets: { a: 1 }, autre: 2 })), { projets: { a: 1 }, autre: 2 }, "une clé inconnue est gardée");
  const ajoutee = D.avecLaVue(BLENDER, { nom: "tab", genre: "application", amont: "http://x:1" });
  egal(ajoutee.vues.map((v) => v.nom), ["bureau", "canvas", "tab"], "une vue s'ajoute à la fin");
  egal(ajoutee.projets, BLENDER.projets, "sans toucher l'échange");
  let refus = "";
  try { D.avecLaVue(BLENDER, { nom: "canvas" }); } catch (e) { refus = e.message; }
  porte(refus, "s'appelle déjà « canvas »", "un nom pris est refusé");
  const modifiee = D.avecLaVue(BLENDER, { nom: "canvas", genre: "application", amont: "http://y:2" }, "canvas");
  egal(modifiee.vues[1].amont, "http://y:2", "une vue se remplace à sa place");
  egal(modifiee.vues.length, 2, "sans doublon");
  const renommee = D.avecLaVue(BLENDER, { nom: "toile", genre: "application", amont: "http://y:2" }, "canvas");
  egal(renommee.vues.map((v) => v.nom), ["bureau", "toile"], "renommer garde la place");
  refus = "";
  try { D.avecLaVue(BLENDER, { nom: "bureau", genre: "bureau", amont: "http://y:2" }, "canvas"); } catch (e) { refus = e.message; }
  porte(refus, "s'appelle déjà « bureau »", "renommer vers un nom pris est refusé");
  egal(D.sansLaVue(BLENDER, "bureau").vues.map((v) => v.nom), ["canvas"], "une vue se retire");
  egal(D.sansLaVue({ vues: [{ nom: "a" }] }, "a"), null, "la dernière retirée, plus de déclaration");
  egal(D.sansLaVue({ vues: [{ nom: "a" }], projets: { x: 1 } }, "a"), { projets: { x: 1 } }, "l'échange reste");
  egal(D.avecLEchange(BLENDER, null).projets, undefined, "l'échange se retire");
  egal(D.avecLEchange({ vues: [] }, { amont: "a" }), { projets: { amont: "a" } }, "ou se déclare");
}

// ── Le jeton : des cas courants ──────────────────────────────────────────
{
  const aller = (j) => D.jetonDepuisFormulaire(j, { connecteur: "blender", vue: "canvas" });
  egal(aller({ jeton: "aucun" }), undefined, "aucun jeton");
  egal(aller({ jeton: "entete" }), { depuis: "entete:Authorization", pose: "entete:Authorization" }, "l'en-tête du connecteur");
  egal(aller({ jeton: "secret-bearer", secret: "mon-jeton" }), { depuis: "secret:mon-jeton", pose: "entete:Authorization", schema: "bearer" }, "un secret en Bearer");
  egal(aller({ jeton: "basic", secret: "" }), { depuis: "secret:blender-canvas", pose: "entete:Authorization", schema: "basic" }, "Basic, le secret par défaut");
  egal(aller({ jeton: "cookie", secret: "s", cookie: "blender_token" }), { depuis: "secret:s", pose: "cookie:blender_token" }, "un cookie");
  egal(aller({ jeton: "autre", jeton_depuis: "secret:x", jeton_pose: "requete:t", jeton_schema: "" }), { depuis: "secret:x", pose: "requete:t" }, "avancé");
  for (const [mauvais, morceau] of [
    [{ jeton: "cookie", secret: "s", cookie: "" }, "cookie"],
    [{ jeton: "basic", secret: "un nom avec espaces" }, "secret"],
    [{ jeton: "autre", jeton_depuis: "", jeton_pose: "" }, "d'où il vient"],
    [{ jeton: "inconnu", secret: "s" }, "cas proposés"],
  ]) {
    let r = "";
    try { aller(mauvais); } catch (e) { r = e.message; }
    porte(r, morceau, `jeton refusé : ${morceau}`);
  }
  // Aller-retour : ce que la fenêtre écrit, elle le relit.
  for (const f of [
    { jeton: "entete" }, { jeton: "secret-bearer", secret: "a" }, { jeton: "basic", secret: "b" },
    { jeton: "cookie", secret: "c", cookie: "k" },
  ]) {
    const j = aller(f);
    egal(D.jetonVersFormulaire(j, "blender", "canvas"), f, `aller-retour du jeton « ${f.jeton} »`);
  }
  egal(D.jetonVersFormulaire(undefined, "b", "v"), { jeton: "aucun" }, "sans jeton, « aucun »");
  egal(D.jetonVersFormulaire({ depuis: "entete:X-Y", pose: "entete:Z" }, "b", "v").jeton, "autre", "une forme inconnue reste « autre »");
  egal(D.jetonEnMots({ depuis: "secret:s", pose: "entete:Authorization", schema: "basic" }), "secret « s » (identifiant:mot de passe)", "en mots, jamais une valeur");
  egal(D.jetonEnMots(undefined), "aucun", "aucun en mots");
  egal(D.jetonEnMots({ depuis: "entete:Authorization", pose: "entete:Authorization" }), "l'en-tête Authorization du connecteur", "l'en-tête en mots");
  egal(D.jetonEnMots({ depuis: "entete:Authorization", pose: "entete:Authorization", schema: "bearer" }), "l'en-tête Authorization du connecteur", "Bearer écrit ou non, c'est le même cas");
}

// ── Une vue depuis la fenêtre ────────────────────────────────────────────
{
  const base = { nom: "bureau", genre: "bureau", titre: " Bureau Blender ", amont: "http://blender-remote-mcp:6080/", vnc: "", portee: "projet", chemin: "retire", jeton: "aucun" };
  egal(D.vueDepuisFormulaire(base, "blender"), { nom: "bureau", genre: "bureau", titre: "Bureau Blender", amont: "http://blender-remote-mcp:6080", par_projet: true }, "un bureau par projet, nettoyé");
  const app = D.vueDepuisFormulaire({ nom: "canvas", genre: "application", amont: "https://svc:8100", accueil: "/canvas", chemin: "garde", jeton: "cookie", secret: "", cookie: "t" }, "blender");
  egal(app, { nom: "canvas", genre: "application", amont: "https://svc:8100", accueil: "/canvas", chemin: "garde", jeton: { depuis: "secret:blender-canvas", pose: "cookie:t" } }, "une page avec jeton en cookie");
  verifier(!("vnc" in app) && !("par_projet" in app), "une page n'a ni flux ni portée");
  const garde = D.vueDepuisFormulaire({ ...base, vnc: "/ws", portee: "commun" }, "blender", { nom: "bureau", extra: 7, amont: "x" });
  egal(garde.extra, 7, "une clé qu'on ne gère pas est gardée");
  egal(garde.vnc, "/ws", "le flux du bureau");
  verifier(!("par_projet" in garde), "commun : pas de par_projet");
  for (const [donnees, morceau] of [
    [{ ...base, nom: "Bureau Blender" }, "Le nom de la vue"],
    [{ ...base, nom: "" }, "Le nom de la vue"],
    [{ ...base, genre: "x" }, "bureau ou une page"],
    [{ ...base, amont: "blender" }, "http://nom-du-service"],
    [{ ...base, amont: "http://svc:80/chemin" }, "sans chemin"],
    [{ ...base, amont: "http://svc :80" }, "http://nom-du-service"],
  ]) {
    let r = "";
    try { D.vueDepuisFormulaire(donnees, "blender"); } catch (e) { r = e.message; }
    porte(r, morceau, `refusé : ${morceau}`);
  }
  const champs = D.champsDeVue("blender", BLENDER.vues[0]);
  egal(champs.find((c) => c.name === "nom").value, "bureau", "la fenêtre d'une vue reprend ses valeurs");
  egal(champs.find((c) => c.name === "portee").value, "projet", "dont la portée");
  verifier(champs.every((c) => !c.showWhen || champs.some((o) => o.name === c.showWhen.name)), "chaque champ conditionnel nomme un champ qui existe");
  verifier(champs.filter((c) => c.type === "text" || c.type === "select").every((c) => c.label && !/[a-z][A-Z]|_/.test(c.label)), "libellés en mots, sans nom interne");
  const neuf = D.champsDeVue("qgis");
  egal(neuf.find((c) => c.name === "genre").value, "bureau", "une nouvelle vue est un bureau par défaut");
  egal(neuf.find((c) => c.name === "secret").value, "", "le secret est laissé vide : il suivra le nom de la vue");
  egal(neuf.find((c) => c.name === "secret").placeholder, "qgis-nom-de-la-vue", "et le dit");
  egal(D.resumeDeVue(BLENDER.vues[0]), { titre: "Bureau Blender", marques: ["Bureau", "un par projet"], lignes: ["Service : http://blender-remote-mcp:6080", "Jeton : aucun"] }, "le résumé d'une vue");
  egal(D.resumeDeVue(BLENDER.vues[1]).marques, ["Page web"], "une page n'a pas de portée");
}

// ── L'échange de fichiers ────────────────────────────────────────────────
{
  const ok = D.echangeDepuisFormulaire({ amont: "http://svc:8100/", echange: "/v1/projets/{slug}/fichiers", seuil: "80", jeton: "entete" }, "blender", { amont: "x", marque: 1 });
  egal(ok, { marque: 1, amont: "http://svc:8100", echange: "/v1/projets/{slug}/fichiers", lourds_au_dela_mo: 80, jeton: { depuis: "entete:Authorization", pose: "entete:Authorization" } }, "l'échange écrit");
  for (const [d, morceau] of [
    [{ amont: "svc", echange: "/a/{slug}", seuil: "50" }, "http://nom-du-service"],
    [{ amont: "http://s:1", echange: "/a/b", seuil: "50" }, "{slug} une seule fois"],
    [{ amont: "http://s:1", echange: "/a/{slug}/{slug}", seuil: "50" }, "{slug} une seule fois"],
    [{ amont: "http://s:1", echange: "a/{slug}", seuil: "50" }, "commence par /"],
    [{ amont: "http://s:1", echange: "/a/{slug}?x=1", seuil: "50" }, "{slug} une seule fois"],
    [{ amont: "http://s:1", echange: "/a/{slug}", seuil: "0" }, "au moins 1"],
  ]) {
    let r = "";
    try { D.echangeDepuisFormulaire(d, "b"); } catch (e) { r = e.message; }
    porte(r, morceau, `échange refusé : ${morceau}`);
  }
  egal(D.champsDeLEchange("b", BLENDER.projets).find((c) => c.name === "seuil").value, "50", "le seuil repris");
  egal(D.champsDeLEchange("b").find((c) => c.name === "seuil").value, "50", "le seuil par défaut");
}

// ── Les gestes ───────────────────────────────────────────────────────────
function controleur(entry = { id: "blender", config: { atelier: BLENDER } }, { confirmation = true, erreur = null } = {}) {
  const state = S.createState();
  const appels = [];
  const fenetres = [];
  const c = createBureauxConnecteurActions({
    state,
    api: { executerCommande: async (nom, args) => { appels.push([nom, args]); if (erreur) throw new Error(erreur); return { resultat: {} }; } },
    render: () => appels.push("render"),
    openModal: (_s, f) => fenetres.push(f),
    apresConnecteur: async () => { appels.push("relire"); },
    confirmer: () => confirmation,
  });
  return { c, state, appels, fenetres, entry };
}
{
  const { c, entry, appels, fenetres } = controleur();
  c.ajouterVue(entry);
  egal(fenetres[0].title, "Ajouter un bureau ou une page", "la fenêtre d'ajout");
  let refus = "";
  try { await fenetres[0].onSubmit({ nom: "bureau", genre: "bureau", amont: "http://s:1", jeton: "aucun" }); } catch (e) { refus = e.message; }
  porte(refus, "s'appelle déjà", "un nom pris se lit dans la fenêtre");
  verifier(!appels.some((a) => Array.isArray(a)), "rien n'est envoyé");
  await fenetres[0].onSubmit({ nom: "tab", genre: "application", amont: "http://s:1", accueil: "/", jeton: "aucun" });
  const [nom, args] = appels.find((a) => Array.isArray(a));
  egal(nom, "atelier_connecteur_modifier", "c'est la commande de « Modifier »");
  egal(args.nom, "blender", "pour ce connecteur");
  egal(args.atelier.vues.map((v) => v.nom), ["bureau", "canvas", "tab"], "la déclaration entière est renvoyée");
  egal(args.atelier.projets, BLENDER.projets, "l'échange est conservé");
  verifier(appels.includes("relire"), "les connecteurs sont relus");
}
{
  const { c, entry, appels, fenetres } = controleur();
  c.modifierVue(entry, "canvas");
  egal(fenetres[0].title, "Modifier la vue « canvas »", "modifier ouvre la vue");
  await fenetres[0].onSubmit({ nom: "canvas", genre: "application", amont: "http://nouveau:8100", accueil: "/canvas", jeton: "aucun" });
  const [, args] = appels.find((a) => Array.isArray(a));
  egal(args.atelier.vues[1].amont, "http://nouveau:8100", "la vue est remplacée");
  verifier(!("jeton" in args.atelier.vues[1]), "choisir « aucun » retire le jeton");
  c.modifierVue(entry, "absente");
  egal(fenetres.length, 1, "une vue absente n'ouvre rien");
}
{
  const { c, entry, appels } = controleur(undefined, { confirmation: false });
  await c.retirerVue(entry, "canvas");
  verifier(!appels.some((a) => Array.isArray(a)), "retirer refusé à la confirmation : rien ne part");
  const oui = controleur();
  await oui.c.retirerVue(oui.entry, "canvas");
  egal(oui.appels.find((a) => Array.isArray(a))[1].atelier.vues.map((v) => v.nom), ["bureau"], "retirer confirmé");
  const seul = controleur({ id: "x", config: { atelier: { vues: [{ nom: "a", genre: "bureau", amont: "http://s:1" }] } } });
  await seul.c.retirerVue(seul.entry, "a");
  egal(seul.appels.find((a) => Array.isArray(a))[1].atelier, null, "la dernière vue retirée : la déclaration part vide");
  const echec = controleur(undefined, { erreur: "atelier : amont refusé" });
  await echec.c.retirerVue(echec.entry, "canvas");
  porte(echec.state.error || "", "amont refusé", "un refus du service se lit");
}
{
  const { c, entry, appels, fenetres } = controleur({ id: "qgis", config: {} });
  c.declarerLEchange(entry);
  egal(fenetres[0].submitLabel, "Déclarer", "pas encore déclaré");
  await fenetres[0].onSubmit({ amont: "http://q:1", echange: "/f/{slug}", seuil: "50", jeton: "aucun" });
  egal(appels.find((a) => Array.isArray(a))[1].atelier, { projets: { amont: "http://q:1", echange: "/f/{slug}", lourds_au_dela_mo: 50 } }, "déclaré");
  const avec = controleur();
  await avec.c.retirerLEchange(avec.entry);
  egal(avec.appels.find((a) => Array.isArray(a))[1].atelier.projets, undefined, "retiré");
  egal(avec.appels.find((a) => Array.isArray(a))[1].atelier.vues.length, 2, "les vues restent");
}

// ── La section de la fiche ───────────────────────────────────────────────
{
  const dit = [];
  const actions = {
    ajouterVue: () => dit.push("ajouter"), modifierVue: (_e, n) => dit.push(`modifier ${n}`), retirerVue: (_e, n) => dit.push(`retirer ${n}`),
    declarerLEchange: () => dit.push("echange"), retirerLEchange: () => dit.push("retirer-echange"), avance: () => dit.push("avance"),
  };
  const s = construireSectionBureaux({ entry: { id: "blender", config: { atelier: BLENDER } }, actions, doc });
  const t = texte(s);
  porte(t, "Bureau Blender", "la vue se lit par son titre");
  porte(t, "un par projet", "et sa portée");
  porte(t, "Jeton : aucun", "le jeton en mots");
  porte(t, "Jeton : personnalisé", "un jeton hors des cas courants se dit « personnalisé », sans rien en montrer");
  nePorte(t, "{", "aucun JSON à l'écran");
  const boutons = s.querySelectorAll("button");
  const par = (libelle, i = 0) => boutons.filter((b) => b.textContent === libelle)[i];
  cliquer(par("Modifier", 1)); egal(dit.at(-1), "modifier canvas", "Modifier la seconde vue");
  cliquer(par("Retirer", 0)); egal(dit.at(-1), "retirer bureau", "Retirer la première");
  cliquer(par("Ajouter un bureau ou une page")); egal(dit.at(-1), "ajouter", "Ajouter");
  cliquer(par("Édition avancée (JSON)")); egal(dit.at(-1), "avance", "l'édition brute reste possible");
  porte(t, "Échange de fichiers par projet", "l'échange est dit");
  const vide = construireSectionBureaux({ entry: { id: "x", config: {} }, actions, doc });
  porte(texte(vide), "n'apparaît pas dans le panneau", "sans déclaration, il le dit");
  porte(texte(vide), "Non déclaré", "et pour l'échange");
  cliquer(vide.querySelectorAll("button").find((b) => b.textContent === "Déclarer l'échange de fichiers"));
  egal(dit.at(-1), "echange", "déclarer l'échange");
  verifier(vide.querySelectorAll("button").every((b) => b.type === "button"), "aucun bouton n'envoie un formulaire");
}

bilan("declaration-atelier");
