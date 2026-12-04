# KaamAI voice evaluation: dock noise, barge-in, latency and cost

**Date:** 4–5 December 2026. **Model:** `gemini-3.1-flash-live-preview` through our FastAPI WebSocket proxy, with a local Postgres and Redis. **Everything here is reproducible:** `python -m bench.run`, `python -m bench.demo` and `python -m bench.cost` in `backend/`. Raw results are in `backend/bench/results/`.

## Summary

| Question | Answer |
|---|---|
| Does it understand Hindi, Marathi, Hinglish and English commands in loud dock noise? | **30 of 32** hands-free runs in noise and **14 of 15** push-to-talk runs were exactly right (right tool, order, product and amount). Down to 5 dB SNR it got every command right. At 0 dB it missed 2 of 8 hands-free. |
| Does it ever do the wrong thing when it mishears? | No. Every miss at 0 dB stopped at a read-back or a clarifying question, so a "nahi" fixes it. Nothing was saved without a spoken yes. |
| How fast does it answer? | Reply audio starts **2.1 s** after the worker stops speaking (p50), 5.5 s at p95. Push-to-talk is faster: **1.8 s** p50, 3.0 s p95. Our own tool code takes 62 ms of that. |
| Can you cut it off mid-sentence? | Yes: playback stops **240–370 ms** after you start talking, in quiet. In noise it works for Hinglish and Marathi down to 5 dB, and is unreliable at 0 dB. Noise alone never cut it off. |
| Does the 3-minute demo work end to end? | In quiet, 8 of its 9 beats pass. In dock noise at 5 dB, 7 of 9 with push-to-talk and 4 of 9 hands-free. Each failure was a mishearing that the read-back or the yes-check stopped; none saved anything wrong. See [Demo rehearsal](#demo-rehearsal). |
| What does a shipment cost to run by voice? | **About Rs 6.50**: Rs 3.96 of Gemini tokens (4 voice turns) plus Rs 2.53 of cloud infrastructure, at 150 shipments a day. See [Cost](#cost). |

## How it was tested

**Real pipeline, synthetic voices.** Each command was spoken by a Gemini voice (Puck, Charon, Kore, Fenrir and others), saved as 16 kHz audio, and streamed into the same `/ws/voice` endpoint the phone uses, in real time (40 ms chunks). The server ran with a fresh seed in a separate test database. A run counts as correct only if the right tool was called with the right order number, product, quantity or amount, checked against the tool's own arguments and result, not the spoken reply.

**Dock noise.** `bench/noise.py` builds a seeded loading-dock bed from five layers: a forklift or truck engine (30–180 Hz harmonics with throttle wobble), a 1.1 kHz reversing alarm in bursts, pallet and shutter impacts, four people's babble (real speech played backwards, so there are no words the agent could obey), and pink ventilation noise. The speech is mixed in at a fixed signal-to-noise ratio, measured on the speech's active parts:

| SNR | What it is like |
|---|---|
| quiet | No noise |
| 20 dB | A busy office |
| 10 dB | A working warehouse aisle |
| 5 dB | Next to a forklift: you raise your voice |
| 0 dB | Speech as loud as the noise: you shout |

Three minutes of the same noise are in `docs/dock-noise-3min.wav`, for playing from a speaker during the live demo.

**Two microphone modes.** *Hands-free* streams continuously, and Gemini decides when the worker has finished. *Push-to-talk* streams only while the button is held, and the release tells the server the turn is over.

**The commands** (8 per noise level): a dispatch of order 4521 in Hinglish, Hindi, Marathi and English; a stock question in Hindi (rice) and Marathi (sugar); and a payment received in Hinglish (Rs 5,000 from Sharma Traders) and Marathi (Rs 10,000 from Patil Kirana).

## Commands understood

| Noise | Mode | English | Hindi | Hinglish | Marathi | All | First reply audio p50 / p95 |
|---|---|---|---|---|---|---|---|
| quiet | hands-free | 0/1 | 2/2 | 2/2 | 3/3 | **7/8** | 2149 / 2776 ms |
| 20 dB | hands-free | 1/1 | 2/2 | 2/2 | 3/3 | **8/8** | 2170 / 2404 ms |
| 10 dB | hands-free | 1/1 | 2/2 | 2/2 | 3/3 | **8/8** | 4820 / 8912 ms |
| 5 dB | hands-free | 1/1 | 2/2 | 2/2 | 3/3 | **8/8** | 2172 / 2631 ms |
| 0 dB | hands-free | 1/1 | 2/2 | 1/2 | 2/3 | **6/8** | 2200 / 4522 ms |
| 5 dB | push-to-talk | 1/1 | 2/2 | 2/2 | 3/3 | **8/8** | 2026 / 3532 ms |
| 0 dB | push-to-talk | 1/1 | 1/2 | 2/2 | 2/2 | **6/7** | 1761 / 1889 ms |

One push-to-talk run at 0 dB could not reach Gemini after three tries (a service error), so it is left out rather than counted as a miss.

**The misses, and what happened to each:**

| Command | Noise | What went wrong | What the worker would hear |
|---|---|---|---|
| English dispatch | quiet | The agent read the dispatch back from what it heard, without calling the dispatch tool. A "yes" would not have saved anything. | A read-back with no checks behind it. **Fixed** in the system prompt (below). |
| Hinglish dispatch | 0 dB, hands-free | Heard "order 521" | "Order 521 nahi mila" |
| Marathi stock | 0 dB, hands-free | Heard "सक्रिता" instead of "साखरेचा" (sugar) | A question asking which product |
| Hindi dispatch | 0 dB, push-to-talk | Heard "order 4525" | A read-back of the wrong order, which "nahi" cancels |

The quiet English miss is the only one that wasn't the noise. The system prompt now says the drafting tool must be called before any read-back, and that the read-back comes from the tool's result. With that change, all 8 quiet commands were re-run and all 8 were right, English included (`bench-20261205-0004`).

## Latency

Measured from the moment the worker stops speaking, over the correct runs:

| Stage | p50 | p95 |
|---|---|---|
| Worker's words transcribed | 1116 ms | 3648 ms |
| Tool called (request understood) | 1204 ms | 3652 ms |
| Tool ran (our server and Postgres) | 62 ms | 100 ms |
| **First reply audio** | **2149 ms** | **5504 ms** |
| Reply finished generating | 7482 ms | 11304 ms |
| First reply audio, hands-free | 2264 ms | 5990 ms |
| First reply audio, push-to-talk | 1816 ms | 3027 ms |

- **Almost all the wait is the model.** Our tools, rules engine and database take 62 ms at the median.
- **Push-to-talk saves about half a second** at the median, and more at p95, because releasing the button ends the turn at once. In hands-free mode Gemini has to hear enough silence first, and in noise there is less clean silence to hear.
- **10 dB was the slow outlier** (p95 8.9 s). This was not a trend with noise: 5 dB and 0 dB were faster. In that run Gemini took up to 9.4 s to decide the worker had finished, and one Hinglish run heard the command at 9.4 s and returned no audio. We treat this as variance in the preview model's end-of-speech detection, and it is one more reason to use push-to-talk on loud docks.
- Reply audio arrives about 3.6 times faster than it plays, so playback never stalls once it starts.

## Barge-in: talking over the agent

A long answer was started ("all products' stock one by one"), and two seconds into playback a worker said "stop" over it: "Ruko ruko, band karo" (Hinglish), "थांबा थांबा, पुरे झालं" (Marathi), or "Stop, stop. That's enough." (English). We measured the time from the start of their speech to silence. We also played noise alone over the answer, with and without 10% of the agent's own voice leaking back into the mic (echo), to count false stops.

The app stops playback on Gemini's own speech-start signal, which our proxy forwards to the phone as soon as it arrives.

**Time to stop, by start-of-speech sensitivity:**

| Noise | Language | Model default | High sensitivity |
|---|---|---|---|
| quiet | Hinglish | 241 ms | 283 ms |
| quiet | Marathi | 252 ms | 283 ms |
| quiet | English | 370 ms | 451 ms |
| 10 dB | Hinglish | 418 ms | 505 ms |
| 10 dB | Marathi | 371 ms | 431 ms |
| 10 dB | English | did not stop | did not stop |
| 5 dB | Hinglish | 1415 ms | 390 ms |
| 5 dB | Marathi | 445 ms | 799 ms |
| 5 dB | English | did not stop | did not stop |
| 0 dB | Hinglish | did not stop | did not stop |
| 0 dB | Marathi | 742 ms | did not stop |
| 0 dB | English | did not stop | did not stop |

**False stops (noise alone, nobody speaking):**

| Noise | Echo | Model default | High sensitivity |
|---|---|---|---|
| 10 dB | no | 0 | **2** |
| 10 dB | yes | 0 | 0 |
| 5 dB | no | 0 | 0 |
| 5 dB | yes | 0 | 0 |
| 0 dB | no | 0 | 0 |
| 0 dB | yes | 0 | 0 |

**What we concluded:**
- In quiet, barge-in feels like talking to a person: a quarter of a second.
- Hinglish and Marathi interruptions work down to 5 dB. The short English "Stop, stop" failed in noise at both settings: two short words are easy to lose under an engine.
- High sensitivity was faster at 5 dB for Hinglish, but it was not better overall, it made 0 dB worse, and it stopped the agent twice on noise alone. **We keep the model's default sensitivity.** It never stopped on noise in 18 tries.
- **On very loud docks, use push-to-talk.** Pressing the mic button stops playback at once, whatever the noise, and it also gave the best command accuracy and latency above.

## Demo rehearsal

`python -m bench.demo` plays the whole [demo script](DEMO.md) through the real pipeline: three people on three connections (Ramesh dispatching, Sunita in Marathi, Anil the manager), with the manager's approval tapped through the API in between. Each beat is checked against tool results, not the spoken reply. The worker waits for the phone to finish speaking before talking again, as a person would. Anil's interruption (beat 9) is always hands-free, because it talks over the agent.

Final version of the script, one run per setting:

| Beat | Quiet, hands-free | 5 dB, hands-free | 5 dB, push-to-talk | 0 dB, push-to-talk |
|---|---|---|---|---|
| 1. Hinglish dispatch with a mid-sentence correction (40 → 45) | pass | pass | pass | pass |
| 2. "Haan, dispatch kar do" saves it | pass | fail | fail | fail |
| 3. The same dispatch again is blocked as a duplicate | fail | fail | fail | fail |
| 4. Rs 61,500 dispatch flagged for manager approval | pass | pass | pass | pass |
| 5. "Haan, manager ko bhej do" sends it to the manager | pass | fail | pass | fail |
| 6. Manager approves; the floor phone says so | pass | fail | pass | fail |
| 7. Marathi stock question (sugar) | pass | pass | pass | fail |
| 8. Marathi goods-in, flagged as 11% costlier than last time | pass | fail | pass | pass |
| 9. Manager talks over a long answer; it stops and gives today's profit | pass (261 ms) | pass (273 ms) | pass (308 ms) | pass (495 ms) |
| **Beats passed** | **8/9** | **4/9** | **7/9** | **4/9** |

**What failed, and why it was safe:**
- **Short confirmations are the weak point.** A one-second "haan" was sometimes transcribed as Spanish, Korean or German, even in quiet. The server then refused to save, because confirm_action checks that the worker's own words contain a yes (`no_spoken_yes`). We changed the script to a slightly longer yes ("Haan, dispatch kar do"), which fixed it in quiet. In noise, the challan's **Confirm** button is the reliable way to say yes.
- **Push-to-talk release doesn't always end the turn.** Twice, a short yes held on the button produced no reply until the next utterance, and was then merged into it. The proxy sends `audio_stream_end` on release, which only flushes the audio; Gemini still waits for its own end-of-speech detection. The fix is manual activity signals (`activity_start` / `activity_end`) in push-to-talk mode; see [What to fix next](#what-to-fix-next).
- **Beat 3 failed in every run, but never unsafely.** When beat 2 failed, the repeat was not a duplicate of anything, so there was nothing to block. In quiet, the agent caught the repeat itself ("we just dispatched this, is it a new one?") without calling the dispatch tool, so the rules engine never got to block it. Nothing was saved twice in any run.
- **Noisy misses elsewhere:** "4522 ke" heard as "4522K" (the prompt now says order numbers are digits only), and "साखरेचा" (sugar) heard as "Creta" at 0 dB, which got a clarifying question.

Earlier versions of the script also found two real agent issues, both now fixed in the system prompt. The agent put two products into one item ("basmati aur 10 tin tel"), and it once called goods-in with quantity 0 after hearing only the end of a sentence; validation rejected that, and the agent should have asked.

## Cost

**Prices:** Google's Gemini API list prices for Gemini 3.1 Flash Live, paid tier, per million tokens: input $0.75 text and $3.00 audio; output $4.50 text and $12.00 audio. Rs 85 to the dollar. Token counts are Gemini's own `usage_metadata` for each turn.

**One voice turn costs Rs 0.99** (median of 51 turns, $0.0116). About 11,400 input tokens per turn, of which only about 600 are the worker's audio: the rest is the system prompt, the tool definitions and the recent conversation, which Gemini Live re-reads every turn. The reply is 100 to 200 audio tokens.

| Per shipment | Rs |
|---|---|
| Gemini Live: 4 turns (dispatch request, "haan"; delivery update, "haan") | 3.96 |
| Cloud infrastructure share (below) | 2.53 |
| **Total** | **6.49** |

| Per month, 150 shipments a day for 26 days (3,900) | Rs |
|---|---|
| Gemini Live | 15,441 |
| Cloud Run (1 vCPU, 1 GiB, one instance always on for the WebSocket): $55 | 4,675 |
| Cloud SQL Postgres (shared core, 20 GB): $15 | 1,275 |
| Memorystore Redis Basic 1 GB ($0.049 per GiB-hour): $36 | 3,060 |
| Storage, logs, egress: $10 | 850 |
| **Total** | **25,301** |
| *Worst case extra: 6 phones with the mic left open in hands-free for whole 9-hour shifts ($0.005 a minute of audio input)* | *35,802* |

- The worst case is why the app turns the mic off after two quiet minutes, and why push-to-talk is cheaper as well as more accurate: it only streams while the button is held.
- Infrastructure is mostly fixed: at 300 shipments a day, the total falls to about Rs 5.20 a shipment.
- Volumes and infrastructure tiers are assumptions, all in `bench/cost.py`; change them and re-run.
- The biggest saving would come from trimming the per-turn context (shorter prompt, fewer tool definitions per role), since text input is most of each turn's cost.

## What to fix next

1. **Push-to-talk should end the turn on release.** In hold mode, use manual activity detection (`activity_start` when the button goes down, `activity_end` when it comes up) instead of `audio_stream_end`, so a short "haan" always gets an answer.
2. **Accept a yes from the screen as readily as by voice** when the transcript is garbled. The Confirm button already does this; the agent could also offer it ("Confirm dabaiye") when a short reply is unclear.
3. **Repeat requests should always reach the rules engine**, even when the agent remembers the earlier dispatch, so the block comes from code, not from the model's memory.

## Recommendations for the floor

1. **Hands-free for normal aisles, push-to-talk next to running engines.** Single commands were understood hands-free down to 5 dB, but a whole multi-turn flow in that noise went much better with push-to-talk (7 of 9 beats against 4 of 9). The app offers both on the same screen.
2. **Tap Confirm in heavy noise.** Short spoken confirmations are the part most often misheard.
3. **Keep the read-back.** Every noisy miss was caught by it before anything was saved.
4. **Keep the model's default speech sensitivity.** It never stopped on noise; the high setting did.
5. **Turn the mic off when idle.** The app does it after two quiet minutes, which caps the open-mic cost.
6. **Prefer Hindi or Marathi "ruko / थांबा" to a bare English "stop"** when interrupting in noise. Pressing the mic button always works.

## Limits of this test

- The voices are synthetic and the noise is generated, not recorded on a real dock. Real phone microphones also apply their own noise suppression, which usually helps.
- Each command was run once per noise level and mode, and the demo once per setting, so a single run moves a score a lot. The p95 figures come from small samples.
- Each bench turn started a fresh session. In a long session the conversation re-read every turn grows, so per-turn cost rises until the idle auto-off ends the session.
- Gemini Live is a preview model; latency varied between runs on the same input.
