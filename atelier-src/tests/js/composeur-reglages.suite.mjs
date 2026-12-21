// Le modèle et le mode du composeur : deux pastilles, chacune avec sa fenêtre de choix.
//
// Ce qu'elles doivent tenir :
//   - la pastille dit sa valeur, « Modèle par défaut » / « Défaut du projet » tant
//     que rien n'est choisi, le nom du modèle ou du mode ensuite ;
//   - l'Assistant n'a pas de projet : son défaut ne s'appelle pas ainsi ;
//   - le mode sans garde-fou est marqué (danger) ;
//   - la fenêtre du modèle range les modèles sous leur fournisseur, nomme le défaut,
//     et garde un modèle choisi qui n'est plus au catalogue ;
//   - la fenêtre du mode explique chaque mode ; les quatre modes restent les mêmes ;
//   - une fenêtre coche la valeur courante, rend le choix, et ne se reconstruit pas
//     tant que ce qu'elle montre ne change pas.

import { cliquer, installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import {
  groupesDesModeles,
  MODES_DE_TRAVAIL,
  nomCourtDuModele,
  optionsDuMode,
  pastilleDuMode,
  pastilleDuModele,
} from "../../mcp_gateway/atelier/web/js/ui/reglages-du-message.js";
import { empreinteDuMenu, rendreMenuDeChoix } from "../../mcp_gateway/atelier/web/js/ui/menu-de-choix.js";
import { indiceSuivant } from "../../mcp_gateway/atelier/web/js/ui/menu-deroulant.js";

const doc = installerDom();

const catalogue = {
  default: "qwen3-6-35b-moe",
  models: [
    { id: "qwen3-6-35b-moe", label: "Recommandé" },
    { id: "gpt-oss-120b", label: "Plus capable" },
    { id: "claude-albert-llama-4", label: "Albert API · llama-4-maverick" },
    { id: "claude-mistral-large", label: "Mistral AI · mistral-large-latest" },
  ],
};

// ── Les pastilles ───────────────────────────────────────────────────────
egal(pastilleDuModele({ catalogue }).texte, "Modèle par défaut", "rien de choisi : « Modèle par défaut »");
verifier(pastilleDuModele({ catalogue }).titre.includes("qwen3-6-35b-moe"), "l'infobulle nomme le modèle du défaut");
egal(pastilleDuModele({ modele: "claude-albert-llama-4", catalogue }).texte, "llama-4-maverick", "un modèle choisi : son nom, sans le fournisseur");
egal(pastilleDuModele({ modele: "sonnet", catalogue }).texte, "sonnet", "un alias hors catalogue : tel quel");
egal(nomCourtDuModele("gpt-oss-120b", catalogue), "gpt-oss-120b", "le nom court d'un modèle du service");
egal(pastilleDuModele({}).texte, "Modèle par défaut", "sans catalogue : la pastille tient");

egal(pastilleDuMode({}).texte, "Défaut du projet", "rien de choisi : « Défaut du projet »");
egal(pastilleDuMode({ assistant: true }).texte, "Mode par défaut", "l'Assistant n'a pas de projet");
egal(pastilleDuMode({ mode: "plan" }).texte, "Plan", "le mode choisi se nomme");
egal(pastilleDuMode({ mode: "acceptEdits" }).texte, "Édite", "« Édite »");
verifier(pastilleDuMode({ mode: "bypassPermissions" }).danger === true, "sans garde-fou est marqué");
verifier(pastilleDuMode({ mode: "bypassPermissions" }).texte === "Sans garde-fou", "et se dit avec ses mots");
verifier(pastilleDuMode({ mode: "plan" }).danger === false, "un autre mode n'alerte pas");
verifier(pastilleDuMode({ mode: "plan" }).titre.includes("tours à venir"), "l'infobulle dit quand ça vaut");

// ── La fenêtre du mode ──────────────────────────────────────────────────
egal(MODES_DE_TRAVAIL, ["plan", "default", "acceptEdits", "bypassPermissions"], "les quatre modes, du plus prudent au plus permissif");
{
  const o = optionsDuMode(false);
  egal(o.map((x) => x.valeur), ["", ...MODES_DE_TRAVAIL], "le défaut puis les quatre modes");
  verifier(o.every((x) => x.titre && x.aide), "chaque option dit ce qu'elle fait");
  verifier(o.filter((x) => x.danger).map((x) => x.valeur).join() === "bypassPermissions", "seul sans garde-fou est marqué");
  egal(o[0].titre, "Défaut du projet", "le premier choix, dans un projet");
  egal(optionsDuMode(true)[0].titre, "Mode par défaut", "le premier choix, dans l'Assistant");
}

// ── La fenêtre du modèle ────────────────────────────────────────────────
{
  const g = groupesDesModeles(catalogue, "");
  egal(g[0].titre, "", "le défaut est en tête, sans groupe");
  egal(g[0].options[0].titre, "Modèle par défaut", "le défaut se nomme « Modèle par défaut »");
  verifier(g[0].options[0].aide.includes("qwen3-6-35b-moe"), "et dit quel modèle il désigne aujourd'hui");
  const titres = g.map((x) => x.titre);
  verifier(titres.includes("Fournisseur de l'Atelier") && titres.includes("Albert API") && titres.includes("Mistral AI"), "les modèles sont rangés par fournisseur");
  const atelier = g.find((x) => x.titre === "Fournisseur de l'Atelier");
  egal(atelier.options.map((o) => [o.titre, o.aide]), [["qwen3-6-35b-moe", "recommandé"], ["gpt-oss-120b", "plus capable"]], "le rôle d'un modèle de l'Atelier s'écrit sous son nom");
  egal(g.find((x) => x.titre === "Albert API").options[0].titre, "llama-4-maverick", "le nom d'un modèle tiers, sans son fournisseur");
  const retire = groupesDesModeles(catalogue, "ancien-modele");
  verifier(retire[0].options.some((o) => o.valeur === "ancien-modele"), "un modèle choisi puis retiré du catalogue reste proposé");
  egal(groupesDesModeles(null, "")[0].options[0].aide, "Celui du service", "sans catalogue : le défaut du service");
}

// ── Le rendu d'une fenêtre ──────────────────────────────────────────────
{
  const menu = doc.createElement("div");
  const choix = [];
  const agis = [];
  const spec = {
    titre: "Mode de travail",
    note: "Le même mode partout.",
    groupes: [{ titre: "", options: optionsDuMode(false) }],
    valeur: "plan",
    pied: [{ texte: "Retenir pour le projet" }],
  };
  rendreMenuDeChoix(menu, { ...spec, choisir: (v) => choix.push(v), pied: spec.pied.map((p) => ({ ...p, agir: () => agis.push(p.texte) })) });
  const items = menu.querySelectorAll("button");
  const radios = items.filter((b) => b.getAttribute("role") === "menuitemradio");
  egal(radios.length, 5, "une ligne par option");
  egal(radios.filter((b) => b.getAttribute("aria-checked") === "true").map((b) => b.dataset.valeur), ["plan"], "seule la valeur courante est cochée");
  verifier(radios.every((b) => b.className.includes("menu-item")), "chaque ligne est un geste de menu (flèches, Échap)");
  verifier(radios.find((b) => b.dataset.valeur === "bypassPermissions").className.includes("choix-item-danger"), "sans garde-fou est marqué dans la fenêtre");
  cliquer(radios.find((b) => b.dataset.valeur === "acceptEdits"));
  egal(choix, ["acceptEdits"], "un clic rend la valeur choisie");
  const pied = items.find((b) => b.getAttribute("role") === "menuitem");
  cliquer(pied);
  egal(agis, ["Retenir pour le projet"], "le geste de pied agit");

  const a = empreinteDuMenu(spec);
  egal(empreinteDuMenu({ ...spec }), a, "même contenu, même empreinte : la fenêtre n'est pas reconstruite");
  verifier(empreinteDuMenu({ ...spec, valeur: "default" }) !== a, "une autre valeur courante change l'empreinte");
  verifier(empreinteDuMenu({ ...spec, pied: [] }) !== a, "un geste de pied de moins aussi");
}

// ── Le clavier : le menu commun ─────────────────────────────────────────
egal(indiceSuivant("ArrowDown", 4, 5), 0, "↓ au dernier choix reboucle");
egal(indiceSuivant("ArrowUp", 0, 5), 4, "↑ au premier choix reboucle");

bilan("composeur-reglages");
