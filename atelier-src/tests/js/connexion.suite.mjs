// L'écran de connexion : la page du design system maison, et ce qu'elle dit
// quand la clé n'est pas la bonne, quand le service ne répond pas, quand la
// session a expiré.

import { readFile } from "node:fs/promises";

import { bilan, egal, verifier } from "./verifier.mjs";

const WEB = "mcp_gateway/atelier/web";
const lire = (chemin) => readFile(`${WEB}/${chemin}`, "utf-8");

// ---- La page --------------------------------------------------------------

const index = await lire("index.html");
const page = index.slice(index.indexOf('<div id="login"'), index.indexOf('<div id="hub"'));
verifier(/<label for="owner-key">[^<]+<\/label>/.test(page), "l'étiquette du champ se voit");
verifier(!page.includes("placeholder="), "aucun texte d'exemple ne tient lieu d'étiquette");
verifier(/aria-describedby="login-aide"/.test(page), "l'aide est rattachée au champ");
verifier(/id="login-message"[^>]*role="alert"[^>]*hidden/.test(page), "le message s'annonce, et n'apparaît que s'il y en a un");
egal((page.match(/<h1>/g) || []).length, 1, "un seul titre");
verifier(page.includes('class="marque"'), "la marque à quatre briques est là");
verifier(!/owner(?!-key|_key)/i.test(page), "aucun « owner » dans ce qui se lit");

const css = (await lire("css/app.css")).replace(/\/\*[\s\S]*?\*\//g, "");
const bloc = css.slice(css.indexOf(".login {"), css.indexOf(".brand-sm {"));
verifier(!/#[0-9a-f]{3,8}\b(?![\w-]*\s*[{,.:\[])/i.test(bloc.replace(/#login-form/g, "")), "aucune couleur en dur");
verifier(!/gradient/.test(bloc), "le fond est celui du thème, sans dégradé");
egal((bloc.match(/min-height: 44px/g) || []).length, 2, "le champ et le bouton font 44 px");
verifier(/focus-visible[^}]*outline: 2px solid var\(--kit-focus\)/s.test(bloc), "le focus se voit");

// ---- Ce qu'elle dit -------------------------------------------------------

const elements = {};
function element(id) {
  const attributs = {};
  return (elements[id] ||= {
    id,
    value: "",
    textContent: "",
    hidden: true,
    disabled: false,
    style: {},
    classList: { add() {}, remove() {}, toggle() {} },
    focus() {
      globalThis.document.activeElement = this;
    },
    setAttribute: (nom, valeur) => (attributs[nom] = valeur),
    removeAttribute: (nom) => delete attributs[nom],
    getAttribute: (nom) => attributs[nom] ?? null,
  });
}
globalThis.document = { getElementById: element, activeElement: null };
globalThis.location = { search: "", host: "atelier.exemple", pathname: "/" };
globalThis.history = { replaceState() {} };
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };

const { createAuthController } = await import(`../../${WEB}/js/controllers/auth.js`);
const { createState } = await import(`../../${WEB}/js/state.js`).then((m) => ({ createState: m.createState || m.creerEtat }));
const state = createState ? createState() : {};
const auth = createAuthController({ state, render() {}, writeQuery() {}, sessionActions: {} });

let reponse;
let boutonPendant = null;
globalThis.fetch = async (url) => {
  if (String(url).startsWith("/v1/auth/cookie")) boutonPendant = element("login-entrer").disabled;
  return reponse();
};
const statut = (code, detail = "") => () => ({
  ok: code < 400,
  status: code,
  statusText: "",
  json: async () => ({ detail }),
});
async function entrer(cle) {
  element("owner-key").value = cle;
  await auth.onLogin({ preventDefault() {} });
}
const dit = () => (element("login-message").hidden ? "" : element("login-error").textContent);

await entrer("  ");
egal(dit(), "Saisissez la clé du propriétaire.", "sans clé, elle le demande");
egal(element("owner-key").getAttribute("aria-invalid"), "true", "le champ est signalé");

reponse = statut(401, "Bearer owner key required");
await entrer("fausse");
egal(dit(), "Cette clé n’est pas la bonne.", "une clé refusée se dit en clair");
egal(element("owner-key").getAttribute("aria-invalid"), "true", "le champ est signalé");
egal(document.activeElement.id, "owner-key", "le curseur revient dans le champ");
egal(element("owner-key").value, "", "la clé ne reste pas dans le champ");
egal(boutonPendant, true, "pendant l'envoi, le bouton ne part pas deux fois");
egal(element("login-entrer").disabled, false, "ensuite, il ressert");

reponse = statut(503);
await entrer("bonne");
egal(dit(), "L’Atelier ne répond pas. Réessayez dans un instant.", "un service en redémarrage n'accuse pas la clé");
egal(element("owner-key").getAttribute("aria-invalid"), null, "le champ n'est pas en cause");

reponse = () => {
  throw new TypeError("Failed to fetch");
};
await entrer("bonne");
egal(dit(), "L’Atelier ne répond pas. Réessayez dans un instant.", "sans réseau non plus");

reponse = statut(200);
auth.logout("Session expirée : saisissez à nouveau la clé.");
egal(dit(), "Session expirée : saisissez à nouveau la clé.", "une session expirée se dit");
auth.logout();
egal(dit(), "", "se déconnecter soi-même n'affiche aucun message");

bilan("connexion");
