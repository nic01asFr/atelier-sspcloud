// Un formulaire par type d'étape, et rien d'autre ne bouge.
//
// Chaque test ouvre l'écran avec le vrai contrôleur et regarde, après une
// saisie, ce que contient l'étape : le champ édité a changé, tous les autres —
// y compris ceux que l'écran ne dessine pas — sont restés tels quels.

import { texte } from "./dom-minimal.mjs";
import { bilan, egal, nePorte, porte, verifier } from "./verifier.mjs";
import { copie, definitionRiche, detailDe } from "./compositeur-fixtures.mjs";
import {
  aUnBouton,
  aUneEtiquette,
  bouton,
  boutonExact,
  boutonsDe,
  carte,
  cartes,
  champ,
  choisir,
  cocher,
  groupe,
  monter,
  options,
  rechercheOutil,
  saisir,
  tous,
} from "./compositeur-banc.mjs";

const etapeDe = (m, i) => m.brouillon().steps[i];

// ── Un brouillon neuf ──────────────────────────────────────────────────────

{
  const m = await monter();
  egal(cartes(m.corps).length, 1, "un brouillon neuf montre une étape");
  const c = carte(m.corps, 0);
  porte(texte(c), "Outil", "son type se lit");
  porte(texte(c), "outil", "son identifiant se voit");
  egal(etapeDe(m, 0), { step_id: "outil", type: "tool", tool: "", parameters: {} }, "l'étape est dans la forme du moteur");
  verifier(aUneEtiquette(c, "Nom de l’étape"), "le nom de l'étape se saisit");

  // Les actions d'un côté, les pauses de l'autre.
  egal(boutonsDe(groupe(m.corps, "Ajouter une action")), ["Outil", "Pour chaque", "Sous-composition", "Lancer un agent"], "le menu des actions");
  egal(boutonsDe(groupe(m.corps, "Ajouter une pause")), ["Demander", "Approbation", "Attendre", "Attendre la fin d’un job"], "le menu des pauses");

  // Ajouter une étape de chaque genre : un identifiant libre, la forme du moteur.
  boutonExact(groupe(m.corps, "Ajouter une action"), "Outil").click();
  egal(etapeDe(m, 1).step_id, "outil2", "deux outils : outil, outil2");
  boutonExact(groupe(m.corps, "Ajouter une pause"), "Attendre").click();
  egal(etapeDe(m, 2), { step_id: "attendre", type: "wait_until", wait_until: { wait_seconds: 60 } }, "attendre une durée");
  boutonExact(groupe(m.corps, "Ajouter une pause"), "Attendre la fin d’un job").click();
  egal(etapeDe(m, 3).wait_until.poll.tool, "", "attendre un job : un bloc poll");
  boutonExact(groupe(m.corps, "Ajouter une action"), "Pour chaque").click();
  egal(etapeDe(m, 4).type, "foreach", "pour chaque");
  boutonExact(groupe(m.corps, "Ajouter une action"), "Sous-composition").click();
  boutonExact(groupe(m.corps, "Ajouter une action"), "Lancer un agent").click();
  boutonExact(groupe(m.corps, "Ajouter une pause"), "Demander").click();
  boutonExact(groupe(m.corps, "Ajouter une pause"), "Approbation").click();
  egal(m.brouillon().steps.map((s) => s.step_id), ["outil", "outil2", "attendre", "attendre_job", "pour_chaque", "sous_composition", "agent", "demander", "approbation"], "des identifiants lisibles et uniques");
  egal(cartes(m.corps).length, 9, "chaque étape a sa carte");
}

{
  // Une étape neuve prend le focus : on peut la nommer tout de suite.
  const m = await monter();
  boutonExact(groupe(m.corps, "Ajouter une action"), "Outil").click();
  egal(document.actif, champ(carte(m.corps, 1), "Nom de l’étape"), "la nouvelle étape reçoit le focus");
}

// ── Le nom ne change jamais l'identifiant ──────────────────────────────────

