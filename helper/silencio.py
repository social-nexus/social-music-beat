"""Limita o silêncio no início e no fim das músicas geradas pelo ACE-Step.

O ACE-Step às vezes devolve músicas com vários segundos de silêncio antes de começar ou depois de
terminar. Aqui o excesso é cortado: no máximo `max_seconds` de silêncio ficam em cada ponta.
O meio da música nunca é tocado. Um som abaixo de `threshold_db` (RMS em janelas de 50 ms) conta
como silêncio; uma música inteira abaixo disso fica como está.
"""
from __future__ import annotations

import io
import math

THRESHOLD_DB = -50.0
WINDOW_SECONDS = 0.05
FADE_SECONDS = 0.01
DEFAULT_MAX_SECONDS = 5.0
MAX_ALLOWED_SECONDS = 60.0


def limit_seconds(value) -> float | None:
    """Valor vindo da interface: número entre 0 e 60; 0 desliga o corte; inválido usa o padrão."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return DEFAULT_MAX_SECONDS
    if not math.isfinite(number):
        return DEFAULT_MAX_SECONDS
    if number <= 0:
        return None
    return min(number, MAX_ALLOWED_SECONDS)


def trim_array(data, samplerate: int, max_seconds: float, threshold_db: float = THRESHOLD_DB):
    """Devolve (áudio cortado, segundos cortados no início, segundos cortados no fim)."""
    import numpy as np

    audio = np.asarray(data)
    frames = audio.shape[0]
    window = max(1, int(samplerate * WINDOW_SECONDS))
    count = math.ceil(frames / window)
    if count == 0:
        return audio, 0.0, 0.0
    padded = np.zeros((count * window,) + audio.shape[1:], dtype=np.float64)
    padded[:frames] = audio
    power = (padded.reshape(count, window, -1) ** 2).mean(axis=(1, 2))
    db = 10 * np.log10(np.maximum(power, 1e-20))
    loud = np.flatnonzero(db > threshold_db)
    if loud.size == 0:
        return audio, 0.0, 0.0  # tudo baixo demais: não decide sozinho apagar a música
    keep = int(round(max_seconds * samplerate))
    first_sound = int(loud[0]) * window
    last_sound = min(frames, (int(loud[-1]) + 1) * window)
    start = max(0, first_sound - keep)
    end = min(frames, last_sound + keep)
    if start == 0 and end == frames:
        return audio, 0.0, 0.0
    out = audio[start:end].astype(np.float64, copy=True)
    fade = min(int(samplerate * FADE_SECONDS), out.shape[0] // 2)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade).reshape((fade,) + (1,) * (out.ndim - 1))
        if start > 0:
            out[:fade] *= ramp
        if end < frames:
            out[-fade:] *= ramp[::-1]
    return out.astype(audio.dtype if audio.dtype.kind == "f" else np.float32), start / samplerate, (frames - end) / samplerate


def trim_bytes(content: bytes, extension: str, max_seconds: float | None):
    """Corta o silêncio de um arquivo de áudio em memória. Devolve (bytes, segundos cortados).

    Se não houver o que cortar ou o formato não puder ser lido/gravado, devolve o original.
    """
    if not max_seconds:
        return content, 0.0
    try:
        import soundfile as sf

        with sf.SoundFile(io.BytesIO(content)) as source:
            info = (source.samplerate, source.format, source.subtype)
            data = source.read(dtype="float32", always_2d=True)
        trimmed, cut_start, cut_end = trim_array(data, info[0], max_seconds)
        if cut_start == 0 and cut_end == 0:
            return content, 0.0
        buffer = io.BytesIO()
        sf.write(buffer, trimmed, info[0], format=info[1], subtype=info[2])
        return buffer.getvalue(), round(cut_start + cut_end, 2)
    except Exception:  # noqa: BLE001 - um áudio que não pode ser tratado é salvo como veio
        return content, 0.0
