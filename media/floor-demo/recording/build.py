"""Turn the recorded run (events.json, reply audio) into the film's sound track and scene.

    python recording/build.py      (from the project folder, with numpy)

Times are the real ones from the run, shifted so the film starts 0.7 s before Ramesh speaks.
Nothing is sped up or reordered."""

import html
import json
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
ROOT = HERE.parent
CLIPS = Path("D:/kaamAI/backend/bench/audio/clean")
SHIFT = 3.2
END = 42.6
LENGTH = round(END - SHIFT, 2)
RATE = 24000


def read_wav(p: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        return x, w.getframerate()


def resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    n = int(len(x) * dst / src)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(x[np.abs(x) > 0.01] ** 2))) if np.any(np.abs(x) > 0.01) else 1.0


data = json.loads((HERE / "events.json").read_text(encoding="utf-8"))
events, spoken = data["events"], data["spoken"]
chunks = json.loads((HERE / "reply_chunks.json").read_text())
reply, _ = read_wav(HERE / "reply_raw.wav")

# ---------------------------------------------------------------- the sound track
track = np.zeros(int(LENGTH * RATE), dtype=np.float32)
agent_level = rms(reply)
pos = 0
for c in chunks:
    n = c["n"] // 2
    at = int((c["t"] - SHIFT) * RATE)
    piece = reply[pos:pos + n]
    pos += n
    end = min(len(track), at + len(piece))
    if at < len(track):
        track[at:end] += piece[: end - at]
for s in spoken:
    x, sr = read_wav(CLIPS / f"{s['clip']}.wav")
    x = resample(x, sr, RATE) * (agent_level / rms(x)) * 0.95
    at = int((s["start"] - SHIFT) * RATE)
    end = min(len(track), at + len(x))
    track[at:end] += x[: end - at]
