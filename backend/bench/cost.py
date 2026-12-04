"""Operating cost per shipment, from measured token usage.

    python -m bench.cost            # uses the bench-*.json in bench/results with the most runs

Prices: Google's Gemini API pricing page, paid tier, Gemini 3.1 Flash Live
(read 2026-12-04): per 1M tokens, input $0.75 text / $3.00 audio,
output $4.50 text / $12.00 audio (output includes thinking tokens).
Everything else (exchange rate, volumes, infrastructure) is an explicit
assumption below: change it and re-run."""

import json
import statistics
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"

PRICE = {"in_text": 0.75, "in_audio": 3.00, "out_text": 4.50, "out_audio": 12.00}  # USD per 1M tokens
USD_INR = 85.0                       # assumption
SHIPMENTS_PER_DAY = 150              # a mid-size MSME warehouse (assumption)
DAYS_PER_MONTH = 26
FLOOR_DEVICES = 6                    # phones on the floor
SHIFT_HOURS = 9

# Infrastructure per month, USD (assumption: asia-south1 list prices, smallest tiers, one always-on
# Cloud Run instance for the voice WebSocket, Cloud SQL shared-core Postgres, Redis on Memorystore Basic 1 GB).
INFRA_USD_MONTH = {"Cloud Run (1 vCPU, 1 GiB, min 1 instance)": 55, "Cloud SQL Postgres (shared core + 20 GB)": 15,
                   "Memorystore Redis Basic 1 GB ($0.049/GiB-hour list)": 36, "Storage, logs, egress": 10}


def turn_cost(u: dict) -> float:
    """USD for one turn's usage. Tokens not broken down by modality are priced as text."""
    in_audio, in_text = u.get("in_audio", 0), u.get("in_text", 0)
    out_audio, out_text = u.get("out_audio", 0), u.get("out_text", 0)
    in_other = max(0, u.get("in_total", 0) - in_audio - in_text)
    out_other = max(0, u.get("out_total", 0) - out_audio - out_text)
    return ((in_text + in_other) * PRICE["in_text"] + in_audio * PRICE["in_audio"]
            + (out_text + out_other) * PRICE["out_text"] + out_audio * PRICE["out_audio"]) / 1e6


def newest(pattern: str) -> Path | None:
    files = sorted(RESULTS.glob(pattern), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def biggest_bench() -> Path | None:
    files = [(len(json.loads(p.read_text(encoding="utf-8"))["runs"]), p.stat().st_mtime, p)
             for p in RESULTS.glob("bench-2*.json")]
    return max(files)[2] if files else None


TURNS_PER_SHIPMENT = 4  # dispatch request + "haan", later the delivery update + "haan"


def main() -> dict:
    bench_file = biggest_bench()
    out: dict = {"prices_usd_per_1m": PRICE, "usd_inr": USD_INR}
    turns = []
    if bench_file:
        runs = [r for r in json.loads(bench_file.read_text(encoding="utf-8"))["runs"] if r.get("usage")]
        turns = [turn_cost(r["usage"]) for r in runs]
        free = [r for r in runs if r["mode"] == "free"]
        hold = [r for r in runs if r["mode"] == "hold"]
        out["bench"] = {
            "file": bench_file.name,
            "turns": len(turns),
            "usd_per_turn_median": statistics.median(turns) if turns else None,
            "input_tokens_per_turn_median": statistics.median(r["usage"].get("in_total", 0) for r in runs) if runs else None,
            "audio_in_tokens_median_handsfree": statistics.median(r["usage"].get("in_audio", 0) for r in free) if free else None,
            "audio_in_tokens_median_hold": statistics.median(r["usage"].get("in_audio", 0) for r in hold) if hold else None,
        }
        out["bench"]["usd_per_turn_p90"] = statistics.quantiles(turns, n=10)[-1] if len(turns) >= 10 else None

    per_turn = out.get("bench", {}).get("usd_per_turn_median") or 0
    # One shipment's whole life by voice: the dispatch request (read back) and the spoken yes, then
    # the delivery update and its yes. Each turn re-sends the system prompt, tools and recent
    # history, which is why input text dominates the bill.
    per_shipment = TURNS_PER_SHIPMENT * per_turn
    out["turns_per_shipment"] = TURNS_PER_SHIPMENT
    # Open mic in hands-free mode bills audio input for every second streamed (Google lists
    # audio input as $0.005/min); push-to-talk streams only while the button is held.
    open_mic_usd_hour = 0.005 * 60
    infra = sum(INFRA_USD_MONTH.values())
    monthly_shipments = SHIPMENTS_PER_DAY * DAYS_PER_MONTH
    out["per_shipment"] = {
        "voice_usd": per_shipment, "voice_inr": per_shipment * USD_INR,
        "infra_usd": infra / monthly_shipments, "infra_inr": infra / monthly_shipments * USD_INR,
        "total_inr": (per_shipment + infra / monthly_shipments) * USD_INR,
    }
    out["monthly"] = {
        "shipments": monthly_shipments,
        "voice_inr": per_shipment * monthly_shipments * USD_INR,
        "infra_inr": infra * USD_INR,
        "handsfree_open_mic_inr_if_always_on": open_mic_usd_hour * SHIFT_HOURS * DAYS_PER_MONTH * FLOOR_DEVICES * USD_INR,
        "assumptions": {"shipments_per_day": SHIPMENTS_PER_DAY, "days": DAYS_PER_MONTH, "devices": FLOOR_DEVICES,
                        "shift_hours": SHIFT_HOURS, "infra_usd": INFRA_USD_MONTH},
    }
    return out


if __name__ == "__main__":
    r = main()
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
    (RESULTS / "cost.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
