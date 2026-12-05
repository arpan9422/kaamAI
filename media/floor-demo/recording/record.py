"""Record a real floor-phone conversation for the homepage film.

Starts the bench server (TEST database, fresh seed), signs in as the first floor employee,
speaks three cached Hinglish clips over a quiet mic, and saves every WebSocket event and
every byte of Gemini's spoken reply with timestamps."""

import asyncio
import json
import subprocess
import sys
import wave
from pathlib import Path

sys.path.insert(0, "D:/kaamAI/backend")

import httpx  # noqa: E402
import numpy as np  # noqa: E402

from bench import demo  # noqa: E402
from bench.run import API, start_server  # noqa: E402
from bench.voices import load_wav  # noqa: E402

OUT = Path(__file__).parent / "run"
OUT.mkdir(exist_ok=True)
CLIPS = Path("D:/kaamAI/backend/bench/audio/clean")


class Recorder(demo.Mic):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.chunks: list[tuple[float, bytes]] = []
        self.spoken: list[dict] = []

    async def _receive(self) -> None:
        async for msg in self.ws:
            if isinstance(msg, bytes):
                self.audio.append((self.now(), len(msg)))
                self.chunks.append((self.now(), msg))
            else:
                self.events.append((self.now(), json.loads(msg)))


async def main() -> None:
    audio = {k: load_wav(CLIPS / f"{k}.wav") for k in ("r_dispatch", "r_yes", "r_repeat")}
    bed = np.zeros(16000 * 240, dtype=np.float32)
    server = start_server("")
    try:
        from seed.seed import EMPLOYEES
        e = EMPLOYEES[0]
        token = httpx.post(f"{API}/api/auth/login", json={"store_code": "PUNE01", "login_id": e[3], "pin": e[4]},
                           timeout=10).json()["token"]
        async with Recorder(token, bed, None, 1) as r:
            for key in ("r_dispatch", "r_yes", "r_repeat"):
                s, t = await r.say(audio[key])
                r.spoken.append({"clip": key, "start": s, "end": t})
                print(key, "heard:", "".join(x["text"] for x in r.since(s, "transcript") if x["role"] == "user")[:90])
                print("   reply:", "".join(x["text"] for x in r.since(s, "transcript") if x["role"] == "agent")[:160])
                print("   tools:", [(x["tool"], (x.get("result") or {}).get("status") or (x.get("result") or {}).get("reason"))
                                    for x in r.since(s, "tool_result")])
            await asyncio.sleep(2)
        (OUT / "events.json").write_text(json.dumps(
            {"spoken": r.spoken, "events": [{"t": t, **ev} for t, ev in r.events]}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        # Reply audio laid out as a phone would play it: each chunk after the previous one ends.
        play = []
        until = 0.0
        for at, b in r.chunks:
            start = max(at, until)
            play.append({"t": start, "n": len(b)})
            until = start + len(b) / 48000
        (OUT / "reply_chunks.json").write_text(json.dumps(play), encoding="utf-8")
        with wave.open(str(OUT / "reply_raw.wav"), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
            w.writeframes(b"".join(b for _, b in r.chunks))
        print("saved", OUT)
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    asyncio.run(main())
