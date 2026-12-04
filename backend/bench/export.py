"""Export bench, demo and cost results as CSV files for the evaluation dashboard.

    python -m bench.export   # writes bench/results/export/*.csv from the newest results

Every number on the dashboard is computed from these rows, so each one traces
back to a single run."""

import csv
import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
OUT = RESULTS / "export"


def newest(pattern: str) -> Path | None:
    files = sorted(RESULTS.glob(pattern), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def write(name: str, rows: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / name).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {name}: {len(rows)} rows")


def snr_label(s) -> str:
    if s in (None, "quiet") or (isinstance(s, str) and s.endswith("dB")):
        return s or "quiet"
    return f"{s:g} dB"


DEMO_RUNS = ["demo-20261205-0035.json", "demo-20261205-0032.json", "demo-20261205-0038.json", "demo-20261205-0041.json"]


def main() -> None:
    full = RESULTS / "bench-20261204-2354.json"       # the full run at default sensitivity
    high = newest("bench-*-high.json")                # barge-in trials at high start sensitivity
    bench = json.loads(full.read_text(encoding="utf-8"))
    mode_name = {"free": "hands-free", "hold": "push-to-talk"}

    write("runs.csv", [{
        "case": r["case"], "language": r["lang"], "kind": r["kind"], "noise": snr_label(r["snr"]),
        "mode": mode_name[r["mode"]], "correct": int(bool(r["correct"])), "outcome": r["reason"],
        "heard": r["heard"], "heard_ms": r["heard_ms"], "tool_ms": r["tool_ms"],
        "tool_exec_ms": round(sum(r["tool_exec_ms"] or [0]), 1) if r.get("tool_exec_ms") else "",
        "first_audio_ms": r["audio_ms"], "done_ms": r["done_ms"],
        "in_tokens": (r.get("usage") or {}).get("in_total", ""), "out_tokens": (r.get("usage") or {}).get("out_total", ""),
    } for r in bench["runs"] if not r.get("error")])

    barges = []
    for label, path in (("model default", full), ("high", high)):
        if not path:
            continue
        for b in json.loads(path.read_text(encoding="utf-8"))["barges"]:
            if b.get("error"):
                continue
            barges.append({
                "sensitivity": label, "trial": b["trial"],
                "language": "" if b.get("lang") in (None, "-") else b["lang"], "noise": snr_label(b["snr"]), "echo": "yes" if b["echo"] else "no",
                "stopped": "" if b["trial"] == "noise only" else int(bool(b["stopped"])),
                "stop_ms": b["stop_ms"] if b.get("stopped") else "", "false_stops": b["false_triggers"],
            })
    write("barge.csv", barges)

    # The final version of the demo script (longer spoken yes, waits for playback), one run per setting.
    demo_rows = []
    for name in DEMO_RUNS:
        demo = json.loads((RESULTS / name).read_text(encoding="utf-8"))
        setting = ("quiet" if demo["snr"] is None else f"{demo['snr']:g} dB") + ", " +             ("push-to-talk" if demo.get("mode") == "hold" else "hands-free")
        demo_rows += [{"setting": setting, "beat": b["name"], "passed": int(bool(b["ok"])),
                       "detail": b.get("detail", ""), "first_audio_ms": b.get("audio_ms") if b.get("audio_ms") is not None else ""}
                      for b in demo["beats"]]
    write("demo.csv", demo_rows)

    cost = json.loads((RESULTS / "cost.json").read_text(encoding="utf-8"))
    ps, mo = cost["per_shipment"], cost["monthly"]
    rows = [
        {"item": "Gemini Live, one voice turn (median)", "inr": round(cost["bench"]["usd_per_turn_median"] * cost["usd_inr"], 2), "basis": "measured tokens x Google list price"},
        {"item": "Gemini Live, one shipment by voice", "inr": round(ps["voice_inr"], 2), "basis": f"{cost['turns_per_shipment']} turns: dispatch request + yes, delivery update + yes"},
        {"item": "Cloud infrastructure, per shipment", "inr": round(ps["infra_inr"], 2), "basis": f"{sum(mo['assumptions']['infra_usd'].values())} USD/month over {mo['shipments']} shipments"},
        {"item": "Total per shipment", "inr": round(ps["total_inr"], 2), "basis": "voice + infrastructure"},
        {"item": "Monthly: voice", "inr": round(mo["voice_inr"]), "basis": f"{mo['assumptions']['shipments_per_day']} shipments/day x {mo['assumptions']['days']} days"},
        {"item": "Monthly: infrastructure", "inr": round(mo["infra_inr"]), "basis": "Cloud Run + Cloud SQL + Memorystore + storage"},
        {"item": "Monthly: hands-free mic left open all shift", "inr": round(mo["handsfree_open_mic_inr_if_always_on"]), "basis": f"{mo['assumptions']['devices']} phones x {mo['assumptions']['shift_hours']} h, worst case"},
    ]
    write("cost.csv", rows)


if __name__ == "__main__":
    main()
