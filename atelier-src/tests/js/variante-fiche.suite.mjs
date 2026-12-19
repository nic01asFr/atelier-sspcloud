// La fiche d'une variante d'outil, son indicateur « obsolète » et sa reconfirmation.
//
// Une variante est un outil réglé paramètre par paramètre : la fiche doit dire,
// ligne à ligne, ce que chaque paramètre devient (exposé, fixé, caché) sans
// jamais reconstituer une valeur que le serveur ne donne pas. Quand l'outil
// source a changé ou disparu, la variante est « obsolète » : la page le dit en
// toutes lettres, ne laisse pas lancer à l'aveugle, et ne propose de
// reconfirmer que s'il y a quelque chose à reconfirmer.

import { cliquer, installerDom, texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";

installerDom();

const S = await import("../../mcp_gateway/atelier/web/js/state.js");
const fiche = await import("../../mcp_gateway/atelier/web/js/ui/variante-fiche.js");
const { createConnectorsView } = await import("../../mcp_gateway/atelier/web/js/views/connectors.js");
const { createConnectorActions } = await import("../../mcp_gateway/atelier/web/js/controllers/connectors.js");

const attendre = () => new Promise((r) => setImmediate(r));
const boutons = (n) => n.querySelectorAll("button");
const bouton = (n, libelle) => boutons(n).find((b) => b.textContent === libelle);
const lignesDe = (n) => n.querySelectorAll("tr");

const VARIANTE = {
  source: "srv__lire",
  verifiee: true,
  parametres: [
    {
      source: "project", mode: "expose", nom: "dossier", type: "string", description: "Le dossier visé",
      obligatoire: true, secret: false, defaut: "atelier",
    },
    { source: "limite", mode: "fixe", valeur: 10, secret: false },
    { source: "cle_api", mode: "fixe", valeur: "••••••", secret: true },
    { source: "actif", mode: "fixe", valeur: false, secret: false },
    { source: "etiquettes", mode: "fixe", valeur: ["a", "b"], secret: false },
    // Un caché ne porte aucune valeur ; même si un serveur fautif en joignait une, on ne l'affiche pas.
    { source: "jeton", mode: "cache", secret: true, valeur: "SECRET-A-NE-PAS-MONTRER" },
    { source: "format", mode: "expose", nom: "format", type: "string", description: "", obligatoire: false, secret: false },
  ],
};
const comp = (extra = {}) => ({
  id: "c1", name: "Lire un projet", status: "production", variant: true, source_tool: "srv__lire",
  variante: VARIANTE, obsolete: null, ...extra,
});

// ── Dire le mode en mots ───────────────────────────────────────────────────

{
  egal(fiche.phraseDuMode(VARIANTE.parametres[0]), "exposé sous le nom dossier", "un exposé dit son nom");
  egal(fiche.phraseDuMode(VARIANTE.parametres[1]), "fixé à 10", "un fixé dit sa valeur");
  egal(fiche.phraseDuMode(VARIANTE.parametres[2]), "fixé à ••••••", "un secret montre ce que le serveur en donne");
  egal(fiche.phraseDuMode(VARIANTE.parametres[3]), "fixé à non", "un booléen se lit oui ou non");
  egal(fiche.phraseDuMode(VARIANTE.parametres[4]), "fixé à a, b", "une liste se lit à plat");
  egal(fiche.phraseDuMode(VARIANTE.parametres[5]), "caché", "un caché ne dit que son mode");
  egal(fiche.phraseDuMode({ source: "x", mode: "fixe", valeur: { a: 1 } }), "fixé à {\"a\":1}", "un objet se lit en JSON");
  egal(fiche.phraseDuMode({ source: "x", mode: "fixe" }), "fixé (valeur non communiquée)", "une valeur absente n'est pas inventée");
  egal(fiche.phraseDuMode({ source: "x", mode: "expose" }), "exposé sous le nom x", "sans nom public, le nom d'origine");
  egal(fiche.phraseDuMode({ source: "x", mode: "inconnu" }), "inconnu", "un mode inconnu passe tel quel");
}

// ── Le tableau ─────────────────────────────────────────────────────────────

{
  const section = fiche.construireFicheVariante(comp());
  verifier(!!section, "une variante a sa fiche");
  const tables = section.querySelectorAll("table");
  egal(tables.length, 1, "un seul tableau");
  const lignes = lignesDe(tables[0]);
  egal(lignes.length, 1 + 7, "un en-tête et une ligne par paramètre");
  const t = texte(section);
  porte(t, "Variante de srv__lire", "la fiche dit de quel outil elle vient");

  const entetes = lignes[0].querySelectorAll("th").map((c) => c.textContent);
  egal(entetes, ["Paramètre", "Mode", "Détail"], "trois colonnes nommées");

  const cellules = (i) => lignes[i].querySelectorAll("td");
  const [param, mode, detail] = cellules(1);
  egal(param.dataset.label, "Paramètre", "chaque cellule porte son étiquette, pour l'affichage étroit");
  egal(mode.dataset.label, "Mode", "…");
  egal(detail.dataset.label, "Détail", "…");
  porte(param.textContent, "project", "le nom chez l'outil");
  porte(param.textContent, "obligatoire", "un obligatoire le dit");
  egal(mode.textContent, "exposé sous le nom dossier", "le mode, en mots");
  porte(detail.textContent, "Le dossier visé", "la description d'un exposé");
  porte(detail.textContent, "valeur par défaut : atelier", "sa valeur par défaut");

  const [p2, m2, d2] = cellules(2);
  nePorte(p2.textContent, "obligatoire", "un facultatif ne le dit pas");
  egal(m2.textContent, "fixé à 10", "un fixé dit sa valeur");
  egal(d2.textContent, "", "un fixé n'a rien à ajouter");

  const [, m3, d3] = cellules(3);
  egal(m3.textContent, "fixé à ••••••", "un secret fixé montre ce que donne le serveur");
  porte(d3.textContent, "secret", "et dit que c'est un secret");

  const [, m6, d6] = cellules(6);
  egal(m6.textContent, "caché", "un caché dit son mode");
  egal(d6.textContent, "valeur cachée", "et que sa valeur est cachée");
  nePorte(t, "SECRET-A-NE-PAS-MONTRER", "une valeur cachée n'est jamais montrée, même si le serveur en joint une");

  const [, m7, d7] = cellules(7);
  egal(m7.textContent, "exposé sous le nom format", "un exposé sans changement");
  porte(d7.textContent, "sans valeur par défaut", "dit qu'il n'a pas de défaut");

  // Le mode se dit par du texte et par une classe de style, jamais par la couleur seule.
  verifier(lignes[1].classList.contains("variante-ligne-expose"), "la ligne porte une classe de mode pour le style");
  verifier(lignes[6].classList.contains("variante-ligne-cache"), "…y compris pour un caché");
}

{
  // Pas une variante, pas de fiche.
  egal(fiche.construireFicheVariante({ id: "x", variant: false, variante: null }), null, "une composition ordinaire n'a pas de fiche");
  // Une variante que le serveur ne détaille pas : une phrase, pas un tableau vide.
  const s = fiche.construireFicheVariante({ id: "x", variant: true, source_tool: "srv__o", variante: null });
  verifier(!!s, "une variante sans détail a tout de même sa fiche");
  egal(s.querySelectorAll("table").length, 0, "sans tableau");
  porte(texte(s), "srv__o", "elle dit son outil");
}

// ── L'indicateur « obsolète » ──────────────────────────────────────────────

const MODIFIEE = {
  raison: "modifie",
  message: "Variante obsolète : l'outil « srv__lire » a changé. Vérifiez-la, puis reconfirmez-la.",
  differences: ["« limite » est devenu obligatoire", "« q » a disparu"],
};
const DISPARUE = {
  raison: "disparu",
  message: "Variante obsolète : l'outil « srv__lire » n'existe plus, elle ne peut plus être appelée.",
  differences: [],
};

{
  egal(fiche.pastilleObsolete(comp()), null, "une variante à jour n'a pas de pastille");
  egal(fiche.pastilleObsolete({ id: "z", variant: false, variante: null, obsolete: null }), null, "ni une composition ordinaire");
  const p = fiche.pastilleObsolete(comp({ obsolete: MODIFIEE }));
  egal(p.textContent, "obsolète", "la pastille le dit en toutes lettres");
  verifier(p.classList.contains("mcp-badge"), "elle est de la famille des autres pastilles");
  porte(p.title, "a changé", "et son infobulle porte le message du serveur");
}

{
  // Le serveur écrit déjà les différences dans son message : on ne les répète pas en liste.
  const deja = {
    raison: "modifie",
    message: "Variante obsolète : l'outil « srv__lire » a changé depuis qu'elle a été réglée : « q » a disparu ; « z » est nouveau. Vérifiez-la.",
    differences: ["« q » a disparu", "« z » est nouveau"],
  };
  const b = fiche.bandeauObsolete(comp({ obsolete: deja }), {});
  egal(b.querySelectorAll("li").length, 0, "les différences déjà dites par le message ne sont pas répétées");
  porte(texte(b), "« q » a disparu", "elles restent lisibles, dans le message");
  const mixte = fiche.bandeauObsolete(comp({ obsolete: { ...deja, message: "Variante obsolète : a changé.", differences: ["« q » a disparu"] } }), {});
  egal(mixte.querySelectorAll("li").length, 1, "une différence que le message ne dit pas reste listée");
}

{
  egal(fiche.bandeauObsolete(comp(), {}), null, "pas de bandeau quand tout est à jour");

  let reconfirme = 0;
  const b = fiche.bandeauObsolete(comp({ obsolete: MODIFIEE }), { onReconfirmer: () => (reconfirme += 1), reconfirmation: null });
  const t = texte(b);
  porte(t, "obsolète", "le bandeau le dit");
  porte(t, MODIFIEE.message, "avec le message du serveur, tel quel");
  porte(t, "« limite » est devenu obligatoire", "et chaque différence");
  porte(t, "« q » a disparu", "…");
  egal(b.querySelectorAll("li").length, 2, "une ligne par différence");
  porte(t, "ne peut pas être lancée", "il dit pourquoi le lancement est fermé");
  const rec = bouton(b, "Reconfirmer");
  verifier(!!rec, "une variante modifiée se reconfirme");
  cliquer(rec);
  egal(reconfirme, 1, "le bouton déclenche la reconfirmation");
  verifier(b.getAttribute("role") === "status" || b.getAttribute("role") === "alert", "le bandeau est annoncé aux lecteurs d'écran");

  // Un refus de reconfirmation : le message ET les problèmes.
  const r = fiche.bandeauObsolete(comp({ obsolete: MODIFIEE }), {
    onReconfirmer: () => {},
    reconfirmation: { id: "c1", message: "Elle ne s'accorde plus à l'outil.", problemes: ["« limite » a changé de type", "« z » est requis"] },
  });
  const tr = texte(r);
  porte(tr, "Elle ne s'accorde plus à l'outil.", "le message du refus est montré");
  porte(tr, "« limite » a changé de type", "avec chaque problème");
  porte(tr, "« z » est requis", "…");
  egal(r.querySelectorAll("li").length, 4, "les problèmes s'ajoutent aux différences");

  // Un refus d'une autre composition ne s'affiche pas ici.
  const autre = fiche.bandeauObsolete(comp({ obsolete: MODIFIEE }), {
    onReconfirmer: () => {},
    reconfirmation: { id: "autre", message: "Refus d'une autre", problemes: ["p"] },
  });
  nePorte(texte(autre), "Refus d'une autre", "le refus d'une autre composition n'est pas montré");

  // Disparu : rien à reconfirmer, on dit quoi faire.
  const d = fiche.bandeauObsolete(comp({ obsolete: DISPARUE }), { onReconfirmer: () => {} });
  verifier(!bouton(d, "Reconfirmer"), "une variante dont l'outil a disparu ne propose pas « Reconfirmer »");
  porte(texte(d), DISPARUE.message, "elle dit le message du serveur");
  porte(texte(d), "Supprimez", "et ce qu'il y a à faire");
  egal(d.querySelectorAll("li").length, 0, "sans liste vide");
}

{
  egal(fiche.motifDuLancement(comp()), null, "une variante à jour se lance");
  egal(fiche.motifDuLancement({ id: "x", variant: false, obsolete: null }), null, "une composition ordinaire aussi");
  porte(fiche.motifDuLancement(comp({ obsolete: MODIFIEE })), "reconfirm", "obsolète modifiée : reconfirmer d'abord");
  porte(fiche.motifDuLancement(comp({ obsolete: DISPARUE })), "existe plus", "obsolète disparue : l'outil n'existe plus");
}

// ── L'écran : liste et fiche ───────────────────────────────────────────────

function monde({ compositions }) {
  document.body.children.length = 0;
  const corps = document.createElement("div");
  corps.id = "connectors-detail-body";
  document.body.appendChild(corps);
  const state = S.createState();
  state.token = "session";
  state.view = "connecteurs";
  state.compositions = compositions;
  const donnees = { reconfirmer: null, apres: null };
  const appels = [];
  const lancements = [];
  const api = {
    listCompositionRuns: async () => ({ runs: [] }),
    getCompositionRun: async () => ({}),
    fileDuGpu: async () => ({ file: [], ressources: [] }),
    listCompositions: async () => {
      appels.push("liste");
      return { compositions: state.compositions };
    },
    mcpTools: async () => ({ services: [] }),
    getComposition: async (_t, id) => {
      appels.push("fiche");
      return donnees.apres || state.compositions.find((c) => c.id === id);
    },
    reconfirmerLaSource: async (_t, id) => {
      appels.push(["reconfirmer", id]);
      if (donnees.reconfirmer instanceof Error) throw donnees.reconfirmer;
      return { id };
    },
    actOnComposition: async (_t, id, action) => {
      lancements.push([id, action]);
      if (donnees.lancement instanceof Error) throw donnees.lancement;
      return { status: "completed" };
    },
  };
  const holder = {};
  const vue = createConnectorsView({ state, actions: holder });
  let deconnexions = 0;
  const ctrl = createConnectorActions({
    state,
    api,
    render: () => vue.renderMcp(),
    renderMcp: () => vue.renderMcp(),
    logout: () => (deconnexions += 1),
    openModal: () => {},
    confirm: () => true,
    apresLaFenetre: (fn) => fn(),
  });
  Object.assign(holder, ctrl);
  return { state, donnees, appels, lancements, ctrl, vue, corps, deconnexions: () => deconnexions };
}

const OBSOLETE = comp({ id: "c1", obsolete: MODIFIEE });
const AJOUR = comp({ id: "c2", name: "Autre variante" });

{
  // La liste des compositions.
  const m = monde({ compositions: [OBSOLETE, AJOUR, { id: "c3", name: "Enchaînement", status: "draft", steps: 2 }] });
  m.state.selectedConnectorId = "atelier:compositions";
  m.state.connectorPanel = "detail";
  m.vue.renderMcp();
  const lignes = m.corps.querySelectorAll("li").filter((li) => li.classList.contains("composition-ligne"));
  egal(lignes.length, 3, "trois lignes dans la liste");
  const [l1, l2, l3] = lignes;
  porte(l1.textContent, "obsolète", "la variante obsolète le dit dans la liste");
  nePorte(l2.textContent, "obsolète", "une variante à jour non");
  nePorte(l3.textContent, "obsolète", "ni un enchaînement");
  porte(l1.textContent, "active", "et garde son état");
}

{
  // La fiche d'une variante à jour.
  const m = monde({ compositions: [AJOUR] });
  await m.ctrl.selectComposition("c2");
  const t = texte(m.corps);
  verifier(m.corps.querySelectorAll("table").length === 1, "la fiche montre le tableau des paramètres");
  porte(t, "exposé sous le nom dossier", "il est lisible");
  nePorte(t, "aux paramètres figés", "l'ancienne phrase ne revient pas");
  nePorte(t, "Reconfirmer", "rien à reconfirmer");
  const lancer = bouton(m.corps, "Lancer");
  verifier(!!lancer && !lancer.disabled, "le bouton « Lancer » est actif");
}

{
  // La liste des étapes ne reprend pas ce que la fiche cache : la valeur d'un caché, celle d'un secret.
  const avecDefinition = comp({
    id: "c9",
    variante: {
      source: "srv__lire",
      verifiee: true,
      parametres: [
        { source: "q", mode: "expose", nom: "mot", type: "string", description: "", obligatoire: true, secret: false },
        { source: "limite", mode: "fixe", valeur: 10, secret: false },
        { source: "cle_api", mode: "fixe", valeur: "••••••", secret: true },
        { source: "ordre", mode: "cache", secret: false },
      ],
    },
    definition: {
      steps: [{
        step_id: "lire", type: "tool", tool: "srv__lire",
        parameters: { q: "${input.mot}", limite: 10, cle_api: "SECRET-REEL-123", ordre: "VALEUR-CACHEE-XYZ" },
      }],
    },
  });
  const m = monde({ compositions: [avecDefinition] });
  await m.ctrl.selectComposition("c9");
  const t = texte(m.corps);
  nePorte(t, "SECRET-REEL-123", "la valeur d'un secret n'est nulle part sur la fiche, étapes comprises");
  nePorte(t, "VALEUR-CACHEE-XYZ", "ni celle d'un caché");
  porte(t, "ordre = valeur cachée", "l'étape dit que la valeur est cachée");
  porte(t, "cle_api = ••••••", "et montre le secret masqué");
  porte(t, "limite = 10", "une valeur fixée reste lisible");
  porte(t, "q = ${input.mot}", "un exposé garde sa référence");
  egal(fiche.parametresAffiches({ a: "x" }, null), { a: "x" }, "hors variante, les paramètres sont tels quels");
}

{
  // La fiche d'une variante obsolète : bandeau, « Lancer » fermé, reconfirmation.
  const m = monde({ compositions: [OBSOLETE] });
  await m.ctrl.selectComposition("c1");
  const t = texte(m.corps);
  porte(t, MODIFIEE.message, "le message du serveur est sur la fiche");
  porte(t, "« q » a disparu", "ses différences aussi");
  porte(t, "obsolète", "…");
  const lancer = bouton(m.corps, "Lancer");
  verifier(lancer.disabled === true, "« Lancer » est désactivé pour une variante obsolète");
  porte(lancer.title, "reconfirm", "et dit pourquoi");
  lancer.click();
  egal(m.lancements, [], "un clic sur le bouton fermé ne lance rien");

  // Reconfirmer : succès, tout est relu.
  const avant = m.appels.length;
  m.donnees.apres = { ...OBSOLETE, obsolete: null };
  m.state.compositions = [{ ...OBSOLETE, obsolete: null }];
  cliquer(bouton(m.corps, "Reconfirmer"));
  await attendre();
  await attendre();
  verifier(m.appels.some((a) => Array.isArray(a) && a[0] === "reconfirmer" && a[1] === "c1"), "la nouvelle route est appelée pour cette composition");
  verifier(m.appels.slice(avant).includes("liste") && m.appels.slice(avant).includes("fiche"), "la liste et la fiche sont relues");
  nePorte(texte(m.corps), "Reconfirmer", "plus d'obsolescence après le succès");
  verifier(!bouton(m.corps, "Lancer").disabled, "« Lancer » se rouvre");
  egal(m.state.error, "", "sans bannière d'erreur");
}

{
  // Reconfirmer refusé : le message et les problèmes, rien d'écrit.
  const m = monde({ compositions: [OBSOLETE] });
  await m.ctrl.selectComposition("c1");
  m.donnees.reconfirmer = Object.assign(new Error("Elle ne s'accorde plus à l'outil."), {
    status: 409,
    detail: { message: "Elle ne s'accorde plus à l'outil.", problemes: ["« limite » a changé de type"] },
  });
  const avant = m.appels.length;
  cliquer(bouton(m.corps, "Reconfirmer"));
  await attendre();
  await attendre();
  const t = texte(m.corps);
  porte(t, "Elle ne s'accorde plus à l'outil.", "le message du refus est sur la fiche");
  porte(t, "« limite » a changé de type", "avec les problèmes");
  verifier(bouton(m.corps, "Reconfirmer"), "on peut réessayer");
  egal(m.appels.slice(avant).filter((a) => a === "liste").length, 0, "rien n'est relu : rien n'a changé");
  egal(m.state.error, "", "et aucune bannière ne double la fiche");

  // Changer de composition efface le refus.
  m.state.compositions = [OBSOLETE, AJOUR];
  await m.ctrl.selectComposition("c2");
  await m.ctrl.selectComposition("c1");
  nePorte(texte(m.corps), "« limite » a changé de type", "le refus ne suit pas d'une fiche à l'autre");
}

{
  // Autres refus : bannière ; session expirée : déconnexion.
  const m = monde({ compositions: [OBSOLETE] });
  await m.ctrl.selectComposition("c1");
  m.donnees.reconfirmer = Object.assign(new Error("Ce n'est pas une variante."), { status: 400 });
  cliquer(bouton(m.corps, "Reconfirmer"));
  await attendre();
  egal(m.state.error, "Ce n'est pas une variante.", "un refus 400 s'affiche en bannière");
  m.donnees.reconfirmer = Object.assign(new Error("clé"), { status: 401 });
  cliquer(bouton(m.corps, "Reconfirmer"));
  await attendre();
  egal(m.deconnexions(), 1, "une session expirée déconnecte");
}

{
  // L'outil a disparu : pas de « Reconfirmer », une consigne, « Lancer » fermé.
  const m = monde({ compositions: [comp({ obsolete: DISPARUE })] });
  await m.ctrl.selectComposition("c1");
  verifier(!bouton(m.corps, "Reconfirmer"), "pas de reconfirmation quand l'outil a disparu");
  porte(texte(m.corps), "Supprimez", "la fiche dit quoi faire");
  const lancer = bouton(m.corps, "Lancer");
  verifier(lancer.disabled === true, "« Lancer » est fermé");
  porte(lancer.title, "existe plus", "et dit pourquoi");
  verifier(!!bouton(m.corps, "Supprimer"), "« Supprimer » reste à portée");
}

{
  // Le refus d'un lancement (409 obsolète, 400 paramètre imposé) : le message du serveur, tel quel.
  const m = monde({ compositions: [AJOUR] });
  await m.ctrl.selectComposition("c2");
  m.donnees.lancement = Object.assign(new Error("Variante obsolète : l'outil a changé (500 octets en plus)."), {
    status: 409,
    detail: { message: "Variante obsolète : l'outil a changé (500 octets en plus).", obsolete: MODIFIEE },
  });
  await m.ctrl.runComposition(AJOUR);
  await attendre();
  egal(m.state.error, "Variante obsolète : l'outil a changé (500 octets en plus).", "le refus 409 est montré tel quel");
  m.donnees.lancement = Object.assign(new Error("« limite » est imposé par la variante."), {
    status: 400,
    detail: { message: "« limite » est imposé par la variante.", ecarts: ["limite"] },
  });
  await m.ctrl.runComposition(AJOUR);
  await attendre();
  egal(m.state.error, "« limite » est imposé par la variante.", "le refus 400 aussi");
}

bilan("variante-fiche");
