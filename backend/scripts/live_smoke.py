"""End-to-end check of the Gemini Live path using typed turns (no mic needed).

Start the API first, then:  python -m scripts.live_smoke
Plays the demo: dispatch order 4521 -> read-back -> "haan" -> committed.
"""

import asyncio
import json
import sys
import time

import websockets

API = "http://localhost:8000"


def sign_in() -> str:
    """Sign in as the first demo employee from the seed (simple-mode PIN login)."""
    import httpx

    from seed.seed import EMPLOYEES

    _, _, _, login_id, pin, _ = EMPLOYEES[0]
    r = httpx.post(f"{API}/api/auth/login", json={"store_code": "PUNE01", "login_id": login_id, "pin": pin}, timeout=10)
    r.raise_for_status()
    return r.json()["token"]
TURNS = ["Order 4521 ke 40 cartons Pune dispatch karo", "haan, kar do"]


async def run_turn(ws, wait_s: float = 25) -> list[dict]:
    events = []
    started = time.monotonic()
    audio_at: list[float] = []
    audio_bytes = 0
    try:
        while True:
            msg = await asyncio.wait_for(ws.recv(), timeout=wait_s)
            if isinstance(msg, bytes):  # agent audio, 24 kHz 16-bit mono
                audio_at.append(time.monotonic())
                audio_bytes += len(msg)
                continue
            ev = json.loads(msg)
            events.append(ev)
            if ev["type"] == "transcript" and ev["role"] == "agent":
                print(ev["text"], end="", flush=True)
            elif ev["type"] in ("tool_call", "tool_result", "pending_action", "error"):
                print(f"\n  [{ev['type']}] {json.dumps({k: v for k, v in ev.items() if k != 'type'}, ensure_ascii=False)[:300]}")
            if ev["type"] == "error":
                sys.exit(1)
            if ev["type"] == "turn_complete":
                print()
                if audio_at:
                    spoken_s = audio_bytes / 48000
                    arrival_s = audio_at[-1] - audio_at[0]
                    print(f"  [streaming] first audio {ev.get('first_audio_ms', '?')} ms after input, "
                          f"{len(audio_at)} chunks over {arrival_s:.1f}s for {spoken_s:.1f}s of speech; "
                          f"first chunk at +{(audio_at[0] - started):.1f}s, turn done at +{time.monotonic() - started:.1f}s; "
                          f"{ev.get('input_transcript_chunks', 0)} input transcript chunks")
                return events
    except TimeoutError:
        print("\n  (timed out waiting for turn_complete)")
        return events


async def main() -> None:
    url = f"ws://localhost:8000/ws/voice?token={sign_in()}"
    async with websockets.connect(url, max_size=None) as ws:
        ready = json.loads(await ws.recv())
        print("ready:", ready)
        print("agent: ", end="")
        await run_turn(ws)  # greeting
        committed = False
        for text in TURNS:
            print(f"\nuser: {text}\nagent: ", end="")
            await ws.send(json.dumps({"type": "text", "text": text}))
            for ev in await run_turn(ws):
                if ev["type"] == "tool_result" and ev["result"].get("status") == "committed":
                    committed = True
        await ws.send(json.dumps({"type": "stop"}))
    print("\nRESULT:", "PASS - shipment committed" if committed else "FAIL - nothing committed")
    sys.exit(0 if committed else 1)


if __name__ == "__main__":
    asyncio.run(main())
