// Le fil pendant une réponse : ce qu'on lit ne bouge pas sous les yeux.
//
// Le raisonnement était recréé à chaque fragment reçu (son défilement revenait
// en haut), le fil retirait et remettait tous ses messages, et la position
// relue une image plus tard annulait le défilement de la personne. Cette suite
// tient : un nœud en place n'est ni recréé ni déplacé, et l'on ne suit le bas
// que si la personne ne l'a pas quitté.

import { berceau } from "./dom-minimal.mjs";
import { bilan, egal, verifier } from "./verifier.mjs";

import { reconcilier } from "../../mcp_gateway/atelier/web/js/ui/reconcilier.js";
import { creerSuiveur } from "../../mcp_gateway/atelier/web/js/ui/suivi-du-bas.js";
import { synchroniserTour } from "../../mcp_gateway/atelier/web/js/ui/message-render.js";
import { poserReglagesDuFil } from "../../mcp_gateway/atelier/web/js/ui/etapes.js";

/** Les nœuds retirés du conteneur : dans un navigateur, ils perdent leur défilement. */
function guetter(conteneur) {
  const retires = [];
  const retirer = conteneur.removeChild.bind(conteneur);
  conteneur.removeChild = (n) => (retires.push(n), retirer(n));
  conteneur.replaceChildren = () => verifier(false, "replaceChildren retire tout : interdit ici");
  return retires;
}

{
  const fil = berceau();
  const [a, b, c, d] = ["a", "b", "c", "d"].map(() => document.createElement("div"));
  reconcilier(fil, [a, b, c]);
  const retires = guetter(fil);
  reconcilier(fil, [a, b, c, d]);
  egal(retires.length, 0, "un message qui s'ajoute ne déplace aucun autre");
  egal(fil.children.length, 4, "le nouveau est au bout");
  reconcilier(fil, [a, c, d]);
  egal(retires.length, 1, "seul le nœud disparu est retiré");
  verifier(fil.children[0] === a && fil.children[1] === c && fil.children[2] === d, "l'ordre est tenu");
  reconcilier(fil, [d, a, c]);
  verifier(fil.children[0] === d && fil.children[2] === c, "un nœud qui change de place est déplacé");
}

{
  poserReglagesDuFil({ raisonnement: true, actions: false });
  const message = berceau();
  const tour = (texte) => ({ streaming: true, phase: "thinking", blocks: [{ type: "thinking", text: texte }] });
  synchroniserTour(message, tour("Je regarde"));
  const etape = message.querySelector(".etape");
  const pli = etape.querySelector("details");
  const zone = etape.querySelector(".etape-raisonnement-texte");
  pli.open = true;
  zone.scrollTop = 40;
  synchroniserTour(message, tour("Je regarde les données de transport"));
  verifier(message.querySelector(".etape") === etape, "l'étape qui grandit garde son nœud");
  verifier(etape.querySelector(".etape-raisonnement-texte") === zone, "la zone de texte est la même");
  egal(zone.textContent, "Je regarde les données de transport", "le texte s'allonge dedans");
  egal(pli.open, true, "le pli ouvert à la main le reste");
}

/** Une zone haute de 100 dans un contenu de 1000, avec ses écouteurs. */
function zone() {
  const z = document.createElement("div");
  z.clientHeight = 100;
  z.scrollHeight = 1000;
  z.scrollTop = 900;
  return z;
}
const evenement = (z, type, plus = {}) => z.dispatchEvent(Object.assign(new Event(type), plus));

{
  const z = zone();
  const suiveur = creerSuiveur(z);
  z.scrollHeight = 1200;
  suiveur.apresRendu();
  verifier(z.scrollTop >= 1100, "en bas, on suit");

  z.scrollTop = 1060; // quarante points plus haut : on est encore « près » du bas
  evenement(z, "scroll");
  z.scrollHeight = 1300;
  suiveur.apresRendu();
  egal(z.scrollTop, 1060, "remonter, même peu, arrête le suivi : rien ne ramène en bas");
  egal(suiveur.suit, false, "le suivi est arrêté");

  z.scrollTop = 1200;
  evenement(z, "scroll");
  egal(suiveur.suit, true, "redescendre au bout le reprend");
}

{
  const z = zone();
  const suiveur = creerSuiveur(z);
  evenement(z, "wheel", { deltaY: -20 });
  egal(suiveur.suit, false, "la molette vers le haut arrête le suivi avant même le défilement");
  const vus = [];
  suiveur.quandChange((suit) => vus.push(suit));
  suiveur.recoller();
  egal(suiveur.suit, true, "le bouton « aller en bas » le reprend");
  verifier(z.scrollTop >= 900, "et y va");
  egal(vus, [true], "le bouton est prévenu");
}

bilan("fil-fluide");
