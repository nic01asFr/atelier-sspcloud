// Les cartes de fournisseurs dans Réglages : une phrase ne se dit qu'une fois.

import { installerDom } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

const doc = installerDom();
const { rendreReglages } = await import("../../mcp_gateway/atelier/web/js/views/reglages.js");

function rendre(detail) {
  const corps = doc.createElement("div");
  rendreReglages(
    corps,
    {
      reglages: {
        charge: true,
        fournisseurs: [{ id: "sspcloud", nom: "SSPCloud", source: "sspcloud", etat: "cle_manquante", base_url: "https://x/api", detail, modeles: [] }],
      },
    },
    {},
  );
  return corps.textContent;
}

const phrase = "sa clé se règle à l";
const nb = (t) => t.split(phrase).length - 1;

egal(nb(rendre("Fournisseur de l'Atelier : sa clé se règle à l'installation.")), 1, "quand le détail la dit déjà, la carte ne la redit pas");
egal(nb(rendre("12 modèles")), 1, "quand le détail est autre chose, la carte la dit une fois");
verifier(rendre("").includes("Réglages"), "la page garde son titre");

bilan("reglages-fournisseurs");
