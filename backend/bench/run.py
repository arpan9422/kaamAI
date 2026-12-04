"""Voice bench: multilingual commands and barge-in under loading-dock noise.

    python -m bench.run                 # full run (about 20 minutes, real-time audio)
    python -m bench.run --quick         # 1 language per kind, fewer noise levels
    python -m bench.run --sensitivity low --only barge   # compare Gemini start-of-speech sensitivity

Starts its own API on port 8001 against the TEST database (kaamai_test), so your
real data is never touched. Speech is streamed in 40 ms chunks at real time,
exactly like the browser does, through /ws/voice and Gemini Live.

Measured per run (times from the end of the worker's speech):
  heard     first transcript of the worker's words
  tool      first tool call (Gemini understood the request)
  audio     first reply audio (what the worker perceives as response time)
  correct   right tool with the right order / product / amount
Barge-in: time from the worker starting to talk over a reply to the phone going
quiet, and false triggers from noise (and speaker echo) alone."""

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import httpx
import numpy as np
import websockets

from bench.noise import RATE, active_rms, dock_noise, mix_at_snr, rms
from bench.voices import load_wav, resample, ensure

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
RESULTS = HERE / "results"
PORT = 8001
API = f"http://127.0.0.1:{PORT}"
CHUNK = 640  # 40 ms at 16 kHz, same as the browser's recorder


# ---------------------------------------------------------------- what we test

@dataclass
class Case:
    id: str
    lang: str
    text: str
    voice: str
    kind: str          # dispatch | stock | payment
    expect: dict


CASES = [
    Case("hinglish_dispatch", "Hinglish", "Order 4521 ke chaalis cartons Pune dispatch karo", "Puck", "dispatch", {"order": "4521", "qty": 40}),
    Case("hindi_dispatch", "Hindi", "ऑर्डर पैंतालीस इक्कीस के चालीस कार्टन पुणे भेज दो", "Charon", "dispatch", {"order": "4521", "qty": 40}),
    Case("marathi_dispatch", "Marathi", "ऑर्डर पंचेचाळीस एकवीस चे चाळीस कार्टन पुण्याला पाठवा", "Kore", "dispatch", {"order": "4521", "qty": 40}),
    Case("english_dispatch", "English", "Dispatch forty cartons of order forty five twenty one to Pune", "Fenrir", "dispatch", {"order": "4521", "qty": 40}),
    Case("hindi_stock", "Hindi", "चावल का स्टॉक कितना बचा है?", "Aoede", "stock", {"sku": "RICE-BAS-25"}),
    Case("marathi_stock", "Marathi", "साखरेचा स्टॉक किती आहे?", "Orus", "stock", {"sku": "SUGAR-50"}),
    Case("hinglish_payment", "Hinglish", "Sharma Traders se paanch hazaar rupaye cash payment aaya hai", "Leda", "payment", {"party": "Sharma Traders", "amount": 5000}),
    Case("marathi_payment", "Marathi", "पाटील किराणा कडून दहा हजार रुपये रोख मिळाले", "Charon", "payment", {"party": "Patil Kirana Stores", "amount": 10000}),
]

BARGE = [
    ("barge_hinglish", "Hinglish", "Ruko ruko, band karo", "Puck"),
    ("barge_marathi", "Marathi", "थांबा थांबा, पुरे झालं", "Kore"),
    ("barge_english", "English", "Stop, stop. That's enough.", "Fenrir"),
]
LONG_QUESTION = "Saare products ka stock ek ek karke naam aur quantity ke saath batao, koi bhi mat chhodna."

SNRS: list[float | None] = [None, 20, 10, 5, 0]   # None = quiet room


def snr_label(snr: float | None) -> str:
    return "quiet" if snr is None else f"{snr:g} dB"


# ---------------------------------------------------------------- server

def bench_env(sensitivity: str) -> dict:
    return {**os.environ,
            "DATABASE_URL": "postgresql+asyncpg://kaam:kaam@localhost:5433/kaamai_test",
            "REDIS_URL": "redis://localhost:6380/14",
            "STRICT_CONFIRM": "true",
            "VOICE_START_SENSITIVITY": sensitivity,
            "PYTHONIOENCODING": "utf-8"}


