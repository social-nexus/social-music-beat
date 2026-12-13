"""Confere a música criada: onde a letra começa a ser cantada e quais linhas o ACE-Step não cantou.

O servidor separa a voz com o Demucs e o Whisper ouve só a voz, com o tempo de cada palavra.
Aqui ficam as partes que não dependem de modelo nenhum (e por isso têm teste):

* `sung_lines`: as linhas da letra que deveriam ser cantadas;
* `align_lines`: casa cada linha com as palavras ouvidas, em ordem, e diz quais faltaram;
* `intro_cut_point`: onde cortar o começo para a introdução ficar com no máximo N segundos;
* `cut_intro`: corta o começo com um fade-in curto.

Os "uuu", "ah" e vocalizes antes da letra não contam como começo do canto: só uma linha da letra
reconhecida conta.
"""
from __future__ import annotations

import difflib
import math
import re
import unicodedata

DEFAULT_MAX_INTRO = 10.0
MAX_ALLOWED_INTRO = 60.0
# Abaixo disso a introdução não é mexida (evita cortar um ou dois segundos à toa).
INTRO_TOLERANCE = 1.0
FADE_IN_SECONDS = 0.8
# Uma linha conta como cantada quando pelo menos esta fração das palavras dela foi ouvida.
LINE_FOUND_RATIO = 0.5

_WORD_RE = re.compile(r"[a-z0-9]+")
_TAG_RE = re.compile(r"^\s*\[[^\]]*\]\s*$")
_PAREN_RE = re.compile(r"\([^)]*\)")


