// Les entrées de la composition, et le verdict du serveur affiché pendant la saisie.

import { texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";
import { copie, definitionRiche, detailDe } from "./compositeur-fixtures.mjs";
import { aUnBouton, attendre, bouton, boutonExact, carte, champ, choisir, cocher, monter, options, saisir, tous } from "./compositeur-banc.mjs";

const etapeDe = (m, i) => m.brouillon().steps[i];
const zoneEntrees = (m) => tous(m.corps).find((n) => n.classList.contains("composition-entrees-liste"));
const lignes = (m) => tous(zoneEntrees(m)).filter((n) => n.classList.contains("composition-entree-ligne"));
const verdict = (m) => tous(m.corps).find((n) => n.classList.contains("composition-verdict"));
const etat = (m) => tous(verdict(m)).find((n) => n.classList.contains("composition-verdict-etat")).textContent;
const messages = (m) => tous(verdict(m)).filter((n) => n.tagName === "li").map((n) => n.textContent);

// ── Cette composition reçoit ───────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  egal(lignes(m).length, 2, "les entrées déclarées");
  const premiere = lignes(m)[0];
  egal(champ(premiere, "Nom de l’entrée").value, "sujet", "son nom");
  egal(champ(premiere, "Type de l’entrée").value, "string", "son type");
  egal(champ(premiere, "Description de l’entrée").value, "Le sujet", "sa description");
  egal(champ(premiere, "Obligatoire").checked, true, "obligatoire");
  egal(champ(lignes(m)[1], "Obligatoire").checked, false, "facultative");
  egal(options(champ(premiere, "Type de l’entrée")).map((o) => o.texte), ["Texte", "Nombre", "Entier", "Oui ou non"], "les types, dans les mots de l'Atelier");

  choisir(champ(premiere, "Type de l’entrée"), "integer");
  saisir(champ(premiere, "Description de l’entrée"), "Le thème");
  cocher(champ(premiere, "Obligatoire"), false);
  egal(m.brouillon().input_schema.properties.sujet, { type: "integer", title: "sujet", description: "Le thème" }, "seuls type et description changent");
  egal(m.brouillon().input_schema.required, [], "plus obligatoire");
  egal(m.brouillon().input_schema.additionalProperties, false, "une clé inconnue du schéma reste");
  saisir(champ(premiere, "Description de l’entrée"), "");
  verifier(!("description" in m.brouillon().input_schema.properties.sujet), "une description vidée disparaît");
}

{
  // Ajouter, renommer, retirer.
  const m = await monter({ detail: detailDe() });
  boutonExact(zoneEntrees(m), "Ajouter une entrée").click();
  egal(lignes(m).length, 3, "une ligne de plus");
  egal(Object.keys(m.brouillon().input_schema.properties), ["sujet", "nombre", "entree"], "nommée « entree »");
  boutonExact(zoneEntrees(m), "Ajouter une entrée").click();
  egal(Object.keys(m.brouillon().input_schema.properties).slice(-1), ["entree2"], "puis « entree2 »");

  // Renommer réécrit les citations des étapes.
  const nom = champ(lignes(m)[0], "Nom de l’entrée");
  nom.value = "theme";
  nom.dispatchEvent(new Event("change", { bubbles: true }));
  egal(Object.keys(m.brouillon().input_schema.properties)[0], "theme", "l'entrée garde son rang");
  egal(m.brouillon().input_schema.required, ["theme"], "et son caractère obligatoire");
  egal(etapeDe(m, 0).parameters.query, "${input.theme}", "les étapes qui la citent suivent");
  egal(etapeDe(m, 1).when.not.path, "input.nombre", "les autres citations restent");

  // Un nom déjà pris est refusé, sans rien casser.
  const nom2 = champ(lignes(m)[0], "Nom de l’entrée");
  nom2.value = "nombre";
  nom2.dispatchEvent(new Event("change", { bubbles: true }));
  egal(Object.keys(m.brouillon().input_schema.properties)[0], "theme", "un doublon n'est pas écrit");
  porte(texte(lignes(m)[0]), "existe déjà", "et on dit pourquoi");

  // Retirer une entrée libre.
  boutonExact(lignes(m).at(-1), "Retirer l’entrée entree2").click();
  egal(Object.keys(m.brouillon().input_schema.properties), ["theme", "nombre", "entree"], "retirée");
  // Une entrée citée ne se retire pas.
  verifier(boutonExact(lignes(m)[0], "Retirer l’entrée theme").disabled, "une entrée citée par une étape ne se retire pas");
}

