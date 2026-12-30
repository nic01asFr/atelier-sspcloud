/**
 * « Parler » : ouvrir la voix sur la conversation d'un Assistant, et l'éteindre dès qu'on la quitte.
 *
 * On parle à un Assistant, jamais à un agent de code : ailleurs, le bouton mène à l'Assistant, et le
 * micro attend le clic suivant. La bande et le micro vont ensemble : l'un ne reste jamais sans l'autre.
 */

import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { tourDeLaConversation } from "../ui/etat-du-tour.js";
import { onEcrit } from "../ui/raccourcis.js";
import { creerBandeVoix, montrerLaFin } from "../views/bande-voix.js";
import { ouvrirLaVoix } from "../voix/liaison.js";
import { VOLUME_DE_DEPART } from "../voix/son.js";

const TITRES = {
  ici: "Parler à l’Assistant, et l’entendre répondre",
  projet: "Aller à l’Assistant de ce projet pour lui parler",
  general: "Aller à l’Assistant pour lui parler",
};

/** Une demande de l'agent attend-elle dans le fil ? */
const demandeAuFil = (state) =>
  (state.messages || []).some((m) =>
    (m.blocks || []).some((b) => b.type === "decision" && (b.etat || "en_attente") === "en_attente"),
  );

/** La barre d'espace y a déjà un sens. */
const aSaBarreDEspace = (cible) =>
  onEcrit(cible) || ["button", "a", "summary", "input"].includes(String(cible?.tagName || "").toLowerCase());

/**
 * @param {object} ctx
 * @param {ReturnType<typeof S.createState>} ctx.state
 * @param {object} ctx.api — `etatDeLaVoix`, `preparerLaVoix`
 * @param {() => void} ctx.render
 * @param {(slug: string) => void} ctx.ouvrirAssistant
 * @param {() => void} ctx.ouvrirGeneral
 * @param {() => Promise<void>} ctx.assurerConversation — fait naître celle de l'Assistant général
 * @param {() => void} ctx.arreterLeTour
 */