{
  const m = await monter();
  saisir(champ(carte(m.corps, 0), "Nom de l’étape"), "Chercher les images");
  egal(etapeDe(m, 0).step_id, "outil", "renommer le libellé ne touche pas l'identifiant");
  egal(etapeDe(m, 0).label, "Chercher les images", "le libellé est dans l'étape");
  saisir(champ(carte(m.corps, 0), "Nom de l’étape"), "");
  verifier(!("label" in etapeDe(m, 0)), "un nom effacé retire la clé plutôt que de laisser une chaîne vide");
  egal(etapeDe(m, 0).step_id, "outil", "et l'identifiant reste");
  // L'identifiant se lit, il ne s'édite pas.
  verifier(!aUneEtiquette(carte(m.corps, 0), "Identifiant"), "l'identifiant n'est pas un champ de saisie");
}

// ── Une composition riche s'ouvre sans rien perdre ─────────────────────────

{
  const m = await monter({ detail: detailDe() });
  egal(cartes(m.corps).length, 10, "toutes les étapes sont là, même le type inconnu");
  egal(m.brouillon().steps, definitionRiche.steps, "le brouillon est la définition, telle quelle");
  porte(texte(carte(m.corps, 9)), "wait_callback", "un type inconnu se nomme");
  porte(texte(carte(m.corps, 9)), "conservé", "et on dit qu'il est gardé tel quel");
}

// ── Outil ──────────────────────────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  const c = carte(m.corps, 0);
  egal(champ(c, "Outil utilisé").value, "genimg__list", "l'outil choisi");
  egal(champ(c, "query").value, "${input.sujet}", "un paramètre texte");
  egal(champ(c, "limite").value, "3", "un paramètre nombre s'affiche");

  saisir(champ(c, "query"), "chat ${input.nombre}");
  egal(etapeDe(m, 0).parameters, { query: "chat ${input.nombre}", limite: 3 }, "seul le paramètre édité change, le nombre reste un nombre");
  saisir(champ(c, "limite"), "5");
  egal(etapeDe(m, 0).parameters.limite, 5, "un champ entier écrit un nombre");
  saisir(champ(c, "limite"), "${input.nombre}");
  egal(etapeDe(m, 0).parameters.limite, "${input.nombre}", "un champ numérique accepte une référence");
  saisir(champ(c, "limite"), "");
  verifier(!("limite" in etapeDe(m, 0).parameters), "un champ vidé disparaît des paramètres");
  egal(etapeDe(m, 0).cle_inconnue, { a: [1, 2] }, "la clé inconnue est restée");
  egal(etapeDe(m, 0).gpu, definitionRiche.steps[0].gpu, "et le bloc gpu");
}

{
  // Liste fermée et oui/non : un choix, ou une référence.
  const m = await monter({ detail: detailDe() });
  let c = carte(m.corps, 0);
  const format = champ(c, "format");
  egal(format.tagName, "select", "une liste fermée est une liste");
  egal(options(format).map((o) => o.value), ["", "png", "jpg"], "ses valeurs");
  choisir(format, "png");
  egal(etapeDe(m, 0).parameters.format, "png", "le choix s'écrit");
  const brut = champ(c, "brut");
  choisir(brut, "true");
  egal(etapeDe(m, 0).parameters.brut, true, "oui/non écrit un booléen");
  // Une référence à la place de la liste : un bouton y mène, le champ devient libre.
  bouton(c, "Utiliser une référence pour format").click();
  c = carte(m.corps, 0);
  egal(champ(c, "format").tagName, "input", "le champ devient libre");
  saisir(champ(c, "format"), "${input.sujet}");
  egal(etapeDe(m, 0).parameters.format, "${input.sujet}", "la référence s'écrit à la place de la valeur");
  verifier(aUnBouton(c, "Choisir dans la liste pour format"), "et on peut revenir à la liste");
}

{
  // Choisir un outil dans une étape vierge charge son schéma.
  const m = await monter();
  const c = carte(m.corps, 0);
  const select = champ(c, "Outil utilisé");
  verifier(options(select).some((o) => o.value === "genimg__list" && o.groupe === "Images"), "les outils sont groupés par connecteur");
  choisir(select, "genimg__list");
  egal(etapeDe(m, 0).tool, "genimg__list", "l'outil est choisi");
  egal(etapeDe(m, 0).step_id, "outil", "sans toucher à l'identifiant");
  verifier(m.appels.schema.includes("genimg__list"), "son schéma est demandé");
  await new Promise((r) => setTimeout(r, 0));
  verifier(aUneEtiquette(carte(m.corps, 0), "query"), "les paramètres typés apparaissent");
  egal(rechercheOutil(carte(m.corps, 0)).tagName, "input", "la recherche d'outil est là");
}