{
  // Citée mais non déclarée : montrée, et ajoutée en texte à l'enregistrement.
  const m = await monter();
  saisir(champ(carte(m.corps, 0), "Nom de l’étape"), "x");
  choisir(champ(carte(m.corps, 0), "Outil utilisé"), "genimg__list");
  await attendre();
  const champQuery = champ(carte(m.corps, 0), "query");
  saisir(champQuery, "${input.sujet}");
  egal(lignes(m).length, 1, "l'entrée citée apparaît sans redessiner les étapes");
  egal(champ(lignes(m)[0], "Nom de l’entrée").value, "sujet", "avec son nom");
  porte(texte(lignes(m)[0]), "ajoutée en texte", "et on dit ce que le serveur fera");
  saisir(champ(m.corps, "Nom"), "ma_compo");
  await bouton(m.corps, "Enregistrer en brouillon").click();
  await attendre();
  egal(m.appels.creer[0].definition.input_schema, { type: "object", properties: { sujet: { type: "string", title: "sujet" } }, required: ["sujet"] }, "ajoutée en texte, obligatoire, comme le serveur");
  // Éditer cette ligne la déclare.
  const m2 = await monter();
  choisir(champ(carte(m2.corps, 0), "Outil utilisé"), "genimg__list");
  await attendre();
  saisir(champ(carte(m2.corps, 0), "query"), "${input.sujet}");
  choisir(champ(lignes(m2)[0], "Type de l’entrée"), "number");
  egal(m2.brouillon().input_schema.properties.sujet, { type: "number", title: "sujet" }, "modifier une entrée citée la déclare");
  egal(m2.brouillon().input_schema.required, ["sujet"], "obligatoire, puisqu'elle l'était");
}

{
  // Saisir dans un champ de la section n'en fait pas perdre le focus : elle n'est pas redessinée.
  const m = await monter({ detail: detailDe() });
  const ligne = lignes(m)[0];
  const description = champ(ligne, "Description de l’entrée");
  saisir(description, "autre");
  verifier(lignes(m)[0] === ligne, "taper dans une entrée ne redessine pas la section");
}

// ── Le verdict du serveur ──────────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  // À l'ouverture d'une composition existante : elle est vérifiée tout de suite.
  await attendre();
  egal(m.appels.verifier.length, 1, "une composition ouverte est vérifiée à l'ouverture");
  egal(etat(m), "Aucune erreur trouvée", "l'état dit le verdict");
  const zone = verdict(m);
  egal(zone.getAttribute("aria-live"), "polite", "le verdict est une région vivante, polie");
  egal(zone.getAttribute("role"), "status", "et un statut");
  egal(m.appels.verifier[0].definition.steps, definitionRiche.steps, "le serveur reçoit la définition complète");
}

{
  // Un brouillon neuf n'accuse pas d'erreurs avant d'avoir été touché.
  const m = await monter();
  egal(m.appels.verifier.length, 0, "rien n'est vérifié avant la première modification");
  egal(etat(m), "", "et rien n'est affiché");
  saisir(champ(m.corps, "Nom"), "ab");
  egal(etat(m), "Vérification…", "dès la saisie : « Vérification… »");
  egal(m.minuterie.en_attente(), 1, "une échéance, pas d'appel");
  egal(m.appels.verifier.length, 0, "rien ne part pendant la frappe");
  saisir(champ(m.corps, "Nom"), "abc");
  saisir(champ(m.corps, "Description"), "une description");
  egal(m.minuterie.en_attente(), 1, "plusieurs saisies : une seule échéance");
  await m.minuterie.declencher();
  egal(m.appels.verifier.length, 1, "puis un seul appel");
  egal(m.appels.verifier[0].name, "abc", "avec ce qui est saisi");
  egal(m.appels.verifier[0].description, "une description", "et la description");
  egal(m.state.compositionVerification, { etat: "ok", ok: true, errors: [] }, "le résultat est dans l'état");
  egal(etat(m), "Aucune erreur trouvée", "et à l'écran");
}