export function createVoix({
  state,
  api,
  render,
  ouvrirAssistant,
  ouvrirGeneral,
  assurerConversation,
  arreterLeTour,
  ouvrir = ouvrirLaVoix,
}) {
  let installee = false;
  let bande = null;
  let ouverte = null; // l'échange en cours : { voix, sessionId, vue, dit, micro, tenu, demandeVue }
  let fin = null; // { code, phrase, sessionId }
  let volume = VOLUME_DE_DEPART;

  async function charger() {
    try {
      installee = !!(await api.etatDeLaVoix()).installee;
    } catch {
      installee = false;
    }
  }

  /** À qui parler d'ici : `ici`, l'Assistant d'un `projet`, ou le `general`. */
  function destination() {
    if (S.parleALAssistant(state)) return { vers: "ici" };
    const courante = (state.sessions || []).find((s) => s.session_id === state.sessionId);
    const slug = state.sessionId ? courante?.slug || state.slug : state.ficheProjet || S.projetDAccueil(state);
    return slug ? { vers: "projet", slug } : { vers: "general" };
  }

  function cliquer() {
    const { vers, slug } = destination();
    if (vers === "projet") ouvrirAssistant(slug);
    else if (vers === "general") ouvrirGeneral();
    else parler();
  }

  // -- l'échange --------------------------------------------------------------

  /** Dans le clic : le navigateur ne laisse naître le son que là. */
  function parler() {
    if (ouverte) return;
    const ici = {
      sessionId: state.sessionId,
      vue: { etat: "prepare", etape: "", accord: null },
      dit: "",
      micro: true,
      tenu: false,
      demandeVue: false,
    };
    const encore = () => ouverte === ici;
    ouverte = ici;
    fin = null;
    ici.voix = ouvrir({
      sessionId: conversation(ici),
      mode: "conversation",
      surEtat(vue) {
        if (vue.accord !== ici.vue.accord) ici.demandeVue = false;
        ici.vue = vue;
        if (encore()) rendre();
      },
      surTexte({ qui, texte, definitif }) {
        if (qui !== "vous") return;
        ici.dit = definitif ? "" : texte;
        if (encore()) rendre();
      },
      surErreur: ({ code, phrase }) => encore() && fermer({ code, phrase, sessionId: state.sessionId }),
    });
    if (volume !== VOLUME_DE_DEPART) ici.voix.volume(volume);
    verifier(encore);
    render();
    bande.focaliser();
  }

  async function conversation(ici) {
    if (!ici.sessionId) {
      await assurerConversation();
      ici.sessionId = state.sessionId;
      if (ouverte === ici) render();
    }
    api.preparerLaVoix(ici.sessionId).catch(() => {}); // il se réveillera à la première phrase
    return ici.sessionId;
  }

  /** Le bouton a pu paraître il y a des heures : on redemande, sans retenir l'ouverture. */
  async function verifier(encore) {
    const etat = await api.etatDeLaVoix().catch(() => null);
    if (encore() && etat && !etat.joignable) fermer({ code: "indisponible", phrase: "", sessionId: state.sessionId });
  }

  function fermer(raison = null) {
    if (!ouverte) return;
    const { voix } = ouverte;
    const avaitLeFocus = !!document.activeElement?.closest?.("#bande-voix");
    ouverte = null;
    fin = raison;
    voix.terminer();
    render();
    if (avaitLeFocus) $("btn-parler").focus({ preventScroll: true });
  }

  /** La conversation ouverte n'est plus celle à qui l'on parle. */
  const quittee = () =>
    !state.token || state.view !== "code" || (!!ouverte.sessionId && ouverte.sessionId !== state.sessionId);

  // -- les gestes -------------------------------------------------------------

  const taire = () => ouverte?.voix.couper();

  function micro(actif) {
    Object.assign(ouverte, { micro: actif, tenu: false });
    ouverte.voix.micro(actif);
    rendre();
  }

  function tenir(actif) {
    if (!ouverte || ouverte.tenu === actif) return;
    ouverte.tenu = actif;
    ouverte.voix.tenir(actif);
    rendre();
  }

  function regler(v) {
    volume = v;
    ouverte?.voix.volume(v);
  }

  function auClavier(e) {
    if (!ouverte || e.defaultPrevented) return;
    if (e.key === "Escape" && ouverte.vue.etat === "parle") taire();
    if (e.key !== " " || ouverte.micro || aSaBarreDEspace(e.target)) return;
    e.preventDefault();
    tenir(true);
  }

  function auRelachement(e) {
    if (e.key === " " && ouverte?.tenu) tenir(false);
  }

  function bind() {
    bande = creerBandeVoix($("bande-voix"), {
      micro,
      tenir,
      taire,
      arreter: () => arreterLeTour(),
      terminer: () => fermer(),
      volume: regler,
    });
    $("btn-parler").addEventListener("click", cliquer);
    $("composer").addEventListener("submit", () => {
      fin = null;
      rendre();
    });
    document.addEventListener("keydown", auClavier);
    document.addEventListener("keyup", auRelachement);
    window.addEventListener("blur", () => tenir(false));
    window.addEventListener("pagehide", () => fermer());
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") ouverte?.voix.reprendre();
    });
  }

  // -- l'écran ----------------------------------------------------------------

  /** La demande a été tranchée à l'écran : le service, lui, peut ne pas en dire la fin. */
  function accordAMontrer() {
    const { vue } = ouverte;
    if (!vue.accord) return null;
    if (demandeAuFil(state)) ouverte.demandeVue = true;
    else if (ouverte.demandeVue) return null;
    return vue.accord;
  }

  function arret() {
    if (!tourDeLaConversation(state).enCours) return "";
    return state.arretDemande === state.sessionId ? "demande" : "possible";
  }

  /** À chaque rendu de l'écran, et à chaque nouvelle du service. */
  function rendre() {
    if (ouverte && quittee()) {
      fermer(); // redessine
      return;
    }
    if (fin && fin.sessionId !== state.sessionId) fin = null;
    const bouton = $("btn-parler");
    bouton.hidden = !installee;
    bouton.title = TITRES[destination().vers];
    $("composer").hidden = !!ouverte;
    $("bande-voix").hidden = !ouverte;
    const alerte = $("voix-alerte");
    if (alerte.dataset.fin !== JSON.stringify(fin)) {
      alerte.dataset.fin = JSON.stringify(fin);
      montrerLaFin(alerte, fin, parler);
    }
    if (!ouverte) return;
    bande.montrer({
      ...ouverte.vue,
      accord: accordAMontrer(),
      dit: ouverte.dit,
      coupe: !ouverte.micro && !ouverte.tenu,
      arret: arret(),
      volume,
    });
  }

  return { bind, charger, rendre };
}
