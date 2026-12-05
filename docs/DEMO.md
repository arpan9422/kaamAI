# KaamAI demo: one shift at the Pune dock, in 3 minutes

**What the judges see:** a floor worker running dispatch by voice on a phone while a loading dock roars in the background. The manager's desk on a laptop updates live. Each beat shows one thing that keeps a small warehouse safe: the agent reads back, checks the rules, blocks mistakes, and only does what the records allow.

Every beat below is rehearsed by `python -m bench.demo --mode hold`. That script plays the same lines in synthesized voices, mixed with dock noise at 5 dB, through the real voice pipeline, and checks the outcome of each one. The latest results are in [EVALUATION.md](EVALUATION.md).

## Setup (before the clock starts)

| Item | Detail |
|---|---|
| Phone (floor) | Signed in as **Ramesh** (store code `PUNE01`, `/employee/talk`), mic in **Hold** (push-to-talk), volume up. With the noise playing, Hold got 7 of 9 rehearsal beats against 4 of 9 hands-free. |
| Laptop (manager) | Signed in as **Anil** (`/manager/overview`), projected |
| Second phone or the same one after signing out | **Sunita** (`/employee/talk`), for the Marathi beat |
| Noise | Play `docs/dock-noise-3min.wav` from a Bluetooth speaker about 1 m from the phone, loud enough that people have to raise their voices (about 75–80 dB). It's forklift engines, a reversing alarm, pallet bangs and a ventilation hum. |
| Data | Fresh seed: `python -m seed.seed` (order 4521: Sharma Traders, 60 cartons of biscuits to Pune; order 4522: Patil Kirana, rice and oil to Nashik) |

## The script

| Time | Who | Says (exactly) | What happens on screen | What it proves |
|---|---|---|---|---|
| 0:00 | Presenter | "This is Ramesh's phone on a loading dock in Pune. Listen to the noise." *(start the noise)* | | It's loud: this is the working condition. |
| 0:10 | Ramesh | **"Order 4521 ke chaalis cartons Pune dispatch karo… nahi nahi, paintaalis cartons."** | A challan card: *Dispatch 45 cartons Glucose Biscuits for order 4521 (Sharma Traders) to Pune, Rs 21,600.* The agent reads it back in Hinglish. | It understood Hinglish in noise and took the corrected number (45, not 40). Nothing is saved yet. |
| 0:25 | Ramesh | **"Haan, dispatch kar do."** | Stamp **DISPATCHED**, shipment number spoken. The desk's "On the floor now" feed shows it within a second. | It saves only after a spoken yes. The manager sees it live. |
| 0:40 | Ramesh | **"Order 4521 ke paintaalis cartons Pune bhejo."** *(the same thing again)* | Stamp **HOLD**: "Looks like a duplicate: shipment N went just now." | The duplicate is caught by rules in code, not by the AI's judgement. |
| 0:55 | Ramesh | **"Order 4522 ke bees bag basmati aur das tin sunflower tel Nashik bhejo."** | Read-back with the value Rs 61,500 and "this needs manager approval". | The Rs 50,000 limit applies, and the agent says so in the read-back. |
| 1:10 | Ramesh | **"Haan, manager ko bhej do."** | Card: *Waiting for the manager.* The laptop's "Waiting for your decision" shows the request with its reason. | Approval routing, live. |
| 1:20 | Anil (laptop) | *(taps **Approve**)* | Ramesh's phone says *"Manager ne approve kar diya, shipment N dispatch ho gaya."* Stamp **DISPATCHED**. | The floor and the manager stay in step without a phone call. |
| 1:40 | Sunita | **"साखरेचा स्टॉक किती आहे?"** | Spoken answer in Marathi with the bag count. | Marathi works as well as Hindi. |
| 1:55 | Sunita | **"तूर डाळ वीस बॅग आली, श्री ट्रेडर्स कडून, तीन हजार रुपये दराने."** | Read-back: *20 bags Toor Dal at Rs 3,000, 11% costlier than last time (Rs 2,706)*, plus "needs manager approval". | Goods-in with a price check against the last purchase, in Marathi. |
| 2:15 | Anil (laptop) | Taps **Ask KaamAI**, types or says **"Aaj ka poora summary detail mein batao."** While it answers, he says **"Bas bas, sirf aaj ka profit batao."** | The long answer stops the moment he speaks, then gives today's profit. | Barge-in: you can cut it off like a person, even with the noise still playing. |
| 2:35 | Presenter | Shows the evaluation numbers (see below). | | It's measured, not hand-waved. |
| 3:00 | | End | | |