{
  // Un brouillon sans nom est quand même vérifiable : le serveur lui donne « brouillon », comme à l'enregistrement.
  const m = await monter();
  saisir(champ(m.corps, "Description"), "x");
  await m.minuterie.declencher();
  egal(m.appels.verifier[0].name, "brouillon", "sans nom : un nom provisoire, jamais une requête refusée d'avance");
}

{
  // Les messages du serveur, tels quels, rattachés à l'étape nommée.
  const erreurs = [
    "Étape « lister » : timeout_seconds doit être un nombre de secondes positif",
    "Référence ${zzz.text} : étape « zzz » inconnue ou ordre invalide",
    "Nom de composition requis",
  ];
  const m = await monter({ detail: detailDe(), api: { verifierComposition: async () => ({ ok: false, errors: erreurs }) } });
  await attendre();
  egal(messages(m).filter((x) => erreurs.includes(x)), erreurs, "tous les messages, mot pour mot");
  egal(etat(m), "3 problèmes à corriger", "le compte");
  const dansEtape = (i) => tous(carte(m.corps, i)).filter((n) => n.tagName === "ul" && n.classList.contains("composition-step-erreurs")).flatMap((u) => u.children.map((li) => li.textContent));
  egal(dansEtape(0), [erreurs[0]], "le message qui nomme « lister » est sous l'étape lister");
  egal(dansEtape(1), [], "les autres étapes n'en reçoivent pas");
  const badge = tous(carte(m.corps, 0)).find((n) => n.classList.contains("composition-step-alerte"));
  egal(badge.hidden, false, "l'étape signale son problème même repliée");
  egal(badge.textContent, "1 problème", "en le comptant");
  const badge1 = tous(carte(m.corps, 1)).find((n) => n.classList.contains("composition-step-alerte"));
  egal(badge1.hidden, true, "une étape sans problème ne signale rien");
}

{
  // Le serveur muet : jamais un arrêt silencieux.
  let muet = true;
  const m = await monter({
    detail: detailDe(),
    api: { verifierComposition: async () => { if (muet) throw new Error("hors ligne"); return { ok: true, errors: [] }; } },
  });
  await attendre();
  egal(etat(m), "Le serveur n’a pas répondu — nouvel essai à la prochaine modification", "le serveur muet est dit");
  muet = false;
  saisir(champ(m.corps, "Nom"), "autre");
  egal(etat(m), "Vérification…", "la modification suivante relance");
  await m.minuterie.declencher();
  egal(etat(m), "Aucune erreur trouvée", "et la réponse s'affiche");
}

{
  // Ne bloque pas l'enregistrement : le serveur revalide.
  const m = await monter({ detail: detailDe(), api: { verifierComposition: async () => ({ ok: false, errors: ["Étape « lister » : x"] }) } });
  await attendre();
  verifier(!bouton(m.corps, "Enregistrer les modifications").disabled, "des erreurs affichées n'empêchent pas d'enregistrer");
  await bouton(m.corps, "Enregistrer les modifications").click();
  await attendre();
  egal(m.appels.mettre.length, 1, "l'enregistrement part");
}

{
  // Une saisie ne redessine pas : le curseur ne se perd pas.
  const m = await monter({ detail: detailDe() });
  const rendusAvant = m.rendus();
  const nom = champ(m.corps, "Nom");
  saisir(nom, "x");
  saisir(champ(carte(m.corps, 0), "query"), "y");
  saisir(champ(carte(m.corps, 5), "Message"), "z");
  egal(m.rendus(), rendusAvant, "trois saisies : aucun rendu complet");
  verifier(champ(m.corps, "Nom") === nom, "le champ est resté le même");
}

bilan("compositeur-entrees-verdict");
