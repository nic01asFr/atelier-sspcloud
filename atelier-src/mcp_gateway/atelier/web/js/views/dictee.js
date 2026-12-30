/**
 * La dictée à l'écran : son bouton, son état, et le provisoire souligné dans la zone de saisie.
 *
 * Un champ de texte n'a qu'un style : le provisoire se redessine sur un calque posé dessus, que les lecteurs
 * d'écran ignorent. `controllers/voix.js` décide, `voix/dictee.js` écrit.
 */

const TEXTES = { prepare: "La voix se prépare", ecoute: "Dictée en cours", conclut: "Fin de la phrase" };

function el(classe, texte) {
  const n = document.createElement("span");
  n.className = classe;
  n.textContent = texte;
  return n;
}

/** @param {{ composer: HTMLElement, champ: HTMLTextAreaElement, calque: HTMLElement, bouton: HTMLButtonElement, etat: HTMLElement }} page */
export function creerVueDictee({ composer, champ, calque, bouton, etat }) {
  const titre = bouton.title;
  const libelle = [...bouton.children].at(-1);
  let montree = "";

  /** Le calque suit le champ : même largeur sans la barre de défilement, même hauteur défilée. */
  function suivre() {
    if (calque.hidden) return;
    calque.style.width = `${champ.clientWidth}px`;
    calque.scrollTop = champ.scrollTop;
  }

  champ.addEventListener("scroll", suivre);
  window.addEventListener("resize", suivre);

  return {
    /** @param {{ debut: number, fin: number } | null} provisoire */
    souligner(provisoire) {
      calque.hidden = !provisoire;
      if (!provisoire) return;
      const { debut, fin } = provisoire;
      const texte = champ.value;
      calque.replaceChildren(
        el("", texte.slice(0, debut)),
        el("dictee-provisoire", texte.slice(debut, fin)),
        el("", texte.slice(fin)),
      );
      suivre();
    },
    /** @param {"" | "prepare" | "ecoute" | "conclut"} phase — vide : on ne dicte pas */
    montrer(phase) {
      bouton.disabled = champ.disabled && !phase; // un micro ouvert peut toujours se fermer
      suivre();
      if (phase === montree) return;
      montree = phase;
      composer.classList.toggle("composer-dicte", !!phase);
      bouton.classList.toggle("bouton-voix-actif", !!phase);
      bouton.title = phase ? "Arrêter la dictée (Échap)" : titre;
      libelle.textContent = phase ? "Arrêter la dictée" : "Dicter";
      etat.dataset.phase = phase;
      etat.textContent = TEXTES[phase] || "";
    },
  };
}
