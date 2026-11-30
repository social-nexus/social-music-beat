import assert from "node:assert/strict";
import { lyricLineBudget, sungLineCount, lyricsTooLong, styleWithoutBpm } from "../src/letra.js";

// Mesma conta do Compositor IA (helper/ia_local.py).
assert.equal(lyricLineBudget(120), 16);
assert.equal(lyricLineBudget(180), 24);
assert.equal(lyricLineBudget(300), 42);
assert.equal(lyricLineBudget(30), 6);

assert.equal(sungLineCount("[Verse 1]\nUma linha\n\n  outra linha  \n[Chorus]\nrefrão\n"), 3);

// "Renacer": 46 linhas cantadas para 180 s não cabem; 26 cabem (folga de 15%).
const longa = Array.from({ length: 46 }, (_, i) => `linha ${i}`).join("\n");
assert.deepEqual(lyricsTooLong(longa, 180), { tooLong: true, lines: 46, max: 24 });
assert.equal(lyricsTooLong(longa.split("\n").slice(0, 26).join("\n"), 180).tooLong, false);
assert.equal(lyricsTooLong(longa, 300).tooLong, false);

assert.equal(
  styleWithoutBpm("Pop Rock, upbeat contemporary dance pop, 122 BPM, four-on-the-floor kick"),
  "Pop Rock, upbeat contemporary dance pop, four-on-the-floor kick",
);
assert.equal(styleWithoutBpm("lofi, 80bpm"), "lofi");
assert.equal(styleWithoutBpm("BPM-driven house"), "BPM-driven house");

console.log("letra.test.js: ok");
