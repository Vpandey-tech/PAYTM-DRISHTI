# Paytm Drishti (दृष्टि)

An autonomous teammate for the shopkeeper whose Soundbox stays silent. It notices the silence,
investigates the box and the payment, acts, checks that the action worked, and asks a human only
when it must.

## Run

```powershell
pip install -r requirements.txt
npm install
.\start_demo.ps1 -Phone   # then open http://127.0.0.1:8000 (omit -Phone for laptop only)
```

API keys in `.env` are optional (see `.env.example`).

## Phone as the Soundbox

1. Put laptop and phone on the same network (the phone's own hotspot is the most reliable).
2. Start with `-Phone`, allow Python through the Windows firewall if asked, and click **Phone** on the laptop.
3. Scan the code, accept the certificate warning (**Advanced → Proceed**) and tap **साउंडबॉक्स चालू करें**.

The phone is the speaker, microphone and camera; the laptop shows Drishti's work and the Paytm team queue.
Phone access needs the pairing key and cannot use the demo or team controls.

## Voice

The shop hears only Hindi or Marathi, worded briefly: amounts, never account names. The language follows
the shopkeeper. **हमेशा सुनें** listens without tapping and ignores chatter that is not about payments.
Saying **“हाँ, अलार्म बजाओ”** confirms a mismatched QR.

## What it does

| Situation | Drishti | Verdict |
|---|---|---|
| Paid, box stuck | Notices the missing confirmation, resets the session, resends, confirms | Give the goods |
| Paid, box dead | Opens a technician ticket; announces once if the box returns within 15 minutes | Give the goods, box needs help |
| Bank still processing | Watches by itself (survives restarts); announces only on success | Wait |
| Bank too slow | Escalates to the Paytm team and keeps watching | Human |
| Claim with no new payment | Refuses and asks for a standee photo | Do not give |
| Swapped QR sticker | Reads the QR, owner confirms, signed siren, fraud ticket | Stop using the QR |
| Two equal amounts | Asks for the last four digits and continues | One question |

## Money rules (enforced in code and tests)

1. An announcement is signed only for a `SETTLED` payment into the shop's own account, at most 15 minutes old.
2. One payment is announced at most once, at the server and again inside the box.
3. Speech, receipts and language models never create or change an amount in the ledger.
4. The box holds only a public key (Ed25519) and checks the signature before reading a command.
5. A siren needs a recorded standee scan that does not match, plus the owner's confirmation.
6. Drishti never issues refunds.

## Code

`backend/rules.py` pure decisions · `backend/ledger.py` signing · `backend/engine.py` agent loop ·
`backend/language.py` Hindi/Marathi/Hinglish amounts · `backend/app.py` API ·
`src/lib/verifier.ts` box-side checks

## Test

```powershell
npm run lint; npm run test:py; npm run test:web
npm run build; npm run test:e2e      # needs: npx playwright install chromium
npm run check:keys                   # live: Hindi/Marathi speech and receipt reading (uses your keys)
npm run build; npm run test:live     # live: phone over HTTPS with simulated microphone and camera
```

## Honest limits

The UPI ledger, bank, Soundbox and remote reset are simulations. Drishti does not judge payment risk:
that stays with Paytm and the banks; it announces only payments whose status is success. The demo controls and the Paytm
team panel have no login; they are reachable only from this computer. The standee check relies on a
photo supplied by the shopkeeper. Production needs real device and switch integrations,
authentication and a hardware-protected signing key.
