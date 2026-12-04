"""Loading-dock noise, generated (seeded, so every run hears the same dock).

Layers, each modelled on what a phone mic picks up on a busy dock:
  * forklift / truck engine: 30-180 Hz harmonics with a slow throttle wobble
  * reversing alarm: 1.1 kHz square-ish beeps, 0.5 s on / 0.5 s off, in bursts
  * impacts: pallets and shutters dropping, decaying broadband bangs
  * crowd babble: other people's speech, played backwards so it has the
    sound of talk without real words for the agent to obey
  * ventilation / traffic floor: pink noise
"""

import numpy as np

RATE = 16000


def _pink(n: int, rng: np.random.Generator) -> np.ndarray:
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    f = np.fft.rfftfreq(n, 1 / RATE)
    f[0] = f[1]
    pink = np.fft.irfft(spec / np.sqrt(f), n)
    return pink / (np.abs(pink).max() + 1e-9)


def _engine(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / RATE
    rpm = 1 + 0.25 * np.sin(2 * np.pi * 0.15 * t + rng.uniform(0, 6)) + 0.08 * rng.standard_normal(n).cumsum() / np.sqrt(n)
    base = 32 * rpm
    phase = 2 * np.pi * np.cumsum(base) / RATE
    x = sum((0.9 / k) * np.sin(k * phase) for k in range(1, 7))
    rumble = np.convolve(rng.standard_normal(n), np.ones(80) / 80, mode="same")
    return x + 2.5 * rumble


def _beeper(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / RATE
    tone = np.tanh(4 * np.sin(2 * np.pi * 1100 * t))
    on = ((t % 1.0) < 0.5).astype(float)
    # The alarm comes and goes as trucks back in: on for 3-6 s, off for 2-5 s.
    gate = np.zeros(n)
    pos = int(rng.uniform(0, 2) * RATE)
    while pos < n:
        length = int(rng.uniform(3, 6) * RATE)
        gate[pos:pos + length] = 1
        pos += length + int(rng.uniform(2, 5) * RATE)
    return tone * on * gate


def _impacts(n: int, rng: np.random.Generator) -> np.ndarray:
    x = np.zeros(n)
    for _ in range(max(1, int(n / RATE / 2.5))):
        at = rng.integers(0, n)
        length = int(RATE * rng.uniform(0.15, 0.5))
        env = np.exp(-np.arange(length) / (RATE * rng.uniform(0.03, 0.1)))
        burst = rng.standard_normal(length) * env * rng.uniform(0.5, 1.0)
        end = min(n, at + length)
        x[at:end] += burst[: end - at]
    return x


def _babble(n: int, speech: list[np.ndarray], rng: np.random.Generator) -> np.ndarray:
    x = np.zeros(n)
    if not speech:
        return x
    for _ in range(4):  # four other people talking
        pos = int(rng.uniform(0, 1) * RATE)
        while pos < n:
            clip = speech[rng.integers(0, len(speech))][::-1] * rng.uniform(0.4, 1.0)
            end = min(n, pos + len(clip))
            x[pos:end] += clip[: end - pos]
            pos = end + int(rng.uniform(0.2, 1.2) * RATE)
    return x


def _norm(x: np.ndarray) -> np.ndarray:
    return x / (np.sqrt(np.mean(x ** 2)) + 1e-9)


def dock_noise(seconds: float, speech: list[np.ndarray] | None = None, seed: int = 7) -> np.ndarray:
    """Unit-RMS dock noise. Mix: engine and babble dominate, alarm and bangs on top."""
    rng = np.random.default_rng(seed)
    n = int(seconds * RATE)
    mix = _norm(_engine(n, rng))
    if speech:
        mix = mix + 0.9 * _norm(_babble(n, speech, rng))
    mix = mix + 0.6 * _norm(_beeper(n, rng)) + 0.7 * _norm(_impacts(n, rng)) + 0.5 * _norm(_pink(n, rng))
    return _norm(mix).astype(np.float32)


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x ** 2)) + 1e-12)


def active_rms(x: np.ndarray, thresh_db: float = -35) -> float:
    """RMS of the speech parts only (ignores pauses), as SNR is usually quoted."""
    win = RATE // 50
    frames = x[: len(x) // win * win].reshape(-1, win)
    e = np.sqrt((frames ** 2).mean(axis=1))
    keep = e > e.max() * 10 ** (thresh_db / 20)
    return float(np.sqrt((frames[keep] ** 2).mean())) if keep.any() else rms(x)


def mix_at_snr(speech: np.ndarray, noise: np.ndarray, snr_db: float | None, offset: int = 0) -> np.ndarray:
    """Place speech at `offset` samples into the noise bed, scaled so speech/noise = snr_db.
    snr_db None = no noise (clean). Output is peak-limited to avoid clipping."""
    out = np.zeros(len(noise), dtype=np.float32) if snr_db is None else noise.copy()
    if snr_db is not None:
        out *= active_rms(speech) / (rms(noise) * 10 ** (snr_db / 20))
    end = min(len(out), offset + len(speech))
    out[offset:end] += speech[: end - offset]
    peak = np.abs(out).max()
    return out / peak * 0.9 if peak > 0.9 else out


if __name__ == "__main__":
    # Export 3 minutes of dock noise to play from a speaker during the live demo.
    import sys
    from pathlib import Path

    from bench.voices import save_wav

    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "audio" / "dock-noise-3min.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    save_wav(out, dock_noise(180, seed=5) * 0.25)
    print(f"wrote {out}")
