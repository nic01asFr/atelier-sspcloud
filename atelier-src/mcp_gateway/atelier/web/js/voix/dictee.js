/**
 * Écrire dans un champ ce que la personne dicte, sans jamais défaire ce qu'elle y écrit elle-même.
 *
 * Le provisoire occupe un seul morceau du texte, remplacé à chaque nouvelle. Dès que la personne tape, efface,
 * colle ou déplace le curseur, ce morceau devient du texte ordinaire : la suite de la phrase s'écrit au curseur, une
 * fois que la personne a fini d'agir.
 * Ici, rien n'envoie jamais le texte.
 */

const MOT = /[\p{L}\p{N}]+/gu;
/** Après quoi l'on n'ajoute pas d'espace, et devant quoi non plus. */
const COLLE_AVANT = /(^|[\s([{«“‘’'/-])$/u;
const COLLE_APRES = /^($|[\s)\]}»”.,…;:!?])/u;
const DEBUT_DE_PHRASE = /(^|[.!?…]|\n)\s*$/u;
/** Les seuls mots qui perdent leur majuscule au milieu d'une phrase : un autre est peut-être un nom. */
const MOTS_OUTILS = new Set(
  (
    "c' d' j' l' m' n' s' t' qu' jusqu' lorsqu' puisqu' à après au aux avant avec car ce ces cet cette chez comme dans de " +
    "depuis des donc dont du elle elles en entre et eux il ils je jusque la le les leur leurs lorsque lui ma mais me mes " +
    "moi mon ne ni nos notre nous on or ou où par pas pendant pour puis puisque quand que qui quoi sa sans se ses si son " +
    "sous sur ta te tes toi ton tu un une vers vos votre vous y"
  ).split(" "),
);
/** Le temps laissé à la personne après son dernier geste, avant de reprendre l'écriture. */
const REPOS_MS = 1000;
/** Dans la file des retenus : la phrase s'arrête là, la suivante est neuve. */
const FIN_DE_PHRASE = null;

const simple = (mot) => mot.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const enMinuscule = (texte) => texte.replace(/^\p{Lu}/u, (l) => l.toLowerCase());

/** Un mot-outil, sauf devant une majuscule : « Le Havre ». */
function ouvreParUnMotOutil(texte) {
  const mot = texte.match(/^[\p{L}\p{N}]+['’]?/u)?.[0] || "";
  return MOTS_OUTILS.has(enMinuscule(mot).replace("’", "'")) && !/^\S+\s+\p{Lu}/u.test(texte);
}

/**
 * `texte` prêt à entrer entre `avant` et `apres` : ses espaces, sa majuscule et son point final selon l'endroit.
 * `suite` : il continue une phrase dont le début est écrit, sa majuscule est donc celle d'un nom.
 */
export function ajuster(avant, texte, apres, suite = false) {
  let dit = texte;
  if (DEBUT_DE_PHRASE.test(avant)) dit = dit.replace(/^\p{Ll}/u, (l) => l.toUpperCase());
  else if (!suite && ouvreParUnMotOutil(dit)) dit = enMinuscule(dit);
  if (/^\s*\p{Ll}/u.test(apres)) dit = dit.replace(/([^.])\.$/u, "$1");
  return `${COLLE_AVANT.test(avant) ? "" : " "}${dit}${COLLE_APRES.test(apres) ? "" : " "}`;
}

/**
 * Combien des premiers `mots` redisent `ecrits`. La phrase se corrige en avançant : on cherche le début qui en est le
 * plus proche, à défaut de même longueur.
 */
function dejaDits(ecrits, mots) {
  let ecarts = Array.from({ length: mots.length + 1 }, (_, n) => n);
  for (const ecrit of ecrits) {
    const ligne = [ecarts[0] + 1];
    mots.forEach((mot, n) => ligne.push(Math.min(ecarts[n] + (mot === ecrit ? 0 : 1), ecarts[n + 1] + 1, ligne[n] + 1)));
    ecarts = ligne;
  }
  const loin = (n) => Math.abs(n - ecrits.length);
  return ecarts.reduce((m, ecart, n) => (ecart < ecarts[m] || (ecart === ecarts[m] && loin(n) < loin(m)) ? n : m), 0);
}

/** Ce que `texte` ajoute à une phrase dont le début, `deja`, est écrit. Un mot resté coupé revient entier. */
export function laSuite(deja, texte) {
  const ecrits = (deja.match(MOT) || []).map(simple);
  const mots = [...texte.matchAll(MOT)];
  let dits = dejaDits(ecrits, mots.map(([mot]) => simple(mot)));
  if (dits && mots[dits - 1]) {
    const [dernier, entier] = [ecrits.at(-1), simple(mots[dits - 1][0])];
    if (entier !== dernier && entier.startsWith(dernier)) dits -= 1;
  }
  return mots[dits] ? texte.slice(mots[dits].index).trim() : "";
}

/**
 * @param {HTMLTextAreaElement} champ
 * @param {() => void} [surChange] — le morceau provisoire a changé, ou n'est plus
 */
export function creerDictee(champ, surChange = () => {}) {
  let morceau = null; // le provisoire : { debut, fin, dit, avant, apres, annulable }, le champ sans lui puis avec
  let deja = ""; // ce que la phrase en cours a déjà laissé dans le texte
  let retenus = []; // ce qui attend que la personne ait fini d'agir
  let repos = null; // la minuterie de son dernier geste
  let choisissait = false; // un texte était choisi la dernière fois qu'on a regardé
  let compose = false; // le clavier tient un mot ouvert, un accent ou un mot entier au téléphone
  let nous = false; // c'est nous qui écrivons

  const intact = () =>
    champ.value === morceau.apres && champ.selectionStart === morceau.fin && champ.selectionEnd === morceau.fin;

  /** Le provisoire devient du texte ; la phrase, elle, continue peut-être. */
  function figer() {
    if (!morceau) return;
    deja = `${deja} ${morceau.dit}`.trim();
    morceau = null;
    surChange();
  }

  function surveiller() {
    if (!nous && morceau && !intact()) figer();
  }

  /** Par les commandes du navigateur, seules à garder Ctrl+Z ; elles demandent le curseur dans le champ. */
  function remplacer(base, place, insere) {
    if (document.activeElement === champ && !champ.disabled) {
      // La version d'avant se défait : Ctrl+Z retirera la phrase d'un coup, pas mot à mot.
      if (morceau?.annulable) document.execCommand("undo");
      else if (morceau) champ.setRangeText("", morceau.debut, morceau.fin, "end");
      if (champ.value !== base) champ.value = base;
      champ.setSelectionRange(place, place);
      if (!insere || document.execCommand("insertText", false, insere)) return true;
    }
    const [debut, fin] = champ.value === base ? [place, place] : [morceau.debut, morceau.fin];
    champ.setRangeText(insere, debut, fin, "end");
    champ.dispatchEvent(new Event("input", { bubbles: true }));
    if (champ.selectionEnd === champ.value.length) champ.scrollTop = champ.scrollHeight; // le navigateur ne suit pas
    return false;
  }

  function ecrire(dit, suite) {
    const base = morceau ? morceau.avant : champ.value;
    const place = morceau ? morceau.debut : champ.selectionEnd; // un texte choisi reste, la phrase vient après
    if (!morceau && !dit) return;
    const insere = dit && ajuster(base.slice(0, place), dit, base.slice(place), suite);
    nous = true;
    try {
      const annulable = remplacer(base, place, insere);
      const fin = place + insere.length;
      morceau = insere ? { debut: place, fin, dit, avant: base, apres: champ.value, annulable } : null;
    } finally {
      nous = false;
    }
  }

  function inscrire(texte, definitif) {
    surveiller();
    ecrire(deja ? laSuite(deja, texte) : texte.trim(), !!deja);
    if (definitif) morceau = null;
    if (definitif || !texte) deja = "";
    surChange();
  }

  // -- laisser agir -----------------------------------------------------------

  const choisit = () => document.activeElement === champ && champ.selectionStart !== champ.selectionEnd;

  /** Elle tape, ou elle a choisi un texte qu'elle va remplacer. */
  const agit = () => !!repos || choisit();

  /** Un clavier de téléphone peut tenir un mot ouvert sans fin, et l'on n'écrit pas dans un mot ouvert. */
  function clore() {
    if (!compose) return;
    nous = true;
    champ.blur();
    champ.focus({ preventScroll: true });
    nous = false;
  }

  function rendreLesRetenus() {
    if (retenus.some((r) => r !== FIN_DE_PHRASE)) clore();
    for (const retenu of retenus.splice(0)) {
      if (retenu !== FIN_DE_PHRASE) {
        inscrire(...retenu);
        continue;
      }
      figer();
      deja = "";
    }
  }

  function rendreSiElleAFini() {
    if (!nous && !agit()) rendreLesRetenus();
  }

  function arreterLAttente() {
    clearTimeout(repos);
    repos = null;
  }

  function noterUnGeste() {
    if (nous) return;
    surveiller();
    arreterLAttente();
    repos = setTimeout(() => {
      repos = null;
      rendreSiElleAFini();
    }, REPOS_MS);
  }

  /** Un choix défait est un geste : elle vient peut-être de cliquer là où elle va taper. */
  function regarderLeChoix() {
    const choisissaitAvant = choisissait;
    choisissait = choisit();
    if (choisissaitAvant && !choisissait) noterUnGeste();
    else rendreSiElleAFini();
  }

  for (const geste of ["input", "compositionstart", "compositionupdate"]) champ.addEventListener(geste, noterUnGeste);
  champ.addEventListener("compositionstart", () => (compose = true));
  champ.addEventListener("compositionend", () => (compose = false));
  champ.addEventListener("blur", () => {
    if (morceau) morceau.annulable = false; // « annuler » déferait ce qui a été tapé ailleurs depuis
    regarderLeChoix();
  });
  document.addEventListener("selectionchange", () => {
    surveiller();
    regarderLeChoix();
  });

  return {
    recevoir(texte, definitif) {
      const [attend, fini] = retenus.at(-1) || [];
      if (attend && !fini) retenus.pop(); // un provisoire remplace le précédent, là aussi
      retenus.push([texte, definitif]);
      rendreSiElleAFini();
    },
    /**
     * La phrase en cours s'arrête là : ce qui en est écrit reste. Ce qui était retenu s'écrit tout de suite, ou, avec
     * `attendre`, quand la personne a fini d'agir.
     */
    deposer({ attendre = false } = {}) {
      retenus.push(FIN_DE_PHRASE);
      if (attendre) {
        rendreSiElleAFini();
        return;
      }
      arreterLAttente();
      rendreLesRetenus();
    },
    /** Où est le provisoire, sans ses espaces ; nul s'il n'y en a pas. */
    get provisoire() {
      if (!morceau) return null;
      const dit = champ.value.slice(morceau.debut, morceau.fin);
      const debut = morceau.debut + dit.length - dit.trimStart().length;
      return { debut, fin: debut + dit.trim().length };
    },
  };
}
