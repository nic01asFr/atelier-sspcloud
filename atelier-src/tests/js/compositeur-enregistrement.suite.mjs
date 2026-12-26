// Ce qui part au serveur quand on enregistre : la définition complète, rien de perdu.

import { texte } from "./dom-minimal.mjs";
import { bilan, egal, porte, verifier } from "./verifier.mjs";
import { copie, definitionRiche, detailDe } from "./compositeur-fixtures.mjs";
import { attendre, bouton, boutonExact, carte, champ, choisir, cocher, monter, saisir, tous } from "./compositeur-banc.mjs";

// ── Le défaut d'origine : ouvrir, enregistrer, ne rien perdre ──────────────

{
  const m = await monter({ detail: detailDe() });
  await attendre();
  await bouton(m.corps, "Enregistrer les modifications").click();
  await attendre();
  egal(m.appels.mettre.length, 1, "un seul enregistrement");
  const { id, corps } = m.appels.mettre[0];
  egal(id, "c1", "la composition ouverte est réécrite, pas dupliquée");
  egal(Object.keys(corps).sort(), ["definition", "description", "name"], "nom, description, définition");
  egal(corps.name, "studio", "le nom");
  egal(corps.description, "Le studio d'images", "la description");
  egal(corps.definition.steps, definitionRiche.steps, "chargée puis enregistrée sans modification : profondément égale à l'originale");
  egal(corps.definition.input_schema, definitionRiche.input_schema, "le schéma d'entrée aussi");
  egal(m.selections, ["c1"], "la composition enregistrée est rouverte");
  egal(m.state.compositionDraft, null, "le brouillon est fermé");
}

// ── Modifier un champ : ce champ, et lui seul ──────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  saisir(champ(carte(m.corps, 0), "Nom de l’étape"), "Lister les images");
  saisir(champ(carte(m.corps, 0), "query"), "chien");
  saisir(champ(carte(m.corps, 5), "Message"), "Quel sujet ?");
  choisir(champ(carte(m.corps, 6), "Qui peut répondre"), "personne");
  await bouton(m.corps, "Enregistrer les modifications").click();
  await attendre();
  const attendu = copie(definitionRiche);
  attendu.steps[0].label = "Lister les images";
  attendu.steps[0].parameters.query = "chien";
  attendu.steps[5].elicit.message = "Quel sujet ?";
  attendu.steps[6].approval.reponse_par = "personne";
  egal(m.appels.mettre[0].corps.definition.steps, attendu.steps, "seules les quatre clés éditées diffèrent de l'originale");
  egal(m.appels.mettre[0].corps.definition.steps[0].step_id, "lister", "renommer l'étape ne change pas son identifiant");
}

// ── Une composition neuve ──────────────────────────────────────────────────

{
  const m = await monter();
  verifier(bouton(m.corps, "Enregistrer en brouillon").disabled, "sans nom, on n'enregistre pas");
  saisir(champ(m.corps, "Nom"), "  Ma composition ");
  verifier(!bouton(m.corps, "Enregistrer en brouillon").disabled, "avec un nom, oui");
  saisir(champ(m.corps, "Description"), " Ce qu'elle fait ");
  choisir(champ(carte(m.corps, 0), "Outil utilisé"), "genimg__list");
  await attendre();
  saisir(champ(carte(m.corps, 0), "query"), "${input.sujet}");
  await bouton(m.corps, "Enregistrer en brouillon").click();
  await attendre();
  egal(m.appels.creer.length, 1, "création");
  egal(m.appels.creer[0], {
    name: "Ma composition",
    description: "Ce qu'elle fait",
    definition: {
      steps: [{ step_id: "outil", type: "tool", tool: "genimg__list", parameters: { query: "${input.sujet}" } }],
      input_schema: { type: "object", properties: { sujet: { type: "string", title: "sujet" } }, required: ["sujet"] },
    },
  }, "la définition complète, avec identifiant d'étape et entrée déclarée en texte");
  egal(m.selections, ["nouvelle"], "la composition créée s'ouvre");
}

// ── Copie ──────────────────────────────────────────────────────────────────

{
  const copieM = await monter({ detail: detailDe() });
  await copieM.actions.dupliquerComposition({ id: "c1", name: "studio" });
  await attendre();
  egal(copieM.brouillon().id, null, "une copie est une nouvelle composition");
  egal(copieM.brouillon().name, "studio_copie", "dont le nom le dit");
  await bouton(copieM.corps, "Enregistrer en brouillon").click();
  await attendre();
  egal(copieM.appels.creer.length, 1, "elle se crée, elle ne remplace pas");
  egal(copieM.appels.creer[0].definition.steps, definitionRiche.steps, "avec les mêmes étapes");
}

// ── Enregistrer et lancer ──────────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  await boutonExact(m.corps, "Enregistrer et lancer").click();
  await attendre();
  egal(m.appels.mettre.length, 1, "d'abord on enregistre");
  egal(m.appels.lancer.length, 1, "puis on lance, par le geste que fournit le contrôleur des exécutions");
  egal(m.appels.lancer[0].id, "c1", "la composition enregistrée");
}

{
  // Le serveur refuse : on ne lance rien, on montre son message.
  const m = await monter({ detail: detailDe(), api: { updateComposition: async () => { throw Object.assign(new Error("Étape « lister » : outil MCP requis"), { status: 400 }); } } });
  await boutonExact(m.corps, "Enregistrer et lancer").click();
  await attendre();
  egal(m.appels.lancer.length, 0, "refusée : pas de lancement");
  porte(texte(m.corps), "Étape « lister » : outil MCP requis", "le message exact du serveur est sous le formulaire");
  verifier(m.state.compositionDraft !== null, "le brouillon reste ouvert, rien n'est perdu");
  egal(m.selections, [], "et on ne quitte pas l'écran");
}

{
  const m = await monter({ detail: detailDe(), api: { updateComposition: async () => { throw Object.assign(new Error("non"), { status: 401 }); } } });
  await bouton(m.corps, "Enregistrer les modifications").click();
  await attendre();
  egal(m.deconnexions, ["Session expirée : saisissez à nouveau la clé."], "une session refusée sort");
}

// ── Annuler ────────────────────────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  saisir(champ(m.corps, "Nom"), "x");
  await bouton(m.corps, "Annuler").click();
  egal(m.state.compositionDraft, null, "annuler ferme le brouillon");
  egal(m.minuterie.en_attente(), 0, "et abandonne la vérification en attente");
  egal(m.appels.mettre.length + m.appels.creer.length, 0, "sans rien écrire");
}

// ── Réouverture : rien ne traîne d'une composition à l'autre ───────────────

{
  const m = await monter({ detail: detailDe(), echantillons: { lister: { structured: {}, text: "" } } });
  m.actions.ouvrirBuilder();
  egal(m.state.compositionEchantillons, {}, "les échantillons d'une composition ne servent pas à la suivante");
  egal(m.state.compositionVerification, null, "ni son verdict");
  egal(m.brouillon().steps.length, 1, "un brouillon neuf");
}

bilan("compositeur-enregistrement");