**Numbers to quote at 2:35** (from [EVALUATION.md](EVALUATION.md)):
- **Commands understood:** 8 of 8 in quiet, and every command down to 5 dB of dock noise. At 0 dB, where speech is as loud as the noise, 12 of 15, and every miss stopped at the read-back.
- **Speed:** the reply starts **2.1 seconds** after you stop talking (median), 5.5 s at worst (p95). Our own code is 62 ms of that.
- **Barge-in:** it goes quiet **a quarter of a second** after you talk over it, and noise alone never cut it off in 18 tries.
- **Cost:** about **Rs 6.50 a shipment**: Rs 4 of AI plus Rs 2.50 of cloud, about Rs 25,000 a month for a 150-shipment-a-day warehouse.

## Extra beat for questions: many stores (about 40 seconds)

| Who | Does | They see | What it proves |
|---|---|---|---|
| Anil (laptop) | Opens **Team**, then **Store** | Positions in plain words ("A Supervisor can … approve up to ₹1,00,000, can't see costs and profit"), and the printable QR poster with the code `PUNE01` | The owner sets who can do what, with rupee limits, without calling anyone. |
| Anyone with a phone | Scans the poster, signs in with Google | "Join KaamAI Demo Warehouse, Pune", then "Waiting to join" | Joining takes one scan. Nobody gets in until a manager lets them in. |
| Anil | Lets them in as Supervisor, then **Remove access** | Their phone is signed out on its next tap | Access can be taken away at once. |
| Presenter | Signs in on the floor phone with code `NASHK2` (Raju's login) and asks for biscuit stock | 30 cartons, not Pune's 120. Order 4521 is a different customer. | Each store sees only its own data, even with the same products and order numbers. |

## Extra beats: Gemini sees, reads and plans (about 90 seconds)

| Who | Does / says | They see | What it proves |
|---|---|---|---|
| Ramesh (phone) | During a call, taps the **camera** button next to the mic and points it at a stack of cartons. Says **"Order 4521 ke cartons dekh ke gino."** | The phone shows what KaamAI sees. It answers "I count 43; the order says 60", and the desk feed shows *Counted by camera: 43 / 60* with the photo. | Gemini Live sees through the camera while you talk. The count is kept as proof and changes nothing by itself; a change still needs a read-back and a yes. |
| Ramesh | Points at a torn, wet carton: **"Ye carton phat gaya hai."** | "Damage photo for shipment N: two cartons crushed and wet." | Damage evidence for a partial delivery or a supplier claim, in one sentence. |
| Anil (laptop) | **From paper**: picks *Stock register*, adds a photo of a handwritten Hindi register page, taps **Read the pages** | A table: each written row, the matched product (or *New item* with Hindi and Marathi names), count and rate. Unclear rows are marked *check this*. | A shop moves off paper in minutes. Nothing is saved until a person checks the rows and taps **Save**. |
| Anil | **Reorder** | Items running out, grouped by supplier. Some say **Gemini**: "Makar Sankranti in 40 days: rice demand rises", with the sales-only number beside it. | The numbers come from our records; Gemini only adjusts them, within limits, and says why. |
| Anil | **Approve order**, then **Send to supplier**, then later **Goods arrived** | The purchase order text goes to the phone's share sheet (WhatsApp, SMS). *Goods arrived* opens *Stock aaya* already filled from the order. | The owner decides and sends; receiving still goes through the price check and limits. |

Before this part: a sample register page and a carton stack (or a printed photo of one). On a demo key, Google Search grounding can run out of quota; Reorder then asks Gemini with only the built-in festival calendar and still shows reasons.

## If something goes wrong on stage

| Problem | What to do |
|---|---|
| The venue Wi-Fi drops | The app reconnects into the same conversation ("Back online"), and any open draft is kept. Keep talking after the notice. |
| The phone is in hands-free and keeps missing words | Switch to **Hold** and hold the mic button while speaking. This is the floor setting we recommend for very loud docks (see the evaluation). |
| "Haan" isn't heard (no stamp, or it asks again) | Tap **Confirm** on the challan. Short spoken yeses are the part most often misheard in noise; that's why the server won't save without one. |
| The agent mishears a number | That's the point of the read-back. Say "nahi, paintaalis" and it corrects the draft. Nothing was saved. |
| Gemini is down | Use the tap buttons: **Dispatch an order** does the same flow on screen, with the same rules and approvals. |
| Everything fails | Play the backup video recorded from a run of `python -m bench.demo`. |
