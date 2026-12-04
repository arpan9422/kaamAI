"""Demo rehearsal: the 3-minute judging script, spoken in dock noise and checked.

    python -m bench.demo            # at 5 dB SNR (a loud dock), hands-free mic
    python -m bench.demo --snr 10

Each beat is real synthesized speech (Hindi / Hinglish / Marathi / English) mixed
with loading-dock noise and streamed through /ws/voice and Gemini Live, on a
bench server with the TEST database. Every beat states what must happen and is
checked against the tool results. Token usage per beat gives the cost of one
shipment. See DEMO.md for the script as presented."""

import argparse
import asyncio
import json
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import httpx
import numpy as np
import websockets

from bench.noise import RATE, dock_noise, mix_at_snr
from bench.run import API, CHUNK, PORT, RESULTS, start_server
from bench.voices import ensure, load_wav

PHRASES = {
    "r_dispatch": ("Order 4521 ke chaalis cartons Pune dispatch karo... nahi nahi, paintaalis cartons", "Puck"),
    "r_yes": ("Haan, dispatch kar do", "Puck"),
    "r_repeat": ("Order 4521 ke paintaalis cartons Pune bhejo", "Puck"),
    "r_big": ("Order 4522 ke bees bag basmati aur das tin sunflower tel Nashik bhejo", "Puck"),
    "r_yes2": ("Haan, manager ko bhej do", "Puck"),
    "s_stock": ("साखरेचा स्टॉक किती आहे?", "Kore"),
    "s_receive": ("तूर डाळ वीस बॅग आली, श्री ट्रेडर्स कडून, तीन हजार रुपये दराने", "Kore"),
    "a_cut": ("Bas bas, sirf aaj ka profit batao", "Fenrir"),
}


@dataclass
class Beat:
    name: str
    ok: bool = False
    detail: str = ""
    audio_ms: float | None = None
    usage: dict = field(default_factory=dict)


class Mic:
    """One worker's phone: an open /ws/voice session that can speak clips into dock noise."""

    def __init__(self, token: str, bed: np.ndarray, snr: float | None, seed: int, hold: bool = False):
        self.token, self.bed, self.snr, self.hold = token, bed, snr, hold
        self.rng = np.random.default_rng(seed)
        self.events: list[tuple[float, dict]] = []
        self.audio: list[tuple[float, int]] = []
        self.t0 = time.perf_counter()
        self.turn_starts: list[float] = []

    async def __aenter__(self):
        self.ws = await websockets.connect(f"ws://127.0.0.1:{PORT}/ws/voice?greet=false&token={self.token}",
                                           max_size=None, close_timeout=3)
        ready = json.loads(await asyncio.wait_for(self.ws.recv(), 30))
        assert ready["type"] == "ready", ready
        self.rx = asyncio.create_task(self._receive())
        return self

    async def __aexit__(self, *exc):
        await asyncio.sleep(1.0)  # let the last reply's events arrive
        self.rx.cancel()
        TRACES.extend(self.traces())
        try:
            await self.ws.send(json.dumps({"type": "stop"}))
            await self.ws.close()
        except Exception:  # noqa: BLE001
            pass

    def now(self) -> float:
        return time.perf_counter() - self.t0

    async def _receive(self) -> None:
        async for msg in self.ws:
            if isinstance(msg, bytes):
                self.audio.append((self.now(), len(msg)))
            else:
                self.events.append((self.now(), json.loads(msg)))

    def since(self, t: float, kind: str | None = None) -> list[dict]:
        return [e for at, e in self.events if at >= t and (kind is None or e["type"] == kind)]

    async def wait(self, pred, t: float, timeout: float) -> bool:
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if any(pred(e) for e in self.since(t)):
                return True
            await asyncio.sleep(0.05)
        return False

    async def say(self, clip: np.ndarray, *, then_wait: float = 12, inject_into_reply: bool = False) -> tuple[float, float]:
        """Stream noise + speech + noise in real time until the agent's reply turn completes.
        Returns (speech_start, speech_end) on this mic's clock."""
        # A worker waits for the phone to finish speaking before talking again; the open mic
        # streams dock noise meanwhile. Reply audio is 24 kHz 16-bit mono (48,000 bytes a second).
        play_until = 0.0
        for at, size in self.audio:
            play_until = max(play_until, at) + size / 48000
        lead = 0.6 if inject_into_reply else max(0.6, play_until - self.now() + 0.6)
        n_tail = int(then_wait * RATE)
        n = int(lead * RATE) + len(clip) + n_tail
        start = int(self.rng.integers(0, len(self.bed) - n))
        mic = mix_at_snr(clip, self.bed[start:start + n], self.snr, offset=int(lead * RATE))
        pcm = (mic * 32767).astype(np.int16)
        t_start = self.now()
        self.turn_starts.append(t_start)
        speech_start, speech_end = t_start + lead, t_start + lead + len(clip) / RATE
        sent_end = False
        for i in range(0, len(pcm), CHUNK):
            wait = self.t0 + t_start + i / RATE - time.perf_counter()
            if wait > 0:
                await asyncio.sleep(wait)
            at = i / RATE
            if not self.hold:
                await self.ws.send(pcm[i:i + CHUNK].tobytes())
            elif lead - 0.2 <= at <= lead + len(clip) / RATE + 0.25:
                # Push-to-talk: audio only while the button is held, just around the speech.
                await self.ws.send(pcm[i:i + CHUNK].tobytes())
            elif at > lead and not sent_end:
                await self.ws.send(json.dumps({"type": "audio_end"}))
                sent_end = True
            if self.now() > speech_end + 0.3 and any(
                    e["type"] == "turn_complete" for e in self.since(speech_end)) and any(
                    e["type"] in ("tool_result",) or (e["type"] == "transcript" and e["role"] == "agent")
                    for e in self.since(speech_end - 0.5)):
                break
        return speech_start, speech_end

    def traces(self) -> list[dict]:
        """What was heard, said and called between one utterance and the next."""
        out = []
        bounds = self.turn_starts + [float("inf")]
        for a, b in zip(bounds, bounds[1:]):
            ev = [e for at, e in self.events if a <= at < b]
            out.append({
                "heard": "".join(e["text"] for e in ev if e["type"] == "transcript" and e["role"] == "user"),
                "reply": "".join(e["text"] for e in ev if e["type"] == "transcript" and e["role"] == "agent"),
                "tools": [{"tool": e["tool"], "result": e.get("result")} for e in ev if e["type"] == "tool_result"],
                "events": sorted({e["type"] for e in ev}),
            })
        return out

    def first_audio_ms(self, after: float) -> float | None:
        ts = [t for t, _ in self.audio if t > after]
        return round((ts[0] - after) * 1000) if ts else None

    def usage(self, t0: float, t1: float | None = None) -> dict:
        out: dict = {}
        for at, e in self.events:
            if e["type"] == "usage" and at >= t0 and (t1 is None or at < t1):
                for k, v in e.items():
                    if k != "type":
                        out[k] = out.get(k, 0) + v
        return out


