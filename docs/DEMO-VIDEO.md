# KaamAI demo video: the whole product in about 4 minutes

The [stage demo](DEMO.md) is a live 3-minute run for judges. This is the **recorded** version: every
feature, cut tight. The rule for every shot is to show one thing happening, then cut. Nobody watches
a cursor travel across a page.

## The idea that keeps it from being boring

Tell it as **one shift at the Pune dock**, morning to evening. Every feature shows up because the
shift needs it, not because it's next on a list. The phone and the manager's laptop are both on
screen, so each spoken line has a visible result somewhere else.

**Shape:** a hook (0:20), the core loop (1:30), where AI earns its place (1:00), running the business
(0:50), the close (0:20).

## Before you record

| Item | Detail |
|---|---|
| Data | Reseed the deployed app right before recording (see the end of this file). The desk then opens on a shift already under way: 2 dispatches, a payment, 1 blocked repeat and **order 4530 waiting for approval** (Rs 63,000). Orders **4521** and **4522** stay open for you to dispatch on camera. |
| Phone | Signed in as **Ramesh** (store `PUNE01`), on the talk screen, mic on **Hold**. Mirror it to the laptop with `scrcpy` (or record the phone screen and put it side by side when editing). Turn on Do Not Disturb. |
| Laptop | Signed in as **Anil** (the owner), on **Overview**. Browser zoom 110–125%, so the text reads on a phone-sized video. Hide the bookmarks bar. |
| Second login | **Sunita** for the Marathi shots (a second phone, or sign out and back in on the same one between takes). |
| Logins | Store code, login IDs and PINs are in `backend/seed/seed.py`. |
| Props | A stack of cartons (or a printed photo of one), one torn carton, a handwritten stock register page, and a printed supplier bill. |
| Sound | `docs/dock-noise-3min.wav` from a speaker near the phone for the opening shots only. Keep it low under the rest, so your words stay clear. |
| Capture | Laptop: OBS at 1920×1080, 30 fps. Record the phone's sound too: the agent's voice is the product. |

## The script

**VO** is the voiceover you record afterwards. **Says** is spoken to the phone on camera. Hinglish and
Marathi lines get English subtitles when you edit.

### 1. Hook (0:00–0:20)

| Time | Picture | Sound |
|---|---|---|
| 0:00 | Black. Dock noise fades in: forklift, reversing beeper. | Noise only |
| 0:03 | Close-up of the phone in a hand, at the dock. Ramesh holds the mic. | **Says:** "Order 4521 ke chaalis cartons Pune dispatch karo… nahi nahi, paintaalis cartons." |
| 0:09 | The read-back card fills in: *45 cartons Glucose Biscuits, order 4521, Sharma Traders, Rs 21,600.* The agent reads it back. | Agent's voice (subtitled) |
| 0:15 | Title over a freeze frame: **KaamAI. Run the warehouse by voice. Nothing saves until you say haan.** | VO: "This is a warehouse in Pune. Nobody here types." |

### 2. The core loop (0:20–1:50)

| Time | Picture | Sound / VO |
|---|---|---|
| 0:20 | Ramesh: **"Haan, dispatch kar do."** The **DISPATCHED** stamp lands. Cut to the laptop: the same dispatch appears in *On the floor now* within a second. | VO: "He corrected himself mid-sentence, and it took the right number. It saved only after a spoken yes. The owner saw it live." |
| 0:35 | Ramesh repeats the same command. Red **HOLD**: "Looks like a duplicate." | VO: "Say it twice by mistake and it stops. That check is code, not the AI's judgement." |
| 0:48 | Ramesh: **"Order 4522 ke bees bag basmati aur das tin sunflower tel Nashik bhejo."** The read-back shows Rs 61,500 and *needs manager approval*. **"Haan, manager ko bhej do."** | VO: "Above fifty thousand rupees, the owner decides." |
| 1:02 | Split screen. Anil's *Waiting for your decision* now lists **two** requests: 4530 from this morning, and 4522. He taps **Approve** on 4522. The phone says the manager approved, and the stamp lands. | VO: "No phone calls between the floor and the office." |
| 1:15 | Sunita's phone: **"साखरेचा स्टॉक किती आहे?"** The answer comes in Marathi. Then **"तूर डाळ वीस बॅग आली, श्री ट्रेडर्स कडून, तीन हजार रुपये दराने."** The read-back flags *11% costlier than last time*. | VO: "Hindi, Marathi, Hinglish. And it notices when a supplier raises the rate." |
| 1:35 | Laptop: Anil taps **Ask KaamAI**: "Aaj ka poora summary detail mein batao". He cuts in with "Bas, sirf aaj ka profit batao". The long answer stops at once. | VO: "Interrupt it like a person." |