track *= 0.89 / max(1e-6, np.abs(track).max())
(ROOT / "assets").mkdir(exist_ok=True)
with wave.open(str(ROOT / "assets" / "conversation.wav"), "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
    w.writeframes((track * 32767).astype(np.int16).tobytes())

# Loudness every 1/15 s, for the ring around the mic.
step = RATE // 15
env = [float(np.sqrt(np.mean(track[i:i + step] ** 2))) for i in range(0, len(track), step)]
peak = max(env) or 1
env = [round(min(1.0, (e / peak) ** 0.6), 2) for e in env]

# ---------------------------------------------------------------- what happened when
def t(x: float) -> float:
    return round(x - SHIFT, 2)


# Agent speech runs: chunks closer than 0.35 s belong to one run.
runs = []
for c in chunks:
    a, b = c["t"], c["t"] + c["n"] / 48000
    if runs and a - runs[-1][1] < 0.35:
        runs[-1][1] = b
    else:
        runs.append([a, b])
runs = [r for r in runs if r[1] - r[0] > 0.3]

turn_bounds = [s["start"] for s in spoken] + [1e9]
blocks = []  # ordered conversation blocks with appear time
for i, s in enumerate(spoken):
    lo, hi = s["start"], turn_bounds[i + 1]
    ev = [e for e in events if lo <= e["t"] < hi]
    heard = next(e for e in ev if e["type"] == "transcript" and e["role"] == "user")
    blocks.append({"kind": "user", "id": f"u{i + 1}", "at": t(heard["t"]), "text": heard["text"]})
    for e in ev:
        if e["type"] == "pending_action" and e["status"] == "draft":
            blocks.append({"kind": "card", "id": f"c{i + 1}", "at": t(e["t"]), "summary": e["summary"]})
        if e["type"] == "pending_action" and e["status"] == "committed":
            blocks.append({"kind": "commit", "id": "c1", "at": t(e["t"]), "message": e["result"]["message"]})
        if e["type"] == "tool_result" and (e.get("result") or {}).get("status") == "blocked":
            blocks.append({"kind": "blocked", "id": f"c{i + 1}", "at": t(e["t"]), "error": e["result"]["error"]})
    words = [(t(e["t"]), e["text"]) for e in ev if e["type"] == "transcript" and e["role"] == "agent"]
    blocks.append({"kind": "agent", "id": f"a{i + 1}", "at": words[0][0], "words": words})

state = []  # (start, end, label) for the line above the mic
cursor = 0.0
marks = []
for s in spoken:
    marks.append((t(s["start"]), "hear"))
    marks.append((t(s["end"]), "think"))
for a, b in runs:
    marks.append((t(a), "speak"))
    marks.append((t(b), "listen"))
marks.sort()
labels = {"listen": "Listening", "hear": "Hearing you", "think": "Checking", "speak": "KaamAI is speaking"}
for (a, k), (b, _) in zip(marks, marks[1:] + [(LENGTH, None)]):
    if b - a > 0.05:
        state.append((round(a, 2), round(b, 2), k))
state.insert(0, (0.0, marks[0][0], "listen"))

# ---------------------------------------------------------------- the scene
E = html.escape
parts = []
for b in blocks:
    if b["kind"] == "user":
        lang = ' lang="hi"' if any("\u0900" <= ch <= "\u097f" for ch in b["text"]) else ' lang="hi-Latn"'
        parts.append(f'<div id="{b["id"]}" class="row me"><p class="bubble me"{lang}>{E(b["text"])}</p></div>')
    elif b["kind"] == "agent":
        words = "".join(f'<span class="w" data-at="{w_at}">{E(w)}</span>' for w_at, w in b["words"])
        parts.append(f'<div id="{b["id"]}" class="row"><div class="bubble ai"><span class="who">KaamAI</span>'
                     f'<p lang="hi-Latn">{words}</p></div></div>')
    elif b["kind"] == "card":
        summary = b["summary"].replace("45 carton", "<b>45 carton</b>")
        parts.append(
            f'<div id="{b["id"]}" class="card"><div class="perf"></div><div class="body">'
            f'<p class="label">Read back for you to confirm</p><p class="what">{summary}</p>'
            f'<div class="foot"><p id="{b["id"]}-note" class="note">Waiting for haan</p>'
            f'<span id="{b["id"]}-done" class="note done">Saved · Shipment 1</span>'
            f'<span id="{b["id"]}-stamp" class="stamp violet">DISPATCHED</span></div></div></div>')
    elif b["kind"] == "blocked":
        parts.append(
            f'<div id="{b["id"]}" class="card held"><div class="perf"></div><div class="body">'
            f'<p class="label">Not saved</p><p class="what">{E(b["error"])}</p>'
            f'<div class="foot"><p class="note">Rule: no same dispatch twice</p>'
            f'<span id="{b["id"]}-stamp" class="stamp red">HOLD</span></div></div></div>')

appear = [{"id": b["id"], "at": b["at"]} for b in blocks if b["kind"] in ("user", "agent", "card", "blocked")]
commit = next(b for b in blocks if b["kind"] == "commit")
blocked = next(b for b in blocks if b["kind"] == "blocked")
status_html = "".join(
    f'<p id="s{i}" class="clip status {k}" data-start="{a}" data-duration="{round(b - a, 2)}" data-track-index="2">'
    f'{labels[k]}</p>' for i, (a, b, k) in enumerate(state))

scene = (HERE / "floor.template.html").read_text(encoding="utf-8")
scene = (scene.replace("{{LENGTH}}", str(LENGTH)).replace("{{BLOCKS}}", "\n        ".join(parts))
         .replace("{{STATUS}}", status_html)
         .replace("{{APPEAR}}", json.dumps(appear)).replace("{{ENV}}", json.dumps(env))
         .replace("{{HEAR}}", str(t(spoken[0]["start"]))).replace("{{HEARLEN}}", str(round(blocks[0]["at"] - t(spoken[0]["start"]), 2)))
         .replace("{{COMMIT}}", str(commit["at"])).replace("{{BLOCKED}}", str(blocked["at"])))
(ROOT / "compositions" / "floor.html").write_text(scene, encoding="utf-8")
root = (HERE / "index.template.html").read_text(encoding="utf-8").replace("{{LENGTH}}", str(LENGTH))
(ROOT / "index.html").write_text(root, encoding="utf-8")
print("length", LENGTH, "blocks", [(b["id"], b["kind"], b["at"]) for b in blocks])
print("states", state)
