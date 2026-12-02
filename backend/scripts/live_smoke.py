"""End-to-end check of the Gemini Live path using typed turns (no mic needed).

Start the API first, then:  python -m scripts.live_smoke
Plays the demo: dispatch order 4521 -> read-back -> "haan" -> committed.
"""

import asyncio
import json
import sys

import websockets

URL = "ws://localhost:8000/ws/voice?employee_id=1"
TURNS = ["Order 4521 ke 40 cartons Pune dispatch karo", "haan, kar do"]


async def run_turn(ws, wait_s: float = 25) -> list[dict]:
    events = []
    try:
        while True:
            msg = await asyncio.wait_for(ws.recv(), timeout=wait_s)
            if isinstance(msg, bytes):
                continue  # agent audio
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
                return events
    except TimeoutError:
        print("\n  (timed out waiting for turn_complete)")
        return events


async def main() -> None:
    async with websockets.connect(URL, max_size=None) as ws:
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
