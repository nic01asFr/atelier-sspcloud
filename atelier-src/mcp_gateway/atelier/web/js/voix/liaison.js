/**
 * La liaison avec le service voix : le contrat voix/1, vu de la page.
 *
 * Le service écoute, décide et parle ; la page envoie le son du micro, joue celui qu'elle reçoit et dit
 * quand elle joue. Chaque trame reçue porte sa génération : une génération passée se jette.
 *
 * Une fin est définitive : `surErreur` est appelé une fois, le micro est déjà éteint. Les codes :
 * `refuse`, `sans_micro`, `indisponible`, `occupee`, `remplacee`, `coupee`. `phrase` est celle du service, s'il en a une.
 */

import { adresseDeLaVoix } from "../api.js";
import { creerSon as creerLeSon } from "./son.js";

const CADENCE_SORTIE = 24000;
const REPRISES_MS = [1000, 2000, 4000];
/** Relâcher coïncide avec la fin du dernier mot, qui est encore dans le micro. */
const TRAINE_MS = 150;
/** La fin d'une phrase dictée ne se fait pas attendre plus longtemps. */
const CONCLUSION_MAX_MS = 2000;
/** Cinq secondes de son en attente d'envoi : la ligne est morte, même si rien ne l'a encore dit. */
const RETARD_MAX = 5 * 32000;

// Les fermetures du relais après lesquelles on ne revient pas de soi-même. 4409 seul : la même personne a ouvert la voix
// ailleurs ; précédé de l'erreur « occupe », la place est à quelqu'un d'autre.
const FERMETURES = { 1000: "coupee", 4401: "coupee", 4403: "coupee", 4409: "remplacee" };

const FINS_DU_SON = ["refuse", "sans_micro", "indisponible"];

/**
 * À appeler dans le clic qui la demande.
 *
 * @param {object} ctx
 * @param {string | (() => Promise<string>)} [ctx.sessionId] — sans objet en dictée. Une fonction : la conversation à
 *   faire naître, une fois le micro accordé
 * @param {"conversation" | "dictee"} [ctx.mode]
 * @param {(e: { etat: string, etape: string, accord: { outil: string } | null }) => void} ctx.surEtat
 * @param {(t: { qui: string, texte: string, definitif: boolean }) => void} ctx.surTexte
 * @param {(e: { code: string, phrase: string }) => void} ctx.surErreur
 */
