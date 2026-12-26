// L'horaire d'un agent « à la demande » : un 31 février, qui n'arrive jamais.
const A_LA_DEMANDE = "0 0 31 2 *";

/** Un horaire cron en mots : « Tous les jours à 08:00 » ; « » si ce n'en est pas un. */
export function cronHuman(cron) {
  const p = String(cron || "").trim().split(/\s+/);
  if (p.length !== 5) return "";
  if (p.join(" ") === A_LA_DEMANDE) return "À la demande";
  const [mi, h, , , dow] = p;
  const pad = (n) => String(n).padStart(2, "0");
  if (String(h).startsWith("*/")) {
    return `Toutes les ${h.slice(2)} h`;
  }
  if (h === "*") return `Chaque heure à ${pad(mi === "*" ? 0 : mi)} min`;
  const time = `à ${pad(h)}:${pad(mi === "*" ? 0 : mi)}`;
  if (dow === "1-5") return `En semaine ${time}`;
  if (dow === "0" || dow === "7") return `Le dimanche ${time}`;
  if (dow !== "*") return `Selon planning ${time}`;
  return `Tous les jours ${time}`;
}
