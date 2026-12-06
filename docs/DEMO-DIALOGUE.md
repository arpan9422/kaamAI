# Phone demo: the lines to say

These are the exact lines for the voice part of the demo video. They match the data the demo seed
loads (see [DEMO-VIDEO.md](DEMO-VIDEO.md)), so the numbers the agent says back should be the ones
below.

**How to read this:**
- **You say** is the line to speak. Say it in one breath, at normal speed.
- **KaamAI says** is the gist of the reply. The exact words change from run to run; the numbers
  should not.
- **On screen** is the result to capture for the video.
- Lines in *italics* are the English meaning, for subtitles.

**Before the first line:**
- Hold the mic button while you speak, and let go when you finish.
- Wait for KaamAI to finish before speaking again. The one exception is scene 7, which shows you
  can cut it off.
- Nothing saves until you say **"haan"** (Marathi: **"ho"**).

---

## Scene 1: Ramesh dispatches, and corrects himself (phone as Ramesh)

**You say:**
> Order 4521 ke chaalis cartons Pune dispatch karo… nahi nahi, paintaalis cartons.

*Dispatch 40 cartons for order 4521 to Pune… no, no, 45 cartons.*

**KaamAI says:** "Order 4521, Sharma Traders: 45 cartons of Glucose Biscuits to Pune, worth
Rs 21,600. Should I dispatch it?"

**On screen:** the read-back card with **45** (not 40). Nothing is saved yet.

**You say:**
> Haan, dispatch kar do.

*Yes, dispatch it.*

**KaamAI says:** "Done. Shipment number __ is dispatched."

**On screen:** the **DISPATCHED** stamp. On the laptop, the new row in *On the floor now*.

---

## Scene 2: the same thing again, by mistake

**You say:**
> Order 4521 ke paintaalis cartons Pune bhejo.

*Send 45 cartons for order 4521 to Pune.*

**KaamAI says:** "This looks like a duplicate. Shipment __ went out with the same items just now."

**On screen:** the red **HOLD** stamp. Nothing is saved.

---

## Scene 3: a big order goes to the owner

**You say:**
> Order 4522 ke bees bag basmati aur das tin sunflower tel Nashik bhejo.

*Send 20 bags of basmati and 10 tins of sunflower oil for order 4522 to Nashik.*

**KaamAI says:** "Order 4522, Patil Kirana Stores: 20 bags of Basmati Rice and 10 tins of
Sunflower Oil to Nashik, Rs 61,500. This is above the Rs 50,000 limit, so it needs the manager's
approval. Shall I send it?"

**You say:**
> Haan, manager ko bhej do.

*Yes, send it to the manager.*

**KaamAI says:** "Sent to the manager for approval."

**On screen:** the *Waiting for the manager* card. On the laptop, Anil taps **Approve**, and the
phone says "Manager ne approve kar diya…" as the **DISPATCHED** stamp lands.

---

## Scene 4: quick questions (still Ramesh)

**You say:**
> Ghee kitna bacha hai?

*How much ghee is left?*

**KaamAI says:** "5 tins of Cow Ghee in stock."

**You say:**
> Kya kya khatam hone wala hai?

*What is about to run out?*

**KaamAI says:** a short list of items under 20 left, including Cow Ghee (5 tins) and Milk Powder
(15 cartons).

**You say:**
> Carton phata hua aaya to kya karna hai?

*What do I do if a carton arrives torn?*

**KaamAI says:** "Keep it aside in the red HOLD bay near Gate 2, don't add it to stock, and take two
photos: one of the damage and one of the supplier's label."

**On screen:** this answer comes from the store's own rule book (SOPs), not from the internet.

---

## Scene 5: camera (Ramesh, camera on)

Tap the **camera** button next to the mic and point it at the stack of cartons.

**You say:**
> Order 4521 ke cartons dekh ke gino.

*Look at the cartons for order 4521 and count them.*

**KaamAI says:** "I count __ cartons; the order says 60."

Point it at the torn carton.

**You say:**
> Ye carton phat gaya hai.

*This carton is torn.*

**KaamAI says:** "Damage photo saved for shipment __."

**On screen:** the laptop feed shows *Counted by camera* and the damage photo.

---

## Scene 6: Marathi (phone as Sunita)

**You say:**
> साखरेचा स्टॉक किती आहे?

*Sakharecha stock kiti aahe?* (How much sugar stock is there?)

**KaamAI says (in Marathi):** "25 bags of sugar."

**You say:**
> तूर डाळ वीस बॅग आली, श्री ट्रेडर्स कडून, तीन हजार रुपये दराने.

*Toor dal vees bag aali, Shree Traders kadun, teen hajaar rupaye darane.* (20 bags of toor dal
came in from Shree Traders, at Rs 3,000 each.)

**KaamAI says (in Marathi):** "20 bags of Toor Dal at Rs 3,000, which is 11% more than last time
(Rs 2,706). It needs the manager's approval. Shall I send it?"

**You say:**
> हो.

*Ho.* (Yes.)

**On screen:** the price warning on the read-back card, then the request on the laptop.

---

## Scene 7: the owner asks, and cuts it off (laptop as Anil, Ask KaamAI)

**You say:**
> Aaj ka poora summary detail mein batao.

*Tell me today's full summary in detail.*

While it is still talking, cut in:

> Bas bas, sirf aaj ka profit batao.

*Enough, just tell me today's profit.*

**On screen:** the long answer stops the moment you speak, then today's profit.

**Optional follow-ups:**
> Sharma Traders ka kitna baaki hai?

*How much does Sharma Traders still owe?*

> Kaun kaun si approval baaki hai?

*Which approvals are still waiting?* (It should mention order 4530 from this morning.)

---

## If something goes wrong

| What happens | What to say or do |
|---|---|
| It hears the wrong number | Say "Nahi, paintaalis" (*no, forty-five*). It fixes the draft. Keep this take: it shows the read-back working. |
| "Haan" isn't heard | Say "Haan, kar do" a little louder, or tap **Confirm** on the card. |
| It starts talking over you | Let go of the mic, wait for it to finish, then say the line again. |
| It asks a question back | Answer in a few words ("Pune", "paintaalis"), then wait. |
| It still misses after two tries | Cut the take, and start that scene again from its first line. |
