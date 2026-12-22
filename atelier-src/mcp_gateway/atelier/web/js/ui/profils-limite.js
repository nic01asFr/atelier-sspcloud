/**
 * La limite d'outils d'un profil : par service, par outil, par composition.
 *
 * La passerelle sait déjà limiter un profil à une liste d'outils nommés
 * (`tool_allowlist`) : vide, tout ce que ses services proposent l'est ; non
 * vide, seuls les outils et compositions nommés le sont. Ce module est la
 * logique pure qui rend cette liste réglable à l'écran sans rien perdre :
 *
 * - décocher un outil fait naître la limite, avec tout le reste coché ;
 * - tout recocher la fait disparaître (liste vide, « tout ») ;
 * - ce que l'écran ne connaît pas (un agent exposé en outil, un outil d'un
 *   service hors ligne) est conservé tel quel à l'enregistrement.
 *
 * Aucun réseau, aucun DOM : des ensembles de noms en entrée, des ensembles en sortie.
 * Les outils de pilotage de la passerelle (`gateway_*`) ne se cochent pas : la
 * passerelle les garde toujours.
 */

const CLE_COMPOSITIONS = "meta:compositions";

/** La clé de `/v1/mcp/tools` d'un connecteur : « registry:<id> » pour les siens, l'identifiant pour ceux de l'organisation. */
function cleDuConnecteur(d) {
  return d.portee === "registry" ? `registry:${d.id}` : d.id;
}

/** Les outils d'un connecteur, une fois chacun ; un service éclaté en familles (« qgis#lecture ») les rend tous. */
export function outilsDuService(connecteur, services) {
  const cle = cleDuConnecteur(connecteur);
  const vus = new Map();
  for (const s of services || []) {
    if (String(s.key).split("#")[0] !== cle) continue;
    for (const t of s.tools || []) if (!vus.has(t.name)) vus.set(t.name, t);
  }
  return [...vus.values()];
}

export const nomsDuService = (connecteur, services) => outilsDuService(connecteur, services).map((t) => t.name);

/** Les compositions promues, que n'importe quel profil peut proposer. */
export function compositionsPromues(services) {
  return (services || []).find((x) => x.key === CLE_COMPOSITIONS)?.tools || [];
}

export const nomsDesCompositions = (services) => compositionsPromues(services).map((t) => t.name);

/** Le libellé d'un outil à l'écran : son libellé propre, sinon son nom court. */
export const libelleDeLOutil = (t) => t.label || t.short || t.name;

/** Tout ce que l'écran sait nommer : les outils de chaque connecteur et les compositions. */
export function tousLesNomsConnus(disponibles, services) {
  const tous = new Set(nomsDesCompositions(services));
  for (const d of disponibles || []) for (const n of nomsDuService(d, services)) tous.add(n);
  return tous;
}

/** Ce que le profil propose quand rien n'est décoché : les outils de ses services choisis, et toutes les compositions. */
export function universDuProfil(choisis, disponibles, services) {
  const u = new Set(nomsDesCompositions(services));
  for (const d of disponibles || []) {
    if (!choisis.has(`${d.portee}:${d.id}`)) continue;
    for (const n of nomsDuService(d, services)) u.add(n);
  }
  return u;
}

/** La limite lue sur un profil : `null` = aucune (tout est proposé), sinon l'ensemble des outils cochés. */
export function limiteDuProfil(profil) {
  const liste = profil?.tool_allowlist;
  return Array.isArray(liste) && liste.length ? new Set(liste) : null;
}

/** Les noms de la liste d'un profil que l'écran ne connaît pas : à garder tels quels (agents exposés, services hors ligne). */
export function nomsConserves(profil, disponibles, services) {
  const liste = Array.isArray(profil?.tool_allowlist) ? profil.tool_allowlist : [];
  if (!liste.length) return [];
  if (!services) return [...liste];
  const connus = tousLesNomsConnus(disponibles, services);
  return liste.filter((n) => !connus.has(n));
}

/** Une limite qui couvre tout l'ensemble n'en est plus une. */
function normaliser(outils, universe) {
  if (!outils) return null;
  for (const n of universe) if (!outils.has(n)) return outils;
  return null;
}

/** Cocher ou décocher plusieurs outils d'un coup (« tout cocher » d'un service) ; même retour que `basculerUnOutil`. */
export function reglerDesOutils(outils, noms, coche, universe) {
  const suivant = new Set(outils ?? universe);
  for (const n of noms) {
    if (coche) suivant.add(n);
    else suivant.delete(n);
  }
  return normaliser(suivant, universe);
}

/** Cocher ou décocher un outil ; rend un nouvel ensemble (ou `null` si plus rien n'est limité). */
export function basculerUnOutil(outils, nom, universe) {
  const suivant = new Set(outils ?? universe);
  if (suivant.has(nom)) suivant.delete(nom);
  else suivant.add(nom);
  return normaliser(suivant, universe);
}

/**
 * Cocher ou décocher un service entier, la limite étant ce qu'elle est :
 * sans limite elle reste sans ; avec une limite, le service ajouté l'est en
 * entier et le service retiré emporte ses outils.
 * @param {Set<string>|null} outils
 * @param {string[]} noms les outils du service
 * @param {boolean} ajoute
 * @param {Set<string>} universe l'ensemble proposé une fois le choix fait
 */
export function apresChoixDeService(outils, noms, ajoute, universe) {
  return outils ? reglerDesOutils(outils, noms, ajoute, universe) : null;
}

/**
 * La liste à envoyer à la passerelle : vide pour « tout » ; sinon les outils cochés
 * qui appartiennent à ce que le profil propose, puis ce que l'écran ne montre pas.
 */
export function allowlistPourEnvoi({ outils, universe, conserves }) {
  if (!outils) return [];
  return [...[...outils].filter((n) => universe.has(n)), ...(conserves || [])];
}

/**
 * Le résumé d'une limite pour la fiche : par service combien d'outils sont proposés
 * sur combien, et combien de compositions. `null` sans limite ou sans outils lus.
 */
export function resumeDeLaLimite(profil, disponibles, services) {
  const limite = limiteDuProfil(profil);
  if (!limite || !services) return null;
  const org = new Set(profil.org_servers || []);
  const perso = new Set(profil.registry_servers || []);
  const lignes = [];
  for (const d of disponibles || []) {
    if (!(d.portee === "org" ? org : perso).has(d.id)) continue;
    const noms = nomsDuService(d, services);
    lignes.push({ nom: d.nom, propose: noms.filter((n) => limite.has(n)).length, total: noms.length });
  }
  const compos = nomsDesCompositions(services);
  return { services: lignes, compositions: { propose: compos.filter((n) => limite.has(n)).length, total: compos.length } };
}