{
  // Réglages repliés de l'étape outil : reveil, gpu, retry, rejouable.
  const m = await monter({ detail: detailDe() });
  const c = carte(m.corps, 0);
  const g = groupe(c, "Réglages avancés de l’outil");
  egal(champ(g, "Service à réveiller").value, "genimg", "le service de réveil");
  egal(champ(g, "Attente maximale du réveil, en secondes").value, "600", "son attente");
  egal(champ(g, "Après l’étape").value, "laisser", "ce qu'on fait du service ensuite");
  egal(champ(g, "Projet du GPU").value, "genimg", "le projet du GPU");
  egal(champ(g, "Libération du GPU").value, "apres_etape", "la libération");
  egal(champ(g, "Nombre d’essais").value, "2", "retry.max");
  egal(champ(g, "Pause entre deux essais, en secondes").value, "5", "retry.delay_seconds");
  egal(champ(g, "Rejouable sans risque").checked, true, "rejouable");
  saisir(champ(g, "Attente maximale du réveil, en secondes"), "900");
  egal(etapeDe(m, 0).reveil, { service: "genimg", attente_max_s: 900, apres: "laisser" }, "reveil : seul le champ édité change");
  choisir(champ(g, "Libération du GPU"), "jamais");
  egal(etapeDe(m, 0).gpu, { projet: "genimg", liberer: "jamais" }, "gpu : idem");
  saisir(champ(g, "Nombre d’essais"), "4");
  egal(etapeDe(m, 0).retry, { max: 4, delay_seconds: 5 }, "retry : idem");
  cocher(champ(g, "Rejouable sans risque"), false);
  verifier(!("rejouable" in etapeDe(m, 0)) || etapeDe(m, 0).rejouable === false, "rejouable décoché");
  cocher(champ(g, "Prendre le GPU"), false);
  verifier(!("gpu" in etapeDe(m, 0)), "décocher retire le bloc gpu");
  egal(etapeDe(m, 0).reveil.service, "genimg", "et pas le bloc reveil");
}

{
  // Cocher crée le bloc avec ses défauts.
  const m = await monter();
  const avance = () => groupe(carte(m.corps, 0), "Réglages avancés de l’outil");
  cocher(champ(avance(), "Prendre le GPU"), true);
  egal(etapeDe(m, 0).gpu, { projet: "", liberer: "fin_du_run" }, "un bloc gpu neuf, libéré à la fin du run");
  cocher(champ(avance(), "Réveiller un service avant l’appel"), true);
  egal(etapeDe(m, 0).reveil, { service: "", apres: "laisser" }, "un bloc reveil neuf");
  cocher(champ(avance(), "Réessayer en cas d’échec"), true);
  egal(etapeDe(m, 0).retry, { max: 2, delay_seconds: 5 }, "un bloc retry neuf");
  verifier(aUneEtiquette(avance(), "Projet du GPU"), "cocher ouvre les champs du bloc");
}

// ── Champs communs : facultative, délai ────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  const c = carte(m.corps, 0);
  egal(champ(c, "Facultative").checked, true, "optional");
  egal(champ(c, "Délai maximal, en secondes").value, "90", "timeout_seconds");
  saisir(champ(c, "Délai maximal, en secondes"), "120");
  egal(etapeDe(m, 0).timeout_seconds, 120, "le délai s'écrit en nombre");
  saisir(champ(c, "Délai maximal, en secondes"), "");
  verifier(!("timeout_seconds" in etapeDe(m, 0)), "un délai vidé retire la clé");
  cocher(champ(c, "Facultative"), false);
  egal(etapeDe(m, 0).optional, false, "décoché : faux, comme le moteur l'écrit");
  // L'étape qui n'avait pas ces clés ne les reçoit pas sans qu'on y touche.
  const sans = etapeDe(m, 1);
  verifier(!("optional" in sans) && !("timeout_seconds" in sans), "une étape non touchée n'a pas de clés de plus");
}

