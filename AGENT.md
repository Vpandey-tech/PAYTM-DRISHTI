# How Drishti's agents work

Drishti runs two cooperating loops on the server, every 0.4 seconds, with no one pressing a button.

| Agent | Time scale | Job |
|---|---|---|
| **Counter agent** | Seconds | One payment, one silent box: notice, investigate, fix, verify, tell the shopkeeper whether to give the goods |
| **Care agent** | Days | Remember every problem, spot repeats, ask the shopkeeper once, complain to Paytm with evidence, check the fix holds |

The counter agent is described in [README.md](README.md). This page is about the care agent ([backend/care.py](backend/care.py)).

## 1. What it watches

Every problem the counter agent handles is written down as an **incident** with its time and outcome.

| Problem | Recorded when | Example evidence line |
|---|---|---|
| **Soundbox** | A payment or alarm was not confirmed by the box; the shopkeeper reports the speaker was not audible | `₹450 payment: box online but silent; fixed by Drishti in 9s (remote reset and resend)` |
| **Bank** | A payment stayed pending past the limit, or failed after waiting | `₹1,200 (ref …4821): pending beyond 90s; cleared after 2.1 min` |
| **Money not reaching the shop** | A customer says they paid but nothing is in the ledger; a receipt shows another account; a standee scan shows a QR paying someone else (a scan within minutes of a complaint explains it, so it counts once) | `Customer said ₹500 was paid; nothing reached the shop's account; the QR on the counter pays stranger9981@ybl` |

One event is recorded once (it has a unique reference), and its outcome is updated when the counter agent finishes.

## 2. When it speaks up

| Problem | Asks after | Within |
|---|---|---|
| Soundbox | 3 incidents | 7 days |
| Bank | 2 incidents | 7 days |
| Money not reaching the shop | 2 incidents | 7 days |

Then it asks, in Hindi or Marathi, for example:

> आपका साउंडबॉक्स इस हफ़्ते 3 बार चुप रहा। क्या पेटीएम को शिकायत भेज दूँ? बोलिए, भेजो या बाद में।
> (Your Soundbox went silent 3 times this week. Shall I send Paytm a complaint? Say "send" or "later".)

The shopkeeper answers by voice ("भेजो", "बाद में", "पाठवा", "नंतर") or with one tap. The card also shows **exactly what Paytm will receive**.

## 3. Rules that stop it from nagging

1. **One question at a time.** If two problems are due, the second waits until the first is answered.
2. **Only in a quiet moment.** Never while a customer is being served: nothing in flight and nothing on screen changed in the last 8 seconds.
3. **Spoken once.** The question is said once when it appears and is never replayed after a reload. Later news (Paytm fixed it, it came back) is shown on screen only. The one other thing it says is a short confirmation right after the shopkeeper says "send".
4. **"Later" means later.** Not asked again for 24 hours, and then only if the problem has happened again since.
5. **Silence is never consent.** An unanswered question is dropped after 10 minutes; nothing is sent.
6. **No repeat complaints.** After a complaint is filed, new incidents are added to it; the shopkeeper is not asked again.
7. **No false understanding.** A bare "नहीं" is not "later" ("बॉक्स नहीं बोला" is a payment complaint, not an answer); a sentence with an amount is always treated as a payment question.

## 4. What Paytm receives

A **Complaint** ticket in the Paytm team queue:

- Shop, merchant ID and device ID
- Every incident with its time and what happened in the end
- **Likely cause** and **requested action**, from plain rules. Examples:
  - The box stays online but its session sticks → *check SIM network quality and firmware; replace the box if resets keep being needed.*
  - No heartbeat → *check power adapter, battery and SIM.*
  - Mostly pending payments → *check the settlement bank's response times for this merchant.*
- A **time pattern** when most incidents fall in one two-hour band (for example, *3 of 4 between 18:00 and 20:00*)
- **Money affected**: total amount across the payments involved
- **Consent**: who approved and how (*Shopkeeper approved by voice at 29 Nov 18:42*)

## 5. Other things it watches on its own

- **A QR that pays someone else** is reported to the Paytm team the moment it is scanned, marked *to verify*. The alarm still needs the shopkeeper's yes. The scanner shows the exact account the QR pays.
- **A payment stuck at the bank** is checked once a day and each check is written to the **Bank watch** log. After 3 days still pending, Drishti tells the shopkeeper to talk to their bank. When several payments are late but clear later, it says plainly that the delay is the bank's, not Paytm's. When 3 or more payments are late at the same time, it sends **one bank report** listing all of them, stops alerting about those payments, updates the report if one clears or fails later, and keeps watching new payments normally.
- **A box that is off**: the money is confirmed from the ledger, so the shopkeeper can give the goods; Drishti asks them to check the plug. If the box stays off past the grace period (30 s in the demo, 30 min in production) it calls a technician with the outage details. When power returns, a fresh payment is announced; an older one is reported on screen, never announced as new. When the Paytm team clicks **Dispatch technician**, the shopkeeper's screen shows **Technician on the way**, and no second technician is called for the same outage.

## 6. After it is sent

```
incidents ─► ASKING ─(send)─► FILED ─(Paytm: Mark fixed)─► VERIFYING ─(no repeat)─► FIXED
                │               ▲                             │
                └─(later/none)─► SNOOZED                      └─(it happens again)─► FILED, re-opened with a note
```

Drishti does not take "fixed" on trust. It keeps watching. If the problem returns, it re-opens the complaint with *"Problem returned after Paytm marked it fixed"* and tells the shopkeeper on screen; nothing for them to do.

## 7. What the screens show

- **Agent bar** (one line, updated in place): what it is doing right now (*Fixing the Soundbox*, *Watching the bank*, *Waiting for your answer*, *Checking Paytm's fix holds*), the box heartbeat, and this week's counts per problem (*Soundbox 2/3*).
- **Question card**: the question, the evidence and two buttons.
- **News line**: complaint sent, fix being checked, fix confirmed, re-opened.
- **Paytm team panel**: the complaint with cause, request, pattern, evidence and consent; **Mark fixed** starts the check.

## 8. Trade-offs, honestly

| Choice | Why | Cost |
|---|---|---|
| Plain rules for thresholds and causes, not an AI model | Predictable and explainable to the shopkeeper and to Paytm; works offline | Causes are "likely", not proven |
| Ask before sending | The shopkeeper stays in charge; matches the human-in-the-loop rule | One question to answer |
| Thresholds per problem (3 / 2 / 2) | A single silent box is common; two stuck payments or two fake QRs in a week are already serious | Tunable in [backend/config.py](backend/config.py) |
| Fix check of 2 minutes | Lets the demo show the full loop | Production would watch for 7 days (`DRISHTI_CARE_VERIFY`) |
| Complaint is a ticket in Drishti's own queue | No real Paytm support API is available here | Production would call Paytm's CRM/ticketing API with the same evidence |

## 9. Tests

[backend/tests/test_care.py](backend/tests/test_care.py) covers: asking only at the threshold; never while serving a customer; "later" and the snooze; silence is not consent; new incidents joining a filed complaint; fix verified, and re-opened when the problem returns; bank and QR problems; one question at a time; voice answers that must not collide with payment talk; time patterns; and hosted access. [backend/tests/test_followups.py](backend/tests/test_followups.py) covers missing money, manual QR reports, daily bank checks and the box-off flow. The browser test ([scripts/e2e.mjs](scripts/e2e.mjs)) checks that the question is spoken exactly once and nothing is sent before "send".
