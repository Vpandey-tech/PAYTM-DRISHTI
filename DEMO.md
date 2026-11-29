# 3-minute judge demo (phone + laptop)

## Before you go on

1. Turn on the phone hotspot and connect the laptop to it. Stop any old server.
2. Run `.\start_demo.ps1 -Phone`. Wait about a minute until it prints **demo voice is ready**.
3. Laptop: open http://127.0.0.1:8000 and choose **Soundbox on a phone**. Scan the code with the phone.
4. Phone: **Advanced → Proceed**, tap **साउंडबॉक्स चालू करें**, allow microphone and camera, volume full.
5. Press **Reset** on the laptop. Keep the printed fake sticker in your pocket.

## Script

| Time | Do | Say |
|---|---|---|
| 0:00 | Show both screens | "Customer says *I paid*. The box is silent. Goods or no goods?" |
| 0:20 | Laptop: **Stuck**, then **₹450 payment succeeds** | Stay quiet. The phone announces by itself. "Nobody asked. Drishti noticed, reset, resent and verified." |
| 0:55 | **₹1,200 stuck at bank**, then **Bank succeeds** | "Not confirmed, so no announcement. It watched and spoke on its own." |
| 1:20 | **₹450 to a fake QR sticker**. Tap mic: "पाँच सौ रुपये आए, बॉक्स नहीं बोला" | "No payment. Drishti opens the camera itself." Show the printed sticker. |
| 1:45 | Tap mic: "हाँ, अलार्म बजाओ" | "Siren, and the Paytm fraud team has the case. Caught on the first victim." |
| 2:05 | **Powered off**, then **₹450 payment succeeds** | First: "Money received, check the plug." About 30 seconds later, still off: technician called with the outage details. "It asks you first, then calls for help." |
| 2:20 | **Stuck**, then **₹450 payment succeeds**; wait about 10 seconds | "Third silent box this week. Drishti waits until no customer is at the counter, asks once, and shows what Paytm will get." Say **"हाँ, भेजो"**. Show the complaint in the Paytm panel, click **Mark fixed**: "It does not trust 'fixed'; it keeps watching." |
| 2:45 | **Working**, then **Try to cheat the Soundbox** | "Edited, forged, redirected, late and replayed commands: all refused." |
| 3:00 | Point at the counter | "Zero announcements without settled money." |

The amount spoken in the mic line must have **no** recent matching payment (use 500), so Drishti finds nothing.

## If something goes wrong

| Problem | Do this |
|---|---|
| Phone cannot connect | Reload the page on the laptop and choose **Soundbox on this laptop** |
| Mic not understood | Tap a sample sentence on the laptop, or type |
| Camera fails | Laptop: **Sample: swapped sticker** |
| Internet drops | Typing, QR scanning and the recorded demo voice keep working; speaking to Drishti does not |

## Likely questions

- **Won't it spam the shopkeeper?** One question at a time, only when the counter is quiet, spoken once; "later" means a day and new evidence; silence sends nothing.

- **Where is the AI?** Hindi and Marathi speech, language detection, receipt reading, and an agent loop that acts and verifies unasked. Money decisions are fixed rules on purpose.
- **Is this real Paytm data?** No. Ledger, bank, box and remote reset are simulated.
- **Can you see a payment to a fake QR?** No. That is why Drishti checks the standee itself.
- **Can the AI be tricked into a chime?** Speech and images only look payments up. Only a settled ledger row can be signed.