### 3. Where AI earns its place (1:50–2:50)

| Time | Picture | Sound / VO |
|---|---|---|
| 1:50 | Phone camera on, pointed at the cartons. **"Order 4521 ke cartons dekh ke gino."** "I count 43; the order says 60." The desk feed shows *Counted by camera* with the photo. | VO: "It sees through the camera while you talk." |
| 2:05 | The torn carton: **"Ye carton phat gaya hai."** "Damage photo saved for shipment N." | VO: "Proof for a claim, in one sentence." |
| 2:15 | Laptop, **From paper**: drop in the register photo, tap **Read the pages**. Speed it up 2× while it reads. The table fills, with Hindi names and *check this* on unclear rows. | VO: "Years of paper registers, in minutes. A person checks the rows before anything saves." |
| 2:32 | **Reorder**: items grouped by supplier, with one **Gemini** reason, such as a festival coming up. Tap **Approve order**, then **Send to supplier**, and the WhatsApp share sheet opens. | VO: "It plans the next order from your own sales, and says why." |

### 4. Running the business (2:50–3:40)

| Time | Picture | Sound / VO |
|---|---|---|
| 2:50 | **Overview**, then **Money** (profit and loss, who owes what), then **Insights** (the 14-day chart: saved against blocked, voice against tap). 3 seconds each, with a slow zoom. | VO: "Every word on the floor becomes the owner's books." |
| 3:05 | **Team**: positions in plain words, with rupee limits. **Store**: the QR join poster. | VO: "The owner sets who can do what. New staff join with one scan." |
| 3:15 | Sign in as `NASHK2` and ask for biscuit stock: 30, not Pune's 120. | VO: "Each store sees only its own data." |
| 3:25 | **AI credits**: the balance, the trial countdown, the 8-day usage chart and *What uses credits*. Hover one bar. | VO: "Only AI work uses credits. Taps and typing are always free, and work never stops when credits run out." |

### 5. Close (3:40–4:00)

| Time | Picture | Sound / VO |
|---|---|---|
| 3:40 | Three numbers on a dark card, one at a time: **30 of 32** commands right in dock noise · **2.1 s** to the first word of a reply · **about Rs 6.50 a shipment** | VO: "Tested in real dock noise. Cheaper than one wrong dispatch." |
| 3:52 | The homepage, logo and URL. The dock noise returns for a second, then cuts. | VO: "KaamAI." |

## Editing rules that keep it moving

1. **Cut every wait.** Show the last half-second of the agent "thinking", then jump. Speed up the
   AI reading and the page loads 2×, and never longer than 2 seconds on screen.
2. **Something changes every 3–4 seconds:** a stamp, a card, a cut to the other screen, or a zoom.
3. **Zoom into whatever just changed** (the stamp, the new feed row, the read-back price). Desk
   pages are dense, and a full-page wide shot reads as nothing on a phone.
4. **Subtitle every Hinglish and Marathi line** in English, big, at the bottom. Keep the agent's
   real voice audible: it proves the product is real.
5. **Keep the voiceover sparse.** One sentence per shot, never describing what the viewer can see.
   Say why it matters.
6. **Music:** low, steady, no lyrics. Duck it under every spoken line, and drop it entirely for the
   hook's dock noise.
7. If a take goes wrong (a misheard number, say), keep it if the read-back catches the mistake. That
   is the product working.

## Reset the deployed data before recording

This **wipes the deployed database** and loads the demo shift. Run it 10–30 minutes before
recording, so "today" looks fresh:

```powershell
./infra/deploy.ps1 -Project <project-id> -Step seed
```

If the deployed app is older than the AI credits work, deploy first
(`-Step deploy`, which also runs the migrations), then seed.
