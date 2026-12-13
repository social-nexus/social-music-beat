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

// Introdução curta: dica na letra e no estilo, sem duplicar e sem mexer quando está desligada.
import { withShortIntro } from "../src/letra.js";
assert.deepEqual(withShortIntro("[Verse 1]\nOi", "Pop", 10), { lyrics: "[Intro - short]\n[Verse 1]\nOi", caption: "Pop, short intro" });
assert.deepEqual(withShortIntro("[Intro]\nOi", "Pop, short intro", 10), { lyrics: "[Intro]\nOi", caption: "Pop, short intro" });
assert.deepEqual(withShortIntro("[Verse 1]\nOi", "Pop", 0), { lyrics: "[Verse 1]\nOi", caption: "Pop" });
assert.deepEqual(withShortIntro("[Verse 1]\nOi", "Pop", 30), { lyrics: "[Verse 1]\nOi", caption: "Pop" });
console.log("letra.test.js (introdução): ok");

import { structureLineCount, STRUCTURE_DEFAULT } from "../src/letra.js";
assert.equal(structureLineCount(STRUCTURE_DEFAULT), 16);
assert.equal(structureLineCount({ ...STRUCTURE_DEFAULT, choruses: 3, bridges: 1 }), 24);
assert.equal(structureLineCount({ verses: 1, verse_lines: 4, choruses: 0, chorus_lines: 6, bridges: 0, bridge_lines: 4 }), 4);