def limit_intro(value) -> float | None:
    """Valor vindo da interface: 0 desliga; inválido usa o padrão; no máximo 60 s."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return DEFAULT_MAX_INTRO
    if not math.isfinite(number):
        return DEFAULT_MAX_INTRO
    if number <= 0:
        return None
    return min(number, MAX_ALLOWED_INTRO)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def words_of(text: str) -> list[str]:
    return _WORD_RE.findall(_plain(text))


def sung_lines(lyrics: str) -> list[str]:
    """Linhas cantadas: sem linhas vazias, sem marcações [Verse] e sem o que está entre parênteses
    (vozes de apoio, que o ACE-Step canta baixinho ou nem canta)."""
    out = []
    for raw in (lyrics or "").splitlines():
        if not raw.strip() or _TAG_RE.match(raw):
            continue
        line = _PAREN_RE.sub(" ", raw).strip()
        if words_of(line):
            out.append(line)
    return out


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 3:
        return False
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.75


def _align_words(script, heard):
    """Alinhamento global (programação dinâmica) entre as palavras da letra e as ouvidas.

    Maximiza as palavras casadas sem cruzar a ordem; palavras curtas valem menos, para um "eu" ou
    "a" solto não puxar o alinhamento. Devolve {índice na letra: índice ouvido}.
    Diferente de procurar linha a linha, um trecho mal ouvido não arrasta o resto da letra.
    """
    n, m = len(script), len(heard)
    if not n or not m:
        return {}
    same = {}
    weight = [1.0 if len(w) >= 3 else 0.3 for w in script]
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        row, prev, w = score[i], score[i - 1], script[i - 1]
        for j in range(1, m + 1):
            best = prev[j] if prev[j] >= row[j - 1] else row[j - 1]
            key = (w, heard[j - 1])
            hit = same.get(key)
            if hit is None:
                hit = same[key] = _same(*key)
            if hit and prev[j - 1] + weight[i - 1] > best:
                best = prev[j - 1] + weight[i - 1]
            row[j] = best
    pairs = {}
    i, j = n, m
    while i and j:
        if _same(script[i - 1], heard[j - 1]) and abs(score[i][j] - score[i - 1][j - 1] - weight[i - 1]) < 1e-9:
            pairs[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif score[i - 1][j] >= score[i][j - 1]:
            i -= 1
        else:
            j -= 1
    return pairs


def align_lines(lines: list[str], heard_words: list[tuple[str, float, float]]):
    """Casa as linhas da letra com as palavras ouvidas (texto, início, fim), na ordem da música.

    Devolve uma lista, uma entrada por linha: {"line", "found", "start", "end", "ratio"}.
    """
    heard = [(w, a, b) for t, a, b in heard_words for w in words_of(t)]
    script, owner = [], []
    for li, line in enumerate(lines):
        for w in words_of(line):
            script.append(w)
            owner.append(li)
    pairs = _align_words(script, [h[0] for h in heard])
    result = []
    for li, line in enumerate(lines):
        idx = [k for k, o in enumerate(owner) if o == li]
        # Palavras curtas (o, a, de, y, I) casam em qualquer lugar; contam só se a linha for só delas.
        key = [k for k in idx if len(script[k]) >= 3] or idx
        hits = [k for k in key if k in pairs]
        ratio = len(hits) / len(key) if key else 0.0
        entry = {"line": line, "found": False, "start": None, "end": None, "ratio": round(ratio, 2)}
        matched = [pairs[k] for k in idx if k in pairs]
        if hits and ratio >= LINE_FOUND_RATIO:
            entry.update(found=True, start=round(heard[min(matched)][1], 2), end=round(heard[max(matched)][2], 2))
        result.append(entry)
    return result


def first_sung_time(aligned, heard_words=None, lookback: float = 30.0) -> float | None:
    """Quando a letra começa a ser cantada: o início da primeira linha reconhecida, ou antes, se
    até `lookback` segundos antes o Whisper já ouviu alguma palavra (uma primeira tentativa da linha
    entendida torto, uma linha que ele não reconheceu). Assim o corte da introdução não come voz."""
    first = next((e["start"] for e in aligned if e["found"]), None)
    if first is None or not heard_words:
        return first
    for text, start, _end in heard_words:
        if start >= first:
            break
        # Qualquer palavra ouvida (o Whisper não escreve "uuu" de vocalize) conta: errar para menos corte.
        if first - start <= lookback and words_of(text):
            return round(start, 2)
    return first


def intro_cut_point(first_sung: float | None, max_intro: float | None, energy=None, hop: float = 0.05):
    """Segundo em que o começo da música deve ser cortado, ou None se a introdução já cabe.

    `energy`: RMS da mistura em janelas de `hop` segundos. Com ela, o corte vai para o ponto mais
    baixo até 1,5 s depois do corte exato (a introdução só fica mais curta, nunca mais longa).
    """
    if first_sung is None or not max_intro or first_sung <= max_intro + INTRO_TOLERANCE:
        return None
    cut = first_sung - max_intro
    if energy is not None and len(energy):
        latest = min(cut + 1.5, first_sung - 1.0)
        a, b = int(cut / hop), int(latest / hop)
        if b > a:
            window = energy[a:b + 1]
            if len(window):
                cut = (a + int(min(range(len(window)), key=lambda i: window[i]))) * hop
    return round(cut, 3)


def rms_frames(audio, samplerate: int, hop: float = 0.05):
    import numpy as np

    data = np.asarray(audio, dtype=np.float64)
    if data.ndim > 1:
        data = data.mean(axis=1)
    size = max(1, int(samplerate * hop))
    count = len(data) // size
    if count == 0:
        return np.zeros(0)
    return np.sqrt((data[: count * size].reshape(count, size) ** 2).mean(axis=1))


def cut_intro(audio, samplerate: int, cut_seconds: float, fade_seconds: float = FADE_IN_SECONDS):
    """Remove os primeiros `cut_seconds` e faz um fade-in curto no novo começo."""
    import numpy as np

    data = np.asarray(audio)
    start = int(round(cut_seconds * samplerate))
    if start <= 0 or start >= data.shape[0]:
        return data
    out = data[start:].astype(np.float64, copy=True)
    fade = min(int(samplerate * fade_seconds), out.shape[0])
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade) ** 2
        out[:fade] *= ramp.reshape((fade,) + (1,) * (out.ndim - 1))
    return out.astype(data.dtype if data.dtype.kind == "f" else np.float32)


def summarize(aligned, intro_before, intro_cut, duration):
    """Resumo guardado na biblioteca junto com a faixa."""
    missing = [e["line"] for e in aligned if not e["found"]]
    return {
        "lines": len(aligned),
        "missing": missing,
        "intro": round(intro_before, 1) if intro_before is not None else None,
        "introCut": round(intro_cut, 1) if intro_cut else 0,
        "duration": round(duration, 1) if duration else None,
    }
