// Prévenir la personne qu'une version plus récente de l'interface est servie, sans jamais recharger seul.
//
// Au premier relevé on retient l'empreinte ; ensuite, à chaque passage (toutes les minutes, et au retour sur
// l'onglet), si elle a changé on le dit une fois. Un rechargement coupe la frappe en cours : il reste le geste
// de la personne. Une lecture qui échoue ne dit rien (hors ligne, session expirée).
export function surveillerLaVersion({ lire, avertir, delaiMs = 60000, minuterie = setInterval }) {
  let connue = "";
  let dite = false;

  async function passer() {
    let empreinte = "";
    try {
      empreinte = String((await lire()) || "");
    } catch {
      return;
    }
    if (!empreinte) return;
    if (!connue) {
      connue = empreinte;
      return;
    }
    if (empreinte !== connue && !dite) {
      dite = true;
      avertir();
    }
  }

  passer();
  const id = minuterie(passer, delaiMs);
  return { passer, arreter: () => (typeof clearInterval === "function" ? clearInterval(id) : undefined) };
}

export function afficherLaBanniere(doc, recharger) {
  if (doc.getElementById("version-interface")) return;
  const b = doc.createElement("div");
  b.id = "version-interface";
  b.className = "banner banner-version";
  b.setAttribute("role", "status");
  const t = doc.createElement("span");
  t.textContent = "Une nouvelle version de l'interface est prête. Rechargez quand vous voulez : votre saisie en cours n'est pas coupée.";
  const bouton = doc.createElement("button");
  bouton.type = "button";
  bouton.className = "banner-version-recharger";
  bouton.textContent = "Recharger";
  bouton.addEventListener("click", recharger);
  b.append(t, bouton);
  doc.body.prepend(b);
}