// ── Demander, approbation ──────────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  const q = carte(m.corps, 5);
  egal(champ(q, "Message").value, "Quoi ?", "le message de la question");
  egal(champ(q, "Délai de réponse, en secondes").value, "600", "son délai");
  saisir(champ(q, "Message"), "Quel sujet ?");
  egal(etapeDe(m, 5).elicit, { ...definitionRiche.steps[5].elicit, message: "Quel sujet ?" }, "seul le message change, le schéma reste");
  porte(texte(q), "a", "les champs demandés se lisent");

  const a = carte(m.corps, 6);
  egal(champ(a, "Message").value, "D'accord ?", "le message de l'approbation");
  egal(champ(a, "Qui peut répondre").value, "personne_ou_agent", "reponse_par");
  choisir(champ(a, "Qui peut répondre"), "personne");
  egal(etapeDe(m, 6).approval.reponse_par, "personne", "la personne seule");
  saisir(champ(a, "Délai de réponse, en secondes"), "");
  verifier(!("ttl_seconds" in etapeDe(m, 6).approval), "ttl_seconds est facultatif");
  egal(etapeDe(m, 6).approval.response_schema, { type: "object" }, "response_schema reste");
}

// ── Attendre, attendre la fin d'un job ─────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  const d = carte(m.corps, 4);
  egal(champ(d, "Durée, en secondes").value, "30", "wait_seconds");
  egal(champ(d, "Reprendre après (ex. +5m)").value, "+5m", "until est gardé et se voit");
  saisir(champ(d, "Durée, en secondes"), "90");
  egal(etapeDe(m, 4).wait_until, { wait_seconds: 90, until: "+5m" }, "la durée change, until reste");

  const j = carte(m.corps, 3);
  verifier(aUneEtiquette(j, "Outil de statut"), "le formulaire d'un job a son outil de statut");
  verifier(!aUneEtiquette(j, "Durée, en secondes"), "et pas de durée");
  egal(champ(j, "Outil de statut").value, "h3video__job_status", "poll.tool");
  egal(champ(j, "Interroger toutes les… (secondes)").value, "30", "every_seconds");
  egal(champ(j, "Attendre au plus… (secondes)").value, "3600", "max_seconds");
  egal(champ(j, "Erreurs de lecture tolérées").value, "3", "max_errors");
  saisir(champ(j, "Attendre au plus… (secondes)"), "7200");
  egal(etapeDe(m, 3).wait_until.poll.max_seconds, 7200, "max_seconds change");
  egal(etapeDe(m, 3).wait_until.poll.inconnue, 1, "la clé inconnue du poll reste");
  egal(champ(j, "job_id").value, "${lister.structured.job_id}", "les paramètres de l'outil de statut");
  saisir(champ(j, "job_id"), "${lister.structured.id}");
  egal(etapeDe(m, 3).wait_until.poll.parameters, { job_id: "${lister.structured.id}" }, "idem");

  const fin = groupe(j, "Le job est fini quand");
  egal(champ(fin, "Valeur à tester").value, "structured.state", "done_when.path");
  egal(champ(fin, "Opérateur").value, "in", "done_when : l'opérateur");
  egal(champ(fin, "Valeurs possibles (séparées par des virgules)").value, "done", "et ses valeurs");
  saisir(champ(fin, "Valeurs possibles (séparées par des virgules)"), "done, succeeded");
  egal(etapeDe(m, 3).wait_until.poll.done_when, { path: "structured.state", in: ["done", "succeeded"] }, "une liste de valeurs");
  const echec = groupe(j, "Le job a échoué quand");
  egal(champ(echec, "Valeur à tester").value, "structured.state", "failed_when.path");
}