TRACES: list[dict] = []


def tool_results(events: list[dict], name: str) -> list[dict]:
    return [e["result"] for e in events if e["type"] == "tool_result" and e["tool"] == name]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["free", "hold"], default="free",
                    help="floor phones hands-free or push-to-talk (the manager's barge-in stays hands-free)")
    ap.add_argument("--snr", type=lambda v: None if v == "quiet" else float(v), default=5.0,
                    help='dock noise level in dB, or "quiet" for none')
    args = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    clips = await ensure(PHRASES)
    audio = {k: load_wav(Path(v["path"])) for k, v in clips.items()}
    bed = dock_noise(240, speech=list(audio.values()), seed=23)
    noise = ("no noise" if args.snr is None else f"dock noise at {args.snr:g} dB SNR") + (
        ", push-to-talk" if args.mode == "hold" else ", hands-free")
    print(f"Starting bench server (test database), {noise}…")
    server = start_server("")
    beats: list[Beat] = []

    def record(b: Beat) -> None:
        beats.append(b)
        print(f"  {'PASS' if b.ok else 'FAIL'}  {b.name:<44} {b.detail}"
              + (f"  (reply audio {b.audio_ms} ms)" if b.audio_ms is not None else ""))

    try:
        from seed.seed import EMPLOYEES

        def token(i: int) -> str:
            e = EMPLOYEES[i]
            return httpx.post(f"{API}/api/auth/login", json={"store_code": "PUNE01", "login_id": e[3], "pin": e[4]}, timeout=10).json()["token"]
        ramesh, sunita, anil = token(0), token(1), token(2)

        async with Mic(ramesh, bed, args.snr, 1, hold=args.mode == "hold") as r:
            # Beat 1: Hinglish dispatch with a mid-sentence correction.
            s0, e0 = await r.say(audio["r_dispatch"])
            res = tool_results(r.since(s0), "create_shipment")
            drafted = [x for x in res if x.get("status") == "needs_confirmation"]
            ok = bool(drafted) and "45 carton" in drafted[-1].get("read_back", "")
            record(Beat("1. Dispatch with correction (40 -> 45)", ok, drafted[-1]["read_back"] if drafted else str(res)[:120],
                        r.first_audio_ms(e0), r.usage(s0)))
            shipment_usage_from = s0

            # Beat 2: spoken yes commits it.
            s1, e1 = await r.say(audio["r_yes"])
            done = [x for x in tool_results(r.since(s1), "confirm_action") if x.get("status") == "committed"]
            record(Beat("2. 'Haan, dispatch kar do' saves it", bool(done), done[0].get("message", "") if done else "not committed",
                        r.first_audio_ms(e1), r.usage(s1)))
            shipment_usage = r.usage(shipment_usage_from)

            # Beat 3: the same dispatch again is blocked as a duplicate.
            s2, e2 = await r.say(audio["r_repeat"])
            blocked = [x for x in tool_results(r.since(s2), "create_shipment") if x.get("reason") == "duplicate"]
            record(Beat("3. Repeat is blocked as a duplicate", bool(blocked), blocked[0]["error"] if blocked else
                        str(tool_results(r.since(s2), "create_shipment"))[:140], r.first_audio_ms(e2), r.usage(s2)))

            # Beat 4: a big dispatch needs the manager.
            s3, e3 = await r.say(audio["r_big"])
            big = [x for x in tool_results(r.since(s3), "create_shipment") if x.get("needs_manager_approval")]
            record(Beat("4. Rs 61,500 dispatch flagged for approval", bool(big),
                        big[0]["needs_manager_approval"] if big else str(tool_results(r.since(s3), "create_shipment"))[:140],
                        r.first_audio_ms(e3), r.usage(s3)))
            s4, e4 = await r.say(audio["r_yes2"])
            sent = [x for x in tool_results(r.since(s4), "confirm_action") if x.get("status") == "sent_for_approval"]
            record(Beat("5. Yes sends it to the manager", bool(sent), "approval " + str(sent[0].get("approval_id")) if sent else "not sent",
                        r.first_audio_ms(e4), r.usage(s4)))

            # Beat 6: Anil approves on the desk; Ramesh's phone tells him.
            t_tap = r.now()
            h = {"Authorization": f"Bearer {anil}"}
            pending = httpx.get(f"{API}/api/approvals", headers=h, timeout=10).json()
            task = next((a for a in pending if a.get("status") == "pending"), None)
            if task:
                httpx.post(f"{API}/api/approvals/{task['id']}/decision", headers=h, json={"approve": True}, timeout=20)
            told = await r.wait(lambda e: e["type"] == "transcript" and e["role"] == "agent", t_tap, 15)
            spoken = "".join(e["text"] for e in r.since(t_tap, "transcript") if e["role"] == "agent")
            record(Beat("6. Manager approves; floor phone says so", bool(task) and told, spoken[:120], r.first_audio_ms(t_tap)))

        async with Mic(sunita, bed, args.snr, 2, hold=args.mode == "hold") as s:
            t, e = await s.say(audio["s_stock"])
            found = [x for x in tool_results(s.since(t), "check_stock") if (x.get("product") or {}).get("sku") == "SUGAR-50"]
            record(Beat("7. Marathi stock question", bool(found), f"{found[0]['available_total']} bags" if found else "no", s.first_audio_ms(e), s.usage(t)))
            t, e = await s.say(audio["s_receive"])
            rec = tool_results(s.since(t), "receive_stock")
            flagged = [x for x in rec if x.get("needs_manager_approval")]
            record(Beat("8. Marathi goods-in, costlier than last time", bool(flagged),
                        (flagged[0].get("read_back", "") + " | " + flagged[0]["needs_manager_approval"])[:160] if flagged else str(rec)[:160],
                        s.first_audio_ms(e), s.usage(t)))

        async with Mic(anil, bed, args.snr, 3) as a:
            # Beat 9: manager asks for a long summary, then cuts in.
            t_q = a.now()
            a.turn_starts.append(t_q)
            await a.ws.send(json.dumps({"type": "text", "text": "Aaj ka poora summary detail mein batao, sab kuch"}))
            while not a.audio and a.now() < t_q + 15:
                await asyncio.sleep(0.05)
            await asyncio.sleep(2.0)  # let the reply play for a moment
            t_cut, e_cut = await a.say(audio["a_cut"], inject_into_reply=True)
            stops = [at for at, ev in a.events if at >= t_cut and ev["type"] in ("vad", "interrupted")
                     and ev.get("state", "start") == "start"]
            await a.wait(lambda e: e["type"] == "tool_result" and e["tool"] == "get_profit", t_cut, 15)
            profit = tool_results(a.since(t_cut), "get_profit")
            stop_ms = round((stops[0] - t_cut) * 1000) if stops else None
            record(Beat("9. Manager barges in; reply stops, answers profit", bool(stops) and bool(profit),
                        f"reply stopped {stop_ms} ms after Anil started talking; get_profit called={bool(profit)}",
                        a.first_audio_ms(e_cut), a.usage(t_q)))
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()

    passed = sum(b.ok for b in beats)
    print(f"\n{passed}/{len(beats)} beats passed with {noise}.")
    print("Tokens for one shipment (request with correction + read-back + yes + saved):", shipment_usage)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (RESULTS / f"demo-{stamp}.json").write_text(json.dumps(
        {"snr": args.snr, "mode": args.mode, "beats": [b.__dict__ for b in beats], "shipment_usage": shipment_usage, "traces": TRACES},
        ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