def start_server(sensitivity: str) -> subprocess.Popen:
    env = bench_env(sensitivity)
    py = sys.executable
    subprocess.run([py, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True, capture_output=True)
    subprocess.run([py, "-c", "import asyncio; from seed.seed import seed; asyncio.run(seed(history=False, sops=False))"],
                   cwd=BACKEND, env=env, check=True, capture_output=True)
    log = open(RESULTS / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([py, "-m", "uvicorn", "app.main:app", "--port", str(PORT)], cwd=BACKEND, env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            if httpx.get(f"{API}/api/health", timeout=1).status_code == 200:
                return proc
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    proc.kill()
    raise RuntimeError("bench server did not start; see bench/results/server.log")


def sign_in(role: str = "employee") -> str:
    from seed.seed import EMPLOYEES

    who = next(e for e in EMPLOYEES if e[1] == role)
    r = httpx.post(f"{API}/api/auth/login", json={"store_code": "PUNE01", "login_id": who[3], "pin": who[4]}, timeout=10)
    r.raise_for_status()
    return r.json()["token"]


# ---------------------------------------------------------------- one recognition run

@dataclass
class Run:
    case: str
    lang: str
    kind: str
    snr: str
    mode: str
    correct: bool = False
    reason: str = ""
    heard: str = ""
    reply: str = ""
    tools: list = field(default_factory=list)
    heard_ms: float | None = None
    tool_ms: float | None = None
    audio_ms: float | None = None
    done_ms: float | None = None
    tool_exec_ms: list = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    reply_audio_s: float = 0
    reply_arrival_s: float = 0
    vad_starts: int = 0
    error: str | None = None


def judge(case: Case, tools: list[dict]) -> tuple[bool, str]:
    want = case.expect
    for t in tools:
        name, args, res = t["tool"], t.get("args") or {}, t.get("result") or {}
        if case.kind == "dispatch" and name == "create_shipment":
            qty = sum(int(i.get("quantity", 0)) for i in args.get("items") or [])
            if str(args.get("order_ref", "")).strip() != want["order"]:
                return False, f"heard order {args.get('order_ref')}"
            if qty != want["qty"]:
                return False, f"heard quantity {qty}"
            return True, res.get("status", "")
        if case.kind == "stock" and name == "check_stock":
            sku = (res.get("product") or {}).get("sku")
            return (sku == want["sku"]), f"found {sku or res.get('status')}"
        if case.kind == "payment" and name == "record_payment":
            amount = float(args.get("amount") or 0)
            party_ok = want["party"] in json.dumps(res, ensure_ascii=False)
            if amount != want["amount"]:
                return False, f"heard amount {amount:g}"
            return party_ok, "ok" if party_ok else f"party {res.get('party') or res.get('question') or res.get('error')}"
    if tools:
        return False, "called " + ", ".join(t["tool"] for t in tools)
    return False, "no tool call"


async def run_case(token: str, case: Case, speech: np.ndarray, bed: np.ndarray, snr: float | None,
                   mode: str, seed: int) -> Run:
    run = Run(case.id, case.lang, case.kind, snr_label(snr), mode)
    lead, tail = 1.0, 9.0
    dur = len(speech) / RATE
    n = int((lead + dur + tail) * RATE)
    start = (seed * 7919) % max(1, len(bed) - n)
    mic = mix_at_snr(speech, bed[start:start + n], snr, offset=int(lead * RATE))
    pcm = (mic * 32767).astype(np.int16)
    speech_end = lead + dur
    url = f"ws://127.0.0.1:{PORT}/ws/voice?greet=false&token={token}"
    got: list[tuple[float, dict]] = []
    audio_at: list[float] = []
    audio_bytes = 0
    done = asyncio.Event()
    t0 = 0.0

    async with websockets.connect(url, max_size=None, close_timeout=3) as ws:
        ready = json.loads(await asyncio.wait_for(ws.recv(), 30))
        if ready.get("type") != "ready":
            run.error = str(ready)
            return run

        async def receive() -> None:
            nonlocal audio_bytes
            async for msg in ws:
                t = time.perf_counter() - t0
                if isinstance(msg, bytes):
                    if t > speech_end - 0.5:
                        audio_at.append(t)
                        audio_bytes += len(msg)
                    continue
                ev = json.loads(msg)
                got.append((t, ev))
                if ev["type"] == "turn_complete" and t > speech_end and any(
                        e["type"] in ("tool_result", "transcript") and e.get("role", "agent") == "agent"
                        and tt > speech_end - 1 for tt, e in got):
                    done.set()
                if ev["type"] == "error":
                    run.error = ev.get("error")
                    done.set()

        rx = asyncio.create_task(receive())
        t0 = time.perf_counter()
        sent_end = False
        for i in range(0, len(pcm), CHUNK):
            at = i / RATE
            wait = t0 + at - time.perf_counter()
            if wait > 0:
                await asyncio.sleep(wait)
            if done.is_set():
                break
            if mode == "hold":
                # Push-to-talk: audio only while the button is held (just around the speech).
                if lead - 0.2 <= at <= speech_end + 0.25:
                    await ws.send(pcm[i:i + CHUNK].tobytes())
                elif at > speech_end + 0.25 and not sent_end:
                    await ws.send(json.dumps({"type": "audio_end"}))
                    sent_end = True
            else:
                await ws.send(pcm[i:i + CHUNK].tobytes())
        try:
            await asyncio.wait_for(done.wait(), timeout=max(0.1, speech_end + 12 - (time.perf_counter() - t0)))
        except TimeoutError:
            pass
        # Gemini reports token usage just after the turn: give it a moment to land.
        for _ in range(30):
            if any(e["type"] == "usage" for _, e in got):
                break
            await asyncio.sleep(0.1)
        await ws.send(json.dumps({"type": "stop"}))
        rx.cancel()

    def first(pred) -> float | None:
        ts = [t for t, e in got if pred(e) and t > lead]
        return round((ts[0] - speech_end) * 1000) if ts else None

    run.heard = "".join(e["text"] for t, e in got if e["type"] == "transcript" and e["role"] == "user")
    run.reply = "".join(e["text"] for t, e in got if e["type"] == "transcript" and e["role"] == "agent")
    results = [e for t, e in got if e["type"] == "tool_result"]
    run.tools = [{"tool": e["tool"], "args": e.get("args"), "result": {k: v for k, v in (e.get("result") or {}).items()
                                                                       if k in ("status", "product", "party", "error", "question", "reason", "read_back")}}
                 for e in results]
    run.tool_exec_ms = [e.get("ms") for e in results if e.get("ms") is not None]
    run.heard_ms = first(lambda e: e["type"] == "transcript" and e["role"] == "user")
    run.tool_ms = first(lambda e: e["type"] == "tool_call")
    run.audio_ms = round((audio_at[0] - speech_end) * 1000) if audio_at else None
    run.done_ms = first(lambda e: e["type"] == "turn_complete")
    run.vad_starts = sum(1 for t, e in got if e["type"] == "vad" and e["state"] == "start")
    run.reply_audio_s = round(audio_bytes / 48000, 2)
    run.reply_arrival_s = round(audio_at[-1] - audio_at[0], 2) if len(audio_at) > 1 else 0
    for t, e in got:
        if e["type"] == "usage":
            for k, v in e.items():
                if k != "type" and isinstance(v, (int, float)):
                    run.usage[k] = run.usage.get(k, 0) + v
    run.correct, run.reason = judge(case, [{"tool": e["tool"], "args": e.get("args"), "result": e.get("result")} for e in results])
    return run


# ---------------------------------------------------------------- barge-in

@dataclass
class Barge:
    trial: str
    lang: str
    snr: str
    echo: bool
    playing_when_spoken: bool | None = None
    stopped: bool = False
    stop_ms: float | None = None          # speech onset -> phone goes quiet (first vad start / interrupted)
    via: str = ""
    false_triggers: int = 0
    reply_audio_s: float = 0
    reply_arrival_s: float = 0
    heard: str = ""
    error: str | None = None
    reason: str = ""


async def run_barge(token: str, phrase: tuple | None, speech: np.ndarray | None, bed: np.ndarray, snr: float | None,
                    level: float, echo: bool, seed: int) -> Barge:
    """Ask for a long answer, keep the mic open in dock noise, and (optionally) talk over the reply
    2 s after it starts playing. Playback is simulated in real time from the audio received."""
    b = Barge(phrase[0] if phrase else "noise only", phrase[1] if phrase else "-", snr_label(snr), echo)
    seconds = 30.0
    n = int(seconds * RATE)
    start = (seed * 104729) % max(1, len(bed) - n)
    noise = np.zeros(n, np.float32) if snr is None else bed[start:start + n] * (level / (rms(bed[start:start + n]) * 10 ** (snr / 20)))
    url = f"ws://127.0.0.1:{PORT}/ws/voice?greet=false&token={token}"
    play = np.zeros(int(60 * RATE), np.float32)   # what the phone's speaker plays, on the stream clock
    play_start: float | None = None
    play_len = 0
    stops: list[tuple[float, str]] = []
    received_end = 0.0
    first_audio = None
    t0 = 0.0

    async with websockets.connect(url, max_size=None, close_timeout=3) as ws:
        ready = json.loads(await asyncio.wait_for(ws.recv(), 30))
        if ready.get("type") != "ready":
            b.error = str(ready)
            return b

        async def receive() -> None:
            nonlocal play_start, play_len, received_end, first_audio
            async for msg in ws:
                t = time.perf_counter() - t0
                if isinstance(msg, bytes):
                    pcm = np.frombuffer(msg, dtype=np.int16).astype(np.float32) / 32768
                    pcm16 = resample(pcm, 24000, 16000)
                    if play_start is None:
                        play_start, first_audio = t, t
                    at = max(int((play_start) * RATE) + play_len, int(t * RATE))
                    if at + len(pcm16) < len(play):
                        play[at:at + len(pcm16)] = pcm16
                    play_len = at + len(pcm16) - int(play_start * RATE)
                    received_end = t
                    b.reply_audio_s += len(pcm16) / RATE
                    continue
                ev = json.loads(msg)
                if ev["type"] == "vad" and ev.get("state") == "start":
                    stops.append((t, "vad"))
                elif ev["type"] == "interrupted":
                    stops.append((t, "interrupted"))
                elif ev["type"] == "transcript" and ev["role"] == "user":
                    b.heard += ev["text"]
                elif ev["type"] == "error":
                    b.error = ev.get("error")

        rx = asyncio.create_task(receive())
        t0 = time.perf_counter()
        await ws.send(json.dumps({"type": "text", "text": LONG_QUESTION}))
        inject_at: float | None = None
        for i in range(0, n, CHUNK):
            at = i / RATE
            wait = t0 + at - time.perf_counter()
            if wait > 0:
                await asyncio.sleep(wait)
            chunk = noise[i:i + CHUNK].copy()
            if echo and play_start is not None:
                # Residual speaker echo after the browser's echo cancellation (about -20 dB).
                chunk += 0.1 * play[i:i + CHUNK][: len(chunk)]
            if phrase is not None and play_start is not None and inject_at is None and at >= play_start + 2.0:
                inject_at = at
            if inject_at is not None:
                k = i - int(inject_at * RATE)
                if 0 <= k < len(speech):
                    seg = speech[k:k + CHUNK]
                    chunk[: len(seg)] += seg
            if play_start is not None and at > play_start + 9:
                break
            await ws.send((np.clip(chunk, -1, 1) * 32767).astype(np.int16).tobytes())
        await asyncio.sleep(1.0)
        await ws.send(json.dumps({"type": "stop"}))
        rx.cancel()

    b.reply_audio_s = round(b.reply_audio_s, 2)
    b.reply_arrival_s = round(received_end - first_audio, 2) if first_audio is not None else 0
    if first_audio is None:
        b.error = b.error or "no reply audio"
        return b
    playing_until = play_start + play_len / RATE
    if phrase is None:
        b.false_triggers = sum(1 for t, _ in stops if play_start < t < playing_until)
        return b
    b.playing_when_spoken = inject_at is not None and inject_at < playing_until
    after = [(t, via) for t, via in stops if inject_at is not None and t >= inject_at]
    before = [(t, via) for t, via in stops if inject_at is not None and play_start < t < inject_at]
    b.false_triggers = len(before)
    if after:
        b.stopped, b.stop_ms, b.via = True, round((after[0][0] - inject_at) * 1000), after[0][1]
    return b


# ---------------------------------------------------------------- report

def pct(xs: list[float], p: float) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo))


def summarize(runs: list[Run], barges: list[Barge], meta: dict) -> str:
    out = [f"# Voice bench: {meta['started']}", "",
           f"Model {meta['model']}, start-of-speech sensitivity: {meta['sensitivity'] or 'model default'}. "
           f"{len(runs)} command runs, {len(barges)} barge-in trials. Times are from the end of the worker's speech.", ""]
    failed = [r for r in runs if service_failed(r)]
    runs = [r for r in runs if not service_failed(r)]
    barges = [b for b in barges if not b.error]
    if failed:
        out += [f"{len(failed)} run(s) could not reach Gemini after 3 tries and are left out of the scores.", ""]
    if runs:
        out += ["## Commands understood (right tool + right order/product/amount)", "",
                "| Noise | Mode | " + " | ".join(sorted({r.lang for r in runs})) + " | All | Reply audio p50 / p95 |",
                "|---|---|" + "---|" * len({r.lang for r in runs}) + "---|---|"]
        for (snr, mode) in sorted({(r.snr, r.mode) for r in runs}, key=lambda k: (k[1], ["quiet", "20 dB", "10 dB", "5 dB", "0 dB"].index(k[0]))):
            sel = [r for r in runs if r.snr == snr and r.mode == mode]
            cells = []
            for lang in sorted({r.lang for r in runs}):
                ls = [r for r in sel if r.lang == lang]
                cells.append(f"{sum(r.correct for r in ls)}/{len(ls)}" if ls else "-")
            lat = [r.audio_ms for r in sel if r.correct]
            out.append(f"| {snr} | {'hands-free' if mode == 'free' else 'push-to-talk'} | " + " | ".join(cells)
                       + f" | **{sum(r.correct for r in sel)}/{len(sel)}** | {pct(lat, .5)} / {pct(lat, .95)} ms |")
        ok = [r for r in runs if r.correct]
        out += ["", "## Latency (correct runs)", "",
                "| Stage | p50 | p95 |", "|---|---|---|",
                f"| Worker's words transcribed | {pct([r.heard_ms for r in ok], .5)} ms | {pct([r.heard_ms for r in ok], .95)} ms |",
                f"| Tool called (request understood) | {pct([r.tool_ms for r in ok], .5)} ms | {pct([r.tool_ms for r in ok], .95)} ms |",
                f"| Tool ran (our server + Postgres) | {pct([x for r in ok for x in r.tool_exec_ms], .5)} ms | {pct([x for r in ok for x in r.tool_exec_ms], .95)} ms |",
                f"| **First reply audio** | **{pct([r.audio_ms for r in ok], .5)} ms** | **{pct([r.audio_ms for r in ok], .95)} ms** |",
                f"| Reply finished generating | {pct([r.done_ms for r in ok], .5)} ms | {pct([r.done_ms for r in ok], .95)} ms |"]
        for mode in ("free", "hold"):
            sel = [r.audio_ms for r in ok if r.mode == mode]
            if sel:
                out.append(f"| First reply audio, {'hands-free' if mode == 'free' else 'push-to-talk'} only | {pct(sel, .5)} ms | {pct(sel, .95)} ms |")
        speech = [r for r in ok if r.reply_audio_s > 0 and r.reply_arrival_s > 0]
        if speech:
            out.append(f"\nReply audio arrives {statistics.median(r.reply_audio_s / r.reply_arrival_s for r in speech):.1f}x faster than it plays "
                       "(median), so it streams ahead of playback.")
        bad = [r for r in runs if not r.correct]
        if bad:
            out += ["", "## Misses", "", "| Case | Noise | Mode | Why | Heard |", "|---|---|---|---|---|"]
            out += [f"| {r.case} | {r.snr} | {r.mode} | {r.error or r.reason} | {r.heard.strip()[:80]} |" for r in bad]
    if barges:
        out += ["", "## Barge-in (talking over a long reply)", "",
                "| Trial | Noise | Echo | Still playing | Stopped | Speech start to silence | Via | False stops before |",
                "|---|---|---|---|---|---|---|---|"]
        for b in barges:
            out.append(f"| {b.trial} | {b.snr} | {'yes' if b.echo else 'no'} | {'' if b.playing_when_spoken is None else ('yes' if b.playing_when_spoken else 'no')} | "
                       f"{'yes' if b.stopped else ('-' if b.trial == 'noise only' else 'NO')} | {'' if b.stop_ms is None else f'{b.stop_ms} ms'} | {b.via} | {b.false_triggers} |"
                       + (f" error: {b.error}" if b.error else ""))
    return "\n".join(out) + "\n"


def service_failed(r) -> bool:
    """Gemini itself failed (no session, or no reply at all): not a recognition result."""
    if r.error:
        return True
    return isinstance(r, Run) and not r.tools and not r.reply and r.audio_ms is None


async def with_retries(make, on_error, tries: int = 3):
    r = None
    for attempt in range(tries):
        try:
            r = await asyncio.wait_for(make(), 90)
        except Exception as e:  # noqa: BLE001
            r = on_error(e)
        if not service_failed(r):
            return r
        await asyncio.sleep(5 * (attempt + 1))
    r.reason = "service error (Gemini unavailable)"
    return r


# ---------------------------------------------------------------- main

async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", choices=["commands", "barge"])
    ap.add_argument("--sensitivity", default="", choices=["", "low", "high"])
    ap.add_argument("--snr", default=None, help="comma list, e.g. quiet,10,0")
    args = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)

    print("Preparing speech…")
    clips = await ensure({c.id: (c.text, c.voice) for c in CASES} | {p[0]: (p[2], p[3]) for p in BARGE})
    audio = {k: load_wav(Path(v["path"])) for k, v in clips.items()}
    bed = dock_noise(180, speech=[audio[c.id] for c in CASES], seed=11)

    snrs = SNRS
    if args.snr:
        snrs = [None if s == "quiet" else float(s) for s in args.snr.split(",")]
    cases = CASES
    if args.quick:
        cases = [c for c in CASES if c.id in ("hinglish_dispatch", "marathi_dispatch", "hindi_stock", "hinglish_payment")]
        snrs = args.snr and snrs or [None, 10, 0]

    print(f"Starting bench server on :{PORT} (test database)…")
    server = start_server(args.sensitivity)
    runs: list[Run] = []
    barges: list[Barge] = []
    meta = {"started": datetime.now().strftime("%Y-%m-%d %H:%M"), "sensitivity": args.sensitivity,
            "model": "", "clips": clips}
    try:
        token = sign_in("employee")
        from app.config import get_settings
        meta["model"] = get_settings().gemini_live_model
        seed = 0
        if args.only != "barge":
            plan = [(c, s, "free") for s in snrs for c in cases] + [(c, s, "hold") for s in snrs if s is not None and s <= 5 for c in cases]
            for c, s, mode in plan:
                seed += 1
                r = await with_retries(lambda: run_case(token, c, audio[c.id], bed, s, mode, seed),
                                       lambda e: Run(c.id, c.lang, c.kind, snr_label(s), mode, error=repr(e)))
                runs.append(r)
                mark = "ok " if r.correct else "MISS"
                print(f"  {mark} {c.id:<18} {snr_label(s):>6} {mode:<4} audio {r.audio_ms} ms  {r.error or r.reason}  | {r.heard.strip()[:60]}")
        if args.only != "commands":
            levels = [s for s in ([None, 10, 5, 0] if not args.quick else [None, 5, 0]) if not args.snr or s in snrs]
            for s in levels:
                for p in BARGE:
                    seed += 1
                    sp = audio[p[0]]
                    b = await with_retries(lambda: run_barge(token, p, sp, bed, s, active_rms(sp), False, seed),
                                           lambda e: Barge(p[0], p[1], snr_label(s), False, error=repr(e)))
                    barges.append(b)
                    print(f"  barge {p[0]:<16} {snr_label(s):>6} stopped={b.stopped} {b.stop_ms} ms via {b.via} false={b.false_triggers} {b.error or ''}")
            ref = active_rms(audio[BARGE[0][0]])
            for s in [x for x in levels if x is not None]:
                for echo in (False, True):
                    seed += 1
                    b = await with_retries(lambda: run_barge(token, None, None, bed, s, ref, echo, seed),
                                           lambda e: Barge("noise only", "-", snr_label(s), echo, error=repr(e)))
                    barges.append(b)
                    print(f"  noise-only {snr_label(s):>6} echo={echo} false stops={b.false_triggers} {b.error or ''}")
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    tag = f"-{args.sensitivity}" if args.sensitivity else ""
    (RESULTS / f"bench-{stamp}{tag}.json").write_text(json.dumps(
        {"meta": meta, "runs": [asdict(r) for r in runs], "barges": [asdict(b) for b in barges]},
        ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    report = summarize(runs, barges, meta)
    (RESULTS / f"bench-{stamp}{tag}.md").write_text(report, encoding="utf-8")
    print("\n" + report)


if __name__ == "__main__":
    asyncio.run(main())