export function ouvrirLaVoix({
  sessionId = "",
  mode = "conversation",
  surEtat,
  surTexte,
  surErreur,
  adresse = adresseDeLaVoix,
  creerSon = creerLeSon,
  creerSocket = (url) => new WebSocket(url),
}) {
  const son = creerSon({ surTrame, surLecture, surPerte: () => finir("sans_micro"), avecLecture: mode !== "dictee" });
  let vue = { etat: "prepare", etape: "", accord: null };
  let conversation = "";
  let socket = null;
  let generation = 0;
  let muette = false; // on a fait taire : ce qui est encore en route ne se joue pas
  let etablie = false; // le service a déjà répondu
  let placePrise = false;
  let essais = 0;
  let minuterie = null;
  let traine = null;
  let limite = null;
  let conclue = null; // on a demandé la fin de la phrase : à appeler quand la ligne se ferme
  let fini = false;

  // -- vers le service --------------------------------------------------------

  const dire = (type, champs = {}) => {
    if (socket?.readyState === 1) socket.send(JSON.stringify({ type, ...champs }));
  };

  function surTrame(pcm) {
    if (socket?.readyState !== 1) return;
    if (socket.bufferedAmount > RETARD_MAX) {
      perdre(1006);
      return;
    }
    socket.send(pcm);
  }

  function surLecture({ actif, generation: jouee }) {
    dire("joue", { actif, generation: jouee });
  }

  // -- du service -------------------------------------------------------------

  function montrer(champs) {
    vue = { ...vue, ...champs };
    surEtat?.(vue);
  }

  function recevoirLeSon(octets) {
    const recue = new DataView(octets).getUint32(0, true);
    if (recue < generation || muette) return;
    generation = recue;
    son.jouer(recue, octets.slice(4));
  }

  function recevoir(message) {
    switch (message.type) {
      case "etat":
        // Un nouvel état suit ce qu'on a demandé : la voix peut reprendre.
        muette = false;
        if (message.etat !== "prepare") {
          etablie = true;
          essais = 0;
        }
        montrer({
          etat: message.etat,
          ...(message.etat === "ecoute" ? { etape: "" } : {}),
          ...(message.etat === "reflechit" ? { accord: null } : {}),
        });
        break;
      case "etape":
        montrer({ etape: message.texte });
        break;
      case "accord_attendu":
        montrer({ accord: { outil: message.outil } });
        break;
      case "texte":
        if (conclue && message.definitif && !message.texte) {
          terminer(); // la phrase est finie, tout son texte est arrivé
          break;
        }
        if (message.definitif && message.qui === "vous") vue = { ...vue, etape: "" };
        surTexte?.({ qui: message.qui, texte: message.texte, definitif: message.definitif });
        break;
      case "baisser":
        son.baisser(message.actif);
        break;
      case "vider":
        generation = message.generation;
        muette = false;
        son.vider();
        break;
      case "erreur":
        if (message.code === "occupe") placePrise = true; // la fermeture qui suit dira si l'on revient
        else finir("coupee", message.phrase);
        break;
      default: // un service plus récent que la page
    }
  }

  // -- la ligne ---------------------------------------------------------------

  function brancher() {
    const ligne = creerSocket(adresse(conversation, mode));
    socket = ligne;
    ligne.binaryType = "arraybuffer";
    ligne.onopen = () => dire("ouvrir", { mode, canal: "page", cadence_sortie: CADENCE_SORTIE });
    ligne.onclose = ({ code }) => perdre(code);
    ligne.onmessage = ({ data }) => {
      if (typeof data !== "string") {
        recevoirLeSon(data);
        return;
      }
      let message;
      try {
        message = JSON.parse(data);
      } catch {
        return;
      }
      recevoir(message);
    };
  }

  function debrancher() {
    if (!socket) return;
    const ligne = socket;
    socket = null;
    ligne.onopen = ligne.onmessage = ligne.onclose = null;
    ligne.close();
  }

  function perdre(code) {
    debrancher();
    if (conclue) {
      terminer();
      return;
    }
    // Notre place d'avant la coupure peut mettre un instant à se libérer : ce n'est pas quelqu'un d'autre.
    const laNotre = placePrise && etablie && essais > 0;
    const occupee = placePrise;
    placePrise = false;
    const sansRetour = laNotre ? "" : occupee ? "occupee" : FERMETURES[code];
    if (sansRetour) {
      finir(sansRetour);
      return;
    }
    if (essais >= REPRISES_MS.length) {
      finir(occupee ? "occupee" : etablie ? "coupee" : "indisponible");
      return;
    }
    // Le service repart de rien : ce qui se jouait appartient à l'échange d'avant.
    generation = 0;
    muette = false;
    son.vider();
    son.baisser(false);
    montrer({ etat: "prepare", etape: "", accord: null });
    minuterie = setTimeout(brancher, REPRISES_MS[essais]);
    essais += 1;
  }

  function terminer() {
    if (fini) return;
    fini = true;
    clearTimeout(minuterie);
    clearTimeout(traine);
    clearTimeout(limite);
    dire("fermer");
    debrancher();
    son.fermer();
    conclue?.();
  }

  function finir(code, phrase = "") {
    if (fini) return;
    const voulue = !!conclue;
    terminer();
    if (!voulue) surErreur?.({ code, phrase });
  }

  /** Relâcher : le micro se coupe, et la phrase commencée se conclut. */
  function relacher() {
    clearTimeout(traine);
    traine = setTimeout(() => {
      son.micro(false);
      dire("fin_de_parole");
    }, TRAINE_MS);
  }

  async function ouvrir() {
    try {
      await son.ouvrir();
    } catch (e) {
      finir(FINS_DU_SON.includes(e?.code) ? e.code : "indisponible");
      return;
    }
    if (fini) return;
    try {
      conversation = await (typeof sessionId === "function" ? sessionId() : sessionId);
    } catch (e) {
      finir("indisponible", e?.status ? e.message : ""); // ce que l'Atelier répond se lit, une panne du réseau non
      return;
    }
    if (!fini) brancher();
  }

  surEtat?.(vue);
  ouvrir();

  return {
    terminer,
    volume: (v) => son.volume(v),
    micro: (actif) => {
      clearTimeout(traine);
      son.micro(actif);
    },
    reprendre: () => son.reprendre(),
    /** Fait taire la voix ; l'agent, lui, continue. */
    couper() {
      dire("couper");
      if (!son.aJouer) return;
      muette = true;
      son.vider();
    },
    /** Appuyer pour parler. */
    tenir(actif) {
      if (!actif) {
        relacher();
        return;
      }
      clearTimeout(traine);
      son.micro(true);
    },
    /** Finir une dictée : la ligne reste ouverte le temps que la phrase s'écrive. Tenue une fois la ligne fermée. */
    conclure() {
      const fermee = new Promise((r) => (conclue = r));
      if (socket?.readyState === 1) {
        relacher();
        limite = setTimeout(terminer, CONCLUSION_MAX_MS);
      } else if (fini) conclue();
      else terminer(); // rien n'a pu être dit
      return fermee;
    },
  };
}
