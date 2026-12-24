// Ce que la fenêtre « Signaler un problème » envoie, et ce qu'elle refuse avant tout appel.
import "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";
import { champsDeLExamen, champsDuSignalement, signalementDepuis } from "../../mcp_gateway/atelier/web/js/ui/signaler.js";

const complet = { genre: "evolution", resume: " Trier par date ", attendu: "un tri", obtenu: "aucun tri", bloquant: "non" };
egal(
  signalementDepuis(complet),
  { args: { genre: "evolution", resume: "Trier par date", attendu: "un tri", obtenu: "aucun tri" } },
  "les textes sont nettoyés, « non bloquant » ne s'envoie pas",
);
egal(signalementDepuis({ ...complet, bloquant: "oui" }).args.bloquant, true, "bloquant s'envoie quand il est dit");
for (const champ of ["resume", "attendu", "obtenu"]) {
  const r = signalementDepuis({ ...complet, [champ]: "  " });
  verifier(r.refus && !r.args, `sans « ${champ} », rien ne part et la fenêtre dit quoi écrire`);
}
verifier(signalementDepuis(undefined).refus, "une fenêtre vide ne casse rien");
egal(
  champsDuSignalement().filter((c) => c.required).map((c) => c.name),
  ["resume", "attendu", "obtenu"],
  "les champs exigés sont ceux de la commande",
);
egal(champsDeLExamen({}).map((c) => c.name), ["motif"], "une fiche presque vide se lit, et écarter demande un motif");

bilan("signaler");