// ── Pour chaque ────────────────────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  const c = carte(m.corps, 2);
  egal(champ(c, "Liste à parcourir").value, "${lister.structured.images}", "foreach.items");
  egal(champ(c, "Outil appelé pour chaque élément").value, "genimg__vignette", "foreach.do.tool");
  egal(champ(c, "image").value, "${_item}", "foreach.do.parameters");
  egal(champ(c, "Nombre maximal d’éléments").value, "20", "max_items");
  egal(champ(c, "Appels en parallèle").value, "2", "concurrency");
  egal(champ(c, "Si un élément échoue").value, "continue", "on_error");

  saisir(champ(c, "Liste à parcourir"), "${lister.structured.autres}");
  egal(etapeDe(m, 2).foreach.items, "${lister.structured.autres}", "items");
  saisir(champ(c, "image"), "${_item.url}");
  egal(etapeDe(m, 2).foreach.do, { tool: "genimg__vignette", parameters: { image: "${_item.url}" }, note: "x" }, "do : seul le paramètre change, la clé inconnue reste");
  saisir(champ(c, "Nombre maximal d’éléments"), "80");
  egal(etapeDe(m, 2).foreach.max_items, 50, "le plafond dur est 50 : on ne peut que l'abaisser");
  saisir(champ(c, "Nombre maximal d’éléments"), "10");
  egal(etapeDe(m, 2).foreach.max_items, 10, "abaissé");
  saisir(champ(c, "Appels en parallèle"), "25");
  egal(etapeDe(m, 2).foreach.concurrency, 10, "au plus 10 appels en parallèle");
  saisir(champ(c, "Appels en parallèle"), "0");
  egal(etapeDe(m, 2).foreach.concurrency, 1, "au moins 1");
  choisir(champ(c, "Si un élément échoue"), "stop");
  egal(etapeDe(m, 2).foreach.on_error, "stop", "on_error");
  egal(etapeDe(m, 2).foreach.autre, true, "la clé inconnue du bloc reste");
  porte(texte(c), "50", "le plafond est dit");
  verifier(aUnBouton(c, "_item") || texte(c).includes("${_item}"), "les variables de boucle sont proposées");
}

{
  // Changer l'outil d'un « pour chaque » charge son schéma, sans toucher au reste.
  const m = await monter({ detail: detailDe() });
  const c = carte(m.corps, 2);
  choisir(champ(c, "Outil appelé pour chaque élément"), "genimg__list");
  egal(etapeDe(m, 2).foreach.do.tool, "genimg__list", "do.tool");
  egal(etapeDe(m, 2).foreach.max_items, 20, "max_items intact");
  verifier(m.appels.schema.includes("genimg__list"), "le schéma du nouvel outil est demandé");
}

// ── Sous-composition ───────────────────────────────────────────────────────

{
  const m = await monter({
    detail: detailDe(),
    compositions: [
      { id: "c1", name: "studio" },
      { id: "c2", name: "habiller", input_schema: { properties: { image: { type: "string" }, style: { type: "string" } } } },
      { id: "c3", name: "autre" },
    ],
  });
  const c = carte(m.corps, 7);
  const cible = champ(c, "Composition à lancer");
  egal(cible.value, "habiller", "subcomposition.composition");
  egal(options(cible).map((o) => o.value), ["", "habiller", "autre"], "les autres compositions, jamais elle-même");
  porte(texte(c), "doit exister", "la cible doit exister avant le parent");
  egal(champ(c, "image").value, "${rendu.structured.url}", "subcomposition.inputs");
  verifier(aUneEtiquette(c, "style"), "les entrées de la cible sont proposées");
  saisir(champ(c, "style"), "sobre");
  egal(etapeDe(m, 7).subcomposition, { composition: "habiller", inputs: { image: "${rendu.structured.url}", style: "sobre" } }, "inputs");
  choisir(cible, "autre");
  egal(etapeDe(m, 7).subcomposition.composition, "autre", "la cible change");
  egal(etapeDe(m, 7).subcomposition.inputs.image, "${rendu.structured.url}", "les entrées restent");
}

