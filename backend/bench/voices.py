"""Test speech for the voice bench, spoken by Gemini Live in several voices.

No TTS model is enabled on this key, so the Live model reads each phrase out
word for word (its own output transcript is kept, so a bad take is visible).
Takes are cached as 16 kHz mono WAV under bench/audio/clean/."""

import asyncio
import json
import wave
from pathlib import Path

import numpy as np
from google import genai
from google.genai import types

from app.config import get_settings

HERE = Path(__file__).resolve().parent
CLEAN = HERE / "audio" / "clean"

READER = ("You are a text-to-speech engine for a test. When given text, say exactly that text, word for word, "
          "once, in a natural Indian speaking voice with the language's normal pronunciation. Do not add, "
          "translate, explain or answer anything.")


def resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    n = int(round(len(x) * dst / src))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def save_wav(path: Path, x: np.ndarray, rate: int = 16000) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def trim_silence(x: np.ndarray, rate: int = 16000, thresh: float = 0.01) -> np.ndarray:
    win = rate // 50
    energy = np.sqrt(np.convolve(x ** 2, np.ones(win) / win, mode="same"))
    idx = np.where(energy > thresh)[0]
    if len(idx) == 0:
        return x
    pad = rate // 10
    return x[max(0, idx[0] - pad): idx[-1] + pad]


async def speak(client: genai.Client, text: str, voice: str) -> tuple[np.ndarray, str]:
    cfg = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=READER,
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    chunks, said = [], ""
    async with client.aio.live.connect(model=get_settings().gemini_live_model, config=cfg) as live:
        await live.send_realtime_input(text=f"Say exactly: {text}")
        async for msg in live.receive():
            sc = msg.server_content
            if not sc:
                continue
            for part in (sc.model_turn.parts if sc.model_turn else []) or []:
                if part.inline_data and part.inline_data.data:
                    chunks.append(part.inline_data.data)
            if sc.output_transcription and sc.output_transcription.text:
                said += sc.output_transcription.text
            if sc.turn_complete:
                break
    pcm = np.frombuffer(b"".join(chunks), dtype=np.int16).astype(np.float32) / 32768
    return trim_silence(resample(pcm, 24000, 16000)), said.strip()


async def ensure(phrases: dict[str, tuple[str, str]], force: bool = False) -> dict[str, dict]:
    """phrases: id -> (text, voice). Returns id -> {path, text, said, seconds}."""
    CLEAN.mkdir(parents=True, exist_ok=True)
    index_file = CLEAN / "index.json"
    index = json.loads(index_file.read_text(encoding="utf-8")) if index_file.exists() else {}
    client = genai.Client(api_key=get_settings().gemini_api_key, http_options=types.HttpOptions(api_version="v1beta"))
    for pid, (text, voice) in phrases.items():
        path = CLEAN / f"{pid}.wav"
        if not force and path.exists() and index.get(pid, {}).get("text") == text:
            continue
        for attempt in range(3):
            try:
                audio, said = await speak(client, text, voice)
                break
            except Exception as e:  # noqa: BLE001 - transient Live errors: try again
                print(f"  {pid}: retry after {e}")
                await asyncio.sleep(2 + attempt * 3)
        else:
            raise RuntimeError(f"could not synthesize {pid}")
        save_wav(path, audio)
        index[pid] = {"text": text, "voice": voice, "said": said, "seconds": round(len(audio) / 16000, 2)}
        print(f"  {pid:<18} {index[pid]['seconds']:>5}s  {voice:<7} said: {said}")
        index_file.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return {pid: {**index[pid], "path": str(CLEAN / f"{pid}.wav")} for pid in phrases}
