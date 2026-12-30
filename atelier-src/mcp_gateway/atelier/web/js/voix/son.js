/**
 * Le micro et la lecture dans la page : un seul contexte de son pour les deux.
 *
 * `creerSon` s'appelle dans le clic : un contexte né plus tard resterait muet. `ouvrir` demande
 * ensuite le micro. Aucun son n'est gardé : ce qui est capté part, ce qui est joué s'oublie.
 */

/** Pendant que la personne parle peut-être, la voix se fait toute petite sans se taire. */
const VOLUME_BAISSE = 0.12;
export const VOLUME_DE_DEPART = 0.6;
/** Le temps d'un changement de volume, pour qu'il ne claque pas. */
const FONDU_S = 0.03;

const CONTRAINTES = {
  audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
};

function navigateurCourant() {
  return {
    AudioContext: globalThis.AudioContext,
    AudioWorkletNode: globalThis.AudioWorkletNode,
    mediaDevices: globalThis.navigator?.mediaDevices,
  };
}

const erreur = (code) => Object.assign(new Error(code), { code });

/**
 * @param {object} ctx
 * @param {(pcm: ArrayBuffer) => void} [ctx.surTrame] — 32 ms du micro, à 16 kHz
 * @param {(e: { actif: boolean, generation: number }) => void} [ctx.surLecture] — la lecture commence ou finit
 * @param {() => void} [ctx.surPerte] — le micro s'est arrêté sans qu'on le demande
 * @param {boolean} [ctx.avecLecture] — faux pour la dictée, qui ne fait rien entendre
 */
export function creerSon({ surTrame, surLecture, surPerte, avecLecture = true, nav = navigateurCourant() } = {}) {
  const contexte = new nav.AudioContext({ latencyHint: "interactive" });
  const gain = contexte.createGain();
  gain.gain.value = VOLUME_DE_DEPART;
  gain.connect(contexte.destination);

  let voulu = VOLUME_DE_DEPART;
  let baisse = false;
  let flux = null;
  let lecture = null;
  let aJouer = false; // du son attend, ou se joue
  let ouvert = true; // le micro laisse passer la voix
  let ferme = false;

  function reglerLeVolume() {
    const cible = baisse ? Math.min(voulu, VOLUME_BAISSE) : voulu;
    gain.gain.setTargetAtTime(cible, contexte.currentTime, FONDU_S);
  }

  const arreter = (f) => f?.getTracks().forEach((piste) => piste.stop());
  const laisserPasser = () => flux?.getAudioTracks().forEach((piste) => (piste.enabled = ouvert));

  async function demanderLeMicro() {
    try {
      return await nav.mediaDevices.getUserMedia(CONTRAINTES);
    } catch (e) {
      throw erreur(["NotAllowedError", "SecurityError"].includes(e?.name) ? "refuse" : "sans_micro");
    }
  }

  async function chargerLesModules() {
    const adresse = (nom) => new URL(`./${nom}.worklet.js`, import.meta.url);
    const modules = avecLecture ? ["capture", "lecture"] : ["capture"];
    try {
      await Promise.all(modules.map((nom) => contexte.audioWorklet.addModule(adresse(nom))));
    } catch {
      throw erreur("indisponible");
    }
  }

  async function ouvrir() {
    const chargement = chargerLesModules();
    chargement.catch(() => {}); // lue plus bas, une fois le micro accordé
    const accorde = await demanderLeMicro();
    if (ferme) return arreter(accorde);
    flux = accorde;
    laisserPasser();
    flux.getAudioTracks().forEach((piste) => piste.addEventListener("ended", () => ferme || surPerte?.()));
    await chargement;
    if (ferme) return undefined;

    const capture = new nav.AudioWorkletNode(contexte, "capture", {
      channelCount: 1,
      channelCountMode: "explicit",
      numberOfOutputs: 0,
    });
    capture.port.onmessage = ({ data }) => ferme || surTrame?.(data);
    contexte.createMediaStreamSource(flux).connect(capture);

    if (avecLecture) brancherLaLecture();
    return reprendre();
  }

  function brancherLaLecture() {
    lecture = new nav.AudioWorkletNode(contexte, "lecture", { numberOfInputs: 0, outputChannelCount: [1] });
    lecture.port.onmessage = ({ data }) => {
      aJouer = data.actif;
      if (!ferme) surLecture?.(data);
    };
    lecture.connect(gain);
  }

  /** Un navigateur suspend le son d'une page passée en arrière-plan. */
  async function reprendre() {
    if (!ferme && contexte.state !== "running") await contexte.resume().catch(() => {});
  }

  return {
    ouvrir,
    reprendre,
    get aJouer() {
      return aJouer;
    },
    jouer(generation, pcm) {
      if (!lecture) return;
      aJouer = true;
      lecture.port.postMessage({ generation, pcm }, [pcm]);
    },
    vider() {
      aJouer = false;
      lecture?.port.postMessage({ vider: true });
    },
    baisser(actif) {
      baisse = actif;
      reglerLeVolume();
    },
    volume(v) {
      voulu = Math.max(0, Math.min(1, v));
      reglerLeVolume();
    },
    /** Coupé, le micro envoie du silence : la phrase commencée se conclut chez le service. */
    micro(actif) {
      ouvert = actif;
      laisserPasser();
    },
    fermer() {
      if (ferme) return;
      ferme = true;
      arreter(flux);
      contexte.close().catch(() => {});
    },
  };
}