// ── Lancer un agent ────────────────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe(), agents: [{ id: "veille", name: "Veille" }, { id: "autre", name: "Autre" }] });
  const c = carte(m.corps, 8);
  const agent = champ(c, "Agent à lancer");
  egal(agent.value, "veille", "agent");
  egal(options(agent).map((o) => o.value), ["", "veille", "autre"], "les agents connus");
  egal(champ(c, "sujet").value, "${input.sujet}", "agent.parameters");
  saisir(champ(c, "sujet"), "${input.nombre}");
  egal(etapeDe(m, 8).parameters, { sujet: "${input.nombre}" }, "paramètres");
  choisir(agent, "autre");
  egal(etapeDe(m, 8).agent, "autre", "l'agent change");
  const nouveau = champ(c, "Nom du paramètre de l’agent", 0);
  verifier(nouveau !== undefined, "les paramètres de l'agent se nomment");
}

{
  // Sans liste d'agents, on saisit l'identifiant.
  const m = await monter({ detail: detailDe(), agents: [] });
  egal(champ(carte(m.corps, 8), "Agent à lancer").tagName, "input", "sans liste d'agents, un champ libre");
}

// ── Résumés des étapes repliées ────────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  const resume = (i) => tous(carte(m.corps, i)).find((n) => n.classList.contains("composition-step-resume")).textContent;
  porte(resume(0), "list", "outil : son nom court");
  porte(resume(1), "sauf si input.nombre < 3", "la condition se lit dans le résumé");
  egal(resume(2), "pour chaque élément de lister.structured.images, appeler vignette — si input.nombre ≥ 2", "pour chaque : de quoi, quel outil, et sa condition");
  porte(resume(3), "attendre la fin de job_status", "un job : l'outil interrogé");
  porte(resume(4), "30 s", "attendre : la durée");
  porte(resume(5), "Quoi ?", "demander : le message");
  porte(resume(6), "D'accord ?", "approbation : le message");
  porte(resume(7), "habiller", "sous-composition : la cible");
  porte(resume(8), "veille", "agent : l'agent");
  porte(resume(9), "wait_callback", "type inconnu : son nom");
}

// ── Déplacer, dupliquer, retirer ───────────────────────────────────────────

{
  const m = await monter({ detail: detailDe() });
  bouton(carte(m.corps, 1), "Monter").click();
  egal(m.brouillon().steps.slice(0, 2).map((s) => s.step_id), ["controle", "lister"], "monter");
  bouton(carte(m.corps, 0), "Descendre").click();
  egal(m.brouillon().steps.slice(0, 2).map((s) => s.step_id), ["lister", "controle"], "descendre");
  bouton(carte(m.corps, 0), "Dupliquer").click();
  egal(m.brouillon().steps[1].step_id, "lister2", "dupliquer : sous un nouvel identifiant, juste après");
  egal(m.brouillon().steps[1].cle_inconnue, { a: [1, 2] }, "la copie garde tout");
  bouton(carte(m.corps, 1), "Retirer").click();
  egal(m.brouillon().steps.length, 10, "retirer");
  verifier(!m.brouillon().steps.some((s) => s.step_id === "lister2"), "la copie est partie");
  egal(m.brouillon().steps[0], definitionRiche.steps[0], "l'original est intact");
}

{
  const m = await monter();
  verifier(bouton(carte(m.corps, 0), "Retirer").disabled, "la dernière étape ne se retire pas");
  verifier(bouton(carte(m.corps, 0), "Monter").disabled, "la première ne monte pas");
}

// ── Cibles tactiles et clavier : ce que le balisage promet ────────────────

{
  const m = await monter({ detail: detailDe() });
  const sansNom = tous(m.corps).filter((n) => n.tagName === "button" && !n.textContent.trim() && !n.getAttribute("aria-label"));
  egal(sansNom.length, 0, "aucun bouton sans nom accessible");
  const champsSansEtiquette = tous(m.corps).filter(
    (n) =>
      ["input", "select", "textarea"].includes(n.tagName) &&
      n.type !== "checkbox" &&
      !n.getAttribute("aria-label") &&
      !tous(m.corps).some((l) => l.tagName === "label" && l.htmlFor && l.htmlFor === n.id)
  );
  egal(champsSansEtiquette.map((n) => n.id || n.placeholder), [], "tout champ a son étiquette (label for) ou un nom accessible");
  const ids = tous(m.corps).map((n) => n.id).filter(Boolean);
  egal(ids.length, new Set(ids).size, "les identifiants de la page sont uniques");
}

bilan("compositeur-etapes");
