/**
 * « Parler » et « Dicter » : ouvrir le micro sur la conversation affichée, et l'éteindre dès qu'on la quitte.
 *
 * On parle à un Assistant, jamais à un agent de code : ailleurs, le bouton mène à l'Assistant, et le
 * micro attend le clic suivant. La bande et le micro vont ensemble : l'un ne reste jamais sans l'autre.
 * On dicte partout : le texte s'écrit dans la zone de saisie, et part quand la personne l'envoie.
 * Un seul des deux à la fois.
 */

import * as S from "../state.js";
import { $ } from "../core/dom.js";
import { tourDeLaConversation } from "../ui/etat-du-tour.js";
import { onEcrit } from "../ui/raccourcis.js";
import { creerBandeVoix, laisserPasserLeDoubleClic, montrerLaFin } from "../views/bande-voix.js";
import { creerVueDictee } from "../views/dictee.js";
import { creerDictee } from "../voix/dictee.js";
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

/** Échap le referme : la même touche n'arrête pas la dictée, et ne fait pas taire la voix. */
const panneauOuvert = () => [$("context-menu"), ...document.querySelectorAll(".popover")].some((n) => n && !n.hidden);

/** Juste après le clic de la personne : le second d'un double clic tomberait sur le bouton qui arrive. */
const garderDuDoubleClic = () => laisserPasserLeDoubleClic($("composer"), "composer-attend");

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
 * @param {(suivre: (id: string) => boolean) => Promise<string>} ctx.assurerConversation — fait naître celle de
 *   l'Assistant général ; `suivre` dit si l'écran l'attend encore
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
  let saisie = null; // ce qu'on dicte dans la zone de saisie
  let vueDictee = null;
  let reste = null; // { espace, sessionId } : la dictée y est finie, la fin de sa phrase attend peut-être de s'écrire
  let ouverte = null; // l'échange en cours, tel que `commencer` le pose
  let fin = null; // { code, phrase, dictee, espace, sessionId }
  let volume = VOLUME_DE_DEPART;
  let sansRepetition = false; // la touche qui a ouvert ou fermé la voix est peut-être encore tenue
  let fenetre = false; // une fenêtre ou un panneau est ouvert par-dessus : la touche est à lui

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

  function parler() {
    if (ouverte && !ouverte.dictee) return;
    fermer();
    if (!commencer(false)) return;
    if (ouverte.sessionId) reveiller(ouverte.sessionId);
    if (volume !== VOLUME_DE_DEPART) ouverte.voix.volume(volume);
    render();
    bande.accueillir();
  }

  function dicter() {
    garderDuDoubleClic();
    if (ouverte?.dictee) {
      conclure();
      return;
    }
    fermer();
    if (!commencer(true)) return;
    const champ = $("composer-input");
    // Un texte choisi retiendrait tout ce qu'on dit.
    if (champ.selectionStart !== champ.selectionEnd) champ.setSelectionRange(champ.selectionEnd, champ.selectionEnd);
    render();
    // Au doigt, le clavier de l'écran couvrirait la conversation.
    const precis = window.matchMedia?.("(pointer: fine)").matches ?? true;
    $(precis ? "composer-input" : "btn-dicter").focus({ preventScroll: true });
  }

  /** Dans le clic : le navigateur ne laisse naître le son que là. Faux s'il n'en a plus à donner. */
  function commencer(dictee) {
    const ici = {
      dictee,
      espace: state.espace,
      sessionId: state.sessionId, // nulle : la conversation est à naître
      vue: { etat: "prepare", etape: "", accord: null },
      dit: "",
      servie: false, // le service a déjà répondu à cet échange
      micro: true,
      tenu: false,
      demandeVue: false,
      conclut: false, // le micro est coupé, la phrase finit de s'écrire
      envoi: false, // le message part ensuite
    };
    const encore = () => ouverte === ici;
    ouverte = ici;
    fin = null;
    sansRepetition = true;
    try {
      ici.voix = ouvrir({
        ...(dictee ? { mode: "dictee" } : { mode: "conversation", sessionId: ici.sessionId || (() => naitre(ici)) }),
        surEtat(vue) {
          if (vue.accord !== ici.vue.accord) ici.demandeVue = false;
          if (vue.etat === "prepare") ici.dit = ""; // la ligne d'avant ne dira pas la fin de cette phrase
          else ici.servie = true;
          ici.vue = vue;
          if (!encore()) return;
          if (dictee && vue.etat === "prepare") saisie.deposer({ attendre: true });
          rendre();
        },
        surTexte({ qui, texte, definitif }) {
          if (qui !== "vous") return;
          if (dictee) {
            if (encore()) saisie.recevoir(texte, definitif);
            return;
          }
          ici.dit = definitif ? "" : texte;
          if (encore()) rendre();
        },
        surErreur: ({ code, phrase }) => encore() && fermer({ code, phrase }),
      });
    } catch {
      fermer({ code: "indisponible", phrase: "" });
      return false;
    }
    verifier(ici);
    return true;
  }

  const reveiller = (id) => void api.preparerLaVoix(id).catch(() => {}); // il se réveillera à la première phrase

  /**
   * La conversation neuve. L'écran la suit s'il n'a pas bougé, même si la voix s'est fermée entre-temps ; celle
   * qui naît pendant qu'on part ailleurs ne s'impose ni à lui ni à la voix.
   */
  async function naitre(ici) {
    const { espace } = ici;
    const id = await assurerConversation((nee) => {
      if (!state.token || state.view !== "code" || !aLEcran({ espace, sessionId: null })) return false;
      for (const lieu of [ouverte, fin]) if (lieu && aLEcran(lieu)) lieu.sessionId = nee;
      return true;
    });
    if (ouverte === ici) reveiller(id);
    render();
    return id;
  }

  /** Le bouton a pu paraître il y a des heures : on redemande, sans retenir l'ouverture. Ouvert, l'échange en sait plus. */
  async function verifier(ici) {
    const etat = await api.etatDeLaVoix().catch(() => null);
    if (ouverte === ici && !ici.servie && etat && !etat.joignable) fermer({ code: "indisponible", phrase: "" });
  }

  /** Arrêter de dicter : la phrase commencée finit de s'écrire, puis le message part si on l'a demandé. */
  async function conclure() {
    const ici = ouverte;
    if (ici.conclut) return;
    ici.conclut = true;
    sansRepetition = true;
    rendre();
    await ici.voix.conclure();
    if (ouverte !== ici) return;
    const part = ici.envoi && !quittee();
    fermer(null, { attendre: !part });
    if (part) $("composer").requestSubmit();
  }

  /** Ce qu'on a dicté s'écrit sans attendre : le message part, ou l'on part d'ici. */
  function toutEcrire() {
    reste = null;
    saisie.deposer();
  }

  /**
   * `raison` nulle : on l'a voulu. Sinon l'alerte reste là où l'on parlait. `attendre` : la fin de la phrase dictée
   * ne s'écrit pas sous les doigts de la personne.
   */
  function fermer(raison = null, { attendre = !!raison } = {}) {
    if (!ouverte) return;
    const { dictee, voix, espace, sessionId } = ouverte;
    const avaitLeFocus = !!document.activeElement?.closest?.("#bande-voix");
    ouverte = null;
    sansRepetition = true;
    fin = raison && { ...raison, dictee, espace, sessionId };
    voix?.terminer();
    if (dictee && attendre) {
      reste = { espace, sessionId };
      saisie.deposer({ attendre });
    } else if (dictee) toutEcrire();
    render();
    if (avaitLeFocus) $("btn-parler").focus({ preventScroll: true });
  }

  const aLEcran = ({ espace, sessionId }) => espace === state.espace && sessionId === state.sessionId;

  /** L'écran montre autre chose que la conversation à qui l'on parle, ou que l'endroit où elle naît. */
  const quittee = (lieu = ouverte) => !state.token || state.view !== "code" || !aLEcran(lieu);

  // -- les gestes -------------------------------------------------------------

  const taire = () => ouverte?.voix.couper();

  function micro(actif) {
    if (!ouverte) return;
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

  /** Tenue, la touche se répète sur ce qui vient de recevoir le focus : elle y agirait à notre place. */
  function auClavierDAbord(e) {
    // Échap ferme la fenêtre : ensuite, elle ne serait déjà plus là.
    fenetre = !!state.modal || (e.key === "Escape" && panneauOuvert());
    sansRepetition &&= !!e.repeat;
    if (!sansRepetition || !["Enter", " "].includes(e.key)) return;
    e.preventDefault();
    e.stopPropagation();
  }

  function auClavier(e) {
    if (!ouverte || fenetre || e.defaultPrevented) return;
    if (e.key === "Escape") {
      if (ouverte.dictee && !e.isComposing) {
        ouverte.envoi = false;
        conclure();
      } else if (ouverte.vue.etat === "parle") taire();
      return;
    }
    if (e.key !== " " || ouverte.micro || aSaBarreDEspace(e.target)) return;
    e.preventDefault();
    tenir(true);
  }

  function auRelachement(e) {
    if (e.key === " " && ouverte?.tenu) tenir(false);
  }

  /** L'envoi attend la fin de la phrase : `conclure` le relance, la dictée fermée. */
  function avantLEnvoi(e) {
    fin = null;
    const plein = $("composer-input").value.trim() || state.composerAttachments?.length;
    if (!ouverte?.dictee || !plein) {
      if (plein) toutEcrire();
      rendre();
      return;
    }
    e.preventDefault();
    e.stopImmediatePropagation();
    ouverte.envoi = true;
    conclure();
  }

  function bind() {
    bande = creerBandeVoix($("bande-voix"), {
      micro,
      tenir,
      taire,
      arreter() {
        taire(); // l'agent peut mettre quelques secondes à s'arrêter
        arreterLeTour();
      },
      terminer() {
        fermer();
        garderDuDoubleClic();
      },
      volume: regler,
    });
    const champ = $("composer-input");
    vueDictee = creerVueDictee({
      composer: $("composer"),
      champ,
      calque: $("dictee-calque"),
      bouton: $("btn-dicter"),
      etat: $("dictee-etat"),
    });
    saisie = creerDictee(champ, () => vueDictee.souligner(saisie.provisoire));
    $("btn-parler").addEventListener("click", cliquer);
    $("btn-dicter").addEventListener("click", dicter);
    $("composer").addEventListener("submit", avantLEnvoi, true);
    document.addEventListener("keydown", auClavierDAbord, true);
    document.addEventListener("keydown", auClavier);
    document.addEventListener("keyup", auRelachement);
    window.addEventListener("blur", () => tenir(false));
    window.addEventListener("pagehide", () => {
      fermer();
      toutEcrire();
    });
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
    if (reste && quittee(reste)) toutEcrire();
    if (fin && !aLEcran(fin)) fin = null;
    const bouton = $("btn-parler");
    const dictee = !!ouverte?.dictee;
    bouton.hidden = !installee || dictee;
    bouton.title = TITRES[destination().vers];
    $("btn-dicter").hidden = !installee;
    vueDictee.montrer(!dictee ? "" : ouverte.conclut ? "conclut" : ouverte.vue.etat === "prepare" ? "prepare" : "ecoute");
    $("composer").hidden = !!ouverte && !dictee;
    $("bande-voix").hidden = !ouverte || dictee;
    const alerte = $("voix-alerte");
    if (alerte.dataset.fin !== JSON.stringify(fin)) {
      alerte.dataset.fin = JSON.stringify(fin);
      montrerLaFin(alerte, fin, fin?.dictee ? dicter : cliquer);
    }
    if (!ouverte || dictee) return;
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
