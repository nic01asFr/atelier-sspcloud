/**
 * Écrire dans un champ ce que la personne dicte, sans jamais défaire ce qu'elle y écrit elle-même.
 *
 * Le provisoire occupe un seul morceau du texte, remplacé à chaque nouvelle. Dès que la personne tape, efface,
 * colle ou déplace le curseur, ce morceau devient du texte ordinaire : la suite de la phrase s'écrit au curseur.
 * Ici, rien n'envoie jamais le texte.
 */

const MOT = /[\p{L}\p{N}]+/gu;
/** Après quoi l'on n'ajoute pas d'espace, et devant quoi non plus. */
const COLLE_AVANT = /(^|[\s([{«“‘’'/-])$/u;
const COLLE_APRES = /^($|[\s)\]}»”.,…;:!?])/u;
const DEBUT_DE_PHRASE = /(^|[.!?…]|\n)\s*$/u;

const simple = (mot) => mot.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** `texte` prêt à entrer entre `avant` et `apres` : ses espaces, et sa majuscule selon l'endroit. */
export function ajuster(avant, texte, apres) {
  const lettre = DEBUT_DE_PHRASE.test(avant)
    ? texte.replace(/^\p{Ll}/u, (l) => l.toUpperCase())
    : texte.replace(/^\p{Lu}(?!\p{Lu})/u, (l) => l.toLowerCase()); // un sigle garde les siennes
  return `${COLLE_AVANT.test(avant) ? "" : " "}${lettre}${COLLE_APRES.test(apres) ? "" : " "}`;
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
  let retenus = null; // un caractère se compose au clavier : ce qui arrive attend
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

  function ecrire(dit) {
    const base = morceau ? morceau.avant : champ.value;
    const place = morceau ? morceau.debut : champ.selectionEnd; // un texte choisi reste, la phrase vient après
    if (!morceau && !dit) return;
    const insere = dit && ajuster(base.slice(0, place), dit, base.slice(place));
    nous = true;
    try {
      const annulable = remplacer(base, place, insere);
      const fin = place + insere.length;
      morceau = insere ? { debut: place, fin, dit, avant: base, apres: champ.value, annulable } : null;
    } finally {
      nous = false;
    }
  }

  function recevoir(texte, definitif) {
    if (retenus) {
      retenus.push([texte, definitif]);
      return;
    }
    surveiller();
    ecrire(deja ? laSuite(deja, texte) : texte.trim());
    if (definitif) morceau = null;
    if (definitif || !texte) deja = "";
    surChange();
  }

  function rendreLesRetenus() {
    const recus = retenus || [];
    retenus = null;
    for (const [texte, definitif] of recus) recevoir(texte, definitif);
  }

  champ.addEventListener("input", surveiller);
  document.addEventListener("selectionchange", surveiller);
  champ.addEventListener("compositionstart", () => (retenus = []));
  champ.addEventListener("compositionend", rendreLesRetenus);

  return {
    recevoir,
    /** La phrase en cours s'arrête là : ce qui en est écrit reste. */
    deposer() {
      rendreLesRetenus();
      figer();
      deja = "";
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
