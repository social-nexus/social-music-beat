// Social Music Beat - conferências da letra e do estilo antes de enviar ao ACE-Step.

// Quantas linhas cantadas cabem na duração sem o motor pular ou atropelar a letra.
// Mesma conta do Compositor IA (helper/ia_local.py, lyric_line_budget): desconta
// introdução, pausas e final (cerca de 17%, entre 15 e 45 s) e conta uns 6 s por linha.
export function lyricLineBudget(seconds) {
  const d = Number(seconds) || 120;
  const sung = d - Math.min(45, Math.max(15, d * 0.17));
  return Math.max(6, Math.min(45, Math.floor(sung / 6)));
}

// Linhas cantadas: ignora linhas vazias e marcações como [Verse 1] ou [Chorus].
export function sungLineCount(text) {
  return String(text || "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !/^\[[^\]]*\]$/.test(line)).length;
}

// Letra longa demais para a duração (com uma folga de 15%).
export function lyricsTooLong(text, seconds) {
  const lines = sungLineCount(text);
  const max = lyricLineBudget(seconds);
  return { tooLong: lines > Math.ceil(max * 1.15), lines, max };
}

// Quando o campo BPM está preenchido, o "122 BPM" escrito no estilo (modelos prontos) sai,
// para o motor não receber dois andamentos diferentes.
export function styleWithoutBpm(style) {
  return String(style || "")
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part && !/^\d{2,3}\s*bpm$/i.test(part))
    .join(", ");
}

// Introdução curta pedida em "Introdução máxima": avisa o motor pela letra ([Intro - short] no começo,
// se a letra ainda não abre com uma marcação de introdução) e pelo estilo ("short intro").
// É só uma dica; o corte de verdade acontece depois de gerar (helper/revisao.py).
export function withShortIntro(lyrics, caption, maxIntro) {
  const limit = Number(maxIntro);
  const text = String(lyrics || "").trim();
  if (!(limit > 0) || limit > 15 || !text) return { lyrics: text, caption };
  const opensWithIntro = /^\[\s*intro\b/i.test(text);
  const hasHint = /\bshort intro\b/i.test(caption || "");
  return {
    lyrics: opensWithIntro ? text : `[Intro - short]\n${text}`,
    caption: hasHint ? caption : [caption, "short intro"].filter(Boolean).join(", "),
  };
}

// Estrutura escolhida no Compositor IA: quantas vezes cada parte aparece e quantas linhas ela tem.
export const STRUCTURE_DEFAULT = { verses: 2, verse_lines: 4, choruses: 2, chorus_lines: 4, bridges: 0, bridge_lines: 4 };

export function structureLineCount(s) {
  return [["verses", "verse_lines"], ["choruses", "chorus_lines"], ["bridges", "bridge_lines"]].reduce((sum, [count, lines]) => sum + (Number(s[count]) || 0) * (Number(s[lines]) || 0), 0);
}
