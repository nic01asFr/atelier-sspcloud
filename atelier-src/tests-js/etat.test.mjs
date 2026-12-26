// La file de messages et la bulle en cours, telles que l'écran les tient.

import { test } from "node:test";
import assert from "node:assert/strict";

import * as S from "../mcp_gateway/atelier/web/js/state.js";

function etat() {
  return { messages: [], enFile: [] };
}

test("un message en file part sous son nom, ou sous son envoi tant qu'il n'en a pas", () => {
  const s = etat();
  S.noterEnFile(s, { id: "a", texte: "un" });
  S.noterEnFile(s, { id: "b", texte: "deux" });
  S.noterEnFile(s, { id: "c", texte: "un" });
  assert.equal(S.retirerDeLaFile(s, { id: "c", texte: "un" }).id, "c", "celui-là, pas son homonyme");
  S.noterEnFile(s, { envoi: "e1", texte: "trois" });
  assert.equal(S.retirerDeLaFile(s, { envoi: "e1", texte: "trois" }).envoi, "e1");
  assert.equal(S.retirerDeLaFile(s, { id: "absent", texte: "un" }), null, "un message nommé ne part pas pour un autre");
  S.noterEnFile(s, { id: "c", texte: "un" });
  assert.deepEqual(s.enFile.map((m) => m.id), ["a", "b", "c"]);
  S.retirerDeLaFileParId(s, "a");
  S.retirerDeLaFileParId(s, "c");
  assert.deepEqual(s.enFile.map((m) => m.id), ["b"]);
});

test("la mise à jour vise la bulle en cours, pas la dernière", () => {
  const s = etat();
  S.appendMessage(s, { role: "assistant", text: "", blocks: [], streaming: true });
  S.appendMessage(s, { role: "user", text: "en file" });
  S.updateLastAssistant(s, { text: "réponse", blocks: [{ type: "text", text: "réponse" }], phase: "reponse" });
  assert.equal(s.messages[0].text, "réponse");
  assert.equal(s.messages[0].phase, "reponse");
  assert.equal(s.messages[1].text, "en file", "le message utilisateur n'a pas bougé");
});

test("clore la bulle la fige", () => {
  const s = etat();
  S.appendMessage(s, { role: "assistant", text: "a", streaming: true });
  S.finalizeAssistant(s);
  assert.equal(s.messages[0].streaming, false);
  S.updateLastAssistant(s, "b");
  assert.equal(s.messages[0].text, "a", "plus rien n'y entre");
});
